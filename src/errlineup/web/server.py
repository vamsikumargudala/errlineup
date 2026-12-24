"""The dashboard: results, and lineups you can play yourself.

A web server on localhost can be reached by every website open in the same browser, so requests are checked
before anything else happens. See R10 in docs/DESIGN_REVIEW.md.
"""

from __future__ import annotations

import ipaddress
import json
import random
import secrets
import threading
from collections import OrderedDict
from collections.abc import Callable, Sequence
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .. import report
from ..analysis import Analysis
from ..lineup import LETTERS, ROUNDS, Lineup, LineupMaker
from ..store import Store, StoreError

MAX_BODY = 4096
MAX_OPEN_QUESTIONS = 200
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; connect-src 'self'; "
        "img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cache-Control": "no-store",
}
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
    "/barlow-400.woff2": ("barlow-400.woff2", "font/woff2"),
    "/barlow-600.woff2": ("barlow-600.woff2", "font/woff2"),
    "/barlow-condensed-600.woff2": ("barlow-condensed-600.woff2", "font/woff2"),
}


class DashboardError(Exception):
    """The dashboard can't start."""


class Dashboard:
    """Holds the current scan and hands out questions."""

    def __init__(self, analysis: Analysis, store: Store, *, rescan: Callable[[], Analysis],
                 host: str = "127.0.0.1", port: int = 0, allowed_hosts: Sequence[str] = ()) -> None:
        self.store = store
        self.allowed_hosts = {h.lower() for h in allowed_hosts}
        self._rescan = rescan
        self._lock = threading.Lock()
        self._open: OrderedDict[str, tuple[Lineup, int]] = OrderedDict()
        self._use(analysis)
        try:
            self._server = _Server((host, port), _Handler)
        except (OSError, OverflowError) as exc:
            why = getattr(exc, "strerror", None) or str(exc)
            raise DashboardError(f"can't listen on {host} port {port}: {why}. Try another --port") from exc
        self._server.dashboard = self

    @property
    def url(self) -> str:
        host, port = self._server.server_address[:2]
        name = str(host)
        if name in ("0.0.0.0", "::", "127.0.0.1"):  # noqa: S104 (only compared, for display)
            name = "localhost"
        return f"http://{name}:{port}"

    def serve_forever(self) -> None:
        self._server.serve_forever(poll_interval=0.1)

    def close(self) -> None:
        self._server.server_close()

    def stop(self) -> None:
        self._server.shutdown()
        self.close()

    def _use(self, analysis: Analysis) -> None:
        self.analysis = analysis
        self._maker = LineupMaker(analysis.result.sites, analysis.twins)
        self.playable = [s for s in analysis.result.sites if self._maker.refusal(s) is None]

    def rescan(self) -> dict[str, Any]:
        fresh = self._rescan()
        with self._lock:
            self._use(fresh)
            self._open.clear()
        return self.results()

    def results(self) -> dict[str, Any]:
        """The current scan, with the last verdicts for messages that haven't changed since."""
        data = report.collect(self.analysis)
        data["project"] = self.analysis.root.resolve().name
        data["playable"] = len(self.playable)
        now = {s["fingerprint"]: s for s in (report.collect_site(self.analysis, x)
                                             for x in self.analysis.result.sites)}
        last = self.store.latest_run(str(self.analysis.root.resolve()))
        trial = last.get("trial") if last else None
        if trial:
            judged = [v for v in trial["verdicts"] if v["site"]["fingerprint"] in now]
            for v in judged:
                v["site"] = now[v["site"]["fingerprint"]]
                if other := v["confused_with"]:
                    v["confused_with"] = now.get(other["fingerprint"], other)
            trial["outdated"] = len(trial["verdicts"]) - len(judged)
            trial["verdicts"] = judged
            trial["unjudged"] = [u for u in trial["unjudged"] if u["site"]["fingerprint"] in now]
        data["trial"] = trial
        data["you"] = self.score(trial)
        return data

    def score(self, trial: dict[str, Any] | None = None) -> dict[str, Any]:
        """How you did, and how often the model is right on the messages you both judged."""
        plays = self.store.plays()
        if trial is None:
            last = self.store.latest_run(str(self.analysis.root.resolve()))
            trial = last.get("trial") if last else None
        hits = {v["site"]["fingerprint"]: v["hits"] for v in trial["verdicts"]} if trial else {}
        shared = [(right, hits[f]) for f, right in plays if f in hits]
        return {
            "played": len(plays),
            "right": sum(right for _, right in plays),
            "shared": len(shared),
            "right_shared": sum(right for right, _ in shared),
            "model_shared": round(sum(h / ROUNDS for _, h in shared), 1),
        }

    def next_question(self, seen: set[str]) -> dict[str, Any]:
        """A random lineup, preferring messages you haven't had yet. The reply never contains the answer."""
        with self._lock:
            sites = random.sample(self.playable, len(self.playable))
            sites.sort(key=lambda s: s.fingerprint in seen)
            left = sum(s.fingerprint not in seen for s in sites)
            lineup = next((x for s in sites if isinstance(x := self._maker.make(s), Lineup)), None)
            if lineup is None:
                return {"id": None}
            turn = random.randrange(ROUNDS)  # noqa: S311 (a game, not a secret)
            key = secrets.token_urlsafe(12)
            self._open[key] = (lineup, turn)
            while len(self._open) > MAX_OPEN_QUESTIONS:
                self._open.popitem(last=False)
        question = lineup.question(turn)
        return {"id": key, "statement": question.statement, "cards": list(question.cards),
                "left": left, "total": len(sites)}

    def answer(self, key: str, choice: str) -> dict[str, Any] | None:
        """Reveal the answer once. None when the question is unknown or already answered."""
        with self._lock:
            entry = self._open.pop(key, None)
        if entry is None:
            return None
        lineup, turn = entry
        question = lineup.question(turn)
        right = choice == question.answer
        self.store.add_play(lineup.site.fingerprint, right)
        return {
            "right": right,
            "answer": question.answer,
            "message": lineup.site.fingerprint,
            "places": [self.analysis.where(s) for s in lineup.order(turn)],
            "statements": [s.statement for s in lineup.order(turn)],
            "you": self.score(),
        }

    def host_allowed(self, header: str | None) -> bool:
        """Names other than localhost are refused, because a hostile DNS name can point here."""
        try:
            host = urlsplit(f"//{header}").hostname if header else None
        except ValueError:
            return False
        if not host:
            return False
        if host == "localhost" or host in self.allowed_hosts:
            return True
        try:
            ipaddress.ip_address(host)
        except ValueError:
            return False
        return True


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    dashboard: Dashboard


class _Handler(BaseHTTPRequestHandler):
    server: _Server
    server_version = "errlineup"
    sys_version = ""
    timeout = 10

    def log_message(self, *_: Any) -> None:
        """Stay quiet."""

    def do_GET(self) -> None:
        self._safely(self._get)

    def do_POST(self) -> None:
        self._safely(self._post)

    def _safely(self, handle: Callable[[], None]) -> None:
        """A problem on our side becomes an answer the page can show, not a dropped connection."""
        try:
            handle()
        except ConnectionError:
            self.close_connection = True  # the browser left
        except (StoreError, OSError) as exc:
            self._refuse(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))

    def _get(self) -> None:
        if not self._welcome():
            return
        path = urlsplit(self.path)
        if path.path in STATIC:
            name, kind = STATIC[path.path]
            file = resources.files(__package__).joinpath("static", name)
            self._send(HTTPStatus.OK, file.read_bytes(), kind)
        elif path.path == "/api/results":
            self._json(self.server.dashboard.results())
        elif path.path == "/api/lineup":
            seen = set(parse_qs(path.query).get("seen", [""])[0].split(","))
            self._json(self.server.dashboard.next_question(seen))
        else:
            self._refuse(HTTPStatus.NOT_FOUND, "there is nothing here")

    def _post(self) -> None:
        if not self._welcome() or not self._same_origin():
            return
        body = self._body()
        if body is None:
            return
        path = urlsplit(self.path).path
        if path == "/api/rescan":
            self._json(self.server.dashboard.rescan())
        elif path == "/api/answer":
            key, choice = body.get("id"), body.get("choice")
            if not isinstance(key, str) or not isinstance(choice, str) or choice not in tuple(LETTERS):
                self._refuse(HTTPStatus.BAD_REQUEST, "expected an id and a choice from A to D")
                return
            result = self.server.dashboard.answer(key, choice)
            if result is None:
                self._refuse(HTTPStatus.GONE, "this question was already answered or has expired")
            else:
                self._json(result)
        else:
            self._refuse(HTTPStatus.NOT_FOUND, "there is nothing here")

    def _welcome(self) -> bool:
        if self.server.dashboard.host_allowed(self.headers.get("Host")):
            return True
        self._refuse(HTTPStatus.FORBIDDEN, "unknown host name. Pass --allow-host to permit it")
        return False

    def _same_origin(self) -> bool:
        """Browsers send Origin with every cross-site POST. Tools such as curl send none, which is fine."""
        origin = self.headers.get("Origin")
        if origin is None or urlsplit(origin).netloc == self.headers.get("Host"):
            return True
        self._refuse(HTTPStatus.FORBIDDEN, "requests from other sites are not accepted")
        return False

    def _body(self) -> dict[str, Any] | None:
        if self.headers.get_content_type() != "application/json":
            self._refuse(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "send JSON")
            return None
        length = self.headers.get("Content-Length", "")
        if not length.isdigit():
            self._refuse(HTTPStatus.LENGTH_REQUIRED, "Content-Length is missing")
            return None
        if int(length) > MAX_BODY:
            self._refuse(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "the request is too large")
            return None
        try:
            body = json.loads(self.rfile.read(int(length)) or b"{}")
        except ValueError:
            body = None
        if not isinstance(body, dict):
            self._refuse(HTTPStatus.BAD_REQUEST, "expected a JSON object")
            return None
        return body

    def _json(self, data: dict[str, Any]) -> None:
        self._send(HTTPStatus.OK, json.dumps(data).encode(), "application/json")

    def _refuse(self, status: HTTPStatus, why: str) -> None:
        self.close_connection = True
        self._send(status, json.dumps({"error": why}).encode(), "application/json")

    def _send(self, status: HTTPStatus, body: bytes, kind: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)


def static_files() -> list[Path]:
    """For tests: every file the page may ask for."""
    folder = Path(str(resources.files(__package__))) / "static"
    return [folder / name for name, _ in STATIC.values()]
