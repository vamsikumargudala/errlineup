import json
import re
from pathlib import Path

import pytest
from helpers import Scripted

from errlineup import report
from errlineup.analysis import analyse
from errlineup.lineup import LETTERS
from errlineup.store import Store
from errlineup.trial import run

m = pytest.mark.milestone


def judged(root, answer):
    analysis = analyse(root)
    trial = run(analysis.result.sites, Scripted(answer), Store(":memory:"), twins=analysis.twins)
    return report.collect(analysis, trial)


def wrong_about(*texts):
    def answer(q):
        if any(t in q.statement for t in texts):
            return LETTERS[(LETTERS.index(q.answer) + 1) % 4]
        return q.answer
    return answer


@m("P4.1")
def test_the_text_report_leads_with_the_place_and_the_message(shop):
    text = report.scan_text(report.collect(analyse(shop)), strict=False, show_advice=False)
    first = text.split("\n\n")[0].splitlines()
    assert re.fullmatch(r".*shop/cart\.py:21  ValueError: invalid input", first[0])
    assert first[1] == "  twin: 2 different checks show this exact text, and it names none of them."
    assert "cart.py:39  In `Cart.apply_coupon`, when `coupon is None`" in first[3]
    assert text.endswith("19 messages in 4 files. 3 must change. 3 could say more. Add --advice to see them.")
    assert "withheld" not in text


@m("P4.1")
def test_advice_is_shown_on_request_and_counts_as_failure_when_strict(shop):
    data = report.collect(analyse(shop))
    assert report.scan_text(data, strict=False, show_advice=True).count("  withheld: ") == 3
    strict = report.scan_text(data, strict=True, show_advice=False)
    assert "6 must change." in strict
    assert "could say more" not in strict


@m("P4.1")
def test_singular_and_empty_wording(tmp_path):
    (tmp_path / "a.py").write_text('raise ValueError("no stock")\n')
    assert report.scan_text(report.collect(analyse(tmp_path)), strict=False, show_advice=False) == (
        "1 message in 1 file. None must change.")
    (tmp_path / "a.py").write_text("")
    assert report.scan_text(report.collect(analyse(tmp_path)), strict=False, show_advice=False) == (
        "0 messages in 1 file.")


@m("P4.1")
def test_a_finding_about_one_place_is_told_once(tmp_path):
    (tmp_path / "a.py").write_text("def f(port):\n    if port > 9:\n        raise ValueError\n")
    text = report.scan_text(report.collect(analyse(tmp_path)), strict=False, show_advice=False)
    assert text.split("\n\n")[0].splitlines()[1:] == [
        "  silent: A reader only sees `ValueError`.", "  Say what went wrong and with which value."]


@m("P4.3")
def test_nothing_is_said_about_unjudged_messages_when_there_are_none(shop):
    data = judged(shop, lambda q: q.answer)
    assert "couldn't be judged" in report.lineup_text(data, strict=False, details=False)
    data["trial"]["unjudged"] = []
    assert "couldn't be judged" not in report.lineup_text(data, strict=False, details=False)


@m("P4.1")
def test_json_holds_everything_the_text_does(shop):
    data = json.loads(report.as_json(judged(shop, wrong_about("unsupported"))))
    assert data["format"] == 1
    assert data["messages"] == 19
    assert [f["code"] for f in data["findings"]].count("twin") == 2
    verdict = next(v for v in data["trial"]["verdicts"] if not v["clear"])
    assert verdict["site"]["statement"] == "ValueError: unsupported currency"
    assert verdict["hits"] == 0
    assert verdict["confused_with"]["card"]


@m("P4.1")
def test_github_annotations(shop):
    data = judged(shop, wrong_about("unsupported"))
    lines = report.as_github(data, strict=False, show_advice=False).splitlines()
    assert len([x for x in lines if x.startswith("::error ")]) == 5, "one for every place, so 2 + 1 + 2"
    unclear, = [x for x in lines if x.startswith("::warning ")]
    assert re.match(r"::warning file=.*shop/checkout\.py,line=25,title=errlineup unclear::A reader who only sees",
                    unclear)
    strict = report.as_github(data, strict=True, show_advice=False)
    assert "::warning" not in strict


@m("P4.1")
def test_github_annotations_cannot_be_broken_by_scanned_text(tmp_path):
    folder = tmp_path / "a,b:c%d"
    folder.mkdir()
    (folder / "x.py").write_text('def f(p):\n    if p > L:\n        raise ValueError("half% ::error::\\n::set-env name=A::b")\n')
    line, = report.as_github(report.collect(analyse(tmp_path)), strict=True, show_advice=False).splitlines()
    assert "a%2Cb%3Ac%25d/x.py,line=3" in line


@m("P4.1")
def test_scanned_text_cannot_drive_the_terminal(tmp_path):
    (tmp_path / "a.py").write_text('raise ValueError("\\x1b[2J\\x1b]0;owned\\x07 bad \\u202e txt")\n')
    data = report.collect(analyse(tmp_path))
    statement = data["findings"][0]["sites"][0]["statement"] if data["findings"] else \
        analyse(tmp_path).result.sites[0].statement
    assert "\x1b" not in statement
    assert "\x07" not in statement
    assert "\u202e" not in statement
    assert "bad" in statement


@m("P4.1")
def test_paths_are_what_you_would_type(shop, monkeypatch):
    monkeypatch.chdir(shop)
    assert analyse(".").path("shop/cart.py") == "shop/cart.py"
    assert analyse("shop").path("cart.py") == "shop/cart.py"
    assert analyse("shop/cart.py").path("cart.py") == "shop/cart.py"
    assert analyse("./shop/../shop").path("cart.py") == "shop/cart.py"


@m("P4.3")
def test_the_lineup_report_shows_both_causes(shop):
    text = report.lineup_text(judged(shop, wrong_about("unsupported")), strict=False, details=False)
    assert "scripted solved 24 of 24 control lineups, needs 21." in text
    block = next(b for b in text.split("\n\n") if "unsupported currency" in b).splitlines()
    assert block[1] == "  picked right 0 of 4 times"
    assert block[2] == "  real cause  In `charge`, when `receipt.currency not in ('INR', 'USD')`"
    assert block[3].startswith("  taken for   In `")
    assert "13 judged messages are clear" in text.replace("12 of ", "")
    assert "4  it is already reported as a twin" in text
    assert "3 more must change whatever the model says." in text
    assert "Not judged" not in text
    assert "KeyError\n  it has no message" not in text
    more = report.lineup_text(judged(shop, wrong_about("unsupported")), strict=False, details=True)
    assert "KeyError\n  it has no message" in more


@m("P4.2")
def test_everything_accepted_is_counted(shop, tmp_path):
    analysis = analyse(shop)
    trial = run(analysis.result.sites, Scripted(wrong_about("unsupported")), Store(":memory:"), twins=analysis.twins)
    report.write_baseline(report.collect(analysis, trial), tmp_path / "b.json")
    accepted = report.read_baseline(tmp_path / "b.json")
    text = report.lineup_text(report.collect(analysis, trial, accepted), strict=True, details=False)
    assert "7 accepted by the baseline." in text
    assert "must change" not in text


@m("P4.2")
def test_the_baseline_keeps_other_scripts_readable(tmp_path):
    (tmp_path / "a.py").write_text('def f(p):\n    if p > L:\n        raise V("zu groß 大")\n', encoding="utf-8")
    report.write_baseline(report.collect(analyse(tmp_path)), tmp_path / "b.json")
    assert "zu groß 大" in (tmp_path / "b.json").read_text(encoding="utf-8")


@m("P4.3")
def test_an_unqualified_model_is_explained(shop):
    text = report.lineup_text(judged(shop, lambda q: "A"), strict=False, details=False)
    assert text.startswith("scripted solved 6 of 24 control lineups, needs 21.")
    assert "Try a larger model" in text


@m("P4.2")
def test_the_baseline_file_is_readable_and_stable(shop, tmp_path):
    data = judged(shop, wrong_about("unsupported"))
    one, two = tmp_path / "one.json", tmp_path / "two.json"
    assert report.write_baseline(data, one) == 7
    report.write_baseline(data, two)
    assert one.read_bytes() == two.read_bytes()
    lines = list(json.loads(one.read_text())["accepted"].values())
    assert lines == sorted(lines)
    assert "unclear shop/checkout.py ValueError: unsupported currency" in lines
    assert len(report.read_baseline(one)) == 7


@m("P4.2")
@pytest.mark.parametrize(
    ("content", "says"),
    [(None, "can't read the baseline"), ("{", "isn't valid JSON"), ("[]", "isn't an errlineup baseline"),
     ('{"format": 9, "accepted": {}}', "format 9, but this version reads format 1")],
)
def test_a_bad_baseline_is_explained(tmp_path, content, says):
    file = tmp_path / "b.json"
    if content is not None:
        file.write_text(content)
    with pytest.raises(report.BaselineError, match=says):
        report.read_baseline(file)


@m("P4.2")
def test_a_baseline_that_cannot_be_written_is_explained(shop):
    with pytest.raises(report.BaselineError, match="can't write the baseline"):
        report.write_baseline(report.collect(analyse(shop)), Path("/nowhere/at/all.json"))
