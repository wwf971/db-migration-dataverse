"""What a conversion is run with (doc/s2f_impl.md#runtimes): its runtimes, built-in resources of the
tool (/sql2fetchxml/runtime/{id}), each the language a text is written in, what runs it, the API of
Dataverse it reads through and the versions of each, as the files written for it say them.

    RUNTIME_LIST       [{ id, target, option, label, text, what, partList }]
    runtime_of(target, option) -> the id of the runtime of a conversion (option: of its target)

    partList   [{ role, name, version, detail }]: role language | platform | api | package | auth

A query kept runs on the runtime of its target and options, a use of the graph (runs on). The
versions are those the program files ask for (tsql_csharp.SDK, tsql_javascript.RUNTIME): when a
template changes what it needs, the runtime says it with no other change.
"""
from __future__ import annotations

import re
from typing import List, Optional

from dmt.sql2fetchxml.tsql_csharp import SDK, SDK_DEFAULT
from dmt.sql2fetchxml.tsql_javascript import RUNTIME as JS_RUNTIME, RUNTIME_DEFAULT as JS_RUNTIME_DEFAULT

ROOT = '/sql2fetchxml/runtime'


def _package_of(reference: str) -> dict:
    """<PackageReference Include="Name" Version="1.*" /> as its name and version"""
    name = re.search(r'Include="([^"]+)"', reference)
    version = re.search(r'Version="([^"]+)"', reference)
    return {'name': name.group(1) if name else '', 'version': version.group(1) if version else ''}


def _csharp(sdk_id: str, platform: str, platform_version: str, client: str, reach: str) -> dict:
    sdk = SDK[sdk_id]
    package = _package_of(sdk['package'])
    return {
        'id': f'csharp-{sdk_id}', 'target': 'csharp', 'option': {'sdk': sdk_id}, 'label': f'{platform} {platform_version} · {client}',
        'text': f'C# 7.3 · {package["name"]} {package["version"]}',
        'what': f'A console program of {platform} {platform_version} reading Dataverse through the SDK for .NET (the Organization service, {client}): {reach}.',
        'partList': [
            {'role': 'language', 'name': 'C#', 'version': '7.3', 'detail': 'what .NET Framework and .NET both compile'},
            {'role': 'platform', 'name': platform, 'version': platform_version, 'detail': f'TargetFramework {sdk["targetFramework"]}'},
            {'role': 'api', 'name': 'Dataverse SDK for .NET', 'version': '9.x', 'detail': f'the Organization service: RetrieveMultiple(FetchExpression), {client}'},
            {'role': 'package', 'name': package['name'], 'version': package['version'], 'detail': 'NuGet, fetched by dotnet build'},
            {'role': 'auth', 'name': 'connection string of the SDK', 'version': '', 'detail': reach},
        ],
    }


RUNTIME_LIST: List[dict] = [
    {
        'id': 'fetchxml', 'target': 'fetchxml', 'option': {}, 'label': 'FetchXML · Web API or SDK', 'text': 'nothing runs it here',
        'what': 'One FetchXML query, run by whoever sends it: the Web API (GET {table set}?fetchXml=...), the SDK for .NET (RetrieveMultiple of a FetchExpression), FetchXML Builder, a view.',
        'partList': [
            {'role': 'language', 'name': 'FetchXML', 'version': '', 'detail': 'only what every version of Dataverse reads'},
            {'role': 'api', 'name': 'Dataverse Web API', 'version': 'v9.2', 'detail': 'GET {table set}?fetchXml=...'},
            {'role': 'api', 'name': 'Dataverse SDK for .NET', 'version': '9.x', 'detail': 'RetrieveMultiple(FetchExpression)'},
        ],
    },
    _csharp('dataverse-client', '.NET', '8', 'ServiceClient', 'online'),
    _csharp('xrm-tooling', '.NET Framework', '4.8', 'CrmServiceClient', 'on-premises and online'),
    {
        'id': f'javascript-{JS_RUNTIME_DEFAULT}', 'target': 'javascript', 'option': {'runtime': JS_RUNTIME_DEFAULT},
        'label': f'Node.js {JS_RUNTIME[JS_RUNTIME_DEFAULT]["node"].lstrip(">=")}+ · Web API v{JS_RUNTIME[JS_RUNTIME_DEFAULT]["apiVersion"]}',
        'text': 'JavaScript (ES2022 modules) · no npm package',
        'what': 'A program of Node.js reading Dataverse through its Web API with fetch: OData 4.0, FetchXML as ?fetchXml=, an application user of the environment signing in with a client secret.',
        'partList': [
            {'role': 'language', 'name': 'JavaScript', 'version': 'ES2022', 'detail': 'ES modules (package.json type module)'},
            {'role': 'platform', 'name': 'Node.js', 'version': JS_RUNTIME[JS_RUNTIME_DEFAULT]['node'].lstrip('>=') + ' or later', 'detail': 'fetch built in'},
            {'role': 'api', 'name': 'Dataverse Web API', 'version': f'v{JS_RUNTIME[JS_RUNTIME_DEFAULT]["apiVersion"]}', 'detail': 'OData 4.0: GET {table set}?fetchXml=..., $batch for a long query, EntityDefinitions for the types of the columns'},
            {'role': 'package', 'name': 'none', 'version': '', 'detail': 'nothing to install (iconv-lite only for a CSV file in shift_jis)'},
            {'role': 'auth', 'name': 'OAuth 2.0 client credentials', 'version': '', 'detail': 'Microsoft Entra ID, or a token got elsewhere'},
        ],
    },
]
RUNTIME_BY_ID = {one['id']: one for one in RUNTIME_LIST}


def runtime_of(target: str, option: Optional[dict] = None) -> str:
    """the runtime a conversion runs on: of its target, and of the option that chooses (sdk, runtime)"""
    option = option or {}
    if target == 'csharp':
        return f'csharp-{option.get("sdk") or SDK_DEFAULT}'
    if target == 'javascript':
        return f'javascript-{option.get("runtime") or JS_RUNTIME_DEFAULT}'
    return 'fetchxml'


def runtime_path(runtime_id: str) -> str:
    return f'{ROOT}/{runtime_id}'
