from math import comb

import pytest
from helpers import sites_in

from errlineup.lineup import LETTERS, PASS_MARK, ROUNDS, SUSPECTS, LineupMaker, build
from errlineup.scanner import scan

m = pytest.mark.milestone

THINGS = "apple book chair door egg flag glass hat ink jar kite lamp map nail oven pen".split()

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
def test_rare_words_count_more_and_the_closest_fill_up_from_other_types(tmp_path):
    lines = [f"    if order.kind_{w}:\n        raise TypeError('about {w}')" for w in
             ("apple", "pear", "plum", "fig", "date", "lime")]
    source = "def f(order):\n" + "\n".join(lines) + "\n    if order.x:\n        raise ValueError('order with a plum and a fig')\n"
    lineups, _ = build(sites_in(tmp_path, a=source))
    lineup = next(x for x in lineups if x.site.label == "ValueError")
    others = {s.message for s in lineup.suspects if s != lineup.site}
    assert {"about plum", "about fig"} <= others


@m("P3.1")
def test_other_types_are_compared_with_the_name_of_the_type_too(tmp_path):
    lines = [f"    if order.{w}:\n        raise TypeError('no {w}')" for w in
             ("apple", "pear", "ticket", "fig", "date", "expired_ticket", "lime", "late_ticket")]
    source = "def f(order):\n" + "\n".join(lines) + "\n    if order.x:\n        raise TicketError('come back tomorrow')\n"
    lineup = next(x for x in build(sites_in(tmp_path, a=source))[0] if x.site.label == "TicketError")
    assert {s.message for s in lineup.suspects if s != lineup.site} == {
        "no ticket", "no expired_ticket", "no late_ticket"}


@m("P3.1")
def test_between_equally_close_suspects_the_nearer_one_wins(tmp_path):
    said = iter("ant bee cat dog elk fox gnu hen ibis jay kid lynx mole newt owl pig quail ram seal toad".split())
    here, far = ("".join(f"def {part}_{x}(o):\n    if o.{x}:\n        raise ValueError('{next(said)}')\n" for x in names)
                 for part, names in (("near", ["red", "blue", "pink", "gold"]), ("far", THINGS)))
    lineups, _ = build(sites_in(tmp_path, here=here, far=far))
    mine = [x for x in lineups if x.site.file == "here.py"]
    assert len(mine) == 4
    assert all(s.file == "here.py" for x in mine for s in x.suspects)


@m("P3.1")
def test_a_long_card_is_not_close_just_because_it_is_long(tmp_path):
    lines = [f"    if order.{w}:\n        raise ValueError('about {w}')" for w in ("pear", "plum", "fig", "date")]
    long = " or ".join(f"order.{w}" for w in ("lime", "kiwi", "peach", "melon", "mango", "grape", "berry", "nut"))
    source = ("def f(order):\n" + "\n".join(lines) + f"\n    if {long}:\n        raise ValueError('about the rest')\n"
              "    if order.x:\n        raise ValueError('no lime with a pear, plum or fig')\n")
    lineups, _ = build(sites_in(tmp_path, a=source))
    lineup = next(x for x in lineups if "no lime" in x.site.statement)
    assert "about the rest" not in {s.message for s in lineup.suspects}


@m("P3.1")
def test_errors_without_a_readable_message_are_never_decoys(tmp_path):
    source = NET + "".join(f"""
    def g{i}(address, text):
        if address.port == {i}:
            raise ValueError(text)
        if address.port.range == {i}:
            raise ValueError
    """ for i in range(5))
    lineups, _ = build(sites_in(tmp_path, a=source))
    assert lineups
    assert not any(s.dynamic or s.silent for x in lineups for s in x.suspects)


@m("P3.4")
def test_value_is_explained_only_when_it_appears(tmp_path):
    texts = [x.question(0).text for x in build(sites_in(tmp_path, a=NET))[0]]
    note = "<value> stands for a real value"
    assert {note in t for t in texts} == {True, False}
    assert all((note in t) == ("<value> is out of range" in t) for t in texts)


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
        "it has no message", "its message can't be read from the code", "it is already reported as a twin"}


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
