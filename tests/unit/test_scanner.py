"""The scanner on small pieces of code."""

import pytest
from helpers import only, sites_in

m = pytest.mark.milestone


def raised(tmp_path, body, before="", kind="def", **files):
    """The single error in a function with this body."""
    lines = "\n".join("    " + line for line in body.strip("\n").splitlines())
    return only(sites_in(tmp_path, main=f"{before}\n{kind} work(port, name, items, e=None):\n{lines}\n", **files))


# Messages


@m("P2.1")
@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ('raise ValueError("bad port")', "ValueError: bad port"),
        ('raise ValueError(f"bad port {port}")', "ValueError: bad port <value>"),
        ('raise ValueError(f"bad port {port!r:>10} for {name}")', "ValueError: bad port <value> for <value>"),
        ('raise ValueError("bad port %s" % port)', "ValueError: bad port <value>"),
        ('raise ValueError("bad %s on %d, 100%%" % (name, port))', "ValueError: bad <value> on <value>, 100%"),
        ('raise ValueError("bad %(port)s" % {"port": port})', "ValueError: bad <value>"),
        ('raise ValueError("bad port {}".format(port))', "ValueError: bad port <value>"),
        ('raise ValueError("bad {p} {{ok}}".format(p=port))', "ValueError: bad <value> {ok}"),
        ('raise ValueError("bad port " + str(port) + "!")', "ValueError: bad port <value>!"),
        ('raise ValueError("one "\n  "two")', "ValueError: one two"),
        ('raise ValueError(""" many\n   lines """)', "ValueError: many lines"),
        ('msg = f"bad port {port}"\nraise ValueError(msg)', "ValueError: bad port <value>"),
        ('msg = "bad port"\nmsg += f" {port}"\nraise ValueError(msg)', "ValueError: bad port <value>"),
        ('raise ValueError(BAD)', "ValueError: bad thing"),
        ('raise ValueError(f"at most {LIMIT} items")', "ValueError: at most 10 items"),
        ('raise ValueError(_("bad port"))', "ValueError: bad port"),
        ('raise ValueError(", ".join(["a", "b"]) + " clash")', "ValueError: a, b clash"),
        ('raise ValueError(name or "no name given")', "ValueError: <value>"),
        ('raise module.CustomError("bad port")', "CustomError: bad port"),
        ('raise CustomError("bad port").with_traceback(None)', "CustomError: bad port"),
        ('raise HTTPException(status_code=404, detail="No such user")', "HTTPException: 404: No such user"),
        ('raise HTTPException(status.HTTP_409_CONFLICT, "Taken")', "HTTPException: 409: Taken"),
        ('raise HTTPException(HTTPStatus.GONE)', "HTTPException: 410"),
        ('raise PydanticError("bad_port", "port is out of range")', "PydanticError: port is out of range"),
        ('raise ValueError("at most %05.1f" % LIMIT)', "ValueError: at most <value>"),
        ('raise ValueError("at most " + str(LIMIT))', "ValueError: at most 10"),
        ('raise ValueError("it is " + repr(BAD))', "ValueError: it is <value>"),
        ('raise ValueError(f"it is {BAD!r}")', "ValueError: it is <value>"),
        ('raise ValueError(f"it is {BAD!s}")', "ValueError: it is bad thing"),
        ('raise ValueError(f"at most {LIMIT:05}")', "ValueError: at most <value>"),
        ('raise ValueError("at most {:>5}".format(LIMIT))', "ValueError: at most <value>"),
        ('raise ValueError("at most {}".format(LIMIT))', "ValueError: at most 10"),
        ('raise ValueError("value bad".strip(name))', "ValueError: <value>"),
        ('raise ValueError(HOST)', "ValueError: host <value> is down"),
        ('msg: str = "bad port"\nraise ValueError(msg)', "ValueError: bad port"),
        ('msg: str\nmsg = "bad port"\nraise ValueError(msg)', "ValueError: bad port"),
        ('raise HTTPException(HTTPStatus.NO_SUCH_THING)', "HTTPException: <value>"),
        ('raise ValueError(ngettext("one port", "many ports", port))', "ValueError: many ports"),
        ('raise ValueError("bad port".replace("port", name))', "ValueError: <value>"),
        ('raise ValueError(" bad {} ".format(port).strip())', "ValueError: bad <value>"),
        ('raise ValueError("bad {port}".format_map(name))', "ValueError: bad <value>"),
        ('raise ValueError("bad { brace".format(port))', "ValueError: bad { brace"),
        ('raise ValueError(f"no {[i for i in items]}")', "ValueError: no <value>"),
        ('raise ValueError(msg := "bad port")', "ValueError: bad port"),
        ('raise (ValueError if port else TypeError)("bad port")', "Error: bad port"),
        ('raise ValueError("a") if port else TypeError("b")', "Error: <value>"),
    ],
)
def test_message_forms(tmp_path, body, expected):
    before = 'BAD = "bad thing"\nLIMIT = 10\nHOST = f"host {find()} is down"\n'
    assert raised(tmp_path, body, before).statement == expected


@m("P2.1")
def test_a_message_that_depends_on_a_branch_is_not_guessed(tmp_path):
    site = raised(tmp_path, """
if port:
    msg = "first"
else:
    msg = "second"
raise ValueError(msg)
""")
    assert site.dynamic
    assert not site.silent


@m("P2.1")
def test_a_branch_that_leaves_does_not_blur_the_message(tmp_path):
    site = raised(tmp_path, """
msg = "bad port"
if port:
    msg = "unused"
    return 1
raise ValueError(msg)
""")
    assert site.statement == "ValueError: bad port"


@m("P2.1")
def test_a_message_changed_in_a_loop_is_not_guessed(tmp_path):
    site = raised(tmp_path, """
msg = "start"
for item in items:
    msg = item
raise ValueError(msg)
""")
    assert site.dynamic


@m("P2.1")
@pytest.mark.parametrize("change", ["msg = [name][0]", "msg *= 2", "msg -= name", "msg: str = name", "msg, x = name, 1", "msg += name", "del msg\nmsg = go()",
                                    "import msg", "for msg in items:\n    pass"])
def test_a_message_that_changes_later_is_not_the_old_one(tmp_path, change):
    site = raised(tmp_path, f'msg = "old"\n{change}\nraise ValueError(msg)')
    assert site.statement != "ValueError: old"


@m("P2.1")
def test_a_parameter_hides_a_module_constant_of_the_same_name(tmp_path):
    assert raised(tmp_path, "raise ValueError(name)", 'name = "constant"').dynamic


@m("P2.1")
def test_a_constant_assigned_twice_or_changed_with_global_is_not_trusted(tmp_path):
    before = 'A = "one"\nA = "two"\nB = "b"\ndef change():\n    global B\n    B = "c"\n'
    sites = sites_in(tmp_path, main=before + "def f():\n    raise ValueError(A)\ndef g():\n    raise ValueError(B)\n")
    assert all(s.dynamic for s in sites)


# Exception classes


@m("P2.2")
@pytest.mark.parametrize(
    ("source", "call", "expected"),
    [
        ('class E(Exception):\n def __init__(self, sku):\n  super().__init__(f"no {sku} left")',
         "E(name)", "E: no <value> left"),
        ('class E(Exception):\n def __init__(self, text, code=1):\n  super().__init__(text)',
         'E("disk is full")', "E: disk is full"),
        ('class E(Exception):\n def __init__(self, text="nothing left"):\n  super().__init__(text)',
         "E()", "E: nothing left"),
        ('class E(Exception):\n def __init__(self, sku):\n  msg = "no " + sku\n  Exception.__init__(self, msg)',
         "E(name)", "E: no <value>"),
        ('class E(Exception):\n def __init__(self, sku):\n  self.sku = sku\n def __str__(self):\n'
         '  return f"no {self.sku} left"', 'E("tea")', "E: no tea left"),
        ('class E(APIException):\n default_detail = "try later"', "E()", "E: try later"),
        ('class B(Exception):\n def __init__(self, text):\n  super().__init__("shop: " + text)\nclass E(B):\n pass',
         'E("closed")', "E: shop: closed"),
        ('class B(Exception):\n def __init__(self, *, detail):\n  super().__init__(detail)\nclass E(B):\n'
         ' def __init__(self, n):\n  super().__init__(detail=f"row {n} is bad")', "E(port)", "E: row <value> is bad"),
        ('class B(Exception):\n fmt = "unspecified"\n def __init__(self, **kw):\n'
         '  super().__init__(self.fmt.format(**kw))\nclass E(B):\n fmt = "no region {name}"',
         "E(name=name)", "E: no region <value>"),
        ('class E(Exception):\n def __init__(self, *, sku="tea"):\n  super().__init__(f"no {sku}")', "E()", "E: no tea"),
        ('class E(Exception):\n def __init__(self, a, b):\n  super().__init__(b)', "E(*items)", "E: <value>"),
        ("class E(Exception):\n def __init__(self):\n  super().__init__()", "E()", "E"),
        ("class E(Exception):\n def __str__(self):\n  self.show()", "E()", "E: <value>"),
        ("class E(Exception):\n pass", "E()", "E"),
    ],
)
def test_messages_set_inside_exception_classes(tmp_path, source, call, expected):
    before = "from .errors import E"
    assert raised(tmp_path, f"raise {call}", before, errors=source).statement == expected


@m("P2.2")
def test_text_set_under_a_condition_in_the_class_is_not_guessed(tmp_path):
    source = """
class E(Exception):
    def __init__(self, status, detail=None):
        if detail is None:
            detail = lookup(status)
        self.detail = detail
    def __str__(self):
        return f"{self.detail}"
"""
    assert raised(tmp_path, "raise E(404)", source).message == "<value>"


@m("P2.2")
def test_two_classes_with_one_name_are_not_mixed_up(tmp_path):
    one = 'class E(Exception):\n    def __init__(self):\n        super().__init__("one")\n'
    two = one.replace('"one"', '"two"')
    sites = sites_in(tmp_path, a=one + "def f():\n    raise E()\n", b=two, c="def g():\n    raise E()\n")
    assert [s.statement for s in sites] == ["E: one", "E: <value>"]


@m("P2.2")
def test_classes_that_inherit_from_each_other_are_survived(tmp_path):
    source = "class A(B):\n    pass\nclass B(A):\n    pass\ndef f():\n    raise A()\n"
    assert only(sites_in(tmp_path, main=source)).statement == "A: <value>"


@m("P2.1")
def test_a_very_long_message_is_cut(tmp_path):
    site = raised(tmp_path, f'raise ValueError("{"word " * 200}")')
    assert len(site.message) <= 400
    assert site.message.endswith("word…")
    assert raised(tmp_path, f'raise ValueError("{"x" * 400}")').message == "x" * 400


# Conditions


@m("P2.3")
@pytest.mark.parametrize(
    ("body", "when"),
    [
        ('if port > 65535:\n raise V("m")', "`port > 65535`"),
        ('if port:\n pass\nelse:\n raise V("m")', "`not port`"),
        ('if not port:\n raise V("m")', "`not port`"),
        ('if not port:\n pass\nelse:\n raise V("m")', "`port`"),
        ('if port is None:\n pass\nelif port < 1:\n raise V("m")', "`port is not None` and `port < 1`"),
        ('if name == "a":\n return 1\nif name == "b":\n return 2\nraise V("m")', "`name != 'a'` and `name != 'b'`"),
        ('if name == "a":\n return 1\nelif name == "b":\n return 2\nraise V("m")',
         "`name != 'a'` and `name != 'b'`"),
        ('if port is None:\n return\nif port < 1:\n raise V("m")', "`port < 1`"),
        ('if port:\n if port > 9:\n  raise V("m")', "`port` and `port > 9`"),
        ('while port:\n raise V("m")', "`port`"),
        ('try:\n open(name)\nexcept OSError:\n raise V("m")', "`open(name)` raised `OSError`"),
        ('try:\n x = items[port]\nexcept (KeyError, IndexError):\n raise V("m")',
         "`items[port]` raised `KeyError` or `IndexError`"),
        ('try:\n return items[port]\nexcept KeyError:\n pass\nraise V("m")', "`items[port]` raised `KeyError`"),
        ('for i in items:\n if i:\n  return i\nraise V("m")', "the loop over `items` ended without a result"),
        ('for i in items:\n if i:\n  break\nelse:\n raise V("m")', "the loop over `items` ended without a result"),
        ('for i in items:\n raise V("m")', "looping over `items`"),
        ('match name:\n case "a":\n  return 1\n case _:\n  raise V("m")', "`name` matches none of the known cases"),
        ('match name:\n case "a":\n  return 1\nraise V("m")', "`name` matches none of the known cases"),
        ('match name:\n case ["go", x] if x:\n  raise V("m")', "`name` matches `['go', x]` and `x`"),
        ('assert port > 0, "m"', "`port <= 0`"),
        ('with open(name) as f:\n if not f:\n  return\n raise V("m")', "`f`"),
        ('try:\n with open(name) as f:\n  go(f)\nexcept OSError:\n raise V("m")', "`open(name)` raised `OSError`"),
        ('try:\n if port:\n  go()\nexcept OSError:\n raise V("m")', "`OSError` was raised"),
        ('try:\n await go(port)\nexcept:\n raise V("m")', "`go(port)` raised an error"),
        ('try:\n go()\nexcept OSError:\n return\nelse:\n if port:\n  raise V("m")', "`port`"),
        ('match name:\n case {"a": 1, **rest}:\n  raise V("m")', "`name` matches `{'a': 1, **rest}`"),
        ('while True:\n if port:\n  raise V("m")', "`port`"),
        ('for i in items:\n for j in i:\n  pass\n else:\n  break\nraise V("m")', None),
        ('if port:\n return 1\nelse:\n return 2\nraise V("m")', None),
        ('while True:\n go()\nraise V("m")', None),
        ('try:\n return 1\nfinally:\n return 2\nraise V("m")', None),
        ('try:\n return 1\nexcept OSError:\n return 2\nraise V("m")', None),
        ('match name:\n case "a":\n  return 1\n case "b":\n  go()\nraise V("m")', None),
        ('if port:\n for i in items:\n  if i:\n   break\n else:\n  go()\nraise V("m")', None),
        ('if port:\n try:\n  go()\n finally:\n  go()\nraise V("m")', None),
        ('for i in items:\n def inner():\n  return 1\nraise V("m")', None),
    ],
)
def test_conditions(tmp_path, body, when):
    site = raised(tmp_path, body, kind="async def" if "await" in body else "def")
    assert site.card == (f"In `work`, when {when}" if when else "In `work`, with no condition")


@m("P2.3")
@pytest.mark.parametrize(
    ("body", "trigger"),
    [
        ('if port:\n if port > 9:\n  raise V("m")', "`port > 9`"),
        ('if name == "a":\n return 1\nif name == "b":\n return 2\nraise V("m")', "`name != 'a'` and `name != 'b'`"),
        ('if port:\n if name:\n  return\n raise V("m")', "`not name`"),
        ('if port:\n for i in items:\n  raise V("m")', "`port`"),
        ('for i in items:\n raise V("m")', "looping over `items`"),
        ('for i in items:\n if i:\n  continue\n raise V("m")', "`not i`"),
        ('raise V("m")', ""),
    ],
)
def test_the_trigger_is_the_nearest_reason(tmp_path, body, trigger):
    assert raised(tmp_path, body).trigger == trigger


@m("P2.3")
def test_no_condition_and_module_level(tmp_path):
    assert raised(tmp_path, 'raise V("m")').card == "In `work`, with no condition"
    site = only(sites_in(tmp_path, main='import sys\nif sys.version_info < (3, 9):\n    raise V("too old")\n'))
    assert site.card == "While the module is loading, when `sys.version_info < (3, 9)`"
    assert site.tested == ()  # a module, not a value of ours


@m("P2.3")
def test_nested_functions_start_with_a_clean_slate(tmp_path):
    site = raised(tmp_path, 'if port:\n def inner():\n  raise V("m")\n return inner')
    assert site.card == "In `work.inner`, with no condition"


@m("P2.3")
def test_methods_are_named_after_their_class(tmp_path):
    site = only(sites_in(tmp_path, main='class A:\n    async def go(self):\n        raise V("m")\n'))
    assert site.function == "A.go"


@m("P2.3")
def test_long_conditions_are_shortened(tmp_path):
    site = raised(tmp_path, f'if name in {[f"option{i}" for i in range(80)]}:\n raise V("m")')
    assert len(site.trigger) < 130
    assert "…" in site.trigger


# What is skipped


@m("P2.4")
@pytest.mark.parametrize(
    "body",
    [
        "try:\n go()\nexcept OSError:\n raise",
        "try:\n go()\nexcept OSError as e:\n raise e",
        "raise NotImplementedError",
        'raise NotImplementedError("write this")',
        "raise StopIteration",
        "raise SystemExit(1)",
        "raise typer.Exit(code=1)",
        "raise EOFError",
        'raise ValueError("bad")  # errlineup: ignore',
        'raise ValueError(\n "bad"  # errlineup: ignore\n)',
        'try:\n raise ValueError("inner")\nexcept ValueError:\n return None',
        'try:\n raise KeyError("inner")\nexcept LookupError:\n return None',
        'try:\n raise ValueError("inner")\nexcept Exception:\n return None',
        'try:\n raise OutOfStock("inner")\nexcept OutOfStock:\n return None',
        'try:\n raise ValueError("inner")\nexcept ValueError as e:\n port = name\n return None',
        'try:\n raise OutOfStock("inner")\nexcept:\n return None',
        "assert port",
    ],
)
def test_errors_nobody_reads_are_skipped(tmp_path, body):
    assert sites_in(tmp_path, main="def work(port):\n" + "\n".join("    " + x for x in body.splitlines())) == []


@m("P2.4")
@pytest.mark.parametrize(
    "handler",
    ["except KeyError:\n  return None", "except ValueError:\n  raise", "except ValueError as e:\n  show(e)",
     'except ValueError:\n  log.exception("x")'],
)
def test_an_error_that_escapes_its_try_is_kept(tmp_path, handler):
    body = f'try:\n raise ValueError("inner")\n{handler}'
    assert "ValueError: inner" in [
        s.statement for s in sites_in(tmp_path, main="def f():\n" + "\n".join("    " + x for x in body.splitlines()))
    ]


@m("P2.4")
def test_system_exit_with_a_message_is_read_by_people(tmp_path):
    assert raised(tmp_path, 'raise SystemExit("usage: work PORT")').statement == "SystemExit: usage: work PORT"


@m("P2.4")
def test_bare_builtins_in_protocol_methods_are_skipped_but_not_in_init(tmp_path):
    source = "class A:\n    def __getitem__(self, i):\n        raise IndexError\n    def __init__(self):\n        raise IndexError\n"
    assert only(sites_in(tmp_path, main=source)).function == "A.__init__"


@m("P2.4")
def test_a_helper_that_builds_the_error_is_not_called_silent(tmp_path):
    for call in ("self.make_error()", 'self.make_error("bad_id")'):
        site = raised(tmp_path, f"raise {call}")
        assert site.dynamic
        assert not site.silent


@m("P2.4")
def test_tests_and_environments_are_skipped_unless_asked_for(tmp_path):
    bad = 'raise ValueError("x")\n'
    (tmp_path / "env").mkdir()
    (tmp_path / "env" / "pyvenv.cfg").write_text("")
    files = {"app": bad, "tests__a": bad, "test_b": bad, "c_test": bad, "conftest": bad, "env__d": bad,
             "pkg__build__e": bad, "build__f": bad, "node_modules__g": bad}
    assert [s.file for s in sites_in(tmp_path, **files)] == ["app.py", "pkg/build/e.py"]
    from errlineup.scanner import scan
    assert len(scan(tmp_path / "test_b.py").sites) == 1
    assert [s.file for s in scan(tmp_path, exclude=["pkg/"]).sites] == ["app.py"]
    assert [s.file for s in scan(tmp_path, exclude=["*/e.py"]).sites] == ["app.py"]


# Logs


@m("P2.5")
@pytest.mark.parametrize(
    ("call", "expected"),
    [
        ('logger.error("disk full")', "ERROR disk full"),
        ('self.log.critical("lost %s after %d tries", name, port)', "CRITICAL lost <value> after <value> tries"),
        ('logging.error(f"lost {name}")', "ERROR lost <value>"),
        ('_LOGGER.error("lost", extra={"name": name})', "ERROR lost"),
        ('logger.error("lost", exc_info=False)', "ERROR lost"),
        ('logger.error("100%% sure")', "ERROR 100%% sure"),
        ('logger.error("100%% of %s", name)', "ERROR 100% of <value>"),
        ('logger.error("%s and %s", name)', "ERROR <value> and <value>"),
        ('logger.error("%s of %s", name, "main")', "ERROR <value> of main"),
        ('logger.error()', "ERROR"),
    ],
)
def test_log_calls(tmp_path, call, expected):
    assert raised(tmp_path, call).statement == expected


@m("P2.5")
@pytest.mark.parametrize(
    "call",
    ['logger.exception("boom")', 'logger.error("boom", exc_info=True)', 'logger.error("boom", exc_info=e)',
     'logger.info("fine")', 'parser.error("usage")', 'print("boom")'],
)
def test_logs_with_a_traceback_and_other_calls_are_skipped(tmp_path, call):
    assert sites_in(tmp_path, main=f"def f(e):\n    {call}\n") == []


@m("P2.5")
def test_logs_can_be_turned_off(tmp_path):
    from errlineup.scanner import scan
    (tmp_path / "a.py").write_text('logger.error("x")\n')
    assert scan(tmp_path, logs=False).sites == []


# Gaps that mutation testing found: each of these could break without any other test noticing


@m("P2.1")
@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ('msg = "one"\nif port:\n    msg = "two"\nraise ValueError(msg)', "ValueError: <value>"),
        ('if port:\n    msg = "same"\nelse:\n    msg = "same"\nraise ValueError(msg)', "ValueError: same"),
        ('if port:\n    msg = "one"\nelse:\n    return\nraise ValueError(msg)', "ValueError: one"),
        ('match port:\n    case 1:\n        msg = "one"\n    case _:\n        return\nraise ValueError(msg)',
         "ValueError: one"),
        ('msg = "no file"\nif port:\n    msg += f" at {port}"\nraise ValueError(msg)', "ValueError: no file <value>"),
        ('msg = "no file"\nif port:\n    msg += "s"\nraise ValueError(msg)', "ValueError: <value>"),
        ('msg = "no file"\nif port:\n    msg += " here"\nelif name:\n    msg += " there"\nraise ValueError(msg)',
         "ValueError: no file <value>"),
        ('msg = "bad: "\nmsg += name\nraise ValueError(msg)', "ValueError: bad: <value>"),
        ('tries = 1\ntries += 1\nraise ValueError(f"gave up after {tries}")', "ValueError: gave up after <value>"),
        ('msg = "no "\nmsg *= 2\nraise ValueError(msg)', "ValueError: <value>"),
        ('raise ValueError("unknown: " + ", ".join(items))', "ValueError: unknown: <value>"),
        ('raise ValueError("{} of {}".format("one", "two"))', "ValueError: one of two"),
        ('raise ValueError("{0} and {1}".format("one"))', "ValueError: one and <value>"),
        ('raise ValueError("at most %5d and %-3s." % (7, "a"))', "ValueError: at most <value> and <value>."),
        ('raise ValueError("0" or "none")', "ValueError: 0"),
        (f'raise ValueError(0x{"f" * 5000})', "ValueError: <value>"),
        ('raise ValueError("%s, %s, %s" % ("a", *items, "b"))', "ValueError: a, <value>, <value>"),
        ('raise ValueError("{}, {}, {}".format("a", *items, "b"))', "ValueError: a, <value>, <value>"),
        ('raise ValueError(None or "none")', "ValueError: none"),
        ('raise ValueError(f"no {port} " .strip())', "ValueError: no <value>"),
    ],
)
def test_more_message_forms(tmp_path, body, expected):
    assert raised(tmp_path, body).statement == expected


@m("P2.3")
@pytest.mark.parametrize(
    ("body", "when"),
    [
        ("if port:\n    while name:\n        port()\nelse:\n    return\nraise ValueError('x')", ["`port`", "`not name`"]),
        ("if port:\n    while True:\n        port()\nraise ValueError('x')", ["`not port`"]),
        ("if port:\n    while True:\n        break\nraise ValueError('x')", []),
        ("match port:\n    case 1:\n        pass\n    case _:\n        pass\nraise ValueError('x')", []),
        ("match port:\n    case 1:\n        return\nraise ValueError('x')", ["`port` matches none of the known cases"]),
        ("if port:\n    while True:\n        for i in items:\n            break\nraise ValueError('x')", ["`not port`"]),
        ("if port:\n    while True:\n        for i in items:\n            pass\n        break\nraise ValueError('x')", []),
        ("if port:\n    while True:\n        def stop():\n            pass\n        break\nraise ValueError('x')", []),
        ("if port:\n    while True:\n        for i in items:\n            pass\n        else:\n            break\n"
         "raise ValueError('x')", []),
        ("if port > 1:\n if port > 2:\n  if port > 3:\n   if port > 4:\n    if port > 5:\n     raise ValueError('x')",
         ["`port > 2`", "`port > 3`", "`port > 4`", "`port > 5`"]),
    ],
)
def test_what_holds_after_loops_and_matches(tmp_path, body, when):
    assert list(raised(tmp_path, body).conditions) == when


@m("P2.6")
def test_variables_of_a_comprehension_are_not_the_readers_business(tmp_path):
    site = raised(tmp_path, 'raise ValueError(f"bad: {[i.name for i in items]}")')
    assert site.mentioned == ("items",)
