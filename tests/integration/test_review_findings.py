"""One test per bug found in the code review. Each failed before its fix. See docs/CODE_REVIEW.md."""

import os
import signal
import threading

import pytest
from fake_ai import FakeAI
from helpers import fits, only, sites_in

from errlineup.analysis import analyse
from errlineup.cli import main
from errlineup.controls import questions
from errlineup.findings import find
from errlineup.lineup import build
from errlineup.scanner import scan
from errlineup.store import Store
from errlineup.witness import OpenAIWitness


def message_of(tmp_path, body, before=""):
    """What the scanner predicts, and what Python really shows."""
    lines = "\n".join("    " + x for x in body.strip("\n").splitlines())
    source = f"{before}\ndef f(n=0, s='text'):\n{lines}\n"
    predicted = only(sites_in(tmp_path, main=source))
    space: dict = {}
    exec(source, space)  # noqa: S102
    with pytest.raises(Exception) as caught:
        space["f"]()
    return predicted.message, str(caught.value)


# Wrong text: the scanner must never claim a message that Python doesn't show


def test_cr01_percent_r_keeps_its_quotes(tmp_path):
    predicted, real = message_of(tmp_path, 'raise ValueError("bad mode %r" % (MODE,))', 'MODE = "fast"')
    assert predicted == real == "bad mode 'fast'"


@pytest.mark.parametrize("name", ["message", "detail", "default_detail"])
def test_cr02_a_class_attribute_is_not_shown_by_python(tmp_path, name):
    predicted, real = message_of(tmp_path, "raise Late()", f'class Late(Exception):\n    {name} = "too late"')
    assert (predicted or "") == real == ""


def test_cr02_but_frameworks_do_show_it(tmp_path):
    source = 'class Late(APIException):\n    default_detail = "too late"\ndef f():\n    raise Late()\n'
    assert only(sites_in(tmp_path, main=source)).statement == "Late: too late"


def test_cr03_text_set_in_a_loop_else_is_not_certain(tmp_path):
    predicted, real = message_of(tmp_path, """
msg = "found"
for i in range(3):
    if i == 1:
        break
else:
    msg = "not found"
raise ValueError(msg)
""")
    assert real == "found"
    assert predicted == "<value>"


@pytest.mark.parametrize(
    "body",
    [
        'msg = "old"\nif (msg := "new"):\n    raise ValueError(msg)',
        'msg = "old"\nwhile (msg := "new"):\n    raise ValueError(msg)',
        'msg = "old"\nprint(msg := "new")\nraise ValueError(msg)',
        'msg = "old"\nother = (msg := "new")\nraise ValueError(msg)',
        'msg = "old"\ndef change():\n    nonlocal msg\n    msg = "new"\nchange()\nraise ValueError(msg)',
        'msg = "old"\nassert (msg := "new")\nraise ValueError(msg)',
        'msg = "old"\nwith open("/dev/null", (msg := "r")):\n    raise ValueError(msg)',
    ],
)
def test_cr04_a_variable_changed_in_passing(tmp_path, body):
    predicted, real = message_of(tmp_path, body)
    assert real != "old"
    assert predicted in (real, "<value>")


@pytest.mark.parametrize("call", ["upper()", "title()", "capitalize()", 'strip("bd")', "lower()", 'rstrip("!d")'])
def test_cr05_string_methods_are_really_applied(tmp_path, call):
    predicted, real = message_of(tmp_path, f'raise ValueError("bad Port!".{call})')
    assert predicted == real


# Missed errors


def test_cr06_page_breaks_do_not_shift_line_numbers(tmp_path):
    breaks = "\x0c\n" * 30 + "x = '\x1c \x0b \x85 \u2028'\n" * 5
    source = breaks + "def f(x):\n    if x:\n        raise ValueError('a')\n    raise ValueError('b')  # errlineup: ignore\n"
    (tmp_path / "a.py").write_text(source, encoding="utf-8")
    assert [s.statement for s in scan(tmp_path).sites] == ["ValueError: a"]


@pytest.mark.parametrize("line", ['audit_log.error("disk full")', 'self.app_logger.error("disk full")',
                                  'logging.getLogger(__name__).error("disk full")'])
def test_cr07_more_ways_to_name_a_logger(tmp_path, line):
    assert only(sites_in(tmp_path, main=f"def f(self):\n    {line}\n")).statement == "ERROR disk full"


def test_cr08_opposite_checks_are_not_copies(tmp_path):
    sites = sites_in(tmp_path, main="""
        def f(n, limit):
            if n > limit:
                raise ValueError("invalid input")
            if n < limit:
                raise ValueError("invalid input")
    """)
    assert [f.code for f in find(sites)].count("twin") == 1


def test_cr08_the_name_of_a_builtin_type_explains_nothing(tmp_path):
    sites = sites_in(tmp_path, main="""
        def f(store, key):
            if store.key is None:
                raise KeyError("lookup failed")
            if not key.owner:
                raise KeyError("lookup failed")
    """)
    assert [f.code for f in find(sites)].count("twin") == 1


# Crashes and bad manners


def test_cr09_an_enormous_number_does_not_stop_the_scan(tmp_path):
    huge = "0x" + "f" * 5000
    (tmp_path / "prime.py").write_text(
        f"P = {huge}\ndef f(x):\n    if x == {huge}:\n        raise ValueError('that is the prime')\n")
    result = scan(tmp_path)
    assert result.problems == []
    assert [s.statement for s in result.sites] == ["ValueError: that is the prime"]


def test_cr10_two_programs_may_create_the_database_together(tmp_path):
    for n in range(15):
        failures = []
        gate = threading.Barrier(8)

        def open_it(path=tmp_path / f"{n}.db", gate=gate, failures=failures):
            gate.wait()
            try:
                Store(path).close()
            except Exception as exc:
                failures.append(exc)

        threads = [threading.Thread(target=open_it) for _ in range(8)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        assert failures == []


@pytest.mark.parametrize("seconds", ["nan", "-1", "0", "inf"])
def test_cr11_a_nonsense_timeout_is_refused(tmp_path, capsys, seconds):
    (tmp_path / "a.py").write_text("raise ValueError('x')\n")
    with pytest.raises(SystemExit, match="2"):
        main(["lineup", str(tmp_path), "--model", "m", "--timeout", seconds, "--db", str(tmp_path / "r.db")])
    assert "--timeout" in capsys.readouterr().err


def test_cr11_an_impossible_path_is_explained(capsys):
    assert main(["scan", "x" * 5000]) == 2
    err = capsys.readouterr().err
    assert "File name too long" in err or "no such file or folder" in err, "Python 3.14 says it differently"


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs named pipes")
def test_cr12_things_that_only_look_like_files(tmp_path):
    (tmp_path / "a.py").write_text("raise ValueError('x')\n")
    os.mkfifo(tmp_path / "pipe.py")
    (tmp_path / ".#a.py").symlink_to("editor-lock")

    def give_up(*_):
        raise AssertionError("the scan hangs on a named pipe")

    signal.signal(signal.SIGALRM, give_up)
    signal.alarm(5)
    try:
        result = scan(tmp_path)
    finally:
        signal.alarm(0)
    assert result.problems == []
    assert result.files == 1


def test_cr13_a_folder_that_cannot_be_opened_is_reported(tmp_path, monkeypatch):
    (tmp_path / "secret").mkdir()
    (tmp_path / "a.py").write_text("x = 1\n")
    real = os.scandir

    def scandir(path):
        if str(path).endswith("secret"):
            raise PermissionError(13, "Permission denied", str(path))
        return real(path)

    monkeypatch.setattr(os, "scandir", scandir)
    problem = only(scan(tmp_path).problems)
    assert problem.file == "secret"
    assert "Permission denied" in problem.reason


def test_cr14_stopping_a_scan_does_not_talk_about_answers(tmp_path, capsys, monkeypatch):
    (tmp_path / "a.py").write_text("x = 1\n")

    def interrupted(*_, **__):
        raise KeyboardInterrupt

    monkeypatch.setattr("errlineup.cli.analyse", interrupted)
    assert main(["scan", str(tmp_path)]) == 130
    assert "Answers" not in capsys.readouterr().err


def test_cr15_a_plain_exclude_name_matches_at_any_depth(tmp_path):
    for place in ("legacy", "app/legacy", "app/core"):
        (tmp_path / place).mkdir(parents=True)
        (tmp_path / place / "a.py").write_text("raise ValueError('x')\n")
    assert [s.file for s in analyse(tmp_path, exclude=["legacy/"]).result.sites] == ["app/core/a.py"]
    assert len(analyse(tmp_path, exclude=["app/legacy"]).result.sites) == 2


# Second round: exception classes, found by raising random and real ones


def text_of(tmp_path, source, error):
    """Like `message_of`, for `raise <error>` after some classes."""
    program = f"{source}\ndef f(n=5, s='text'):\n    raise {error}\n"
    predicted = sites_in(tmp_path, main=program)[-1].message
    space: dict = {}
    exec(program, space)  # noqa: S102
    with pytest.raises(Exception) as caught:
        space["f"]()
    return predicted, str(caught.value)


def test_cr17_several_arguments_are_all_shown(tmp_path):
    predicted, real = text_of(tmp_path, "", 'ValueError("bad port %s", n)')
    assert real == "('bad port %s', 5)"
    assert fits(predicted, real), predicted


CHOOSES = """
class E(Exception):
    def __init__(self, text=None):
        if text is None:
            super().__init__("nothing found")
        else:
            super().__init__(text)
"""
RETURNS_EARLY = """
class E(Exception):
    def __str__(self):
        if self.args:
            return "read the manual"
        return "something failed"
"""


@pytest.mark.parametrize(("source", "error", "text"), [
    (CHOOSES, "E()", "nothing found"), (RETURNS_EARLY, "E(1)", "read the manual")])
def test_cr18_an_if_inside_an_exception_class(tmp_path, source, error, text):
    predicted, real = text_of(tmp_path, source, error)
    assert real == text
    assert fits(predicted, real), predicted


def test_cr19_setting_args_sets_the_text(tmp_path):
    source = "class E(Exception):\n    def __init__(self, name):\n        self.args = (f'no {name} left',)"
    predicted, real = text_of(tmp_path, source, "E('tea')")
    assert predicted == real == "no tea left"


@pytest.mark.parametrize(("parents", "text"), [("Says, ValueError", "the mixin speaks"), ("ValueError, Says", "no tea")])
def test_cr20_parents_are_searched_in_pythons_order(tmp_path, parents, text):
    source = f"class Says:\n    def __str__(self):\n        return 'the mixin speaks'\nclass E({parents}): pass"
    predicted, real = text_of(tmp_path, source, "E('no tea')")
    assert predicted == real == text


def test_cr21_a_class_of_the_same_name_elsewhere_is_not_ours(tmp_path):
    ours = "class {}(Exception):\n    def __init__(self, *_):\n        super().__init__('from our project')\n"
    sites = sites_in(tmp_path, errors=ours.format("Timeout") + ours.format("TimeoutError"), main="""
        from requests import Timeout
        def a(): raise Timeout("no answer")
        def b(): raise TimeoutError("too slow")
    """)
    assert [s.statement for s in sites] == ["Timeout: no answer", "TimeoutError: too slow"]


def test_cr22_an_error_swallowed_through_its_parent_is_not_reported(tmp_path):
    assert sites_in(tmp_path, main="""
        class E(ValueError): pass
        def f():
            try:
                raise E("only used to get out of here")
            except ValueError:
                return None
    """) == []


def test_cr23_handing_on_all_arguments_does_not_hide_the_text(tmp_path):
    source = """class E(Exception):
    def __init__(self, *args, **kwargs):
        self.response = kwargs.pop("response", None)
        super().__init__(*args, **kwargs)"""
    predicted, real = text_of(tmp_path, source, "E('no host supplied', response=None)")
    assert predicted == real == "no host supplied"


def test_cr24_the_label_is_the_name_python_shows(tmp_path):
    sites = sites_in(tmp_path, errors="class SoldOut(Exception): pass\n", main="""
        from errors import SoldOut as Problem
        def a(): raise Problem("no tea")
        def b(): raise IOError("disk is full")
    """)
    assert [s.statement for s in sites] == ["SoldOut: no tea", "OSError: disk is full"]


def test_cr25_a_library_error_without_arguments_may_have_its_own_text(tmp_path):
    source = "from boto3 import NoCredentialsError\ndef f():\n    raise NoCredentialsError()\n"
    assert only(sites_in(tmp_path, main=source)).dynamic


THINGS = "apple book chair door egg flag glass hat ink jar kite lamp map nail oven pen quilt rope sock tent".split()


def test_cr26_a_card_is_not_close_because_it_mentions_an_error(tmp_path):
    checks = "".join(f"def a_{x}({x}):\n    if {x} > TOP: raise ValueError('pick another {x}')\n" for x in THINGS[:14])
    lookups = "".join(f"def b_{x}({x}):\n    try: return SHELF[{x}]\n    except KeyError: raise ValueError('nobody "
                      f"knows this {x}')\n" for x in THINGS[14:])
    lineups, _ = build(sites_in(tmp_path, main=checks + lookups))
    decoys = [s.card for x in lineups for s in x.suspects if s != x.site]
    assert 0.1 < sum("raised" in card for card in decoys) / len(decoys) < 0.5, "30% of the cards mention one"


def test_cr26_different_messages_get_different_suspects(tmp_path):
    source = "".join(f"def f_{x}({x}):\n    if {x} > TOP: raise ValueError('no. {n}')\n" for n, x in enumerate(THINGS))
    lineups, _ = build(sites_in(tmp_path, main=source))
    assert len({frozenset(s.card for s in x.suspects) for x in lineups}) > 0.8 * len(lineups)


def test_cr27_a_model_behind_an_openai_style_server_is_told_not_to_think():
    with FakeAI() as ai:
        OpenAIWitness("tiny", ai.url).pick(questions()[0])
        assert ai.requests[-1][2]["reasoning_effort"] == "none"


def test_cr27_a_model_that_takes_no_temperature_can_be_asked():
    with FakeAI(trouble="picky") as ai:
        assert OpenAIWitness("tiny", ai.url).pick(questions()[0]) == questions()[0].answer
