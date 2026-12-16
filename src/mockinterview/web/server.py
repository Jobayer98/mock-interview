"""Loopback only. The local OS account is the data owner."""
from __future__ import annotations

import argparse
import base64
import hashlib
from http.cookies import SimpleCookie
import json
import os
import tempfile
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from secrets import token_hex

from mockinterview.interview.planning import Preferences, build_plan
from mockinterview.interview.voice import CHECK_INS
from mockinterview.interview.recovery import Checkpoint, SequenceError
from mockinterview.llm.anthropic import AnthropicLLM
from mockinterview.llm.claude_cli import ClaudeCliLLM
from mockinterview.llm.base import LLM, LLMError, MeteredLLM
from mockinterview.report.history import recent_practice
from mockinterview.resume.loaders import MAX_BYTES, load_resume
from mockinterview.resume.profile import ProfileError, extract_profile
from mockinterview.resume.questions import personalize_plan
from mockinterview.storage import delete_session, generate_report, session_folder, session_path
from mockinterview.web import realtime


class LocalApp:
    def __init__(self, folder: Path, grader: LLM, turns: LLM):
        self.folder, self.grader, self.turns = folder, grader, turns
        self.lock = Lock()
        self.requests = deque()
        self.live_checkpoint = None
        self.openers = deque(maxlen=3)

    def dispatch(self, route: str, data: dict):
        # A single local writer owns the checkpoint, including retries after reload.
        with self.lock:
            now = time.monotonic()
            while self.requests and self.requests[0] < now - 60:
                self.requests.popleft()
            if len(self.requests) >= 60:
                raise SequenceError("Slow down")
            self.requests.append(now)
            sid = data["session_id"]
            path = session_path(self.folder, sid)
            saved = Checkpoint(self.folder, sid, self.grader, self.turns)
            if route == "/voice":
                if not saved.path.is_file():
                    raise SequenceError("Voice session is stale")
                current = saved.current()
                if current["finished"] or current["seq"] != data["seq"]:
                    raise SequenceError("Voice session is stale")
                credentials = realtime.negotiate({**data, "interviewer": saved.interviewer()})
                if not self.live_checkpoint or self.live_checkpoint.path != saved.path:
                    self.live_checkpoint = saved
                credentials["context"] = self.live_checkpoint.connect_voice()
                credentials["check_ins"] = list(CHECK_INS)
                return credentials
            if route == "/analyze":
                if data.get("consent") is not True:
                    raise ValueError("Consent required")
                profile, _ = self._analyze(MeteredLLM(self.grader), data["resume"])
                return self._summary(profile)
            if route == "/start":
                if data.get("consent") is not True:
                    raise ValueError("Consent required")
                if path.exists() or saved.path.exists():
                    return saved.current()
                return self._start(sid, data)
            if route == "/current":
                return saved.current()
            if route == "/answer":
                if "voice_move" in data and (not self.live_checkpoint or self.live_checkpoint.path != saved.path):
                    raise SequenceError("Reconnect the voice session")
                if self.live_checkpoint and self.live_checkpoint.path == saved.path:
                    response = self.live_checkpoint.answer(data["seq"], data["text"], live=True,
                                                           probe=data.get("probe"), anchor=data.get("anchor"),
                                                           read=data.get("read"), continued=data.get("continued"),
                                                           silent=data.get("silent"),
                                                           voice_move=(data["voice_move"] or "advance")
                                                           if "voice_move" in data else None)
                    if response["finished"] and not response.get("report_pending"):
                        self.live_checkpoint = None
                    return response
                return saved.answer(data["seq"], data["text"])
            if route == "/delete":
                if self.live_checkpoint and self.live_checkpoint.path == saved.path:
                    self.live_checkpoint = None
                delete_session(self.folder, sid)
                return {"deleted": True}
            if route == "/report":
                if not path.exists() and saved.path.exists():
                    if self.live_checkpoint and self.live_checkpoint.path == saved.path:
                        self.live_checkpoint.finalize()
                        self.live_checkpoint = None
                    else:
                        saved.finalize()
                return generate_report(path)
            raise ValueError("Unknown operation")

    def _start(self, sid, data):
        prefs = Preferences(**data["preferences"])
        grade = MeteredLLM(self.grader)
        profile = None
        if data.get("resume"):
            profile, text = self._analyze(grade, data["resume"])
        previous, openers, background = recent_practice(self.folder)
        questions = build_plan(prefs, profile, previous=previous, background=background,
                               openers=tuple(dict.fromkeys((*self.openers, *openers)))[:3])
        if profile:
            questions, _ = personalize_plan(grade.for_purpose("resume"), questions, profile, text)
        response = Checkpoint(self.folder, sid, grade, self.turns).start(questions, prefs.minutes, explore=True, calibrate=True,
                                                                              job_description=prefs.job_description,
                                                                              interviewer=prefs.interviewer)
        self.openers.appendleft(questions[0]["warmup_prompt"])
        # Shown to the candidate so they can see what the interview was tailored from. Not saved in the checkpoint.
        return {**response, "resume": self._summary(profile)} if profile else response

    @staticmethod
    def _summary(profile):
        return {key: profile[key] for key in ("skills", "experience", "projects", "education", "seniority")}

    @staticmethod
    def _analyze(grade, upload):
        suffix = upload["suffix"]
        if suffix not in (".pdf", ".docx", ".txt"):
            raise ValueError("Unsupported document")
        raw = base64.b64decode(upload["content"], validate=True)
        if len(raw) > MAX_BYTES:
            raise ValueError("Resume too large")
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / ("resume" + suffix)
            file.write_bytes(raw)
            text, _ = load_resume(file)
        return extract_profile(grade.for_purpose("resume"), text), text


ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/capture.js": ("capture.js", "text/javascript"),
          "/style.css": ("style.css", "text/css"), "/icons.svg": ("icons.svg", "image/svg+xml"),
          "/inter.woff2": ("inter.woff2", "font/woff2"), "/mark.svg": ("mark.svg", "image/svg+xml")}


def make_server(app: LocalApp, port=8765):
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(15)

        def log_message(self, *args):
            pass

        def owner(self):
            cookies = SimpleCookie()
            cookies.load(self.headers.get("Cookie", ""))
            item = cookies.get("practice_owner")
            return item.value if item and len(item.value) == 64 and item.value.isalnum() else None

        def send(self, code, value, mime="application/json"):
            body = value if isinstance(value, bytes) else json.dumps(value).encode()
            self.send_response(code)
            if self.path == "/" and code == 200 and not self.owner():
                self.send_header("Set-Cookie", f"practice_owner={token_hex(32)}; SameSite=Strict; HttpOnly; Path=/")
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; connect-src 'self' "
                             "wss://generativelanguage.googleapis.com; frame-ancestors 'none'; "
                             "base-uri 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(body)

        def local(self):
            return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

        def do_GET(self):
            if not self.local() or self.path not in ASSETS:
                return self.send(404, {})
            name, mime = ASSETS[self.path]
            body = Path(__file__).with_name(name).read_bytes()
            if name == "index.html":
                available = " ".join(p for p in realtime.KEYS if realtime.configured(p))
                body = body.replace(b"VOICE_PROVIDERS", available.encode())
            if name == "index.html" and isinstance(app.grader, ClaudeCliLLM):
                body = body.replace(b'data-cli="false"', b'data-cli="true"')
            self.send(200, body, mime)

        def do_POST(self):
            if not self.local() or self.headers.get("Origin") != "http://" + self.headers["Host"]:
                return self.send(403, {})
            if self.headers.get_content_type() != "application/json":
                return self.send(415, {})
            try:
                size = int(self.headers["Content-Length"])
                if not 0 < size <= 8 * 1024 * 1024:
                    return self.send(413, {})
                data = json.loads(self.rfile.read(size))
                session_path(app.folder, data["session_id"])
                owner = self.owner()
                if not owner:
                    return self.send(403, {})
                # A public browser ID alone cannot open another browser's local interview.
                data["session_id"] = hashlib.sha256((owner + data["session_id"]).encode()).hexdigest()[:32]
                value = app.dispatch(self.path, data)
            except realtime.VoiceError as error:
                return self.send(503, {"error": str(error)})
            except SequenceError:
                return self.send(409, {"error": "Refresh to resume the last saved turn."})
            except (LLMError, ProfileError):
                return self.send(503, {"error": "Could not analyze the resume. Retry or remove the file."})
            except (KeyError, ValueError, TypeError, AttributeError, RecursionError, FileNotFoundError):
                return self.send(400, {"error": "Check the session, selected duration and resume format."})
            except Exception:
                return self.send(500, {"error": "Request failed. Reload to recover the last saved turn."})
            self.send(200, value)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Local interview practice")
    parser.add_argument("--provider", choices=("api", "cli"), default=os.getenv("MOCKINTERVIEW_PROVIDER", "api"),
                        help="Use cli for private developer testing with Claude Code")
    provider = parser.parse_args(argv).provider
    if provider not in ("api", "cli"):
        parser.error("MOCKINTERVIEW_PROVIDER must be api or cli")
    backend = ClaudeCliLLM if provider == "cli" else AnthropicLLM
    try:
        app = LocalApp(session_folder(), backend(os.getenv("MOCKINTERVIEW_GRADE_MODEL", "claude-sonnet-5-5")),
                       backend(os.getenv("MOCKINTERVIEW_TURN_MODEL", "claude-haiku-5-5"), timeout_s=30))
    except LLMError as error:
        raise SystemExit(f"{error}. For private testing, run python -m mockinterview.web --provider cli") from None
    with make_server(app) as server:
        print(f"Local practice app at http://127.0.0.1:{server.server_port} (provider: {provider})", flush=True)
        server.serve_forever()
