"""The dashboard over real HTTP, including requests that no honest browser would send."""

import http.client
import json
import re
import shutil
import socket
import threading

import pytest
from helpers import Scripted

from errlineup import report
from errlineup.analysis import analyse
from errlineup.store import Store
from errlineup.trial import run
from errlineup.web.server import MAX_OPEN_QUESTIONS, STATIC, Dashboard, DashboardError, static_files

m = pytest.mark.milestone


class Site:
    def __init__(self, root, db, **options):
        self.root, self.store = root, Store(db)
        self.dashboard = Dashboard(analyse(root), self.store, rescan=lambda: analyse(root), **options)
        self.port = int(self.dashboard.url.rsplit(":", 1)[1])
        threading.Thread(target=self.dashboard.serve_forever, daemon=True).start()

    def ask(self, method, path, body=None, **headers):
        """Returns status, headers and body. Header names use _ for -. A None value drops the header."""
        headers = {k.replace("_", "-"): v for k, v in headers.items()}
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        connection.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        sent = {"Host": f"localhost:{self.port}"}
        data = None
        if method == "POST":
            data = body if isinstance(body, bytes) else json.dumps(body or {}).encode()
            sent |= {"Content-Type": "application/json", "Content-Length": str(len(data))}
        for name, value in (sent | headers).items():
            if value is not None:
                connection.putheader(name, value)
        connection.endheaders(data)
        reply = connection.getresponse()
        raw = reply.read()
        connection.close()
        kind = reply.headers.get_content_type()
        return reply.status, reply.headers, json.loads(raw) if kind == "application/json" else raw

    def judge(self, answer=lambda q: q.answer):
        analysis = analyse(self.root)
        trial = run(analysis.result.sites, Scripted(answer), self.store, twins=analysis.twins)
        self.store.save_run(str(self.root.resolve()), report.collect(analysis, trial))
        return trial


@pytest.fixture
def site(shop, tmp_path):
    shutil.copytree(shop / "shop", tmp_path / "shop")
    s = Site(tmp_path / "shop", tmp_path / "db" / "r.db")
    yield s
    s.dashboard.stop()
    s.store.close()


# results and playing


@m("P4.6")
def test_results_without_a_trial(site):
    status, _, data = site.ask("GET", "/api/results")
    assert status == 200
    assert data["project"] == "shop"
    assert data["trial"] is None
    assert data["messages"] == 19
    assert data["playable"] == 13


@m("P4.6")
def test_results_with_a_trial(site):
    site.judge()
    data = site.ask("GET", "/api/results")[2]
    assert data["trial"]["qualified"]
    assert len(data["trial"]["verdicts"]) == 13
    assert data["trial"]["outdated"] == 0


@m("P4.6")
def test_verdicts_follow_the_code(site):
    site.judge()
    file = site.root / "checkout.py"
    file.write_text("\n\n" + file.read_text().replace("unsupported currency", "we only take rupees and dollars"))
    data = site.ask("POST", "/api/rescan")[2]
    assert data["trial"]["outdated"] == 1
    assert "ValueError: unsupported currency" not in {v["site"]["statement"] for v in data["trial"]["verdicts"]}
    moved = next(v for v in data["trial"]["verdicts"] if "whole order" in v["site"]["statement"])
    assert moved["site"]["line"] == 38


@m("P4.6")
def test_an_unjudged_message_that_is_gone_is_not_listed(site):
    unjudged = site.judge().unjudged
    listed = site.ask("GET", "/api/results")[2]["trial"]["unjudged"]
    assert len(listed) == len(unjudged) > 1
    gone = listed[0]["site"]["file"]
    (site.root / gone).write_text("")
    left = site.ask("POST", "/api/rescan")[2]["trial"]["unjudged"]
    assert left == [] or all(u["site"]["file"] != gone for u in left)
    assert len(left) == sum(u["site"]["file"] != gone for u in listed)


@m("P4.6")
def test_the_question_does_not_contain_the_answer(site):
    _, _, q = site.ask("GET", "/api/lineup")
    assert set(q) == {"id", "statement", "cards", "left", "total"}
    assert len(q["cards"]) == 4
    assert q["total"] == 13


@m("P4.6")
def test_answers_are_recorded_and_compared_with_the_model(site):
    site.judge(lambda q: None if "whole order" in q.statement else q.answer)
    right = 0
    for _ in range(13):
        _, _, q = site.ask("GET", "/api/lineup")
        status, _, a = site.ask("POST", "/api/answer", {"id": q["id"], "choice": "A"})
        assert status == 200
        assert a["right"] == (a["answer"] == "A")
        assert len(a["places"]) == 4
        right += a["right"]
    assert a["you"]["played"] == 13
    assert a["you"]["right"] == right == sum(r for _, r in site.store.plays())
    assert a["you"]["shared"] == 13
    assert 0 <= a["you"]["model_shared"] <= 13


@m("P4.6")
def test_messages_you_have_seen_come_last(site):
    fingerprints = [s.fingerprint for s in site.dashboard.playable]
    for _ in range(5):
        q = site.ask("GET", f"/api/lineup?seen={','.join(fingerprints[1:])}")[2]
        assert q["left"] == 1
        assert q["statement"] == site.dashboard.playable[0].statement
    assert site.ask("GET", f"/api/lineup?seen={','.join(fingerprints)}")[2]["id"]


@m("P4.6")
def test_a_question_counts_once(site):
    q = site.ask("GET", "/api/lineup")[2]
    assert site.ask("POST", "/api/answer", {"id": q["id"], "choice": "B"})[0] == 200
    status, _, body = site.ask("POST", "/api/answer", {"id": q["id"], "choice": "B"})
    assert status == 410
    assert "already answered" in body["error"]
    assert len(site.store.plays()) == 1


@m("P4.6")
def test_open_questions_are_limited(site):
    first = site.dashboard.next_question(set())["id"]
    for _ in range(MAX_OPEN_QUESTIONS):
        site.dashboard.next_question(set())
    assert site.ask("POST", "/api/answer", {"id": first, "choice": "A"})[0] == 410


@m("P4.6")
def test_a_project_too_small_to_play(tmp_path):
    (tmp_path / "a.py").write_text('raise ValueError("x")\n')
    s = Site(tmp_path, tmp_path / "r.db")
    try:
        assert s.ask("GET", "/api/lineup")[2] == {"id": None}
    finally:
        s.dashboard.stop()


@m("P4.6")
def test_trouble_on_our_side_is_an_answer_not_a_dropped_connection(site):
    shutil.rmtree(site.root)
    status, _, body = site.ask("POST", "/api/rescan")
    assert status == 500
    assert "no such file or folder" in body["error"]
    site.store.close()
    status, _, body = site.ask("GET", "/api/results")
    assert status == 500
    assert "results database" in body["error"]


@m("P4.6")
def test_a_busy_port_is_explained(site):
    with pytest.raises(DashboardError, match=rf"can't listen on 127.0.0.1 port {site.port}: .* Try another --port"):
        Dashboard(analyse(site.root), site.store, rescan=lambda: None, port=site.port)
    with pytest.raises(DashboardError, match="Try another --port"):
        Dashboard(analyse(site.root), site.store, rescan=lambda: None, port=99999)


# requests that must be refused


@m("P4.7")
@pytest.mark.parametrize("host", ["evil.example", "evil.example:80", "localhost.evil.example", "127.0.0.1.evil.example",
                                  None, "", "[::1", "a b"])
@pytest.mark.parametrize("path", ["/", "/api/results", "/api/lineup"])
def test_unknown_host_names_are_refused(site, host, path):
    status, _, body = site.ask("GET", path, Host=host)
    assert status == 403
    assert "unknown host name" in body["error"]


@m("P4.7")
@pytest.mark.parametrize(
    "request_text",
    [
        "GET /api/results HTTP/1.1\r\nHost: evil.example\r\n\r\n",
        "POST /api/rescan HTTP/1.1\r\nHost: evil.example\r\nContent-Type: application/json\r\nContent-Length: 2\r\n\r\n{}",
        "POST /api/rescan HTTP/1.1\r\nHost: localhost\r\nOrigin: http://evil.example\r\n"
        "Content-Type: application/json\r\nContent-Length: 2\r\n\r\n{}",
    ],
)
def test_a_refused_request_gets_one_short_reply_and_nothing_else(site, request_text):
    with socket.create_connection(("127.0.0.1", site.port), timeout=5) as raw:
        raw.sendall(request_text.encode())
        reply = b""
        while chunk := raw.recv(65536):
            reply += chunk
    assert reply.startswith(b"HTTP/1.0 403") or reply.startswith(b"HTTP/1.1 403")
    assert reply.count(b"HTTP/1.") == 1
    assert b"cart.py" not in reply


@m("P4.7")
@pytest.mark.parametrize("host", ["localhost", "localhost:1", "127.0.0.1", "192.168.1.20:4774", "[::1]:4774", "LOCALHOST"])
def test_this_machine_by_any_honest_name(site, host):
    assert site.ask("GET", "/api/results", Host=host)[0] == 200


@m("P4.7")
def test_extra_host_names_can_be_allowed(shop, tmp_path):
    s = Site(shop, tmp_path / "r.db", allowed_hosts=["Dash.Local"])
    try:
        assert s.ask("GET", "/", Host="dash.local:80")[0] == 200
        assert s.ask("GET", "/", Host="other.local")[0] == 403
    finally:
        s.dashboard.stop()


@m("P4.7")
@pytest.mark.parametrize("origin", ["http://evil.example", "null", "http://localhost:1", "https://localhost.evil.example"])
def test_other_sites_cannot_write(site, origin):
    q = site.ask("GET", "/api/lineup")[2]
    status, _, body = site.ask("POST", "/api/answer", {"id": q["id"], "choice": "A"}, Origin=origin)
    assert status == 403
    assert "other sites" in body["error"]
    assert site.store.plays() == []


@m("P4.7")
def test_the_page_itself_can_write(site):
    assert site.ask("POST", "/api/rescan", Origin=f"http://localhost:{site.port}")[0] == 200


@m("P4.7")
@pytest.mark.parametrize(
    ("body", "headers", "status"),
    [
        (b"x" * 5000, {}, 413),
        (b"{}", {"Content_Type": "text/plain"}, 415),
        (b"{}", {"Content_Type": "application/x-www-form-urlencoded"}, 415),
        (b"{}", {"Content_Length": None}, 411),
        (b"{}", {"Content_Length": "-5"}, 411),
        (b"{", {}, 400),
        (b"[]", {}, 400),
        (b"\xff\xfe", {}, 400),
        (b'{"id": 5, "choice": "A"}', {}, 400),
        (b'{"id": "x", "choice": "E"}', {}, 400),
        (b'{"id": "x", "choice": "AB"}', {}, 400),
        (b'{"id": "x", "choice": ""}', {}, 400),
        (b'{"id": "unknown", "choice": "A"}', {}, 410),
    ],
)
def test_malformed_requests(site, body, headers, status):
    assert site.ask("POST", "/api/answer", body, **headers)[0] == status
    assert site.store.plays() == []


@m("P4.7")
@pytest.mark.parametrize("path", ["/nope", "/../server.py", "/static/app.js", "/%2e%2e/server.py", "/FONT_LICENSE.txt",
                                  "//etc/passwd", "/api", "/api/answer"])
def test_unknown_paths(site, path):
    assert site.ask("GET", path)[0] == 404


@m("P4.7")
def test_unknown_post_path_and_other_methods(site):
    assert site.ask("POST", "/api/results")[0] == 404
    assert site.ask("DELETE", "/api/results")[0] == 501


@m("P4.7")
@pytest.mark.parametrize("path", ["/", "/app.js", "/api/results", "/nope"])
def test_every_reply_carries_the_security_headers(site, path):
    headers = site.ask("GET", path)[1]
    policy = headers["Content-Security-Policy"]
    assert "default-src 'none'" in policy
    assert "frame-ancestors 'none'" in policy
    assert "unsafe" not in policy
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Cross-Origin-Resource-Policy"] == "same-origin"


@m("P4.7")
def test_the_page_works_offline_and_under_the_policy(site):
    for path, (_, kind) in STATIC.items():
        status, headers, body = site.ask("GET", path)
        assert status == 200
        assert headers["Content-Type"] == kind
        assert body
    html, script, css = (f.read_text() for f in static_files()[:3])
    for text in (html, css, script.replace("http://www.w3.org/2000/svg", "")):
        assert "//" not in re.sub(r"^\s*//.*$", "", text, flags=re.M), "nothing may be loaded from elsewhere"
    assert not re.search(r"<script(?![^>]*src=)|<style|\sstyle=|\son\w+=", html)
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(|new Function", script)
