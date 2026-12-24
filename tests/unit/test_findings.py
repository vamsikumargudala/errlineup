import pytest
from helpers import sites_in

from errlineup.analysis import analyse
from errlineup.conditions import is_sensitive
from errlineup.findings import find
from errlineup.wording import names_the_cause, similarity, words

m = pytest.mark.milestone


def codes(tmp_path, body, args="value, mode, port, limit, token, seen, name"):
    lines = "\n".join("    " + line for line in body.strip("\n").splitlines())
    return [f.code for f in find(sites_in(tmp_path, main=f"def work({args}):\n{lines}\n"))]


# silent


@m("P2.6")
@pytest.mark.parametrize("body", ["raise ValueError", "raise ValueError()", 'raise ValueError("")', 'logger.error("")'])
def test_silent(tmp_path, body):
    assert codes(tmp_path, body) == ["silent"]


@pytest.mark.parametrize(("body", "detail"), [
    ("raise ValueError", "A reader only sees `ValueError`."), ('logger.error("")', "This log line has no text.")])
def test_silent_says_what_a_reader_sees(tmp_path, body, detail):
    finding, = find(sites_in(tmp_path, main=f"def f():\n    {body}\n"))
    assert finding.detail == detail


@m("P2.6")
@pytest.mark.parametrize("body", ["raise OutOfStock()", "raise ValueError(name)", 'raise ValueError("no stock")'])
def test_not_silent(tmp_path, body):
    assert codes(tmp_path, body) == []


# twin


@m("P2.6")
def test_twin_groups_every_place_that_shows_the_text(tmp_path):
    sites = sites_in(tmp_path, main="""
        def a(x):
            if x.ready:
                raise ValueError("invalid input")
        def b(y):
            if not y.owner:
                raise ValueError("invalid input")
        def c(z):
            if z.colour is None:
                raise ValueError("invalid input")
    """)
    finding, = find(sites)
    assert finding.code == "twin"
    assert finding.fails
    assert [s.function for s in finding.sites] == ["a", "b", "c"]
    assert finding.detail.startswith("3 different checks")


@m("P2.6")
@pytest.mark.parametrize(
    ("first", "second", "text", "why_fine"),
    [
        ("self.closed", "self.closed", "failed", "one check, repeated"),
        ("start_key == END", "start == END", "END cannot be a start node", "the text names the check"),
        ("a.ready", "b.owner", "failed for {name}", "a run-time value can tell them apart"),
        ("await_(getaddrinfo(host, port)) is None", "getaddrinfo(host, port) is None", "blocked", "copies of one check"),
    ],
)
def test_same_text_that_is_not_a_twin(tmp_path, first, second, text, why_fine):
    sites = sites_in(tmp_path, main=f"""
        def one(name):
            if {first}:
                raise ValueError(f"{text}")
        def two(name):
            if {second}:
                raise ValueError(f"{text}")
    """)
    assert [f.code for f in find(sites)] == [], why_fine


@m("P2.6")
@pytest.mark.parametrize(("text", "twin"), [("the port is wrong", False), ("this is wrong", True)])
def test_a_text_that_names_one_of_two_checks_is_not_a_twin(tmp_path, text, twin):
    body = f'if port:\n    raise ValueError("{text}")\nif mode:\n    raise ValueError("{text}")'
    assert codes(tmp_path, body) == (["twin"] if twin else [])


@m("P2.6")
@pytest.mark.parametrize(
    ("text", "fails"),
    [("invalid input", True), ("REQUEST_FAILED", True), ("something went wrong", True), ("bad config", True),
     ("the file is empty", False), ("call reset() first", False), ("too_large", False)],
)
def test_only_a_twin_that_leaves_open_what_is_wrong_fails_the_build(tmp_path, text, fails):
    body = f'if mode:\n    raise V("{text}")\nif port.ready:\n    raise V("{text}")'
    finding, = find(sites_in(tmp_path, main="def f(mode, port):\n" + "\n".join("    " + x for x in body.splitlines())))
    assert (finding.code, finding.fails) == ("twin", fails)
    assert ("Fine if" in finding.advice) is not fails


def test_a_twin_that_states_a_fact_can_still_be_judged(tmp_path):
    (tmp_path / "main.py").write_text("def f(a, b):\n" + "".join(
        f"    if {check}:\n        raise V('{text}')\n" for check, text in
        [("a.x", "not now"), ("b.y", "not now"), ("a.z", "bad config"), ("b.v", "bad config"), ("a.w", "")]))
    assert {s.message for s in analyse(tmp_path).twins} == {"bad config"}


@m("P2.6")
def test_same_text_with_another_type_is_not_a_twin(tmp_path):
    assert codes(tmp_path, 'if mode:\n    raise ValueError("bad")\nif port:\n    raise TypeError("bad")') == []


@m("P2.6")
def test_twin_identity_survives_line_moves(tmp_path):
    source = 'def a(x):\n    if x.r:\n        raise V("bad")\ndef b(y):\n    if y.o:\n        raise V("bad")\n'
    before, = find(sites_in(tmp_path, main=source))
    after, = find(sites_in(tmp_path, main="\n\n\n" + source))
    assert before.sites[0].line != after.sites[0].line
    assert before.fingerprint == after.fingerprint
    assert len(before.fingerprint) == 16


# withheld


@m("P2.6")
@pytest.mark.parametrize(
    "test",
    ["port > limit", "port < 1", "mode != 'w'", "mode not in MODES", "not isinstance(value, str)", "name in seen",
     "not 0 < port < 10", "len(value) != 3", "mode == 'w' and port > limit"],
)
def test_withheld(tmp_path, test):
    assert codes(tmp_path, f'if {test}:\n    raise ValueError("no good")') == ["withheld"]


@m("P2.6")
@pytest.mark.parametrize(
    ("test", "text"),
    [
        ("port > limit", "no good: {port}"),
        ("port > limit", "no good, limit is {limit}"),
        ("port.number > 9", "no good: {port}"),
        ("port > 65535", "the maximum is 65535"),
        ("mode == 'w'", "no good"),
        ("value is None", "no good"),
        ("not value", "no good"),
        ("value.closed", "no good"),
        ("mode in ('a', 'b')", "no good"),
        ("mode != None", "no good"),
        ("mode != True", "no good"),
        ("LIMIT > MODES.SIZE", "no good"),
        ("port > limit", "{name}"),
    ],
)
def test_nothing_withheld(tmp_path, test, text):
    assert codes(tmp_path, f'if {test}:\n    raise ValueError(f"{text}")') == []


@m("P2.6")
def test_showing_the_source_of_a_value_is_enough(tmp_path):
    body = "count = len(name)\nif count > limit:\n    raise ValueError(f\"{X} is too long\")"
    assert codes(tmp_path, body.replace("{X}", "{name}")) == []
    assert codes(tmp_path, body.replace("{X}", "{mode}")) == ["withheld"]


@m("P2.6")
def test_the_source_is_followed_through_several_steps(tmp_path):
    body = "m = mode.strip()\nm = ALIASES.get(m, m)\nif m not in MODES:\n    raise ValueError(f\"no mode {X}\")"
    assert codes(tmp_path, body.replace("{X}", "{mode}")) == []
    assert codes(tmp_path, body.replace("{X}", "{name}")) == ["withheld"]


@m("P2.6")
@pytest.mark.parametrize(
    ("test", "shown", "expected"),
    [("self.radius < 0", "radius", []), ("radius < 0", "self.radius", []), ("self.radius < 0", "width", ["withheld"]),
     ("a.ndim != 2", "a.shape", []), ("a.size < 2", "a.shape", []), ("a.ndim != 2", "b.shape", ["withheld"]),
     ("a.width != 2", "a.shape", ["withheld"]), ("self.radius < 0", "self", []), ("self.a.ndim != 2", "a.shape", [])],
)
def test_the_same_value_under_another_name(tmp_path, test, shown, expected):
    assert codes(tmp_path, f'if {test}:\n    raise ValueError(f"no good: {{{shown}}}")', "self, a, b, radius, width") == expected


@m("P2.6")
def test_withheld_names_the_value_and_is_only_advice(tmp_path):
    sites = sites_in(tmp_path, main='def f(mode):\n    if mode not in M:\n        raise ValueError("unsupported mode")\n')
    finding, = find(sites)
    assert "`mode`" in finding.advice
    assert not finding.fails


@m("P2.6")
def test_constants_are_not_suggested_because_readers_can_look_them_up(tmp_path):
    source = 'class A:\n    def f(self, port):\n        if port > self.MAX_PORT:\n            raise ValueError("no good")\n'
    finding, = find(sites_in(tmp_path, main=source))
    assert finding.advice == "Say what `port` was."


@m("P2.6")
@pytest.mark.parametrize(
    "name", ["token", "expected_token", "user.password", "apiKey", "api_key", "self._secrets", "request.headers.cookie",
             "privateKey", "cardNumber", "HMACDigest", "session_id"]
)
def test_sensitive_names(name):
    assert is_sensitive(name)


@m("P2.6")
@pytest.mark.parametrize("name", ["port", "spin", "author", "tokenizer_name", "key", "monkey", "keyboard", "pinned"])
def test_ordinary_names(name):
    assert not is_sensitive(name)


@m("P2.6")
def test_a_secret_is_never_suggested(tmp_path):
    assert codes(tmp_path, 'if token != expected_token:\n    raise PermissionError("no good")',
                 "token, expected_token") == []
    finding, = find(sites_in(tmp_path, main='def f(token, attempt):\n    if token != attempt:\n        raise V("no good")\n'))
    assert "`attempt`" in finding.advice
    assert "token" not in finding.advice


# wording


def test_words_split_identifiers_and_drop_endings():
    assert words("maxRetries_exceeded of <value>") == {"max", "retry", "exceed"}
    assert words("HTTPServer entries 404") == {"http", "server", "entry", "404"}
    assert words("closed") == words("closing") == words("close")
    assert words("the of is") == frozenset()


def test_words_ignore_single_letters_but_keep_digits():
    assert words("x = y2 a b") == {"2"}


def test_names_the_cause_needs_a_telling_word():
    assert names_the_cause("Function must be provided", "`func is None`")
    assert not names_the_cause("invalid value", "`value < 0`")
    assert not names_the_cause("invalid input", "`port > 9`")


def test_similarity_bounds():
    assert similarity("a_port", "a_port") == 1
    assert similarity("port", "host") == 0
    assert similarity("", "") == 1
    assert similarity("", "`x`") == 0
