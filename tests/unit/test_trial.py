import json
import runpy
from collections import Counter
from pathlib import Path

import pytest
from fake_ai import Reader
from helpers import Scripted, WordWitness

from errlineup import controls
from errlineup.lineup import LETTERS, build
from errlineup.scanner import scan
from errlineup.store import Store
from errlineup.trial import run

m = pytest.mark.milestone
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def store():
    with Store(":memory:") as s:
        yield s


def right(question):
    return question.answer


@m("P3.6")
def test_controls_are_balanced_and_well_formed():
    questions = controls.questions()
    assert len(questions) == 24
    assert [sum(q.answer == letter for q in questions) for letter in LETTERS] == [6, 6, 6, 6]
    assert all(len(set(q.cards)) == 4 for q in questions)
    assert len({q.statement for q in questions}) == 24


@m("P3.6")
def test_every_control_was_solved_in_the_blind_trial():
    script = runpy.run_path(str(ROOT / "scripts" / "make_controls.py"))
    assert json.loads(script["TARGET"].read_text(encoding="utf-8")) == script["make"]()


@m("P3.6")
@pytest.mark.parametrize("letter", [*LETTERS, None])
def test_a_witness_stuck_on_one_letter_is_refused(shop, store, letter):
    witness = Scripted(lambda _: letter)
    trial = run(scan(shop).sites, witness, store)
    assert not trial.qualification.passed
    assert trial.verdicts == []
    assert len(witness.questions) == 24, "it must not even be asked about your code"


@m("P3.6")
def test_matching_words_is_not_enough_to_qualify(shop, store):
    trial = run(scan(shop).sites, WordWitness(), store)
    assert not trial.qualification.passed
    assert trial.verdicts == []


@m("P3.6")
@pytest.mark.parametrize(("mistakes", "passes"), [(0, True), (3, True), (4, False), (24, False)])
def test_the_line_is_twenty_one_of_twenty_four(shop, store, mistakes, passes):
    wrong = {q.statement for q in controls.questions()[:mistakes]}
    trial = run(scan(shop).sites, Scripted(lambda q: None if q.statement in wrong else q.answer), store)
    assert trial.qualification.correct == 24 - mistakes
    assert trial.qualification.passed is passes
    assert bool(trial.verdicts) is passes


@m("P3.3")
@pytest.mark.parametrize(("hits", "clear"), [(4, True), (3, True), (2, False), (0, False)])
def test_three_of_four_is_clear(shop, store, hits, clear):
    rounds = Counter()

    def answer(q):
        lineup = (q.statement, frozenset(q.cards))
        rounds[lineup] += 1
        control = q.statement in {c.statement for c in controls.questions()}
        return q.answer if control or rounds[lineup] <= hits else None

    trial = run(scan(shop).sites, Scripted(answer), store)
    assert {v.hits for v in trial.verdicts} == {hits}
    assert {v.clear for v in trial.verdicts} == {clear}


@m("P3.2")
def test_a_qualified_witness_that_then_sticks_to_one_letter_clears_nothing(shop, store):
    trial = run(scan(shop).sites, Scripted(lambda q: Reader()(q.text)), store)
    assert trial.qualification.passed
    assert {v.hits for v in trial.verdicts} == {1}
    assert not any(v.clear for v in trial.verdicts)


def test_confused_with_names_the_usual_wrong_suspect(shop, store):
    sites = scan(shop).sites
    lineup = build(sites)[0][0]
    culprit = next(s for s in lineup.suspects if s != lineup.site)

    def answer(q):
        if q.statement == lineup.site.statement and culprit.card in q.cards:
            return LETTERS[q.cards.index(culprit.card)]
        return q.answer

    trial = run(sites, Scripted(answer), store)
    verdict = next(v for v in trial.verdicts if v.site == lineup.site)
    assert verdict.confused_with == culprit
    assert verdict.hits == 0
    assert next(v for v in trial.verdicts if v.hits == 4).confused_with is None


def test_limit_judges_the_first_few_and_says_so(shop, store):
    trial = run(scan(shop).sites, Scripted(right), store, limit=2)
    assert len(trial.verdicts) == 2
    assert sum(why == "it is past the --limit" for _, why in trial.unjudged) >= 8


def test_without_a_limit_every_message_ends_up_in_one_place(shop, store):
    sites = scan(shop).sites
    trial = run(sites, Scripted(right), store)
    judged, unjudged = [v.site for v in trial.verdicts], [s for s, _ in trial.unjudged]
    assert not set(judged) & set(unjudged)
    assert sorted(s.fingerprint for s in judged + unjudged) == sorted(s.fingerprint for s in sites)


def test_progress_is_reported(shop, store):
    seen = []
    run(scan(shop).sites, Scripted(right), store, limit=3, progress=lambda *a: seen.append(a))
    assert seen[0] == ("Checking the model", 0, 24)
    assert seen[-1] == ("Judging messages", 2, 3)
