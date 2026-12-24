"""End-to-end fixtures: a built wheel in a clean environment, real processes and a real browser."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import venv
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@dataclass
class Installed:
    """errlineup as a user has it: installed from the wheel, run as a program."""

    python: Path
    wheel: Path

    @property
    def program(self) -> Path:
        return self.python.parent / "errlineup"

    def run(self, *args: object, cwd: Path, code: int | None = None) -> subprocess.CompletedProcess[str]:
        done = subprocess.run([str(self.program), *map(str, args)], cwd=cwd, env=clean_environment(),
                              capture_output=True, text=True, timeout=120, check=False)
        assert "Traceback" not in done.stderr, done.stderr
        if code is not None:
            assert done.returncode == code, f"{done.stdout}\n{done.stderr}"
        return done


def clean_environment() -> dict[str, str]:
    """Nothing from the development environment may help the installed program."""
    return {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "VIRTUAL_ENV", "ERRLINEUP"))}


@pytest.fixture(scope="session")
def installed(tmp_path_factory) -> Installed:
    folder = tmp_path_factory.mktemp("wheel")
    subprocess.run([sys.executable, "-m", "build", "--wheel", "--no-isolation", "--outdir", folder, ROOT],
                   check=True, capture_output=True)
    wheel, = folder.glob("*.whl")
    env = tmp_path_factory.mktemp("env")
    venv.create(env, with_pip=True)
    python = env / "bin" / "python"
    subprocess.run([python, "-m", "pip", "install", "--no-index", "--quiet", wheel], check=True,
                   env=clean_environment())
    return Installed(python, wheel)


@pytest.fixture
def project(shop, tmp_path) -> Path:
    shutil.copytree(shop / "shop", tmp_path / "shop")
    return tmp_path


@pytest.fixture
def serve(installed):
    """Start `errlineup serve` as a separate process and return its address."""
    running = []

    def start(*args: object, cwd: Path) -> str:
        process = subprocess.Popen([str(installed.program), "serve", *map(str, args), "--port", "0"], cwd=cwd,
                                   env=clean_environment(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        running.append(process)
        line = process.stdout.readline()
        found = re.fullmatch(r"Dashboard: (http://localhost:\d+)\n", line)
        assert found, line + process.stderr.read()
        return found[1]

    yield start
    for process in running:
        process.terminate()
        process.wait(timeout=10)


@pytest.fixture(scope="session")
def browser():
    from playwright.sync_api import Error, sync_playwright

    with sync_playwright() as p:
        chrome = shutil.which("google-chrome") or shutil.which("chromium")
        try:
            b = p.chromium.launch(args=["--no-sandbox"])
        except Error:
            if not chrome:
                raise
            b = p.chromium.launch(executable_path=chrome, args=["--no-sandbox"])
        yield b
        b.close()


@pytest.fixture
def page(browser):
    """A fresh browser tab that fails the test on any script error, blocked resource or dialog."""
    context = browser.new_context()
    tab = context.new_page()
    trouble: list[str] = []
    tab.on("pageerror", lambda e: trouble.append(f"script error: {e}"))
    tab.on("console", lambda m: trouble.append(f"console {m.type}: {m.text}") if m.type in ("error", "warning") else None)
    tab.on("dialog", lambda d: (trouble.append(f"dialog: {d.message}"), d.dismiss()))
    tab.on("request", lambda r: trouble.append(f"left the machine: {r.url}")
           if not r.url.startswith("http://localhost:") else None)
    tab.trouble = trouble
    yield tab
    assert trouble == []
    context.close()
