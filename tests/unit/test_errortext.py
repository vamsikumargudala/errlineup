"""What text an exception shows. Every example is also raised for real, so an expectation can't be wrong."""

import textwrap

import pytest
from helpers import fits, only, sites_in

from errlineup.scanner import scan

m = pytest.mark.milestone

PLAIN = "class E(Exception): pass"


def shown(tmp_path, source, error, **values):
    """The predicted text for `raise <error>`, after checking it against Python."""
    program = f"{textwrap.dedent(source)}\ndef work(n, s, items, info):\n    raise {error}\n"
    site = sites_in(tmp_path, main=program)[-1]
    space = {}
    exec(program, space)  # noqa: S102
    with pytest.raises(BaseException) as caught:
        space["work"](**{"n": 5, "s": "some text", "items": ("x", 2), "info": {}} | values)
    assert caught.traceback[-1].name == "work", caught.value
    assert fits(site.message, str(caught.value)), f"predicted {site.message!r}, Python shows {str(caught.value)!r}"
    assert site.label == type(caught.value).__name__
    return site.message


# Arguments


@m("P2.1")
@pytest.mark.parametrize(
    ("error", "expected"),
    [
        ('ValueError("bad port %s", n)', "('bad port %s', <value>)"),
        ('ValueError("one", 2, None)', "('one', 2, None)"),
        ('ValueError("it\'s", s)', "(\"it's\", <value>)"),
        ("ValueError(404)", "404"),
        ("ValueError(None)", "None"),
        ("ValueError()", None),
        ("ValueError", None),
        ("ValueError(*items)", "<value>"),
        ('ValueError("first", *items)', "<value>"),
        ('OSError("disk is full")', "disk is full"),
        ('OSError(28, "No space left")', "[Errno 28] No space left"),
        ('OSError(n, "No such file", s)', "[Errno <value>] No such file <value>"),
        ('OSError(n, "No such file", str(s))', "[Errno <value>] No such file: '<value>'"),
        ('OSError(28, "No space left", None)', "[Errno 28] No space left"),
        ('OSError(18, "Cannot move", "a", None, "b")', "[Errno 18] Cannot move: 'a' -> 'b'"),
        ('OSError(1, 2, 3, 4, 5, 6)', "(1, 2, 3, 4, 5, 6)"),
        ('IOError("disk is full")', "disk is full"),
        ('UnicodeDecodeError("utf-8", b"x", 0, 1, "invalid start byte")', "<value>: invalid start byte"),
        ('ExceptionGroup("two jobs failed", [KeyError(n)])', "two jobs failed <value>"),
        ('SyntaxError("bad name", ("a.py", 3, 1, "x"))', "bad name <value>"),
        ('E("E7", "disk is full")', "('E7', 'disk is full')"),
        ('E(f"no {s}", n)', "('no <value>', <value>)"),
    ],
)
def test_arguments(tmp_path, error, expected):
    assert shown(tmp_path, PLAIN, error) == expected


# Classes that decide the text themselves


DEFAULT = """
class E(Exception):
    def __init__(self, text=None):
        if text is None:
            text = "nothing found"
        super().__init__(text)
"""
EITHER_WAY = """
class E(Exception):
    def __init__(self, text=None):
        if text is None:
            super().__init__("nothing found")
        else:
            super().__init__(text)
"""
LEAVES_EARLY = """
class E(Exception):
    def __init__(self, text=None):
        if not text:
            super().__init__("nothing found")
            return
        super().__init__(text)
"""
HINT = """
class E(Exception):
    def __init__(self, text, hint=None):
        self.text = text
        self.hint = hint
    def __str__(self):
        if self.hint:
            return f"{self.text} (try {self.hint})"
        return self.text
"""
OTHER_TEXT = """
class E(Exception):
    def __init__(self, text, hint=None):
        self.hint = hint
        super().__init__(text)
    def __str__(self):
        if self.hint:
            return "read the manual"
        return super().__str__()
"""
IN_A_LOOP = """
class E(Exception):
    def __str__(self):
        for name in self.args:
            return f"no {name}"
        return "nothing"
"""
SETS_ARGS = """
class E(Exception):
    def __init__(self, name):
        self.args = (f"no {name} left",)
"""
KEEPS_ARGS = """
class E(Exception):
    def __init__(self, *args):
        self.args = args
"""
BUILDS_UP = """
class E(Exception):
    def __init__(self, name, *more):
        text = "no "
        text += name
        self.name, self.text = name, text + " left"
    def __str__(self):
        return self.text
"""
PASSES_ON = """
class Base(Exception):
    def __init__(self, text, *args, code=1, **more):
        super().__init__(f"E{code}: {text}", *args)
class E(Base):
    def __init__(self, *args, **more):
        super().__init__(*args, **more)
"""
FIRST_ARG = """
class E(Exception):
    def __str__(self):
        return "failed: " + self.args[0]
"""
ADDS_TO_PARENT = """
class Base(Exception):
    def __str__(self):
        return f"[{super().__str__()}]"
class E(Base):
    def __str__(self):
        return super().__str__() + " again"
"""
CHANGED_LATER = """
class E(Exception):
    text = "from the class"
    kind = "thing"
    def __init__(self):
        self.look_up()
    def look_up(self):
        self.text = "from a method"
    def __str__(self):
        return f"{self.kind}: {self.text}"
"""
GIVEN_AWAY = """
def fill(error):
    error.text = "from a function"
class E(Exception):
    text = "from the class"
    def __init__(self):
        fill(self)
    def __str__(self):
        return self.text
"""
IN_PASSING = """
class E(Exception):
    def __init__(self, text):
        if (text := text.upper()):
            pass
        super().__init__(text)
"""
DATACLASS = """
from dataclasses import dataclass, field
@dataclass
class E(Exception):
    name: str
    text: str = "nothing left"
    places: list = field(default_factory=list)
    def __str__(self):
        return f"{self.name}: {self.text}"
@dataclass(frozen=False)
class Plain(Exception):
    text: str = "nothing left"
@dataclass
class More(E):
    code: int = 7
"""
RETURNS_IT = """
class E(Exception):
    def __init__(self, name):
        return super().__init__(f"no {name}")
"""
PROPERTY = """
class E(Exception):
    def __init__(self, text):
        self.text = text
    @property
    def text(self):
        return self._text.upper()
    @text.setter
    def text(self, value):
        self._text = value
    def __str__(self):
        return self.text
"""
OTHER_NAME = """
class E(Exception):
    def __repr__(self):
        return "shown by repr"
    __str__ = __repr__
"""
DEFAULTS = """
MISSING = "nothing found"
class E(Exception):
    def __init__(self, text=MISSING, /, *, code=1):
        super().__init__(text)
"""
COUNTS_ARGS = """
class E(Exception):
    def __str__(self):
        if not self.args:
            return "nothing given"
        return f"given {self.args}"
"""
FILLS_IN = """
class E(Exception):
    def __str__(self):
        return "no %s named %s" % self.args
"""
ANOTHER_OBJECT = """
class Part:
    pass
class E(Exception):
    def __init__(self, text):
        self.part = Part()
        self.part.__init__()
        super().__init__(text)
"""
OLD_STYLE = """
class E(Exception):
    text = "no tea"
    def __init__(self):
        super(E, self).__init__(self.text)
"""
IN_AN_EXPRESSION = """
class E(Exception):
    def __init__(self, text):
        super().__init__(text) if text else super().__init__("nothing")
"""
EITHER_RETURNS = """
class E(Exception):
    def __str__(self):
        if self.args[0]:
            return "read the manual"
        else:
            return "read the manual twice"
"""
TWO_CONDITIONS = """
class E(Exception):
    def __init__(self, text, code=None, port=None):
        if code is not None and port is not None:
            text += f" ({code} on {port})"
        elif code or port:
            text += " (code or port)"
        super().__init__(text)
"""
UNPACKS = """
class E(Exception):
    text = "from the class"
    def __init__(self, pair):
        self.text, self.code = pair
    def __str__(self):
        return self.text
"""
OTHER_KEYWORDS = """
class Base(Exception):
    def __init__(self, text="nothing", **more):
        super().__init__(text)
class E(Base):
    def __init__(self, text, **info):
        super().__init__(**{"text": text.upper()})
class Named(Base):
    def __init__(self, text, **info):
        more = {"text": text.upper()}
        super().__init__(**more)
"""
KEYWORD_ONLY = """
class E(Exception):
    def __init__(self, *args, code=1):
        super().__init__(f"E{code}")
"""
ADDS_A_HINT = """
class E(Exception):
    def __init__(self, text, hint):
        if hint:
            super().__init__(f"{text} ({hint})")
        else:
            super().__init__(text)
"""
CANNOT_BE_MADE = """
class E(Exception):
    def __init__(self, text):
        self.ready = True
        if text:
            raise E("")
        raise TypeError("no text")
"""


@m("P2.2")
@pytest.mark.parametrize(
    ("source", "error", "expected"),
    [
        (DEFAULT, "E()", "nothing found"),
        (DEFAULT, 'E("no port")', "no port"),
        (DEFAULT, "E(s)", "<value>"),
        (EITHER_WAY, "E()", "nothing found"),
        (EITHER_WAY, 'E("no port")', "no port"),
        (EITHER_WAY, "E(s)", "<value>"),
        (LEAVES_EARLY, "E()", "nothing found"),
        (LEAVES_EARLY, 'E("no port")', "no port"),
        (HINT, 'E("no port")', "no port"),
        (HINT, 'E("no port", "80")', "no port (try 80)"),
        (HINT, 'E("no port", s)', "no port <value>"),
        (HINT, 'E(f"no {s}", s or n)', "no <value>"),
        (OTHER_TEXT, 'E("no port")', "no port"),
        (OTHER_TEXT, 'E("no port", s)', "<value>"),
        (IN_A_LOOP, 'E("port")', "<value>"),
        (SETS_ARGS, 'E("tea")', "no tea left"),
        (KEEPS_ARGS, 'E("no", "tea")', "('no', 'tea')"),
        (BUILDS_UP, 'E("tea")', "no tea left"),
        (PASSES_ON, 'E("no tea")', "E1: no tea"),
        (PASSES_ON, 'E("no tea", code=7)', "E7: no tea"),
        (PASSES_ON, 'E("no tea", "left")', "('E1: no tea', 'left')"),
        (PASSES_ON, "E(*items)", "<value>"),
        (PASSES_ON, 'E("no tea", **info)', "E<value>: no tea"),
        (FIRST_ARG, 'E("no tea")', "failed: no tea"),
        (ADDS_TO_PARENT, 'E("no tea")', "[no tea] again"),
        (CHANGED_LATER, "E()", "thing: <value>"),
        (GIVEN_AWAY, "E()", "<value>"),
        (IN_PASSING, 'E("tea")', "<value>"),
        (DATACLASS, 'E("tea")', "tea: nothing left"),
        (DATACLASS, 'E("tea", "sold out")', "tea: sold out"),
        (DATACLASS, 'E("tea", text=s)', "tea: <value>"),
        (DATACLASS, 'E(name="tea")', "tea: nothing left"),
        (DATACLASS, "Plain()", None),
        (DATACLASS, 'Plain("sold out")', "sold out"),
        (DATACLASS, 'More("tea", "sold out", [], 8)', "<value>: <value>"),
        (RETURNS_IT, 'E("tea")', "no tea"),
        (PROPERTY, 'E("tea")', "<value>"),
        (OTHER_NAME, 'E("tea")', "shown by repr"),
        (DEFAULTS, "E()", "nothing found"),
        (COUNTS_ARGS, "E()", "nothing given"),
        (COUNTS_ARGS, 'E("tea")', "given ('tea',)"),
        (COUNTS_ARGS, 'E("tea", n)', "given ('tea', <value>)"),
        (COUNTS_ARGS, "E(*items)", "<value>"),
        (FILLS_IN, 'E("tea", "chai")', "no tea named chai"),
        (FILLS_IN, 'E("tea", n)', "no tea named <value>"),
        (ANOTHER_OBJECT, 'E("no tea")', "no tea"),
        (OLD_STYLE, "E()", "no tea"),
        (IN_AN_EXPRESSION, 'E("no tea")', "<value>"),
        (EITHER_RETURNS, "E(n)", "read the manual <value>"),
        (TWO_CONDITIONS, 'E("no tea")', "no tea"),
        (TWO_CONDITIONS, 'E("no tea", 7)', "no tea (code or port)"),
        (TWO_CONDITIONS, 'E("no tea", 7, 80)', "no tea (7 on 80)"),
        (TWO_CONDITIONS, 'E("no tea", None, n)', "no tea <value>"),
        (TWO_CONDITIONS, 'E("no tea", n, 80)', "<value>"),
        (UNPACKS, 'E(("tea", 1))', "<value>"),
        (OTHER_KEYWORDS, 'E("no tea")', "<value>"),
        (OTHER_KEYWORDS, 'Named("no tea")', "<value>"),
        (KEYWORD_ONLY, "E(*items)", "E1"),
        (ADDS_A_HINT, 'E("no tea", s)', "no tea <value>"),
    ],
)
def test_classes(tmp_path, source, error, expected):
    assert shown(tmp_path, source, error) == expected


@m("P2.2")
def test_a_class_that_cannot_be_made_is_survived(tmp_path):
    assert sites_in(tmp_path, main=CANNOT_BE_MADE + 'def work():\n    raise E("x")\n')[-1].label == "E"


@m("P2.2")
@pytest.mark.parametrize(("encoding", "newline"), [("latin-1", "\r\n"), ("utf-8", "\r"), ("utf-8-sig", "\n")])
def test_classes_in_files_with_other_encodings_and_line_ends(tmp_path, encoding, newline):
    source = f"""# -*- coding: {encoding.removesuffix("-sig")} -*-
class Outer:
\tclass E(Exception):
\t\tdef __init__(self, n):
\t\t\tsuper().__init__('''caf\xe9 {{}}
closed'''.format(n))
def work(): raise Outer.E("noir")
"""
    (tmp_path / "main.py").write_bytes(source.replace("\n", newline).encode(encoding))
    assert only(scan(tmp_path).sites).statement == "E: caf\xe9 noir closed"


# Parents


MIXIN = """
class Says:
    def __str__(self):
        return "the mixin speaks"
class First(Says, ValueError): pass
class Last(ValueError, Says): pass
"""
DIAMOND = """
class A(Exception):
    def __init__(self, text):
        super().__init__("A " + text)
class B(A):
    def __init__(self, text):
        super().__init__("B " + text)
class C(A):
    def __init__(self, text):
        super().__init__("C " + text)
class D(B, C): pass
"""
NAMED = """
class Mixin:
    def __init__(self, text):
        self.note = text
class Quiet: pass
class E(Mixin, Quiet, ValueError):
    def __init__(self, text):
        Mixin.__init__(self, "a note")
        Quiet.__init__(self)
        ValueError.__init__(self, text)
"""
SHADOWED = """
class Base(Exception):
    text = "from the parent"
    def __str__(self):
        return self.text
class E(Base):
    @property
    def text(self):
        return "from a property"
"""
HIDES_BUILT_IN = """
class TimeoutError(TimeoutError):
    def __init__(self, seconds):
        super().__init__(f"waited {seconds} s")
"""
KNOWS_NOTHING = """
class E(OSError):
    def __init__(self, text, code):
        self.code = code
"""


@m("P2.2")
@pytest.mark.parametrize(
    ("source", "error", "expected"),
    [
        (MIXIN, 'First("no tea")', "the mixin speaks"),
        (MIXIN, 'Last("no tea")', "no tea"),
        (DIAMOND, 'D("x")', "A C B x"),
        (DIAMOND, 'C("x")', "A C x"),
        (NAMED, 'E("no tea")', "no tea"),
        (SHADOWED, "E()", "<value>"),
        (HIDES_BUILT_IN, "TimeoutError(3)", "waited 3 s"),
        (KNOWS_NOTHING, 'E("no tea", 7)', None),
    ],
)
def test_parents(tmp_path, source, error, expected):
    assert shown(tmp_path, source, error) == expected


@m("P2.2")
def test_a_text_that_is_only_stored_still_counts(tmp_path):
    """Python shows nothing here, but nobody passes `message=` without showing it somewhere."""
    source = "class E(Exception):\n    def __init__(self, message):\n        self.message = message\n"
    sites = sites_in(tmp_path, main=source + 'def work():\n    raise E(message="no tea")\n')
    assert only(sites).statement == "E: no tea"


@m("P2.2")
def test_attrs_writes_the_init_so_it_counts_as_a_library(tmp_path):
    sites = sites_in(tmp_path, main="""
        import attr
        from attrs import define
        @define
        class A(Exception):
            text: str = "from the class"
            def __str__(self): return self.text
        @attr.s(auto_exc=True)
        class B(Exception):
            text = attr.ib()
        def a(): raise A("no tea")
        def b(): raise B("no tea")
        def c(): raise A()
    """)
    assert [s.statement for s in sites] == ["A: <value>", "B: no tea", "A: <value>"]


@m("P2.2")
def test_a_library_may_have_a_text_of_its_own(tmp_path):
    sites = sites_in(tmp_path, main="""
        from boto3 import NoCredentialsError
        from requests import ConnectionError
        class Slow(ConnectionError):
            pass
        def a(): raise NoCredentialsError()
        def b(): raise ConnectionError
        def c(): raise Slow()
        def d(): raise Slow("no answer")
    """)
    assert [s.statement for s in sites] == [
        "NoCredentialsError: <value>", "ConnectionError: <value>", "Slow: <value>", "Slow: no answer"]
    assert not any(s.builtin or s.silent for s in sites)


@m("P2.2")
def test_a_library_parent_called_by_name(tmp_path):
    sites = sites_in(tmp_path, main="""
        from lib import Base, Mixin
        class A(Base):
            def __init__(self, name):
                Base.__init__(self, f"no {name}")
        class B(Mixin, ValueError):
            def __init__(self, name):
                ValueError.__init__(self, f"no {name}")
                Mixin.__init__(self)
        def a(): raise A("tea")
        def b(): raise B("tea")
    """)
    assert [s.statement for s in sites] == ["A: no tea", "B: no tea"]


# Which class a name means


def last_of(tmp_path, **files):
    return next(s.statement for s in sites_in(tmp_path, **files) if s.file.endswith("main.py"))


def says(text, name="E"):
    return f'class {name}(Exception):\n    def __init__(self):\n        super().__init__("{text}")\n'


@m("P2.2")
@pytest.mark.parametrize(
    ("place", "line", "name", "expected"),
    [
        ("main", "from one import E", "E", "E: one"),
        ("main", "from two.errors import E", "E", "E: two"),
        ("main", "import two.errors", "two.errors.E", "E: two"),
        ("main", "import two.errors as t", "t.E", "E: two"),
        ("main", "from two import errors", "errors.E", "E: two"),
        ("main", "from two import E", "E", "E: two"),
        ("main", "from three import E as Problem", "Problem", "E: one"),
        ("main", "from three import *", "E", "E: <value>"),
        ("main", "from requests import E", "E", "E: <value>"),
        ("two/main", "from .errors import E", "E", "E: two"),
        ("two/main", "from . import E", "E", "E: two"),
        ("two/deep/main", "from ..errors import E", "E", "E: two"),
        ("src/main", "from shop.errors import E", "E", "E: shop"),
    ],
)
def test_imports_decide_between_classes_of_one_name(tmp_path, place, line, name, expected):
    assert last_of(tmp_path, **{
        "one": says("one"), "two/errors": says("two"), "two/__init__": "from .errors import E\n",
        "three": "from one import E\n", "src/shop/errors": says("shop"),
        place: f"{line}\ndef work():\n    raise {name}()\n",
    }) == expected


@m("P2.2")
def test_a_built_in_is_not_confused_with_a_class_in_another_file(tmp_path):
    files = {"errors": says("from the project", "TimeoutError")}
    assert last_of(tmp_path, **files, main='def work():\n    raise TimeoutError("too slow")\n'
                   ) == "TimeoutError: too slow"
    assert last_of(tmp_path, **files, main="from errors import *\ndef work():\n    raise TimeoutError()\n"
                   ) == "TimeoutError: from the project"
    assert last_of(tmp_path, **files, main='import asyncio\ndef work():\n    raise asyncio.TimeoutError("late")\n'
                   ) == "TimeoutError: late"


@m("P2.2")
def test_a_file_named_like_a_standard_module_does_not_hide_it(tmp_path):
    files = {"tools/queue": says("from our tools", "Empty")}
    work = "def work():\n    raise Empty()\n"
    assert last_of(tmp_path, **files, main=f"from queue import Empty\n{work}") == "Empty: <value>"
    assert last_of(tmp_path, **files, main=f"from tools.queue import Empty\n{work}") == "Empty: from our tools"


@m("P2.2")
def test_scanning_a_package_from_inside(tmp_path):
    files = {"errors": says("one"), "other": says("two"),
             "main": "from shop.errors import E\ndef work():\n    raise E()\n"}
    assert last_of(tmp_path / "shop", **files) == "E: one"  # a package doesn't need an `__init__.py`
    assert last_of(tmp_path / "mounted", **files) == "E: <value>", "`shop.errors` could be anything here"
    package = tmp_path / "big" / "shop"
    (tmp_path / "big").mkdir()
    (tmp_path / "big" / "__init__.py").write_text("")
    assert last_of(package, **{"./__init__": "from .other import E\n"}, **files | {
        "main": "from big.shop.errors import E\ndef work():\n    raise E()\n"}) == "E: one"
    assert last_of(package, sub__main="from big.shop import E\ndef work():\n    raise E()\n",
                   main="", **{"sub/__init__": ""}) == "E: two"


@m("P2.2")
@pytest.mark.parametrize(("line", "name"), [
    ("from ..errors import E", "E"), ("from ... import E", "E"), ("from .. import errors", "errors.E")])
def test_an_import_from_above_the_scanned_folder_is_not_ours(tmp_path, line, name):
    files = {"errors": says("one"), "main": f"{line}\ndef work():\n    raise {name}()\n"}
    assert last_of(tmp_path, **files) == "E: <value>"


@m("P2.2")
def test_the_label_is_the_name_python_shows(tmp_path):
    sites = sites_in(tmp_path, errors=says("sold out", "SoldOut"), main="""
        from errors import SoldOut as Problem
        def a(): raise Problem()
        def b(): raise IOError("disk is full")
        def c(): raise EnvironmentError("disk is full")
    """)
    assert [s.statement for s in sites] == ["SoldOut: sold out", "OSError: disk is full", "OSError: disk is full"]


# Handlers


@m("P2.2")
@pytest.mark.parametrize(("handler", "reported"), [
    ("ValueError", False), ("Base", False), ("(KeyError, ValueError)", False), ("Exception", False),
    ("KeyError", True), ("Late", True),
])
def test_an_error_caught_through_its_parent_is_not_reported(tmp_path, handler, reported):
    sites = sites_in(tmp_path, main=f"""
        class Base(ValueError): pass
        class Late(Exception): pass
        class E(Base): pass
        def work():
            try:
                raise E("no tea")
            except {handler}:
                return None
    """)
    assert bool(sites) == reported


# Hostile code


@m("P2.2")
def test_classes_built_to_waste_time(tmp_path):
    calls = "\n".join("        super().__init__(text + 'x')" for _ in range(9))
    chain = "class E0(Exception): pass\n" + "".join(
        f"class E{i}(E{i - 1}):\n    def __init__(self, text):\n{calls}\n" for i in range(1, 40))
    ladder = "class M: pass\nclass L0(Exception): pass\n" + "".join(
        f"class L{i}(L{i - 1}, M): pass\n" for i in range(1, 200))
    sites = sites_in(tmp_path, main=chain + ladder + 'def a(): raise E39("x")\ndef b(): raise L199("x")\n')
    assert [s.statement for s in sites] == ["E39: <value>", "L199: x"]
