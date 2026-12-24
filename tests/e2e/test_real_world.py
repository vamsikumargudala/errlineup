"""Things we didn't write: a real model server and a lot of real code."""

import json
import os
import sysconfig
import time
import urllib.request

import pytest

from errlineup.analysis import analyse
from errlineup.controls import CONTROL_PASS_MARK, questions
from errlineup.lineup import LETTERS, build
from errlineup.witness import OllamaWitness, OpenAIWitness

m = pytest.mark.milestone
SERVER = os.environ.get("ERRLINEUP_LIVE_URL", "http://127.0.0.1:11434")


@pytest.fixture(scope="module")
def model():
    """The model to use. Skips when no Ollama server is running."""
    wanted = os.environ.get("ERRLINEUP_LIVE_MODEL")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"{SERVER}/api/tags", timeout=3) as reply:
            names = [x["name"] for x in json.load(reply)["models"]]
    except OSError:
        pytest.skip(f"no Ollama server at {SERVER}")
    if not wanted and not names:
        pytest.skip("Ollama has no models")
    return wanted or names[0]


@m("P5.6")
def test_real_ollama_answers_with_a_letter_every_time(model):
    witness = OllamaWitness(model, SERVER)
    assert witness.identity.startswith("ollama:")
    assert len(witness.identity.split("@")[1]) == 12
    picks = [witness.pick(q) for q in questions()]
    assert set(picks) <= set(LETTERS)
    assert [witness.pick(q) for q in questions()[:3]] == picks[:3], "the same question gets the same answer"


@m("P5.6")
def test_real_openai_compatible_server(model):
    witness = OpenAIWitness(model, f"{SERVER}/v1")
    assert {witness.pick(q) for q in questions()[:4]} <= set(LETTERS)


@m("P5.6")
def test_the_whole_program_against_a_real_model(installed, project, model):
    args = ("lineup", "shop", "--model", model, "--url", SERVER, "--limit", "3", "--format", "json")
    done = installed.run(*args, cwd=project)
    trial = json.loads(done.stdout)["trial"]
    if trial["qualified"]:
        assert done.returncode == 1, "the shop has twins"
        assert len(trial["verdicts"]) == 3
    else:
        assert done.returncode == 3
        assert trial["verdicts"] == []
        assert trial["controls"]["correct"] < CONTROL_PASS_MARK
    again = json.loads(installed.run(*args, cwd=project).stdout)["trial"]
    assert again["asked"] == 0
    assert again["verdicts"] == trial["verdicts"]


@m("P5.7")
@pytest.mark.parametrize("where", ["stdlib", "purelib"])
def test_large_real_code_does_not_trip_it(where):
    started = time.monotonic()
    analysis = analyse(sysconfig.get_paths()[where], exclude=["site-packages", "dist-packages"])
    assert time.monotonic() - started < 120
    sites = analysis.result.sites
    assert analysis.result.files > 300
    assert len(sites) > 1000
    for s in sites:
        assert s.label
        assert s.statement
        assert s.card.startswith(("In `", "While the module"))
        assert "\n" not in s.statement + s.card
        assert s.statement.isprintable()
    lineups, unjudged = build(sites[:1500], analysis.twins)
    assert len(lineups) + len(unjudged) == 1500
    assert all(len({x.card for x in lineup.suspects}) == 4 for lineup in lineups)
