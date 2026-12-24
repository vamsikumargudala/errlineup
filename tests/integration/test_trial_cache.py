"""Scanner, lineup, HTTP witness and database working together."""

import shutil

import pytest
from fake_ai import FakeAI, Reader

from errlineup.scanner import scan
from errlineup.store import Store
from errlineup.trial import run
from errlineup.witness import OllamaWitness

m = pytest.mark.milestone


@pytest.fixture
def project(shop, tmp_path):
    return shutil.copytree(shop, tmp_path / "shop")


def judge(project, db, ai):
    with Store(db) as store:
        return run(scan(project).sites, OllamaWitness("tiny", ai.url), store)


@m("P3.9")
def test_a_second_run_asks_nothing(project, tmp_path):
    with FakeAI() as ai:
        first = judge(project, tmp_path / "r.db", ai)
        asked = len(ai.prompts)
        second = judge(project, tmp_path / "r.db", ai)
        assert first.asked == asked == 24 + 4 * len(first.verdicts)
        assert len(ai.prompts) == asked
    assert second.asked == 0
    assert second.remembered == asked
    assert second.verdicts == first.verdicts


@m("P3.9")
def test_editing_one_message_only_asks_about_that_message_again(project, tmp_path):
    with FakeAI() as ai:
        judge(project, tmp_path / "r.db", ai)
        before = len(ai.prompts)
        file = project / "shop" / "checkout.py"
        file.write_text(file.read_text().replace("no warehouse can ship the whole order", "split this order"))
        judge(project, tmp_path / "r.db", ai)
        new = ai.prompts[before:]
    assert len(new) == 4
    assert all("LookupError: split this order" in p for p in new)


@m("P3.9")
def test_a_new_model_behind_the_same_name_is_asked_again(project, tmp_path):
    with FakeAI() as ai:
        judge(project, tmp_path / "r.db", ai)
        before = len(ai.prompts)
        ai.model = "tiny:latest"
        ai.reader = Reader()
        original = OllamaWitness.identity.fget
        try:
            OllamaWitness.identity = property(lambda self: original(self).replace("abcdef", "fedcba"))
            judge(project, tmp_path / "r.db", ai)
        finally:
            OllamaWitness.identity = property(original)
        assert len(ai.prompts) == 2 * before


@m("P3.9")
def test_answers_are_kept_when_the_server_dies_halfway(project, tmp_path):
    from errlineup.witness import WitnessError

    with FakeAI() as ai:
        calls = 0

        def failing(prompt):
            nonlocal calls
            calls += 1
            if calls == 30:
                ai.trouble = "crash"
            return Reader()(prompt)

        ai.reader = failing
        with pytest.raises(WitnessError):
            judge(project, tmp_path / "r.db", ai)
        ai.trouble, ai.reader = "", Reader()
        done = len(ai.prompts)
        trial = judge(project, tmp_path / "r.db", ai)
        assert trial.remembered == 30
        assert trial.asked == len(ai.prompts) - done
