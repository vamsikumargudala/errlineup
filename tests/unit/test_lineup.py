from math import comb

import pytest
from helpers import sites_in

from errlineup.lineup import LETTERS, PASS_MARK, ROUNDS, SUSPECTS, LineupMaker, build
from errlineup.scanner import scan

m = pytest.mark.milestone

NET = """
    def bind_zebra(address, hidden_name):
        if address.port > 65535:
            raise ValueError(f"port {hidden_name} is out of range")
        if address.port < 0:
            raise ValueError("a port can't be negative")
        if address.port in RESERVED:
            raise ValueError("this port is reserved by the system")
        if not address.host:
            raise ValueError("no host name was given")
    def brew(tea):
        if tea.leaves == 0:
            raise RuntimeError("the tin is empty")
        if tea.water.cold:
            raise RuntimeError("boil the kettle first")
"""


@m("P3.1")
def test_four_suspects_with_their_own_card_words_and_cause(shop):
    lineups, _ = build(scan(shop).sites)
    assert len(lineups) >= 10
    for x in lineups:
        assert len(x.suspects) == SUSPECTS == 4
        assert x.suspects.count(x.site) == 1
        assert len({s.card for s in x.suspects}) == 4
        others = [s for s in x.suspects if s != x.site]
        assert all(s.statement != x.site.statement for s in others)
        assert not any(s.same_cause(x.site) for s in others)


@m("P3.1")
def test_decoys_are_the_most_confusable_errors(tmp_path):
    lineups, _ = build(sites_in(tmp_path, net=NET))
    port = next(x for x in lineups if "out of range" in x.site.statement)
    assert {s.statement for s in port.suspects} >= {
        "ValueError: a port can't be negative", "ValueError: this port is reserved by the system"}
    assert not any("kettle" in s.statement for s in port.suspects)


@m("P3.1")
def test_errors_of_the_same_type_are_preferred_as_decoys(tmp_path):
    source = NET + """
    def load(address, port):
        if address.port.number == 7:
            raise ImportError("install the port package")
        if address.a:
            raise ImportError("install a")
        if address.b:
            raise ImportError("install b")
        if address.c:
            raise ImportError("install c")
    """
    lineups, _ = build(sites_in(tmp_path, net=source))
    x = next(x for x in lineups if "port package" in x.site.statement)
    assert {s.label for s in x.suspects} == {"ImportError"}
    tea = next(x for x in lineups if "kettle" in x.site.statement)
    assert {s.label for s in tea.suspects} != {"RuntimeError"}, "there are only two, so others fill the lineup"


@m("P3.1")
def test_the_same_code_gives_the_same_lineups_in_any_order(shop):
    sites = scan(shop).sites
    first = {x.site.fingerprint: x.question(0).text for x in build(sites)[0]}
    second = {x.site.fingerprint: x.question(0).text for x in build(list(reversed(sites)))[0]}
    assert first == second


@m("P3.1")
def test_what_cannot_be_judged_is_listed_with_a_reason(tmp_path):
    sites = sites_in(tmp_path, a=NET + """
    def f(x):
        if x:
            raise ValueError
        raise ValueError(x)
    """)
    twin = next(s for s in sites if "kettle" in s.statement)
    lineups, unjudged = build(sites, twins=[twin])
    assert len(lineups) == 5
    assert {why for _, why in unjudged} == {
        "it has no message", "its message is only known at run time", "it is already reported as a twin"}


@m("P3.1")
def test_too_few_errors_means_no_lineup(tmp_path):
    sites = sites_in(tmp_path, a="""
        def f(x):
            if x.a:
                raise V("one")
            if x.b:
                raise V("two")
            if x.c:
                raise V("three")
    """)
    lineups, unjudged = build(sites)
    assert lineups == []
    assert {why for _, why in unjudged} == {"the project has too few different errors to compare it with"}


@m("P3.1")
def test_a_log_line_is_not_a_decoy_for_the_raise_next_to_it(shop):
    lineups, _ = build(scan(shop).sites)
    log = next(x for x in lineups if x.site.statement.startswith("ERROR payment gateway"))
    assert not any("did not answer in time" in s.statement for s in log.suspects)


@m("P3.1")
def test_making_one_lineup_gives_the_same_result_as_making_all(shop):
    sites = scan(shop).sites
    maker = LineupMaker(sites)
    lineups, unjudged = build(sites)
    assert [maker.make(x.site) for x in lineups] == lineups
    assert [maker.make(s) for s, _ in unjudged] == [why for _, why in unjudged]


@m("P3.2")
def test_every_suspect_stands_in_every_position_once(shop):
    for x in build(scan(shop).sites)[0]:
        seen = [(s.fingerprint, place) for n in range(ROUNDS) for place, s in enumerate(x.order(n))]
        assert len(seen) == len(set(seen)) == SUSPECTS * SUSPECTS


@m("P3.2")
@pytest.mark.parametrize("letter", LETTERS)
def test_always_giving_one_letter_is_right_exactly_once(shop, letter):
    for x in build(scan(shop).sites)[0]:
        assert sum(x.question(n).answer == letter for n in range(ROUNDS)) == 1


@m("P3.2")
def test_the_answer_points_at_the_true_card(shop):
    for x in build(scan(shop).sites)[0]:
        for n in range(ROUNDS):
            q = x.question(n)
            assert q.cards[LETTERS.index(q.answer)] == x.site.card


@m("P3.3")
def test_the_pass_mark_keeps_luck_near_five_percent():
    lucky = sum(comb(ROUNDS, k) * 3 ** (ROUNDS - k) for k in range(PASS_MARK, ROUNDS + 1)) / SUSPECTS**ROUNDS
    assert lucky == 13 / 256
    assert 0.05 < lucky < 0.052


@m("P3.4")
def test_the_question_gives_nothing_away(tmp_path):
    sites = sites_in(tmp_path, quagga_module=NET)
    for x in build(sites)[0]:
        for n in range(ROUNDS):
            text = x.question(n).text
            assert "quagga" not in text
            assert "hidden_name" not in text
            assert str(x.site.line) not in text.replace("65535", "")
            assert not any(s.message in text for s in x.suspects if s != x.site)


@m("P3.4")
def test_the_question_never_hints_at_the_answer(shop):
    """Two sites with the same suspects in the same order would get the same text apart from the message."""
    x = build(scan(shop).sites)[0][0]
    q = x.question(0)
    assert q.text.count(q.statement) == 1
    lines = q.text.splitlines()
    assert [line[:3] for line in lines[-4:]] == ["A. ", "B. ", "C. ", "D. "]
    assert "answer" not in q.text.lower()
