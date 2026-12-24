"""Compare what errlineup predicts with what real exception classes of real libraries show.

Usage: python scripts/real_exceptions.py requests click django ...

Run it in an environment that has errlineup and those libraries. It creates every exception class it can
import, with several kinds of arguments, and checks that `str(error)` fits the text the scanner predicts for
the matching `raise`. It imports the libraries, so only name ones you trust.
"""

from __future__ import annotations

import ast
import contextlib
import importlib
import importlib.metadata
import inspect
import io
import re
import shutil
import sys
import tempfile
import warnings
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

from errlineup.errortext import TEXT_KEYWORDS
from errlineup.models import VALUE
from errlineup.scanner import scan

VALUES = ['"no such port"', '"E7"', "7", "None", "n", "s"]
REAL = {"n": 5, "s": "some text"}
NOT_FOR_IMPORT = {"tests", "test", "testing", "conftest", "__main__"}


def fits(predicted: str, real: str) -> bool:
    """A `<value>` stands for anything, and spacing doesn't count. Very long texts are cut."""
    real = "".join(c if c.isprintable() else "\N{REPLACEMENT CHARACTER}" for c in " ".join(real.split()))
    if predicted.endswith("…"):
        predicted = predicted[:-1] + VALUE
    parts = re.split(f"({VALUE})", predicted)
    pattern = "".join(".*" if part == VALUE else re.escape(part).replace(r"\ ", r"\s*") for part in parts)
    return re.fullmatch(pattern, real) is not None


def classes(package: str, folder: Path) -> Iterator[tuple[str, type[BaseException]]]:
    """Every exception class the package defines, with the module it's in."""
    for file in sorted(folder.rglob("*.py")):
        parts = list(file.relative_to(folder.parent).with_suffix("").parts)
        if NOT_FOR_IMPORT & set(parts):
            continue
        module = ".".join(parts[:-1] if parts[-1] == "__init__" else parts)
        try:
            names = [n.name for n in ast.parse(file.read_bytes()).body if isinstance(n, ast.ClassDef)]
            loaded = importlib.import_module(module) if names else None
        except BaseException:  # noqa: S112 (an optional part, or one for another system)
            continue
        for name in names:
            found = getattr(loaded, name, None)
            if (isinstance(found, type) and issubclass(found, BaseException) and found.__name__ == name
                    and found.__module__.split(".")[0] == package):
                yield module, found


def arguments(kind: type[BaseException]) -> set[str]:
    """Several ways to call it: too few, the right number and too many, by position and by name."""
    try:
        params = list(inspect.signature(kind.__init__).parameters.values())[1:]
    except (TypeError, ValueError):
        params = []
    normal = [p for p in params if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
    needed = [p.name for p in normal if p.default is p.empty]
    named = [p.name for p in params if p.kind == p.KEYWORD_ONLY and p.default is p.empty]
    shapes: set[tuple[int, tuple[str, ...]]] = {(n, ()) for n in (0, 1, 2, 3, len(needed), len(normal))}
    shapes |= {(len(needed), tuple(named)), (0, (*needed, *named)), (0, (*(p.name for p in normal), *named))}
    calls = set()
    for count, names in shapes:
        for turn in range(3):
            values = [VALUES[(i * (turn + 1) + turn) % len(VALUES)] for i in range(count + len(names))]
            by_name = [f"{n}={v}" for n, v in zip(names, values[count:], strict=True)]
            calls.add(", ".join(values[:count] + by_name))
    return calls


def check(package: str) -> tuple[Counter[str], dict[str, str]]:
    """How the predictions did, and one example for each class that shows something else."""
    folder = Path(next(iter(importlib.import_module(package).__path__)))
    results: Counter[str] = Counter()
    wrong: dict[str, str] = {}
    probes: dict[str, list[str]] = {}
    calls: dict[tuple[str, int], tuple[type[BaseException], str]] = {}
    for module, kind in classes(package, folder):
        results["classes"] += 1
        file = f"{package}/probe_{module.replace('.', '_')}.py"
        for text in sorted(arguments(kind)):
            name, lines = kind.__name__, probes.setdefault(file, [])
            lines += ["def f(n, s):", f"    from {module} import {name}", f"    raise {name}({text})"]
            calls[file, len(lines)] = kind, text
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copytree(folder, Path(tmp, package), ignore=shutil.ignore_patterns("tests", "test", "*.so"))
        for file, lines in probes.items():
            Path(tmp, file).write_text("\n".join(lines) + "\n", encoding="utf-8")
        predicted = {(s.file, s.line): s.message or "" for s in scan(Path(tmp)).sites}
    for place, (kind, text) in calls.items():
        try:
            error = eval(f"kind({text})", {"kind": kind, **REAL})  # noqa: S307 (our own text)
            real = str(error)
        except BaseException:  # noqa: S112 (these arguments don't suit this class)
            continue
        said = predicted.get(place)
        if said is None:
            continue  # a signal such as `Exit`, which nobody reads
        results["checked"] += 1
        # The quotes that KeyError puts around its text are left out on purpose.
        bare = str(error.args[0]) if isinstance(error, KeyError) and len(error.args) == 1 else real
        if fits(said, real) or fits(said, bare):
            results["exact"] += said == " ".join(real.split())
            results["unknown"] += said == VALUE
        elif not real and re.search(rf"\b({'|'.join(TEXT_KEYWORDS)})=", text):
            results["stored"] += 1  # such as `E(message="x")`: only the program's own handler can show it
        else:
            results["wrong"] += 1
            wrong.setdefault(f"{kind.__module__}.{kind.__name__}",
                             f"({text})\n    predicted: {said!r}\n    real:      {real!r}")
    return results, wrong


def main(packages: list[str]) -> int:
    warnings.simplefilter("ignore")

    def row(first: str, second: str, results: Counter[str]) -> str:
        numbers = [str(results[k]) for k in ("classes", "checked", "exact", "unknown", "stored", "wrong")]
        return "| " + " | ".join([first, second, *numbers]) + " |"

    total: Counter[str] = Counter()
    print("| Library | Version | Classes | Texts checked | Word for word | Unknown | Stored only | Wrong |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- |")
    examples: dict[str, str] = {}
    for package in packages:
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            results, wrong = check(package)
        owner = importlib.metadata.packages_distributions().get(package, [package])[0]
        print(row(package, importlib.metadata.version(owner), results), flush=True)
        total += results
        examples |= wrong
    print(row("all", "", total))
    for name, example in examples.items():
        print(f"\n{name}{example}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]) if sys.argv[1:] else __doc__)
