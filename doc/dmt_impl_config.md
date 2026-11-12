# Application Configuration

`dmt/core/config.py` is the configuration layer for settings shared by all projects and connections. It reads `config.yaml` in the data folder (`DMT_DATA_DIR`, otherwise `~/.config/dmt` for the backend CLI). The app sets this folder: source runs and builds inside the repository share `data/config.yaml` at the repository root, outside build output and excluded from Git. Distributed builds outside the checkout retain their standalone data location ([The data folder](dmt_impl_ui.md#the-data-folder)).

This is separate from a project's resources, Electron's remembered state, and react-doc's own configuration.

```yaml
network:
  trustWindowsCertificates: true
```

## Network trust

`network.trustWindowsCertificates` is a boolean, defaulting to **false** when omitted. The example above explicitly opts this machine into Windows trust:

- **true**: on Windows, sign-in, environment discovery and Dataverse sessions use Windows-trusted certificate authorities through Python's default SSL context, including administrator-installed corporate/private CAs.
- **false**: use Requests' normal certificate bundle instead, without adding Windows trust.

Neither value disables certificate or hostname verification or accepts arbitrary untrusted/self-signed certificates. Other operating systems retain Requests' normal trust behavior. Explicit `REQUESTS_CA_BUNDLE` / `CURL_CA_BUNDLE` settings retain precedence in either mode; proxy selection is unchanged.

The transport reads the configuration when creating a session. Existing sessions retain their policy: **restart the app and any running CLI processes after changing network trust** to apply it everywhere.

## Reading and writing

The registry exposes both operations without requiring a project:

- `config/get {}` returns the effective configuration, including defaults.
- `config/update { patch: { network: { trustWindowsCertificates: false } } }` validates and merges the supplied keys, writes atomically through the file layer, and returns the effective configuration.

All transports expose these APIs; for example:

```sh
dmt call config/get
dmt call config/update '{"patch":{"network":{"trustWindowsCertificates":false}}}'
```

A missing or empty file uses defaults and is not created by a read. Unknown keys, non-mapping sections, malformed YAML, and non-boolean values (including `"false"`, `0`, and `null`) are reported as errors, never silently coerced. An invalid update leaves the existing file unchanged. The file contains settings only, never secrets or certificate contents.
