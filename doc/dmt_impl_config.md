# Application Configuration

`dmt/core/config.py` is the configuration layer for settings shared by all projects and connections. It reads `config.yaml` in the data folder (`DMT_DATA_DIR`, otherwise `~/.config/dmt` for the backend CLI). The app sets this folder: source runs and builds inside the repository share `data/config.yaml` at the repository root, outside build output and excluded from Git. Distributed builds outside the checkout retain their standalone data location ([The data folder](dmt_impl_ui.md#the-data-folder)).

This is separate from a project's resources, Electron's remembered state, and react-doc's own configuration.

```yaml
network:
  trustWindowsCertificates: true
reactDoc:
  pathCandidateList: [../react-doc, ~/work/react-doc]
```

## The settings, declared once

What the file may hold is declared in one place, `backend/dmt/core/config_setting.yaml`: its sections, their settings, and the `type`, `default` and `description` of each. It has two readers, which check the file against that declaration the same way and fill in the defaults:

| reader | when | what it reads |
| --- | --- | --- |
| `dmt/core/config.py` (`config_get`, `config_update`) | the backend, at run time | every setting |
| `app/build-script/app-config.js` (`appConfigRead`) | the build of the app (`vite.config.mjs`), before any backend runs | every setting; the build uses `reactDoc` |

A type is one both readers check (`TYPE_CHECK` in each): `boolean`, or `path-list` (a list of non-empty folder paths). A new setting is a line in the declaration and a section of this document; a new type is a check in both readers. The build reads the data folder a run from the checkout uses (`DMT_DATA_DIR`, else `{repository}/data`); the backend CLI run on its own, without `DMT_DATA_DIR`, reads `~/.config/dmt`.

| setting | type | default |
| --- | --- | --- |
| `network.trustWindowsCertificates` | boolean | `false` ([Network trust](#network-trust)) |
| `reactDoc.pathCandidateList` | path-list | `[../react-doc, ../../react-doc]` ([Where react-doc is](#where-react-doc-is)) |

## Network trust

`network.trustWindowsCertificates` is a boolean, defaulting to **false** when omitted. The example above explicitly opts this machine into Windows trust:

- **true**: on Windows, sign-in, environment discovery and Dataverse sessions use Windows-trusted certificate authorities through Python's default SSL context, including administrator-installed corporate/private CAs.
- **false**: use Requests' normal certificate bundle instead, without adding Windows trust.

Neither value disables certificate or hostname verification or accepts arbitrary untrusted/self-signed certificates. Other operating systems retain Requests' normal trust behavior. Explicit `REQUESTS_CA_BUNDLE` / `CURL_CA_BUNDLE` settings retain precedence in either mode; proxy selection is unchanged.

The transport reads the configuration when creating a session. Existing sessions retain their policy: **restart the app and any running CLI processes after changing network trust** to apply it everywhere.

## Where react-doc is

The app is built from react-doc's source (its diagrams: [The diagrams](dmt_impl_ui.md#the-diagrams)) and the backend runs react-doc's command line for the doc page of a project ([The doc page](dmt_impl_doc_page.md)). Both look for it the same way, the first that holds what they need:

1. `DMT_REACT_DOC`, when set;
2. each folder of `reactDoc.pathCandidateList`, in order: absolute, `~/…` from the home folder, or relative to the repository (the folder holding `app/` and `backend/`).

The default list covers a checkout beside the repository (`../react-doc`) and one beside the folder holding it (`../../react-doc`, for a repository kept as `{name}/main`), so both layouts the tool is developed in build with no setting. A list in the file replaces the default one. The build looks for `package/cloud-dev-vis`, the backend for `main/frontend/cli/doc-cli.js`, then for `react-doc` on the PATH; when nothing is found, the error names every folder tried.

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
