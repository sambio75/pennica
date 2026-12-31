"""python3 -m unittest discover tests   (starts a fake engine, no GPU needed)"""
import http.client
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAKE = '''
import json, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def do_GET(self): self.out(b'{"data":[]}')
    def do_POST(self):
        b = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path == "/slow": time.sleep(3)
        if self.path == "/cut":
            self.send_response(200); self.send_header("Content-Length", "100"); self.end_headers()
            self.wfile.write(b"half"); self.wfile.flush(); self.close_connection = True; return
        self.out(b)
    def out(self, b):
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
time.sleep(0.7)
ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
'''


def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Pennica(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.p, up = port(), port()
        self.pid, self.starts = d + "/pid", d + "/starts"
        Path(d + "/fake.py").write_text(FAKE)
        Path(d + "/start.sh").write_text(f"echo x >> {self.starts}\n{sys.executable} {d}/fake.py {up} >/dev/null 2>&1 &\necho $! > {self.pid}\n")
        Path(d + "/stop.sh").write_text(f"kill $(cat {self.pid}); rm {self.pid}\n")
        Path(d + "/status.sh").write_text(f"test -f {self.pid} && kill -0 $(cat {self.pid})\n")
        env = dict(os.environ, PENNICA_LISTEN=f"127.0.0.1:{self.p}", PENNICA_UPSTREAM=f"127.0.0.1:{up}", PENNICA_IDLE="2",
                   PENNICA_TICK="0.3", PENNICA_NO_THINK="1", PENNICA_MODEL="m", PENNICA_START=f"sh {d}/start.sh",
                   PENNICA_STOP=f"sh {d}/stop.sh", PENNICA_STATUS=f"sh {d}/status.sh")
        self.g = subprocess.Popen([sys.executable, ROOT + "/pennica.py"], env=env, stdout=subprocess.DEVNULL)
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", self.p), 1).close()
                break
            except OSError:
                time.sleep(0.1)

    def tearDown(self):
        self.g.terminate()
        self.g.wait()
        if os.path.exists(self.pid):
            try:
                os.kill(int(Path(self.pid).read_text()), signal.SIGTERM)
            except ProcessLookupError:
                pass
        self.tmp.cleanup()

    def req(self, method, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.p, timeout=20)
        c.request(method, path, body)
        r = c.getresponse()
        out = r.status, r.read()
        c.close()
        return out

    def test_get_does_not_wake(self):
        self.assertEqual(json.loads(self.req("GET", "/v1/models")[1])["data"][0]["id"], "m")
        self.assertEqual(self.req("GET", "/health")[0], 200)
        self.assertEqual(self.req("GET", "/other")[0], 503)
        self.assertFalse(os.path.exists(self.starts))

    def test_parallel_posts_start_once_then_stop(self):
        res = []
        t = [threading.Thread(target=lambda: res.append(self.req("POST", "/v1/chat/completions", b'{"a":1}'))) for _ in range(6)]
        [x.start() for x in t], [x.join() for x in t]
        self.assertEqual([r[0] for r in res], [200] * 6)
        self.assertEqual(json.loads(res[0][1]), {"a": 1, "chat_template_kwargs": {"enable_thinking": False}})
        self.assertEqual(Path(self.starts).read_text().count("x"), 1)
        time.sleep(3.5)
        self.assertFalse(os.path.exists(self.pid))
        self.assertEqual(self.req("POST", "/x", b"{}")[0], 200)
        self.assertEqual(Path(self.starts).read_text().count("x"), 2)

    def test_long_request_is_not_stopped(self):
        self.assertEqual(self.req("POST", "/slow", b"ok"), (200, b"ok"))

    def test_cut_answer_is_not_hidden(self):
        with self.assertRaises((http.client.HTTPException, ConnectionError)):
            self.req("POST", "/cut", b"{}")

    def test_explicit_thinking_is_kept(self):
        b = b'{"reasoning_effort": "high"}'
        self.assertEqual(self.req("POST", "/v1/chat/completions", b)[1], b)
