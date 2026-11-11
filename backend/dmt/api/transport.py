"""The transports of the api registry (doc/dmt_impl_api.md#transports).

http    POST /api/{name}, the parameters as a JSON object; GET /health. Bound to 127.0.0.1; with a token,
        every call carries it in X-Dmt-Token (the ui gets it from the process that started the server),
        so another page of the browser cannot call the tool. Prints one line {"event": "ready", "port"}
        once it listens, for whoever started it.
stdio   one JSON object per line in { id, name, param }, one per line out { id, code, data, message }.
"""
from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional

from dmt import __version__
from dmt.api.registry import ApiContext, api_call
from dmt.local.mock_webapi import QuietHTTPServer


class _HttpHandler(BaseHTTPRequestHandler):
    token: Optional[str] = None
    project_root: Optional[str] = None
    protocol_version = 'HTTP/1.1'

    def log_message(self, format, *args):
        pass

    def _send(self, status: int, data) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, X-Dmt-Token')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.end_headers()
        self.wfile.write(raw)

    def do_OPTIONS(self):
        self._send(204, {})

    def do_GET(self):
        if self.path.split('?')[0] == '/health':
            self._send(200, {'code': 0, 'data': {'version': __version__, 'project': self.project_root}, 'message': ''})
            return
        self._send(404, {'code': -2, 'data': None, 'message': 'POST /api/{name}'})

    def do_POST(self):
        path = self.path.split('?')[0]
        if not path.startswith('/api/'):
            self._send(404, {'code': -2, 'data': None, 'message': 'POST /api/{name}'})
            return
        if self.token and self.headers.get('X-Dmt-Token') != self.token:
            self._send(401, {'code': -4, 'data': None, 'message': 'the token is missing or wrong'})
            return
        length = int(self.headers.get('Content-Length') or 0)
        try:
            param = json.loads(self.rfile.read(length) or b'{}') if length else {}
        except ValueError:
            self._send(400, {'code': -1, 'data': None, 'message': 'the body is not JSON'})
            return
        if not isinstance(param, dict):
            self._send(400, {'code': -1, 'data': None, 'message': 'the parameters are a JSON object'})
            return
        answer = api_call(path[len('/api/'):], param, ApiContext(self.project_root, caller='http'))
        self._send(200, answer)


def http_serve(port: int = 0, token: Optional[str] = None, project_root: Optional[str] = None, host: str = '127.0.0.1') -> None:
    handler = type('Handler', (_HttpHandler,), {'token': token, 'project_root': project_root})
    server = QuietHTTPServer((host, port), handler)
    server.daemon_threads = True
    print(json.dumps({'event': 'ready', 'port': server.server_address[1], 'url': f'http://{host}:{server.server_address[1]}'}), flush=True)
    # the apis are loaded while the caller reads the line, so its first call does not wait for them
    import threading
    from dmt.api import registry
    threading.Thread(target=registry._load, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def stdio_serve(project_root: Optional[str] = None) -> None:
    lock = threading.Lock()

    def answer(call: dict) -> None:
        out = api_call(str(call.get('name') or ''), call.get('param') or {}, ApiContext(project_root, caller='stdio'))
        out['id'] = call.get('id')
        with lock:
            sys.stdout.write(json.dumps(out, ensure_ascii=False) + '\n')
            sys.stdout.flush()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            call = json.loads(line)
        except ValueError:
            with lock:
                sys.stdout.write(json.dumps({'id': None, 'code': -1, 'data': None, 'message': 'a line is one JSON object'}) + '\n')
                sys.stdout.flush()
            continue
        threading.Thread(target=answer, args=(call,), daemon=True).start()
