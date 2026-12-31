#!/usr/bin/env python3
"""Pennica: on-demand gate for a local OpenAI-compatible LLM server.

Starts the engine on the first POST, stops it after a quiet period so the GPU can sleep.
GET/HEAD (health checks, metrics, model list) never wake the GPU. Standard library only.

Environment:
  PENNICA_LISTEN    host:port to listen on           (default 127.0.0.1:8060; there is NO authentication)
  PENNICA_UPSTREAM  host:port of the engine          (default 127.0.0.1:8061)
  PENNICA_START     command that starts the engine and returns (e.g. "systemctl start llm-engine")
  PENNICA_STOP      command that stops it
  PENNICA_STATUS    command that exits 0 while the engine process is alive
  PENNICA_MODEL     model name shown while the engine is off
  PENNICA_IDLE      seconds without requests before stopping  (default 600)
  PENNICA_KEEP      "7-20": hours in which the model stays loaded; PENNICA_TZ sets the time zone
  PENNICA_START_MAX seconds to wait for the engine to come up  (default 600)
  PENNICA_NO_THINK  1: turn reasoning off when a chat request says nothing about it
"""
import datetime
import http.client
import json
import os
import shlex
import subprocess
import threading
import time
import zoneinfo
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

E = os.environ.get


def addr(s):
    h, p = s.rsplit(":", 1)
    return h, int(p)


LISTEN, UP = addr(E("PENNICA_LISTEN", "127.0.0.1:8060")), addr(E("PENNICA_UPSTREAM", "127.0.0.1:8061"))
START, STOP, STATUS = (shlex.split(E(k, "")) for k in ("PENNICA_START", "PENNICA_STOP", "PENNICA_STATUS"))
MODEL, IDLE, START_MAX = E("PENNICA_MODEL", "local-model"), float(E("PENNICA_IDLE", "600")), float(E("PENNICA_START_MAX", "600"))
KEEP, TZ, NO_THINK = E("PENNICA_KEEP", ""), E("PENNICA_TZ", "UTC"), E("PENNICA_NO_THINK", "0") == "1"
TICK = float(E("PENNICA_TICK", "30"))
HOP = {"connection", "keep-alive", "transfer-encoding", "te", "trailer", "upgrade",
       "proxy-authorization", "proxy-authenticate", "host", "content-length"}

lock, start_lock = threading.Lock(), threading.Lock()
state = {"active": 0, "last": time.monotonic()}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def run(cmd):
    return subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode


def alive():
    return run(STATUS) == 0


def ready():
    c = http.client.HTTPConnection(*UP, timeout=3)
    try:
        c.request("GET", "/v1/models")
        return c.getresponse().status == 200
    except (OSError, http.client.HTTPException):
        return False
    finally:
        c.close()


def ensure_started():
    if ready():
        return True
    with start_lock:
        if ready():
            return True
        if not alive():
            log("starting the engine")
            run(START)
        t0 = time.monotonic()
        while time.monotonic() - t0 < START_MAX:
            if ready():
                log(f"ready in {time.monotonic() - t0:.0f} s")
                return True
            if not alive():
                log("the engine stopped while starting")
                return False
            time.sleep(0.5)
        log("start timed out")
        return False


def keep_loaded():
    if not KEEP:
        return False
    a, b = (int(x) for x in KEEP.split("-"))
    h = datetime.datetime.now(zoneinfo.ZoneInfo(TZ)).hour
    return a <= h < b if a <= b else h >= a or h < b


def quiet():
    with lock:
        return state["active"] == 0 and time.monotonic() - state["last"] > IDLE


def reaper():
    last_try = -1e9
    while True:
        time.sleep(TICK)
        try:
            if keep_loaded():
                if time.monotonic() - last_try > 300 and not ready():
                    last_try = time.monotonic()
                    ensure_started()
            elif quiet() and alive():
                with start_lock:
                    if quiet():
                        log(f"no requests for {IDLE:.0f} s: stopping the engine")
                        run(STOP)
        except Exception as e:  # the reaper must survive a failed command
            log("reaper:", e)


def without_thinking(body):
    try:
        d = json.loads(body)
    except (ValueError, TypeError):
        return body
    if not isinstance(d, dict) or "reasoning_effort" in d or "reasoning" in d:
        return body
    k = d.get("chat_template_kwargs")
    if isinstance(k, dict) and "enable_thinking" in k:
        return body
    d["chat_template_kwargs"] = {**(k if isinstance(k, dict) else {}), "enable_thinking": False}
    return json.dumps(d).encode()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *a):
        if "/metrics" not in fmt % a:
            log(fmt % a)

    def reply(self, code, obj):
        b = obj.encode() if isinstance(obj, str) else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/plain" if isinstance(obj, str) else "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(b)

    def handle_any(self):
        path = self.path.split("?")[0].rstrip("/")
        if self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            return self.reply(411, {"error": {"message": "send Content-Length"}})
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else None
        if path == "/pennica/status":
            with lock:
                s = dict(state)
            return self.reply(200, {"alive": alive(), "ready": ready(), "active": s["active"],
                                    "idle_s": round(time.monotonic() - s["last"])})
        if self.command in ("GET", "HEAD"):
            if ready():
                return self.forward(body)
            if path == "/v1/models":
                return self.reply(200, {"object": "list", "data": [{"id": MODEL, "object": "model", "owned_by": "pennica"}]})
            if path == "/health":
                return self.reply(200, {})
            if path == "/metrics":
                return self.reply(200, "")
            return self.reply(503, {"error": {"message": "model is off: it starts at the first POST"}})
        if NO_THINK and path.endswith("/chat/completions"):
            body = without_thinking(body)
        with lock:
            state["active"] += 1
        try:
            if not ensure_started():
                return self.reply(503, {"error": {"message": "the engine did not start"}})
            self.forward(body)
        finally:
            with lock:
                state["active"] -= 1
                state["last"] = time.monotonic()

    def forward(self, body):
        c, sent = http.client.HTTPConnection(*UP, timeout=7200), False
        try:
            c.request(self.command, self.path, body=body,
                      headers={k: v for k, v in self.headers.items() if k.lower() not in HOP})
            r = c.getresponse()
            self.send_response(r.status)
            sent = True
            for k, v in r.getheaders():
                if k.lower() not in HOP:
                    self.send_header(k, v)
            if self.command == "HEAD" or r.status in (204, 304):
                return self.end_headers()
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            while chunk := r.read1(65536):
                self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                self.wfile.flush()
            if r.length:  # read1 does not complain when the engine hangs up early
                raise http.client.IncompleteRead(b"", r.length)
            self.wfile.write(b"0\r\n\r\n")
        except (OSError, http.client.HTTPException) as e:
            log("forward:", repr(e))
            self.close_connection = True  # never let a cut answer look complete
            if not sent:
                self.reply(502, {"error": {"message": "the engine closed the connection"}})
        finally:
            c.close()

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = handle_any


if __name__ == "__main__":
    if not (START and STOP and STATUS):
        raise SystemExit("set PENNICA_START, PENNICA_STOP and PENNICA_STATUS")
    threading.Thread(target=reaper, daemon=True).start()
    log(f"pennica {LISTEN} -> {UP}, idle {IDLE:.0f} s, keep {KEEP or 'never'}")
    ThreadingHTTPServer(LISTEN, Handler).serve_forever()
