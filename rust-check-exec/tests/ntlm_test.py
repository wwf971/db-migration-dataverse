"""The ntlm sign-in of the Migration check execution tool, held against a server that checks it
(doc/chk_impl_exec_tool.md#tests).

An on-premises database signs a connection in by NTLM: a handshake of three requests **on one
connection** (negotiate, the challenge of the server, authenticate), after which that connection is
signed in. This test stands a small server before a mock Web API that does what such a database does:

    - a request on a connection not signed in is answered 401 with `WWW-Authenticate: NTLM`
    - a negotiate message is answered 401 with a challenge
    - an authenticate message is checked as MS-NLMP says an NTLMv2 answer is (the proof computed from
      the password it knows), and the connection is signed in only when it holds
    - what a signed-in connection asks is handed on to the mock Web API

and runs a plan through it: the run must end as the same run without the sign-in does, the server
must have seen the handshake, and a wrong password must be refused in words.

    python3 tests/ntlm_test.py [--work DIR] [--chkexec PATH]
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import http.server
import json
import os
import shutil
import struct
import sys
import tempfile
import threading
import urllib.error
import urllib.request

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reference_test import Bench, TOOL_DIR, pack_write, plan_build, port_free  # noqa: E402

DOMAIN, USER, PASSWORD = 'CORP', 'migrator', 'p@ss-ワード 1'
SERVER_CHALLENGE = bytes.fromhex('0123456789abcdef')


def md4(data: bytes) -> bytes:
    """MD4 (RFC 1320): what an NT hash is made with; the python of the backend may not have it"""
    def rol(value, count):
        return ((value << count) | (value >> (32 - count))) & 0xFFFFFFFF
    message = data + b'\x80' + b'\x00' * ((55 - len(data)) % 64) + struct.pack('<Q', len(data) * 8)
    a, b, c, d = 0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476
    for start in range(0, len(message), 64):
        x = struct.unpack('<16I', message[start:start + 64])
        aa, bb, cc, dd = a, b, c, d
        for i in range(16):
            k, s = i, (3, 7, 11, 19)[i % 4]
            a, b, c, d = d, rol((a + ((b & c) | (~b & d)) + x[k]) & 0xFFFFFFFF, s), b, c
        for i in range(16):
            k, s = (i % 4) * 4 + i // 4, (3, 5, 9, 13)[i % 4]
            a, b, c, d = d, rol((a + ((b & c) | (b & d) | (c & d)) + x[k] + 0x5A827999) & 0xFFFFFFFF, s), b, c
        order = (0, 8, 4, 12, 2, 10, 6, 14, 1, 9, 5, 13, 3, 11, 7, 15)
        for i in range(16):
            k, s = order[i], (3, 9, 11, 15)[i % 4]
            a, b, c, d = d, rol((a + (b ^ c ^ d) + x[k] + 0x6ED9EBA1) & 0xFFFFFFFF, s), b, c
        a, b, c, d = (a + aa) & 0xFFFFFFFF, (b + bb) & 0xFFFFFFFF, (c + cc) & 0xFFFFFFFF, (d + dd) & 0xFFFFFFFF
    return struct.pack('<4I', a, b, c, d)


assert md4(b'abc').hex() == 'a448017aaf21d8525fc10ae87aa6729d', 'md4 is wrong'


def challenge_message() -> bytes:
    """the challenge of the server (type 2), with what it says of itself (its target information)"""
    def pair(kind: int, text: str) -> bytes:
        value = text.encode('utf-16le')
        return struct.pack('<HH', kind, len(value)) + value
    target = DOMAIN.encode('utf-16le')
    info = pair(2, DOMAIN) + pair(1, 'SERVER') + struct.pack('<HH', 0, 0)
    # unicode, request target, ntlm, target type domain, target info
    flags = 0x00000001 | 0x00000004 | 0x00000200 | 0x00010000 | 0x00800000
    head = 56
    return (b'NTLMSSP\x00' + struct.pack('<I', 2) + struct.pack('<HHI', len(target), len(target), head) + struct.pack('<I', flags) + SERVER_CHALLENGE + b'\x00' * 8
            + struct.pack('<HHI', len(info), len(info), head + len(target)) + b'\x00' * 8 + target + info)


def authenticate_check(message: bytes) -> str:
    """'' when the answer (type 3) proves the password, else why not"""
    if message[:8] != b'NTLMSSP\x00' or struct.unpack('<I', message[8:12])[0] != 3:
        return 'no authenticate message'

    def field(at: int) -> bytes:
        length, _, offset = struct.unpack('<HHI', message[at:at + 8])
        return message[offset:offset + length]
    answer, domain, user = field(20), field(28).decode('utf-16le'), field(36).decode('utf-16le')
    if user != USER or domain != DOMAIN:
        return f'signed in as {domain}\\{user}, not as {DOMAIN}\\{USER}'
    if len(answer) < 24:
        return 'no NTLMv2 answer'
    proof, blob = answer[:16], answer[16:]
    key = hmac.new(md4(PASSWORD.encode('utf-16le')), (user.upper() + domain).encode('utf-16le'), hashlib.md5).digest()
    expected = hmac.new(key, SERVER_CHALLENGE + blob, hashlib.md5).digest()
    return '' if hmac.compare_digest(proof, expected) else 'the password is wrong'


class Front(http.server.BaseHTTPRequestHandler):
    """one instance a connection: signed in once its handshake held"""
    protocol_version = 'HTTP/1.1'
    backend = ''
    seen = {'refused': 0, 'negotiate': 0, 'signedIn': 0, 'wrong': 0, 'handedOn': 0, 'connection': 0}
    lock = threading.Lock()

    def setup(self):
        super().setup()
        self.is_signed_in = False
        self.count('connection')

    @classmethod
    def count(cls, key: str) -> None:
        with cls.lock:
            cls.seen[key] += 1

    def log_message(self, format, *args):  # quiet
        pass

    def answer(self, status: int, header: dict, body: bytes) -> None:
        self.send_response(status)
        for key, value in header.items():
            self.send_header(key, value)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        said = self.headers.get('Authorization') or ''
        if not self.is_signed_in:
            if said.startswith('NTLM '):
                message = base64.b64decode(said[5:])
                kind = struct.unpack('<I', message[8:12])[0] if len(message) >= 12 else 0
                if kind == 1:
                    self.count('negotiate')
                    return self.answer(401, {'WWW-Authenticate': 'NTLM ' + base64.b64encode(challenge_message()).decode()}, b'')
                why = authenticate_check(message)
                if why:
                    self.count('wrong')
                    return self.answer(401, {'WWW-Authenticate': 'NTLM'}, why.encode())
                self.is_signed_in = True
                self.count('signedIn')
            else:
                self.count('refused')
                return self.answer(401, {'WWW-Authenticate': 'NTLM'}, b'')
        # signed in: what is asked is handed on to the mock Web API
        request = urllib.request.Request(self.backend + self.path, headers={key: value for key, value in self.headers.items() if key.lower() in ('accept', 'prefer', 'odata-version', 'odata-maxversion')})
        try:
            with urllib.request.urlopen(request, timeout=60) as found:
                status, kind, body = found.status, found.headers.get('Content-Type') or 'application/json', found.read()
        except urllib.error.HTTPError as error:
            status, kind, body = error.code, error.headers.get('Content-Type') or 'application/json', error.read()
        self.count('handedOn')
        self.answer(status, {'Content-Type': kind}, body)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--work')
    parser.add_argument('--chkexec', default=os.path.join(os.path.dirname(TOOL_DIR), 'target', 'debug', 'chkexec'))
    args = parser.parse_args()
    work = os.path.abspath(args.work) if args.work else tempfile.mkdtemp(prefix='chkexec-ntlm-')
    os.makedirs(work, exist_ok=True)
    bench = Bench(work, args.chkexec)
    try:
        if not os.path.isdir(bench.ws):
            bench.dmt('example', 'create', bench.ws, '--type', 'medium')
        local = os.path.join(bench.ws, 'example', 'medium-1', 'local-db')
        source_port, target_port = bench.serve(os.path.join(local, 'source')), bench.serve(os.path.join(local, 'target'))
        Front.backend = f'http://127.0.0.1:{source_port}'
        front_port = port_free()
        server = http.server.ThreadingHTTPServer(('127.0.0.1', front_port), Front)
        threading.Thread(target=server.serve_forever, daemon=True).start()

        example_plan = next(plan for plan in bench.call('check/plan/list', {})['planList'] if plan.get('isExample'))
        pack = os.path.join(work, 'ntlm-pack.zip')
        pack_write(pack, plan_build(bench, bench.call('check/plan/get', {'id': example_plan['id']}), source_port))
        plain, target = bench.connection_file('plain-source', source_port), bench.connection_file('target', target_port)
        ntlm = os.path.join(work, 'connection-ntlm.yaml')
        with open(ntlm, 'w', encoding='utf-8') as f:
            yaml.safe_dump({'format': 'dmt.resource/1', 'kind': 'connection', 'name': 'Legacy (ntlm)', 'key': 'ntlm', 'itemList': [{'part': '', 'kind': 'connection', 'data': {
                'name': 'Legacy (ntlm)', 'method': 'webapi', 'url': f'http://127.0.0.1:{front_port}', 'auth': {'kind': 'ntlm', 'domain': DOMAIN, 'user': USER}}}]}, f, allow_unicode=True)

        def run(name: str, source: str, *more) -> dict:
            out = os.path.join(work, name)
            shutil.rmtree(out, ignore_errors=True)
            done = bench.chk('run', '--plan', pack, '--source', source, '--target', target, '--out', out, '--workers', '3', *more, check=False)
            return {'code': done.returncode, 'text': done.stdout + done.stderr, 'view': json.loads(bench.chk('examine', out).stdout) if done.returncode in (0, 1) else None}

        print('1  the plan run without a sign-in, then through the ntlm sign-in')
        direct = run('out-direct', plain)
        signed = run('out-ntlm', ntlm, '--secret-source', f'password={PASSWORD}')
        assert direct['code'] in (0, 1) and signed['code'] in (0, 1), signed['text'][-600:]
        assert signed['view']['isComplete'] and signed['view']['integrity']['isSound']
        assert signed['view']['count'] == direct['view']['count'], (signed['view']['count'], direct['view']['count'])
        seen = dict(Front.seen)
        assert seen['signedIn'] > 0 and seen['negotiate'] >= seen['signedIn'] and seen['wrong'] == 0, seen
        assert seen['handedOn'] > seen['signedIn'] * 2, f'a connection signed in was not used again: {seen}'
        print(f'   ok: the same counts ({signed["view"]["count"]["checked"]} rows checked); {seen["connection"]} connections, {seen["signedIn"]} signed in, {seen["handedOn"]} requests handed on')

        print('2  a wrong password, and none, are refused in words')
        wrong = run('out-wrong', ntlm, '--secret-source', 'password=not-the-password')
        assert wrong['code'] == 2 and 'refused the user and password' in wrong['text'], wrong['text'][-400:]
        none = run('out-none', ntlm)
        assert none['code'] == 2 and 'password is not given' in none['text'], none['text'][-400:]
        assert not os.path.exists(os.path.join(work, 'out-wrong')) and not os.path.exists(os.path.join(work, 'out-none')), 'a run that could not sign in wrote a folder'
        print('   ok: neither started a run, nor wrote a folder')
        server.shutdown()
    finally:
        bench.stop()
        if not args.work:
            shutil.rmtree(work, ignore_errors=True)
    print('PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
