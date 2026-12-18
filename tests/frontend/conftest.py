"""Headless-Chrome fixtures for the static whiteboard/dashboard logic tests.

The browser tests intercept only the LLM and test-paper endpoints so they can
run deterministically against a locally started FastAPI app.  If Chrome is not
installed they are skipped rather than failing the non-browser unit suite.
"""
from __future__ import annotations

import base64
import json
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

try:
    import websockets.sync.client as _ws_client
except ImportError:  # pragma: no cover - optional test dependency
    _ws_client = None


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_http(url: str, timeout: float = 20.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.1)
    raise RuntimeError(f"Timed out waiting for {url}")


@pytest.fixture(scope="session")
def browser_base_url():
    root = Path(__file__).resolve().parents[2]
    port = _free_port()
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=str(root),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        url = f"http://127.0.0.1:{port}"
        _wait_http(url + "/")
        yield url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


@pytest.fixture(scope="session")
def browser_ws_url(browser_base_url, tmp_path_factory):
    if _ws_client is None:
        pytest.skip("websockets package is required for browser tests")
    chrome = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    if not chrome:
        pytest.skip("Chrome/Chromium is not installed")

    port = _free_port()
    profile = tmp_path_factory.mktemp("chrome-profile")
    proc = subprocess.Popen(
        [
            chrome,
            "--headless=new",
            f"--remote-debugging-port={port}",
            f"--user-data-dir={profile}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-gpu",
            "--no-sandbox",
            "--window-size=1440,900",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_http(f"http://127.0.0.1:{port}/json/version", timeout=20)
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list") as resp:
            tabs = json.loads(resp.read().decode("utf-8"))
        page = next(tab for tab in tabs if tab.get("type") == "page")
        yield page["webSocketDebuggerUrl"]
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


class CDP:
    """Small Chrome DevTools Protocol helper with Fetch request mocking."""

    def __init__(self, ws_url: str):
        self.ws = _ws_client.connect(ws_url, max_size=None, legacy=True)
        self.seq = 0
        self.errors: list[str] = []
        self.fetch_handler = None
        self.deferred: list[dict] = []
        targets = self.call("Target.getTargets")
        page = next(t for t in targets["targetInfos"] if t["type"] == "page")
        self.sid = self.call(
            "Target.attachToTarget",
            {"targetId": page["targetId"], "flatten": True},
        )["sessionId"]
        self.call("Page.enable", sid=self.sid)
        self.call("Runtime.enable", sid=self.sid)

    def close(self) -> None:
        try:
            self.ws.close()
        except Exception:
            pass

    def send(self, method, params=None, sid=None):
        self.seq += 1
        msg = {"id": self.seq, "method": method, "params": params or {}}
        if sid is not None:
            msg["sessionId"] = sid
        self.ws.send(json.dumps(msg))
        return self.seq

    def fulfill(self, rid, sid, body, *, ctype="application/json", code=200):
        if isinstance(body, str):
            raw = body.encode("utf-8")
        elif isinstance(body, (dict, list)):
            raw = json.dumps(body).encode("utf-8")
        else:
            raw = body
        self.send(
            "Fetch.fulfillRequest",
            {
                "requestId": rid,
                "responseCode": code,
                "responseHeaders": [{"name": "Content-Type", "value": ctype}],
                "body": base64.b64encode(raw).decode("ascii"),
            },
            sid,
        )

    def _handle_event(self, msg):
        method = msg.get("method")
        params = msg.get("params") or {}
        sid = msg.get("sessionId")
        if method == "Runtime.exceptionThrown":
            details = params.get("exceptionDetails") or {}
            exc = (details.get("exception") or {}).get("description")
            self.errors.append(str(exc or details.get("text") or "exception"))
            return
        if method != "Fetch.requestPaused":
            return
        req = params.get("request") or {}
        url = req.get("url", "")
        rid = params["requestId"]
        rmethod = req.get("method", "GET")
        post = req.get("postData", "")
        result = self.fetch_handler(url, rmethod, post) if self.fetch_handler else None
        if result is None:
            self.send("Fetch.continueRequest", {"requestId": rid}, sid)
        elif isinstance(result, dict) and result.get("__defer__"):
            self.deferred.append(
                {
                    "requestId": rid,
                    "sessionId": sid,
                    "url": url,
                    "method": rmethod,
                    "post": post,
                }
            )
        elif isinstance(result, dict):
            self.fulfill(rid, sid, result)
        elif isinstance(result, tuple):
            # (status, content_type, body)
            code, ctype, body = result
            self.fulfill(rid, sid, body, ctype=ctype, code=code)
        else:
            self.fulfill(rid, sid, str(result))

    def call(self, method, params=None, sid=None, timeout=30):
        mid = self.send(method, params, sid)
        end = time.time() + timeout
        while time.time() < end:
            raw = self.ws.recv(timeout=max(0.05, end - time.time()))
            msg = json.loads(raw)
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result")
            if msg.get("id") is None:
                self._handle_event(msg)
        raise TimeoutError(method)

    def eval(self, expr, *, await_promise=True):
        result = self.call(
            "Runtime.evaluate",
            {
                "expression": expr,
                "returnByValue": True,
                "awaitPromise": await_promise,
            },
            sid=self.sid,
        )
        if "exceptionDetails" in result:
            details = result["exceptionDetails"]
            desc = (details.get("exception") or {}).get("description") or details
            raise RuntimeError(str(desc))
        return (result.get("result") or {}).get("value")

    def wait_for(self, expr: str, timeout: float = 12.0, *, message: str = ""):
        deadline = time.time() + timeout
        last_exc = None
        while time.time() < deadline:
            try:
                if self.eval(expr):
                    return True
            except Exception as exc:
                last_exc = exc
            time.sleep(0.1)
        if last_exc:
            raise AssertionError(f"Timed out waiting for {expr}: {last_exc}")
        raise AssertionError(message or f"Timed out waiting for {expr}")

    def configure_fetch(self, patterns, handler) -> None:
        self.fetch_handler = handler
        try:
            self.call("Fetch.disable", sid=self.sid)
        except Exception:
            pass
        self.call(
            "Fetch.enable",
            {"patterns": [{"urlPattern": p, "requestStage": "Request"} for p in patterns]},
            sid=self.sid,
        )

    def fulfill_deferred(self, entry, body, *, ctype="application/json", code=200):
        self.fulfill(entry["requestId"], entry["sessionId"], body, ctype=ctype, code=code)

    def reset(self, base_url: str, patterns=None, handler=None) -> None:
        """Fresh dashboard + empty browser storage before each scenario."""
        self.errors.clear()
        self.deferred.clear()
        self.fetch_handler = None
        try:
            self.call("Fetch.disable", sid=self.sid)
        except Exception:
            pass
        self.call("Page.navigate", {"url": base_url + "/"}, sid=self.sid)
        self.wait_for(
            "document.readyState === 'complete' && typeof window.MM_populateSubtopicSelect === 'function'",
        )
        self.eval("localStorage.clear(); sessionStorage.clear(); 1")
        if patterns is not None:
            self.configure_fetch(patterns, handler)

    def navigate(self, url: str):
        self.call("Page.navigate", {"url": url}, sid=self.sid)


@pytest.fixture(scope="session")
def browser(browser_base_url, browser_ws_url):
    cdp = CDP(browser_ws_url)
    try:
        yield cdp
    finally:
        cdp.close()
