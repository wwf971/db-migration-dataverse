"""The tutorial of the tool (doc/dmt_impl_tutorial.md): a doc page outside the tool (db-migration-doc,
its portal Tutorial), shown in the tool's window and never built into it.

The tool depends on it by place and by name only: where it may be is the setting tutorial.sourceList
(tried in order: a url of a page served, a folder of a static build, the html file of one), which of its
portals is shown is tutorial.portal (a portal's name, as react-doc's address takes it). Nothing of the
doc page is read, imported or copied: a place that does not answer is said with why, the next is tried,
and when none answers the tool says so and goes on without it.

    tutorial_find()             the first place that answers, and what was tried before it
    tutorial_static_get(path)   a file of the first static build found, served by the transport at
                                /tutorial/{path} (a build opened in a frame needs an http origin)
"""
from __future__ import annotations

import mimetypes
import os
import re
import urllib.error
import urllib.request
from typing import Dict, List, Optional, Tuple

from dmt.core.config import config_get
from dmt.docpage.bridge import TOOL_MAIN_DIR

URL_REGEX = re.compile(r'^https?://', re.IGNORECASE)
# how long a url is waited for: a page served beside the tool answers at once, a place nobody serves
# is refused at once; this bounds a place that hangs
URL_TIMEOUT_SECOND = 1.5
STATIC_ROUTE = '/tutorial/'


def tutorial_source_list() -> List[Dict[str, str]]:
    """the places of tutorial.sourceList as the tool reads them: { source, kind, location }, kind url |
    build (a folder holding index.html) | file (an html file); relative paths from the repository"""
    out = []
    for source in config_get()['tutorial']['sourceList']:
        text = str(source).strip()
        if URL_REGEX.match(text):
            out.append({'source': text, 'kind': 'url', 'location': text})
            continue
        path = os.path.normpath(os.path.join(TOOL_MAIN_DIR, os.path.expanduser(text)))
        out.append({'source': text, 'kind': 'file' if path.lower().endswith(('.html', '.htm')) else 'build', 'location': path})
    return out


def _url_why(url: str) -> str:
    """'' when a page answers at the url, else why not"""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method='GET'), timeout=URL_TIMEOUT_SECOND) as response:
            return '' if response.status < 400 else f'it answers http {response.status}'
    except urllib.error.HTTPError as error:
        return f'it answers http {error.code}'
    except (urllib.error.URLError, OSError, ValueError) as error:
        reason = getattr(error, 'reason', error)
        return f'nothing answers there ({reason})'


def _place_why(one: Dict[str, str]) -> str:
    """'' when a place holds the tutorial, else why not"""
    if one['kind'] == 'url':
        return _url_why(one['location'])
    if one['kind'] == 'file':
        return '' if os.path.isfile(one['location']) else 'no such file'
    if not os.path.isdir(one['location']):
        return 'no such folder'
    return '' if os.path.isfile(os.path.join(one['location'], 'index.html')) else 'the folder holds no index.html (no static build)'


def tutorial_find() -> dict:
    """the first place that holds the tutorial, the portal to show, and what was tried before it:
    { isFound, found: { source, kind, location, path } | None, portal, triedList: [{ source, kind, location, why }] }.
    path is where the tool's window opens it: the url itself, or the static route of the transport"""
    portal = str(config_get()['tutorial']['portal'] or '').strip()
    tried_list = []
    for one in tutorial_source_list():
        why = _place_why(one)
        if why:
            tried_list.append({**one, 'why': why})
            continue
        if one['kind'] == 'url':
            path = one['location']
        else:
            path = STATIC_ROUTE + ('index.html' if one['kind'] == 'build' else os.path.basename(one['location']))
        return {'isFound': True, 'found': {**one, 'path': path}, 'portal': portal, 'triedList': tried_list}
    return {'isFound': False, 'found': None, 'portal': portal, 'triedList': tried_list}


def _static_root() -> Optional[Tuple[str, str]]:
    """the first static build or html file among the places: (folder, the file of /tutorial/ alone)"""
    for one in tutorial_source_list():
        if one['kind'] == 'url' or _place_why(one):
            continue
        if one['kind'] == 'file':
            return os.path.dirname(one['location']), os.path.basename(one['location'])
        return one['location'], 'index.html'
    return None


def tutorial_static_get(sub_path: str) -> Optional[Tuple[bytes, str]]:
    """the bytes and the media type of a file of the static build, by its path under /tutorial/;
    None when there is no build, or the path leaves it or names nothing"""
    root = _static_root()
    if not root:
        return None
    folder, file_default = root
    relative = sub_path.split('?')[0].split('#')[0].lstrip('/') or file_default
    folder_real = os.path.realpath(folder)
    path = os.path.realpath(os.path.join(folder_real, *[part for part in relative.split('/') if part]))
    if path != folder_real and not path.startswith(folder_real + os.sep):
        return None
    if not os.path.isfile(path):
        return None
    with open(path, 'rb') as stream:
        data = stream.read()
    media = mimetypes.guess_type(path)[0] or 'application/octet-stream'
    if path.endswith(('.js', '.mjs')):
        media = 'text/javascript'
    if media.startswith('text/') or media in ('application/javascript', 'application/json', 'image/svg+xml'):
        media += '; charset=utf-8'
    return data, media
