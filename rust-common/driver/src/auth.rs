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
//! shared by every worker working as that account. Nothing of it is written anywhere, but where whoever
//! made it keeps the newest refresh token a sign-in is given (`keep_set`: the app, in its workspace).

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
/// the discovery service of Dataverse: the environments an account sees
pub const DISCOVERY_DEFAULT: &str = "https://globaldisco.crm.dynamics.com";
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

/// where a newer secret Entra gives (its refresh token) is kept: (key, value)
pub type SecretKeep = Box<dyn Fn(&str, &str) + Send + Sync>;

pub struct Connection {
    pub config: ConnectionConfig,
    /// where a newer refresh token goes besides this connection; None: nowhere
    keep: Option<SecretKeep>,
    /// how a message names signing in, after "sign in": "" (the Migration check execution tool), " (connection/signin)" (the app)
    signin_said: String,
    secret: Mutex<SecretMap>,
    token: Mutex<Option<(String, Instant)>>,
    pub stat: Stat,
    /// how much a run asks of it at once (throughput.rs): as its file says, changed in the window
    throughput: Mutex<Throughput>,
    /// the parallelism its database recommends, as it answered who the connection is (x-ms-dop-hint)
    dop_hint: Mutex<Option<usize>>,
}

fn http_client() -> Result<reqwest::blocking::Client, DriverError> {
    // the sign-in of Entra is asked through the proxy of the system as the system says it (webapi.rs:
    // a ProxyServer of Windows written by protocol is not read by the http client itself)
    super::webapi::apply_system_proxy(reqwest::blocking::Client::builder(), ENTRA_AUTHORITY_DEFAULT)
        .timeout(Duration::from_secs(TOKEN_TIMEOUT_SEC))
        .build()
        .map_err(|error| DriverError::new(format!("the http client could not be made: {error}"), 0))
}

impl Connection {
    pub fn new(config: ConnectionConfig, secret: SecretMap) -> Connection {
        let throughput = Throughput::of_option(&config.option);
        Connection { config, keep: None, signin_said: String::new(), secret: Mutex::new(secret), token: Mutex::new(None), stat: Stat::default(), throughput: Mutex::new(throughput), dop_hint: Mutex::new(None) }
    }

    /// the newest refresh token kept by whoever made the connection too, and how its messages name signing in
    pub fn keep_set(mut self, keep: SecretKeep, signin_said: &str) -> Connection {
        self.keep = Some(keep);
        self.signin_said = signin_said.to_string();
        self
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

    /// The same connection asking its database in another version of the Web API: what it signs in with
    /// goes with it, in memory alone (nothing it learns is kept: it is made to ask once)
    pub fn with_api_version(&self, version: &str) -> Connection {
        let mut config = self.config.clone();
        config.api_version = version.to_string();
        let secret = crate::connection::SECRET_KEY_LIST.iter().filter_map(|key| self.secret_get(key).map(|value| (key.to_string(), value))).collect();
        Connection::new(config, secret)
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

    fn entra_error(&self, body: &Value, what: &str) -> DriverError {
        let said = Some(text_at(body, "error_description")).filter(|said| !said.is_empty()).unwrap_or(text_at(body, "error"));
        let text = said.split("Trace ID").next().unwrap_or("").trim().to_string();
        let hint = if ["AADSTS50076", "AADSTS50079", "AADSTS50158"].iter().any(|code| text.contains(code)) {
            format!(" The account asks for a second factor, which a password alone cannot give: sign in instead{}.", self.signin_said)
        } else {
            String::new()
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
                return Err(self.entra_error(&body, "the sign-in is no longer valid, sign in again"));
            }
            body
        } else if let (Some(password), false) = (&password, user.is_empty()) {
            let body = self.entra_post("token", &[("grant_type", "password"), ("username", user), ("password", password), ("scope", &scope)])?;
            if text_at(&body, "access_token").is_empty() {
                return Err(self.entra_error(&body, "the user and password were refused"));
            }
            body
        } else {
            return Err(DriverError::new(format!("the connection is not signed in: sign in{}, or give its user and its password", self.signin_said), 401));
        };
        let newest = text_at(&body, "refresh_token");
        if !newest.is_empty() && Some(newest) != refresh_token.as_deref() {
            if let Ok(mut map) = self.secret.lock() {
                map.insert("refreshToken".into(), newest.to_string());
            }
            if let Some(keep) = &self.keep {
                keep("refreshToken", newest);
            }
        }
        Ok(body)
    }

    /// the device code flow, started for the database of the connection: a code the person types on Microsoft's page
    pub fn signin_start(&self) -> Result<Value, DriverError> {
        self.signin_start_for(&self.config.url)
    }

    /// the device code flow, started for a resource (a database, the discovery service)
    pub fn signin_start_for(&self, resource: &str) -> Result<Value, DriverError> {
        let scope = Self::entra_scope(resource);
        let body = self.entra_post("devicecode", &[("scope", &scope)])?;
        if text_at(&body, "device_code").is_empty() {
            return Err(self.entra_error(&body, "the sign-in could not be started"));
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
        Ok(self.signin_poll_body(device_code)?.is_some())
    }

    /// None while the person has not finished; the tokens once they have, the refresh token kept by the connection
    pub fn signin_poll_body(&self, device_code: &str) -> Result<Option<Value>, DriverError> {
        let body = self.entra_post("token", &[("grant_type", "urn:ietf:params:oauth:grant-type:device_code"), ("device_code", device_code)])?;
        if matches!(text_at(&body, "error"), "authorization_pending" | "slow_down") {
            return Ok(None);
        }
        if text_at(&body, "access_token").is_empty() {
            return Err(self.entra_error(&body, "the sign-in did not finish"));
        }
        if let Ok(mut map) = self.secret.lock() {
            map.insert("refreshToken".into(), text_at(&body, "refresh_token").to_string());
        }
        let expires_in = body.get("expires_in").and_then(Value::as_f64).unwrap_or(3600.0);
        if let Ok(mut token) = self.token.lock() {
            *token = Some((text_at(&body, "access_token").to_string(), Instant::now() + Duration::from_secs_f64(expires_in.max(0.0))));
        }
        Ok(Some(body))
    }

    /// the environments the account sees, asked of the discovery service of Dataverse, by their names:
    /// [{ id, organizationId, name, uniqueName, url, region, version }]
    pub fn environment_list(&self) -> Result<Vec<Value>, DriverError> {
        let discovery = Some(text_at(&self.config.auth, "discovery")).filter(|said| !said.is_empty()).unwrap_or(DISCOVERY_DEFAULT).trim_end_matches('/').to_string();
        let token = text_at(&self.entra_token(&discovery)?, "access_token").to_string();
        let answer = http_client()?
            .get(format!("{discovery}/api/discovery/v2.0/Instances"))
            .header("Authorization", format!("Bearer {token}"))
            .header("Accept", "application/json")
            .send()
            .map_err(|error| DriverError::transient(format!("the discovery service could not be reached: {error}"), 0))?;
        let status = answer.status().as_u16();
        let text = answer.text().unwrap_or_default();
        if status != 200 {
            return Err(DriverError::new(format!("the discovery service refused ({status}): {}", text.chars().take(300).collect::<String>()), status));
        }
        let body: Value = serde_json::from_str(&text).unwrap_or_else(|_| json!({}));
        let said = |one: &Value, key_list: &[&str]| key_list.iter().map(|key| text_at(one, key)).find(|said| !said.is_empty()).unwrap_or("").to_string();
        let mut out: Vec<Value> = body.get("value").and_then(Value::as_array).into_iter().flatten()
            .map(|one| json!({
                "id": said(one, &["EnvironmentId"]), "organizationId": said(one, &["Id"]), "name": said(one, &["FriendlyName", "UniqueName"]),
                "uniqueName": said(one, &["UniqueName"]), "url": said(one, &["ApiUrl", "Url"]).trim_end_matches('/'), "region": said(one, &["Region"]), "version": said(one, &["Version"]),
            }))
            .collect();
        out.sort_by_key(|one| text_at(one, "name").to_lowercase());
        Ok(out)
    }
}

/// the id of an environment (or of an organization) where a connection names one instead of the url of its
/// database: the id alone, or the address of the environment in the maker portal
/// (https://make.powerapps.com/environments/{id}/…, the admin center's the same). "" for the url of a database
pub fn environment_hint_of(url: &str) -> String {
    let text = url.trim().to_lowercase();
    let id_at = |rest: &str| -> Option<usize> {
        let rest_id = rest.strip_prefix("default-").unwrap_or(rest);
        let skip = rest.len() - rest_id.len();
        guid_is_prefix(rest_id).then_some(skip + 36)
    };
    if id_at(&text) == Some(text.len()) {
        return text;
    }
    let mut from = 0;
    while let Some(found) = text[from..].find("/environment") {
        let start = from + found + "/environment".len();
        let rest = text[start..].strip_prefix('s').unwrap_or(&text[start..]);
        if let Some(rest) = rest.strip_prefix('/') {
            if let Some(length) = id_at(rest) {
                return rest[..length].to_string();
            }
        }
        from = start;
    }
    String::new()
}

/// whether a text starts with a GUID (8-4-4-4-12 hexadecimal digits)
fn guid_is_prefix(text: &str) -> bool {
    let byte_list = text.as_bytes();
    byte_list.len() >= 36
        && byte_list[..36].iter().enumerate().all(|(index, byte)| if [8, 13, 18, 23].contains(&index) { *byte == b'-' } else { byte.is_ascii_hexdigit() })
}

/// the environment of an id: of the environment, or of its organization
pub fn environment_find(environment_list: &[Value], hint: &str) -> Result<Value, DriverError> {
    let hint = hint.to_lowercase();
    if let Some(found) = environment_list.iter().find(|one| text_at(one, "id").to_lowercase() == hint || text_at(one, "organizationId").to_lowercase() == hint) {
        return Ok(found.clone());
    }
    let name_list = environment_list.iter().take(12).map(|one| format!("{} ({})", text_at(one, "name"), text_at(one, "id"))).collect::<Vec<_>>().join(", ");
    Err(DriverError::new(format!("the account sees no environment {hint}. It sees: {}", if name_list.is_empty() { "none" } else { &name_list }), 404))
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
