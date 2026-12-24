import json
import subprocess
import zipfile

import pytest

m = pytest.mark.milestone


@m("P5.1")
def test_the_wheel_is_complete_and_has_no_dependencies(installed):
    with zipfile.ZipFile(installed.wheel) as z:
        names = z.namelist()
        metadata = z.read(next(n for n in names if n.endswith("METADATA"))).decode()
    assert "Requires-Dist" not in metadata
    assert "License-Expression: MIT" in metadata
    for needed in ("errlineup/py.typed", "errlineup/web/static/index.html", "errlineup/web/static/app.js",
                   "errlineup/web/static/style.css", "errlineup/web/static/barlow-400.woff2",
                   "errlineup/web/static/FONT_LICENSE.txt"):
        assert needed in names
    assert any(n.endswith("licenses/LICENSE") for n in names)
    assert not [n for n in names if "test" in n or "fixture" in n]


@m("P5.1")
def test_only_errlineup_is_installed(installed):
    done = subprocess.run([installed.python, "-m", "pip", "list", "--format", "json"], check=True,
                          capture_output=True, text=True)
    assert {p["name"] for p in json.loads(done.stdout)} <= {"errlineup", "pip", "setuptools"}


@m("P5.1")
def test_it_runs_from_the_command_line(installed, project):
    assert installed.run("--version", cwd=project, code=0).stdout == "errlineup 0.1.0\n"
    done = installed.run("scan", "shop", cwd=project, code=1)
    assert done.stdout.startswith("shop/cart.py:21  ValueError: invalid input\n")
    module = subprocess.run([installed.python, "-m", "errlineup", "scan", "shop"], cwd=project,
                            capture_output=True, text=True, check=False)
    assert (module.returncode, module.stdout) == (1, done.stdout)
    helped = installed.run("--help", cwd=project, code=0).stdout
    assert all(command in helped for command in ("scan", "lineup", "show", "serve"))


@m("P5.1")
def test_piping_into_head_is_quiet(installed, project):
    done = subprocess.run(f"'{installed.program}' scan shop --format json | head -1", shell=True, cwd=project,  # noqa: S602
                          capture_output=True, text=True, check=False)
    assert done.stdout == "{\n"
    assert done.stderr == ""


@m("P5.1")
def test_odd_characters_survive_a_plain_terminal(installed, project):
    (project / "odd.py").write_text('def f(x):\n    if x:\n        raise ValueError("naïve 日本 \\x1b[31m red")\n'
                                    '    if x.b:\n        raise ValueError\n', encoding="utf-8")
    done = subprocess.run([installed.program, "scan", "odd.py", "--format", "json"], cwd=project, check=False,
                          env={"LC_ALL": "C", "PYTHONIOENCODING": "ascii", "PATH": "/usr/bin"}, capture_output=True)
    assert done.returncode == 1
    assert b"Traceback" not in done.stderr
    assert b"\x1b" not in done.stdout
