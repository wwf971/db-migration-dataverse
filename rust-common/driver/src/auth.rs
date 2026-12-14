//! How a connection authenticates (doc/dmt_impl_connection.md#authentication), as the other tools
//! of db-migration-tool do (backend/dmt/driver/auth.py):
//!
//! ```text
//! none                       nothing: a mock, a proxy that authenticates for us
//! bearer                     a token given as a secret (token)
//! basic                      user + password
//! ntlm                       domain\user + password (on-premises AD): a handshake of the connection
//!                            itself, made by the driver (webapi.rs) with ntlm_* below
//! oauth-client-credentials   an app of Entra ID: tenant, clientId, the secret clientSecret
//! entra-user                 a person's Microsoft account: signed in on Microsoft's own page (the
//!                            device code flow), or its user and password given directly
//! ```
//!
//! A `Connection` is one account: its file, the secrets typed for it, and the token it was given,
//! shared by every worker working as that account. Nothing of it is written anywhere.

use base64::Engine;
use base64::engine::general_purpose::STANDARD as BASE64;
use serde_json::{Value, json};
use std::sync::Mutex;
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{Duration, Instant};

use super::DriverError;
use super::connection::{ConnectionConfig, SecretMap};
use crate::throughput::Throughput;
use dmt_base::value::text_at;

/// the app a sign-in is made as, when the connection names none: the public client Microsoft
/// publishes for developing against Dataverse
const ENTRA_CLIENT_ID_DEFAULT: &str = "51f81489-12ee-4a9e-aaae-a2591f45987d";
const ENTRA_AUTHORITY_DEFAULT: &str = "https://login.microsoftonline.com";
const TOKEN_TIMEOUT_SEC: u64 = 30;
/// a token is asked again this long before it expires
const TOKEN_MARGIN_SEC: u64 = 120;

/// what a connection did, for the log of a run
#[derive(Debug, Default)]
pub struct Stat {
    pub request: AtomicU64,
    pub throttled: AtomicU64,
    pub retried: AtomicU64,
    pub failed: AtomicU64,
    pub row_read: AtomicU64,
    pub row_written: AtomicU64,
    /// how long its requests waited before they were asked again, in microseconds
    pub wait_micro: AtomicU64,
}

impl Stat {
    pub fn snapshot(&self) -> Value {
        json!({
            "request": self.request.load(Ordering::Relaxed), "throttled": self.throttled.load(Ordering::Relaxed), "retried": self.retried.load(Ordering::Relaxed),
            "failed": self.failed.load(Ordering::Relaxed), "rowRead": self.row_read.load(Ordering::Relaxed),
            "rowWritten": self.row_written.load(Ordering::Relaxed), "waitSec": self.wait_micro.load(Ordering::Relaxed) as f64 / 1e6,
        })
    }

    pub fn wait_add(&self, seconds: f64) {
        self.wait_micro.fetch_add((seconds.max(0.0) * 1e6) as u64, Ordering::Relaxed);
    }
}

pub struct Connection {
    pub config: ConnectionConfig,
    secret: Mutex<SecretMap>,
    token: Mutex<Option<(String, Instant)>>,
    pub stat: Stat,
    /// how much a run asks of it at once (throughput.rs): as its file says, changed in the window
    throughput: Mutex<Throughput>,
    /// the parallelism its database recommends, as it answered who the connection is (x-ms-dop-hint)
    dop_hint: Mutex<Option<usize>>,
}

fn http_client() -> Result<reqwest::blocking::Client, DriverError> {
    reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(TOKEN_TIMEOUT_SEC))
        .build()
        .map_err(|error| DriverError::new(format!("the http client could not be made: {error}"), 0))
}

impl Connection {
    pub fn new(config: ConnectionConfig, secret: SecretMap) -> Connection {
        let throughput = Throughput::of_option(&config.option);
        Connection { config, secret: Mutex::new(secret), token: Mutex::new(None), stat: Stat::default(), throughput: Mutex::new(throughput), dop_hint: Mutex::new(None) }
    }

    pub fn throughput(&self) -> Throughput {
        self.throughput.lock().map(|said| *said).unwrap_or_default()
    }

    pub fn throughput_set(&self, throughput: Throughput) {
        if let Ok(mut said) = self.throughput.lock() {
            *said = throughput;
        }
    }

    pub fn dop_hint(&self) -> Option<usize> {
        self.dop_hint.lock().ok().and_then(|said| *said)
    }

    pub fn dop_hint_set(&self, hint: Option<usize>) {
        if let Ok(mut said) = self.dop_hint.lock() {
            *said = hint;
        }
    }

    pub fn secret_get(&self, key: &str) -> Option<String> {
        self.secret.lock().ok().and_then(|map| map.get(key).cloned()).filter(|value| !value.is_empty())
    }

    pub fn secret_set(&self, key: &str, value: &str) {
        if let Ok(mut map) = self.secret.lock() {
            map.insert(key.to_string(), value.to_string());
        }
        // what was asked with the secret before is asked again
        if let Ok(mut token) = self.token.lock() {
            *token = None;
        }
    }

    /// what the connection still lacks before it can be used: "" when nothing
    pub fn lack(&self) -> String {
        let auth = &self.config.auth;
        match self.config.auth_kind() {
            "bearer" if self.secret_get("token").is_none() => "its token is not given".into(),
            "basic" | "ntlm" if self.secret_get("password").is_none() => "its password is not given".into(),
            "oauth-client-credentials" => {
                if text_at(auth, "tenant").is_empty() || text_at(auth, "clientId").is_empty() {
                    "its file names no tenant or no clientId".into()
                } else if self.secret_get("clientSecret").is_none() {
                    "its client secret is not given".into()
                } else {
                    String::new()
                }
            }
            "entra-user" => {
                if self.secret_get("refreshToken").is_some() || (self.secret_get("password").is_some() && !text_at(auth, "user").is_empty()) {
                    String::new()
                } else {
                    "it is not signed in: sign in, or give its password".into()
                }
            }
            _ => String::new(),
        }
    }

    /// the Authorization header of one request; None for a connection sending none (none, ntlm)
    pub fn authorization(&self) -> Result<Option<String>, DriverError> {
        match self.config.auth_kind() {
            "bearer" => match self.secret_get("token") {
                Some(token) => Ok(Some(format!("Bearer {token}"))),
                None => Err(DriverError::new("the connection has no token (auth bearer)", 401)),
            },
            "basic" => match self.secret_get("password") {
                Some(password) => Ok(Some(format!("Basic {}", BASE64.encode(format!("{}:{password}", text_at(&self.config.auth, "user")))))),
                None => Err(DriverError::new("the connection has no password (auth basic)", 401)),
            },
            "oauth-client-credentials" | "entra-user" => Ok(Some(format!("Bearer {}", self.token_get(false)?))),
            _ => Ok(None),
        }
    }

    /// after a 401: whether asking for a new token may help
    pub fn token_refresh(&self) -> Result<bool, DriverError> {
        match self.config.auth_kind() {
            "oauth-client-credentials" | "entra-user" => {
                self.token_get(true)?;
                Ok(true)
            }
            _ => Ok(false),
        }
    }

    fn token_get(&self, is_forced: bool) -> Result<String, DriverError> {
        let mut held = self.token.lock().map_err(|_| DriverError::new("the token of the connection is not reachable", 0))?;
        if let Some((token, expire)) = held.as_ref() {
            if !is_forced && Instant::now() + Duration::from_secs(TOKEN_MARGIN_SEC) < *expire {
                return Ok(token.clone());
            }
        }
        let body = if self.config.auth_kind() == "entra-user" { self.entra_token(&self.config.url)? } else { self.client_credentials_token()? };
        let token = text_at(&body, "access_token").to_string();
        let expires_in = body.get("expires_in").and_then(|said| said.as_f64().or_else(|| said.as_str().and_then(|text| text.parse().ok()))).unwrap_or(3600.0);
        *held = Some((token.clone(), Instant::now() + Duration::from_secs_f64(expires_in.max(0.0))));
        Ok(token)
    }

    fn authority(&self) -> String {
        Some(text_at(&self.config.auth, "authority")).filter(|said| !said.is_empty()).unwrap_or(ENTRA_AUTHORITY_DEFAULT).trim_end_matches('/').to_string()
    }

    /// the client credentials flow of Entra ID: POST {authority}/{tenant}/oauth2/v2.0/token
    fn client_credentials_token(&self) -> Result<Value, DriverError> {
        let auth = &self.config.auth;
        let (tenant, client_id) = (text_at(auth, "tenant"), text_at(auth, "clientId"));
        let secret = self.secret_get("clientSecret");
        let (false, false, Some(secret)) = (tenant.is_empty(), client_id.is_empty(), secret) else {
            return Err(DriverError::new("auth oauth-client-credentials needs tenant, clientId and the secret clientSecret", 401));
        };
        let scope = Some(text_at(auth, "scope")).filter(|said| !said.is_empty()).map(str::to_string).unwrap_or_else(|| format!("{}/.default", self.config.url.trim_end_matches('/')));
        let form = [("grant_type", "client_credentials"), ("client_id", client_id), ("client_secret", secret.as_str()), ("scope", scope.as_str())];
        let answer = http_client()?
            .post(format!("{}/{tenant}/oauth2/v2.0/token", self.authority()))
            .form(&form)
            .send()
            .map_err(|error| DriverError::transient(format!("the token request failed: {error}"), 0))?;
        let status = answer.status().as_u16();
        let text = answer.text().unwrap_or_default();
        if status != 200 {
            return Err(DriverError::new(format!("the token request was refused ({status}): {}", text.chars().take(300).collect::<String>()), 401));
        }
        let body: Value = serde_json::from_str(&text).map_err(|_| DriverError::new("the token request answered no JSON", 401))?;
        if text_at(&body, "access_token").is_empty() {
            return Err(DriverError::new("the token request answered no token", 401));
        }
        Ok(body)
    }

    // ---------- a person's Microsoft account

    fn entra_post(&self, endpoint: &str, data: &[(&str, &str)]) -> Result<Value, DriverError> {
        let auth = &self.config.auth;
        let tenant = Some(text_at(auth, "tenant")).filter(|said| !said.is_empty()).unwrap_or("organizations");
        let client_id = Some(text_at(auth, "clientId")).filter(|said| !said.is_empty()).unwrap_or(ENTRA_CLIENT_ID_DEFAULT);
        let mut form: Vec<(&str, &str)> = vec![("client_id", client_id)];
        form.extend_from_slice(data);
        let answer = http_client()?
            .post(format!("{}/{tenant}/oauth2/v2.0/{endpoint}", self.authority()))
            .form(&form)
            .send()
            .map_err(|error| DriverError::transient(format!("Microsoft sign-in could not be reached: {error}"), 0))?;
        let status = answer.status().as_u16();
        let text = answer.text().unwrap_or_default();
        let mut body: Value = serde_json::from_str(&text).unwrap_or_else(|_| json!({ "error": "invalid_answer", "error_description": text.chars().take(300).collect::<String>() }));
        if status != 200 && body.get("error").is_none() {
            body["error"] = json!(format!("http_{status}"));
        }
        Ok(body)
    }

    fn entra_error(body: &Value, what: &str) -> DriverError {
        let said = Some(text_at(body, "error_description")).filter(|said| !said.is_empty()).unwrap_or(text_at(body, "error"));
        let text = said.split("Trace ID").next().unwrap_or("").trim().to_string();
        let hint = if ["AADSTS50076", "AADSTS50079", "AADSTS50158"].iter().any(|code| text.contains(code)) {
            " The account asks for a second factor, which a password alone cannot give: sign in instead."
        } else {
            ""
        };
        DriverError { code: text_at(body, "error").to_string(), ..DriverError::new(format!("{what}: {text}{hint}"), 401) }
    }

    fn entra_scope(resource: &str) -> String {
        format!("{}/.default offline_access", resource.trim_end_matches('/'))
    }

    /// a token of the person for a resource: from the refresh token a sign-in left, else from user
    /// and password. The newest refresh token is kept (in memory)
    fn entra_token(&self, resource: &str) -> Result<Value, DriverError> {
        let scope = Self::entra_scope(resource);
        let refresh_token = self.secret_get("refreshToken");
        let password = self.secret_get("password");
        let user = text_at(&self.config.auth, "user");
        let body = if let Some(refresh_token) = &refresh_token {
            let body = self.entra_post("token", &[("grant_type", "refresh_token"), ("refresh_token", refresh_token), ("scope", &scope)])?;
            if text_at(&body, "access_token").is_empty() {
                return Err(Self::entra_error(&body, "the sign-in is no longer valid, sign in again"));
            }
            body
        } else if let (Some(password), false) = (&password, user.is_empty()) {
            let body = self.entra_post("token", &[("grant_type", "password"), ("username", user), ("password", password), ("scope", &scope)])?;
            if text_at(&body, "access_token").is_empty() {
                return Err(Self::entra_error(&body, "the user and password were refused"));
            }
            body
        } else {
            return Err(DriverError::new("the connection is not signed in: sign in, or give its user and its password", 401));
        };
        let newest = text_at(&body, "refresh_token");
        if !newest.is_empty() && Some(newest) != refresh_token.as_deref() {
            if let Ok(mut map) = self.secret.lock() {
                map.insert("refreshToken".into(), newest.to_string());
            }
        }
        Ok(body)
    }

    /// the device code flow, started: a code the person types on Microsoft's page
    pub fn signin_start(&self) -> Result<Value, DriverError> {
        let scope = Self::entra_scope(&self.config.url);
        let body = self.entra_post("devicecode", &[("scope", &scope)])?;
        if text_at(&body, "device_code").is_empty() {
            return Err(Self::entra_error(&body, "the sign-in could not be started"));
        }
        let verification = Some(text_at(&body, "verification_uri")).filter(|said| !said.is_empty()).unwrap_or(text_at(&body, "verification_url"));
        Ok(json!({
            "deviceCode": text_at(&body, "device_code"), "userCode": text_at(&body, "user_code"), "verificationUri": verification,
            "expiresIn": body.get("expires_in").and_then(Value::as_i64).unwrap_or(900), "interval": body.get("interval").and_then(Value::as_i64).unwrap_or(5),
            "message": text_at(&body, "message"),
        }))
    }

    /// false while the person has not finished; true once they have, the refresh token kept
    pub fn signin_poll(&self, device_code: &str) -> Result<bool, DriverError> {
        let body = self.entra_post("token", &[("grant_type", "urn:ietf:params:oauth:grant-type:device_code"), ("device_code", device_code)])?;
        if matches!(text_at(&body, "error"), "authorization_pending" | "slow_down") {
            return Ok(false);
        }
        if text_at(&body, "access_token").is_empty() {
            return Err(Self::entra_error(&body, "the sign-in did not finish"));
        }
        if let Ok(mut map) = self.secret.lock() {
            map.insert("refreshToken".into(), text_at(&body, "refresh_token").to_string());
        }
        let expires_in = body.get("expires_in").and_then(Value::as_f64).unwrap_or(3600.0);
        if let Ok(mut token) = self.token.lock() {
            *token = Some((text_at(&body, "access_token").to_string(), Instant::now() + Duration::from_secs_f64(expires_in.max(0.0))));
        }
        Ok(true)
    }
}

// ---------- ntlm: the messages of its handshake

/// the user and the domain an ntlm connection signs in as: `CORP\user` in the user says both
pub fn ntlm_credentials(config: &ConnectionConfig, password: &str) -> ntlmclient::Credentials {
    let user = text_at(&config.auth, "user");
    let (domain, user) = match user.split_once('\\') {
        Some((domain, user)) => (domain.to_string(), user.to_string()),
        None => (text_at(&config.auth, "domain").to_string(), user.to_string()),
    };
    ntlmclient::Credentials { username: user, password: password.to_string(), domain }
}

fn workstation() -> String {
    std::env::var("COMPUTERNAME").or_else(|_| std::env::var("HOSTNAME")).ok().filter(|name| !name.is_empty()).unwrap_or_else(|| "WORKSTATION".into())
}

/// the first message of the handshake (negotiate), as the value of an Authorization header after its scheme
pub fn ntlm_negotiate() -> Result<String, DriverError> {
    let flags = ntlmclient::Flags::NEGOTIATE_UNICODE | ntlmclient::Flags::REQUEST_TARGET | ntlmclient::Flags::NEGOTIATE_NTLM | ntlmclient::Flags::NEGOTIATE_WORKSTATION_SUPPLIED;
    let message = ntlmclient::Message::Negotiate(ntlmclient::NegotiateMessage { flags, supplied_domain: String::new(), supplied_workstation: workstation(), os_version: Default::default() });
    let bytes = message.to_bytes().map_err(|error| DriverError::new(format!("the ntlm negotiation could not be written: {error:?}"), 401))?;
    Ok(BASE64.encode(bytes))
}

/// the third message (authenticate) answering the challenge of the server
pub fn ntlm_authenticate(challenge_base64: &str, credentials: &ntlmclient::Credentials) -> Result<String, DriverError> {
    let wrong = |what: &str| DriverError::new(format!("the ntlm challenge of the server {what}"), 401);
    let bytes = BASE64.decode(challenge_base64.trim()).map_err(|_| wrong("is not base64"))?;
    let message = ntlmclient::Message::try_from(bytes.as_slice()).map_err(|_| wrong("could not be read"))?;
    let ntlmclient::Message::Challenge(challenge) = message else {
        return Err(wrong("is no challenge"));
    };
    let target_info: Vec<u8> = challenge.target_information.iter().flat_map(|entry| entry.to_bytes()).collect();
    let response = ntlmclient::respond_challenge_ntlm_v2(challenge.challenge, &target_info, ntlmclient::get_ntlm_time(), credentials);
    let flags = ntlmclient::Flags::NEGOTIATE_UNICODE | ntlmclient::Flags::NEGOTIATE_NTLM;
    let message = response.to_message(credentials, &workstation(), flags);
    let bytes = message.to_bytes().map_err(|error| DriverError::new(format!("the ntlm answer could not be written: {error:?}"), 401))?;
    Ok(BASE64.encode(bytes))
}
