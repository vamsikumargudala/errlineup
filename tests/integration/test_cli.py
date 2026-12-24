"""The command line on real files, with a model server that speaks real HTTP."""

import json
import shutil

import pytest
from fake_ai import FakeAI, Reader

from errlineup.cli import main
from errlineup.scanner import scan

m = pytest.mark.milestone


@pytest.fixture
def project(shop, tmp_path, monkeypatch):
    shutil.copytree(shop / "shop", tmp_path / "shop")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def errlineup(capsys, *args):
    code = main([str(a) for a in args])
    out, err = capsys.readouterr()
    return code, out, err


def knows_everything(project, *but):
    return Reader((s.statement, s.card) for s in scan(project).sites if not any(b in s.statement for b in but))


# scan


@m("P4.1")
def test_scan_finds_problems(project, capsys):
    code, out, err = errlineup(capsys, "scan", "shop")
    assert code == 1
    assert out.startswith("shop/cart.py:21  ValueError: invalid input\n")
    assert err == ""


@m("P4.1")
def test_scan_a_clean_project(project, capsys):
    (project / "clean.py").write_text('def f(p):\n    if p > 9:\n        raise ValueError(f"p is {p}, the most is 9")\n')
    assert errlineup(capsys, "scan", "clean.py") == (0, "1 message in 1 file. None must change.\n", "")
    assert errlineup(capsys, "scan", "clean.py", "--strict")[0] == 0


@m("P4.1")
def test_scan_formats(project, capsys):
    code, out, _ = errlineup(capsys, "scan", "shop", "--format", "json")
    assert code == 1
    assert json.loads(out)["findings"][0]["sites"][0]["where"] == "shop/cart.py:21"
    code, out, _ = errlineup(capsys, "scan", "shop", "--format", "github", "--advice")
    assert code == 1
    assert out.count("::error ") == 5
    assert out.count("::notice ") == 3


@m("P4.1")
def test_advice_fails_only_when_strict(project, capsys):
    (project / "a.py").write_text('def f(p):\n    if p > L:\n        raise ValueError("too big")\n')
    assert errlineup(capsys, "scan", "a.py")[0] == 0
    assert errlineup(capsys, "scan", "a.py", "--strict")[0] == 1


@m("P4.1")
def test_a_broken_file_is_not_a_clean_result(project, capsys):
    (project / "bad").mkdir()
    (project / "bad" / "x.py").write_text("def (:\n")
    code, _, err = errlineup(capsys, "scan", "bad")
    assert code == 2
    assert err.startswith("errlineup: skipped bad/x.py:1, syntax error")


@m("P4.1")
@pytest.mark.parametrize(("path", "says"), [("nowhere", "no such file or folder: nowhere"),
                                            ("empty", "no Python files to read in empty")])
def test_nothing_to_scan_is_an_error_not_a_pass(project, capsys, path, says):
    (project / "empty").mkdir()
    code, out, err = errlineup(capsys, "scan", path)
    assert (code, out, err) == (2, "", f"errlineup: {says}\n")


@m("P4.1")
def test_exclude_and_no_logs(project, capsys):
    _, out, _ = errlineup(capsys, "scan", "shop", "--exclude", "cart.py", "--no-logs", "--format", "json")
    data = json.loads(out)
    assert {s["file"] for f in data["findings"] for s in f["sites"]} == {"checkout.py"}
    assert data["messages"] == 6


# baseline


@m("P4.2")
def test_baseline_accepts_today_and_catches_tomorrow(project, capsys):
    code, out, _ = errlineup(capsys, "scan", "shop", "--write-baseline", "accepted.json")
    assert code == 0
    assert "Accepted 6 in accepted.json" in out
    code, out, _ = errlineup(capsys, "scan", "shop", "--baseline", "accepted.json", "--strict")
    assert code == 0
    assert "None must change. 6 accepted by the baseline." in out

    file = project / "shop" / "cart.py"
    file.write_text("# moved down\n\n\n" + file.read_text())
    assert errlineup(capsys, "scan", "shop", "--baseline", "accepted.json", "--strict")[0] == 0

    file.write_text(file.read_text() + "\n\ndef broken(x):\n    if x:\n        raise ValueError\n")
    code, out, _ = errlineup(capsys, "scan", "shop", "--baseline", "accepted.json")
    assert code == 1
    assert out.count("silent:") == 1


@m("P4.2")
def test_a_twin_that_gains_a_place_is_new(project, capsys):
    errlineup(capsys, "scan", "shop", "--write-baseline", "accepted.json")
    file = project / "shop" / "cart.py"
    file.write_text(file.read_text() + '\ndef third(z):\n    if z.colour:\n        raise ValueError("invalid input")\n')
    code, out, _ = errlineup(capsys, "scan", "shop", "--baseline", "accepted.json")
    assert code == 1
    assert "3 different checks" in out


@m("P4.2")
def test_missing_baseline_is_an_error(project, capsys):
    code, _, err = errlineup(capsys, "scan", "shop", "--baseline", "gone.json")
    assert code == 2
    assert "can't read the baseline gone.json" in err


# lineup


@m("P4.3")
def test_lineup_with_a_clear_project_passes(project, capsys):
    (project / "ok.py").write_text("""
def f(a):
    if a.port > 65535:
        raise ValueError(f"port {a.port} is above 65535")
    if not a.host:
        raise ValueError("no host given")
    if a.user is None:
        raise ValueError("log in first")
    if a.disk == 0:
        raise ValueError("the disk is full")
""")
    with FakeAI(knows_everything(project / "ok.py")) as ai:
        code, out, err = errlineup(capsys, "lineup", "ok.py", "--model", "tiny", "--url", ai.url, "--strict")
    assert code == 0
    assert err == "", "progress is only for a terminal"
    assert "4 of 4 judged messages are clear." in out
    assert (project / ".errlineup" / "results.db").exists()
    assert (project / ".errlineup" / ".gitignore").exists()


@m("P4.3")
def test_unclear_messages_fail_only_when_strict(project, capsys):
    (project / "vague.py").write_text("""
def f(a):
    if a.port > a.limit:
        raise ValueError(f"port {a.port} is above the limit")
    if not a.host:
        raise ValueError("no host given")
    if a.user is None:
        raise ValueError("log in first")
    if a.disk == 0:
        raise ValueError("nope")
""")
    with FakeAI(knows_everything(project / "vague.py", "nope")) as ai:
        args = ("lineup", "vague.py", "--model", "tiny", "--url", ai.url)
        code, out, _ = errlineup(capsys, *args)
        assert code == 0
        assert "vague.py:10  ValueError: nope\n  picked right 1 of 4 times" in out
        assert "3 of 4 judged messages are clear." in out
        assert errlineup(capsys, *args, "--strict")[0] == 1
        assert errlineup(capsys, *args, "--write-baseline", "b.json")[0] == 0
        code, out, _ = errlineup(capsys, *args, "--strict", "--baseline", "b.json")
        assert code == 0
        assert "1 accepted by the baseline." in out


@m("P4.3")
def test_twins_fail_lineup_too(project, capsys):
    with FakeAI(knows_everything(project)) as ai:
        code, out, _ = errlineup(capsys, "lineup", "shop", "--model", "tiny", "--url", ai.url)
    assert code == 1
    assert "3 more must change whatever the model says" in out


@m("P4.3")
def test_an_unqualified_model_exits_with_3(project, capsys):
    with FakeAI(Reader(competent=False)) as ai:
        code, out, _ = errlineup(capsys, "lineup", "shop", "--model", "tiny", "--url", ai.url)
    assert code == 3
    assert "solved 3 of 12 control lineups" in out


@m("P4.3")
@pytest.mark.parametrize(
    ("args", "says"),
    [
        ((), "which model? Pass --model"),
        (("--model", "x", "--url", "http://127.0.0.1:9"), "can't reach Ollama"),
        (("--model", "x", "--url", "http://example.com"), "isn't this machine"),
    ],
)
def test_no_usable_model_exits_with_3(project, capsys, args, says):
    code, _, err = errlineup(capsys, "lineup", "shop", *args)
    assert code == 3
    assert says in err


@m("P4.3")
def test_openai_api_limit_and_details(project, capsys):
    with FakeAI(knows_everything(project)) as ai:
        code, out, _ = errlineup(capsys, "lineup", "shop", "--api", "openai", "--model", "tiny", "--url", ai.url,
                                 "--limit", "2", "--details")
        assert {p for p, _, _ in ai.requests} == {"/v1/chat/completions"}
    assert code == 1
    assert "2 of 2 judged messages are clear" in out
    assert "\n  it is past the --limit" in out


@m("P4.3")
@pytest.mark.parametrize(("limit", "code"), [("1", 1), ("0", 2), ("-1", 2), ("x", 2)])
def test_the_smallest_limit_is_one(project, capsys, limit, code):
    with FakeAI(knows_everything(project)) as ai:
        args = "lineup", "shop", "--model", "tiny", "--url", ai.url, "--limit", limit
        if code == 2:
            with pytest.raises(SystemExit, match="2"):
                main(list(args))
        else:
            assert "1 of 1 judged message is clear" in errlineup(capsys, *args)[1]


# settings


@m("P4.4")
def test_settings_apply_and_flags_win(project, capsys):
    with FakeAI(knows_everything(project)) as ai:
        (project / "pyproject.toml").write_text(
            f'[tool.errlineup]\nexclude = ["cart.py"]\nmodel = "tiny"\nurl = "{ai.url}"\n')
        code, out, _ = errlineup(capsys, "lineup", "shop", "--format", "json")
        assert code == 0
        assert {v["site"]["file"] for v in json.loads(out)["trial"]["verdicts"]} == {"checkout.py"}
        code, _, err = errlineup(capsys, "lineup", "shop", "--model", "other")
        assert code == 3
        assert "ollama pull other" in err


@m("P4.4")
def test_a_cloned_project_cannot_send_code_away(project, capsys):
    (project / "pyproject.toml").write_text('[tool.errlineup]\nmodel = "m"\nurl = "http://evil.example"\n')
    code, _, err = errlineup(capsys, "lineup", "shop")
    assert code == 3
    assert "evil.example isn't this machine" in err


@m("P4.4")
def test_a_bad_setting_stops_the_run(project, capsys):
    (project / "pyproject.toml").write_text("[tool.errlineup]\nstrct = true\n")
    code, _, err = errlineup(capsys, "scan", "shop")
    assert code == 2
    assert "unknown setting 'strct'" in err


# show


@m("P4.5")
def test_show_prints_exactly_what_the_model_gets(project, capsys):
    code, out, _ = errlineup(capsys, "show", "shop/checkout.py:36", "shop")
    assert code == 0
    with FakeAI(knows_everything(project)) as ai:
        errlineup(capsys, "lineup", "shop", "--model", "tiny", "--url", ai.url)
        asked = next(p for p in ai.prompts if "no warehouse can ship" in p)
    assert out.startswith(asked + "\n\nThe answer is ")


@m("P4.5")
def test_show_explains_what_is_not_asked(project, capsys):
    code, out, _ = errlineup(capsys, "show", "shop/cart.py:34", "shop")
    assert code == 0
    assert "No question is asked about this message: it has no message." in out


@m("P4.5")
def test_show_covers_every_message_on_the_line(project, capsys):
    (project / "shop" / "more.py").write_text("def f(x):\n    if x: raise ValueError\n    log.error('no tea'); raise KeyError('no cup')\n")
    _, out, _ = errlineup(capsys, "show", "shop/more.py:3", "shop")
    assert "no tea" in out
    assert "no cup" in out
    (project / "shop" / "more.py").write_text("def f(x):\n    log.error(x); raise KeyError('no cup')\n")
    _, out, _ = errlineup(capsys, "show", "shop/more.py:2", "shop")
    assert "No question is asked" in out
    assert "KeyError: no cup" in out


@m("P4.5")
@pytest.mark.parametrize(("at", "says"), [("shop/cart.py:22", "Nearby: shop/cart.py:21"), ("cart.py", "expected FILE:LINE"),
                                          ("shop/cart.py:x", "expected FILE:LINE"), ("zzz.py:1", "no error message at zzz.py:1\n")])
def test_show_helps_when_the_place_is_wrong(project, capsys, at, says):
    code, _, err = errlineup(capsys, "show", at, "shop")
    assert code == 2
    assert says in err


# the rest


def test_ctrl_c_keeps_what_was_answered(project, capsys):
    with FakeAI() as ai:
        calls = 0

        def impatient(prompt):
            nonlocal calls
            calls += 1
            return Reader()(prompt)

        ai.reader = impatient
        from errlineup import witness
        original = witness.OllamaWitness.pick

        def pick(self, question):
            if calls == 20:
                raise KeyboardInterrupt
            return original(self, question)

        witness.OllamaWitness.pick = pick
        try:
            code, _, err = errlineup(capsys, "lineup", "shop", "--model", "tiny", "--url", ai.url)
        finally:
            witness.OllamaWitness.pick = original
        assert code == 130
        assert "the next run continues from here" in err
        _, out, _ = errlineup(capsys, "lineup", "shop", "--model", "tiny", "--url", ai.url, "--format", "json")
        assert json.loads(out)["trial"]["remembered"] == 20


@pytest.mark.parametrize(("host", "warned"), [("127.0.0.1", False), ("localhost", False), ("0.0.0.0", True)])
def test_serving_to_the_network_comes_with_a_warning(project, capsys, monkeypatch, host, warned):
    from errlineup.web.server import Dashboard

    monkeypatch.setattr(Dashboard, "serve_forever", lambda self: None)
    code, out, err = errlineup(capsys, "serve", "shop", "--host", host, "--port", "0")
    assert code == 0
    assert out.startswith("Dashboard: http://localhost:")
    assert ("Anyone who can reach this machine" in err) is warned


@pytest.mark.parametrize(("seconds", "code"), [("9", 1), ("0.3", 3)])
def test_the_timeout_is_used(project, capsys, seconds, code):
    with FakeAI() as ai:
        assert errlineup(capsys, "lineup", "shop", "--model", "tiny", "--url", ai.url, "--timeout", seconds)[0] == 1
        ai.trouble = "slow"
        ai.model = "other"
        args = "lineup", "shop", "--model", "other", "--url", ai.url, "--timeout", seconds, "--limit", "1"
        if code == 3:
            assert errlineup(capsys, *args)[0] == 3


@pytest.mark.parametrize(("flag", "setting", "logs"), [([], "", True), (["--no-logs"], "", False),
                                                       ([], "logs = false", False)])
def test_the_dashboard_rescans_with_the_same_options(project, capsys, monkeypatch, flag, setting, logs):
    from errlineup.web.server import Dashboard

    (project / "pyproject.toml").write_text(f"[tool.errlineup]\n{setting}\n")
    counts = []
    monkeypatch.setattr(Dashboard, "serve_forever",
                        lambda self: counts.extend([self.results()["messages"], self.rescan()["messages"]]))
    assert errlineup(capsys, "serve", "shop", "--port", "0", *flag)[0] == 0
    everything = len(scan(project / "shop").sites)
    assert counts[0] == counts[1]
    assert (counts[0] == everything) is logs


def test_without_a_command_it_explains_itself(capsys):
    with pytest.raises(SystemExit, match="2"):
        main([])
    assert "usage: errlineup" in capsys.readouterr().err


def test_version(capsys):
    with pytest.raises(SystemExit, match="0"):
        main(["--version"])
    assert capsys.readouterr().out == "errlineup 0.1.0\n"
