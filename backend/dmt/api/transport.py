"""The transports of the api registry (doc/dmt_impl_api.md#transports).

http    POST /api/{name}, the parameters as a JSON object; GET /health; GET /tutorial/{path}, a file of the
        static build of the tutorial (dmt/docpage/tutorial.py), which a frame opens without a token: it is
        a published doc page, read only. Bound to 127.0.0.1; with a token,
        every call carries it in X-Dmt-Token (the ui gets it from the process that started the server),
        so another page of the browser cannot call the tool. Prints one line {"event": "ready", "port"}
        once it listens, for whoever started it (an event, not an answer).
stdio   one JSON object per line in { id, name, param }, one per line out { id, answer }: the answer is the
        answer of the api, and the line around it says which call it answers, since calls are answered
        as they finish.

Every answer of a transport is { code, message, data } and nothing else at its top level: also for a
method the server does not take, a request it cannot read, and a failure nobody foresaw.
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

    # data None: an answer without a body (a preflight)
    def _send(self, status: int, data=None) -> None:
        raw = b''
        if data is not None:
            try:
                raw = json.dumps(data, ensure_ascii=False).encode('utf-8')
            except (TypeError, ValueError) as error:
                status = 500
                raw = json.dumps({'code': -1, 'data': None, 'message': f'the answer could not be written as JSON: {error}'}).encode('utf-8')
        self.send_response(status)
        if raw:
            self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, X-Dmt-Token')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.end_headers()
        if raw and self.command != 'HEAD':
            self.wfile.write(raw)

    # what the http server of the standard library answers itself (a request line it cannot read, a
    # method without a handler): in the one shape too, not as its html page
    def send_error(self, code, message=None, explain=None):
        self.close_connection = True
        self._send(code, {'code': -1, 'data': None, 'message': message or explain or f'http {code}'})

    def do_OPTIONS(self):
        self._send(204)

    def _method_refuse(self):
        self._send(405, {'code': -1, 'data': None, 'message': f'{self.command} is not taken: POST /api/{{name}}, GET /health, GET /tutorial/{{path}}'})

    do_PUT = do_DELETE = do_PATCH = do_HEAD = _method_refuse

    def do_GET(self):
        path = self.path.split('?')[0]
        if path == '/health':
            self._send(200, {'code': 0, 'data': {'version': __version__, 'project': self.project_root}, 'message': ''})
            return
        if path.startswith('/tutorial/'):
            self._tutorial_file(path[len('/tutorial/'):])
            return
        self._send(404, {'code': -2, 'data': None, 'message': 'POST /api/{name}'})

    # a file of the static build of the tutorial: the file itself, or this shape when there is none
    def _tutorial_file(self, sub_path: str):
        from urllib.parse import unquote
        from dmt.docpage.tutorial import tutorial_static_get
        answer = tutorial_static_get(unquote(sub_path))
        if answer is None:
            self._send(404, {'code': -2, 'data': None, 'message': f'the tutorial has no static build holding {sub_path or "index.html"} (tutorial.sourceList, doc/dmt_impl_tutorial.md)'})
            return
        data, media = answer
        self.send_response(200)
        self.send_header('Content-Type', media)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        try:
            self._post()
        except Exception as error:
            # a failure nobody foresaw is answered, not left as a closed connection
            self._send(500, {'code': -1, 'data': None, 'message': f'{type(error).__name__}: {error}'})

    def _post(self):
        path = self.path.split('?')[0]
        if not path.startswith('/api/'):
            self._send(404, {'code': -2, 'data': None, 'message': 'POST /api/{name}'})
            return
        if self.token and self.headers.get('X-Dmt-Token') != self.token:
            self._send(401, {'code': -4, 'data': None, 'message': 'the token is missing or wrong'})
            return
        try:
            length = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            self._send(400, {'code': -1, 'data': None, 'message': 'Content-Length is a number'})
            return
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

    # one line out: { id, answer }. the answer is the answer of the api as every transport gives it,
    # { code, message, data }; the line around it names the call, since calls are answered as they finish
    def line_write(call_id, answer_of_api: dict) -> None:
        try:
            text = json.dumps({'id': call_id, 'answer': answer_of_api}, ensure_ascii=False)
        except (TypeError, ValueError) as error:
            text = json.dumps({'id': call_id, 'answer': {'code': -1, 'data': None, 'message': f'the answer could not be written as JSON: {error}'}})
        with lock:
            sys.stdout.write(text + '\n')
            sys.stdout.flush()

    def answer(call: dict) -> None:
        try:
            out = api_call(str(call.get('name') or ''), call.get('param'), ApiContext(project_root, caller='stdio'))
        except Exception as error:
            out = {'code': -1, 'data': None, 'message': f'{type(error).__name__}: {error}'}
        line_write(call.get('id'), out)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            call = json.loads(line)
        except ValueError:
            call = None
        if not isinstance(call, dict):
            line_write(None, {'code': -1, 'data': None, 'message': 'a line is one JSON object { id, name, param }'})
            continue
        threading.Thread(target=answer, args=(call,), daemon=True).start()
