//! What a conversion is run with (doc/s2f_impl.md#runtimes), as python's `dmt/sql2fetchxml/runtime.py`
//! says it: its runtimes, built-in resources of the tool (/sql2fetchxml/runtime/{id}), each the language a
//! text is written in, what runs it, the API of Dataverse it reads through and the versions of each, as the
//! files written for it say them.

use serde_json::{Value, json};

pub const ROOT: &str = "/sql2fetchxml/runtime";

/// the SDKs a program in C# is written for: (id, label, targetFramework, the PackageReference of its project)
pub const SDK: [(&str, &str, &str, &str); 2] = [
    ("dataverse-client", ".NET 8, Dataverse ServiceClient (online)", "net8.0", "<PackageReference Include=\"Microsoft.PowerPlatform.Dataverse.Client\" Version=\"1.*\" />"),
    ("xrm-tooling", ".NET Framework 4.8, CrmServiceClient (on-premises and online)", "net48", "<PackageReference Include=\"Microsoft.CrmSdk.XrmTooling.CoreAssembly\" Version=\"9.1.*\" />"),
];
pub const SDK_DEFAULT: &str = "dataverse-client";

/// the runtimes a program in JavaScript is written for: (id, label, node, apiVersion)
pub const JS_RUNTIME: [(&str, &str, &str, &str); 1] = [("node-webapi", "Node.js 18 or later, Dataverse Web API v9.2 (fetch)", ">=18", "9.2")];
pub const JS_RUNTIME_DEFAULT: &str = "node-webapi";

/// <PackageReference Include="Name" Version="1.*" /> as its name and version
fn package_of(reference: &str) -> (String, String) {
    let found = |key: &str| reference.split(&format!("{key}=\"")).nth(1).and_then(|rest| rest.split('"').next()).unwrap_or("").to_string();
    (found("Include"), found("Version"))
}

fn csharp(sdk_id: &str, platform: &str, platform_version: &str, client: &str, reach: &str) -> Value {
    let (_, _, target_framework, package) = SDK.iter().copied().find(|one| one.0 == sdk_id).unwrap_or(SDK[0]);
    let (name, version) = package_of(package);
    json!({
        "id": format!("csharp-{sdk_id}"), "target": "csharp", "option": { "sdk": sdk_id }, "label": format!("{platform} {platform_version} · {client}"),
        "text": format!("C# 7.3 · {name} {version}"),
        "what": format!("A console program of {platform} {platform_version} reading Dataverse through the SDK for .NET (the Organization service, {client}): {reach}."),
        "partList": [
            { "role": "language", "name": "C#", "version": "7.3", "detail": "what .NET Framework and .NET both compile" },
            { "role": "platform", "name": platform, "version": platform_version, "detail": format!("TargetFramework {target_framework}") },
            { "role": "api", "name": "Dataverse SDK for .NET", "version": "9.x", "detail": format!("the Organization service: RetrieveMultiple(FetchExpression), {client}") },
            { "role": "package", "name": name, "version": version, "detail": "NuGet, fetched by dotnet build" },
            { "role": "auth", "name": "connection string of the SDK", "version": "", "detail": reach },
        ],
    })
}

/// the runtimes, each with what it is made of and the versions
pub fn runtime_list() -> Vec<Value> {
    let (js_id, _, node, api_version) = JS_RUNTIME[0];
    let node_version = node.trim_start_matches(['>', '=']);
    vec![
        json!({
            "id": "fetchxml", "target": "fetchxml", "option": {}, "label": "FetchXML · Web API or SDK", "text": "nothing runs it here",
            "what": "One FetchXML query, run by whoever sends it: the Web API (GET {table set}?fetchXml=...), the SDK for .NET (RetrieveMultiple of a FetchExpression), FetchXML Builder, a view.",
            "partList": [
                { "role": "language", "name": "FetchXML", "version": "", "detail": "only what every version of Dataverse reads" },
                { "role": "api", "name": "Dataverse Web API", "version": "v9.2", "detail": "GET {table set}?fetchXml=..." },
                { "role": "api", "name": "Dataverse SDK for .NET", "version": "9.x", "detail": "RetrieveMultiple(FetchExpression)" },
            ],
        }),
        csharp("dataverse-client", ".NET", "8", "ServiceClient", "online"),
        csharp("xrm-tooling", ".NET Framework", "4.8", "CrmServiceClient", "on-premises and online"),
        json!({
            "id": format!("javascript-{js_id}"), "target": "javascript", "option": { "runtime": js_id },
            "label": format!("Node.js {node_version}+ · Web API v{api_version}"),
            "text": "JavaScript (ES2022 modules) · no npm package",
            "what": "A program of Node.js reading Dataverse through its Web API with fetch: OData 4.0, FetchXML as ?fetchXml=, an application user of the environment signing in with a client secret.",
            "partList": [
                { "role": "language", "name": "JavaScript", "version": "ES2022", "detail": "ES modules (package.json type module)" },
                { "role": "platform", "name": "Node.js", "version": format!("{node_version} or later"), "detail": "fetch built in" },
                { "role": "api", "name": "Dataverse Web API", "version": format!("v{api_version}"), "detail": "OData 4.0: GET {table set}?fetchXml=..., $batch for a long query, EntityDefinitions for the types of the columns" },
                { "role": "package", "name": "none", "version": "", "detail": "nothing to install (iconv-lite only for a CSV file in shift_jis)" },
                { "role": "auth", "name": "OAuth 2.0 client credentials", "version": "", "detail": "Microsoft Entra ID, or a token got elsewhere" },
            ],
        }),
    ]
}

/// the runtime a conversion runs on: of its target, and of the option that chooses (sdk, runtime)
pub fn runtime_of(target: &str, option: Option<&Value>) -> String {
    let said = |key: &str| option.and_then(|option| option.get(key)).filter(|one| dmt_base::value::truthy(Some(one))).map(dmt_base::value::text_of);
    match target {
        "csharp" => format!("csharp-{}", said("sdk").unwrap_or_else(|| SDK_DEFAULT.into())),
        "javascript" => format!("javascript-{}", said("runtime").unwrap_or_else(|| JS_RUNTIME_DEFAULT.into())),
        _ => "fetchxml".into(),
    }
}

pub fn runtime_path(runtime_id: &str) -> String {
    format!("{ROOT}/{runtime_id}")
}
