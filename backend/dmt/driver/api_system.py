"""The API systems (doc/dmt_impl_connection.md#api-systems): the ways the tool can speak to a database.
They are resources the tool brings along, not made by anyone: a database names one when it is made
and keeps it, its connections speak it, and a driver implements it (dmt/driver/registry.py).

    api system   { id, name, description, capabilityList, isBuiltIn: True, isAvailable, reason? }

An API system without a driver is listed all the same, not available, so that what a database could
be reached by is seen where it is chosen; a driver registered for it makes it available.
"""
from __future__ import annotations

from typing import List, Optional

API_SYSTEM_DEFAULT = 'webapi'

API_SYSTEM_LIST = [
    {'id': 'webapi', 'name': 'Dataverse Web API',
     'description': 'OData v4 over HTTP ({url}/api/data/v9.2/), which the online database and an on-premises one (8.0 and later) both expose.',
     'capabilityList': ['table names in one request', 'global option sets', 'the schema of a table', 'keyset reads', 'writes in $batch requests']},
    {'id': 'local', 'name': 'Local database',
     'description': 'A folder holding a schema and its rows (sqlite), behaving as a Dataverse database does where a migration meets it: for rehearsals and tests.',
     'capabilityList': ['table names', 'global option sets', 'the schema of a table', 'keyset reads', 'writes']},
    {'id': 'sdk-dotnet', 'name': '.NET SDK (Organization Service)',
     'description': 'The SOAP organization service through the .NET SDK (IOrganizationService): what XrmToolBox speaks, and the only way into a database older than 8.0.',
     'capabilityList': [], 'reason': 'no driver yet'},
    {'id': 'tds', 'name': 'TDS endpoint (SQL, read-only)',
     'description': 'The SQL endpoint of an online database: reads in SQL, no writes.',
     'capabilityList': [], 'reason': 'no driver yet'},
    {'id': 'sqlserver', 'name': 'SQL Server (filtered views)',
     'description': 'The SQL Server of an on-premises database, read through its filtered views: fast reads where the Web API is slow or missing.',
     'capabilityList': [], 'reason': 'no driver yet'},
]

API_SYSTEM_ID_LIST = [one['id'] for one in API_SYSTEM_LIST]


def api_system_list(method_available=None) -> List[dict]:
    """the API systems, each saying whether a driver speaks it (method_available: the methods with one)"""
    available = set(method_available) if method_available is not None else {'webapi', 'local'}
    out = []
    for one in API_SYSTEM_LIST:
        is_available = one['id'] in available
        out.append({**{key: value for key, value in one.items() if key != 'reason'}, 'isBuiltIn': True, 'isAvailable': is_available,
                    **({} if is_available else {'reason': one.get('reason') or 'no driver yet'})})
    return out


def api_system_get(api_id: str) -> Optional[dict]:
    return next((one for one in API_SYSTEM_LIST if one['id'] == api_id), None)
