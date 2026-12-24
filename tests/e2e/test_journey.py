"""What a person does: scan, ask a model, read the results in a browser, take the stand, fix the messages."""

import json
import re

import pytest
from fake_ai import FakeAI, Reader, WordReader
from playwright.sync_api import expect

from errlineup.scanner import scan

m = pytest.mark.milestone
FIXES = {
    "cart.py": [
        ('if quantity < 1:\n            raise ValueError("invalid input")',
         'if quantity < 1:\n            raise ValueError(f"quantity must be 1 or more, got {quantity}")'),
        ("raise KeyError()", 'raise KeyError(f"sku {sku} is not one of the lines in this cart")'),
        ('if coupon is None:\n            raise ValueError("invalid input")',
         'if coupon is None:\n            raise ValueError(f"no coupon has the code {code}")'),
        ('raise ValueError("this coupon needs a bigger order")',
         'raise ValueError(f"coupon minimum is {coupon.minimum}, the order total is only {self.total()}")'),
        ('log.error("something went wrong")', 'log.error("cannot sum the lines, a price is missing")'),
    ],
    "checkout.py": [
        ('raise ValueError("unsupported currency")',
         'raise ValueError(f"receipt is in currency {receipt.currency}, we only take INR and USD")'),
        ('logger.error("something went wrong")', 'logger.error("cannot ship, the order has no address")'),
        ('raise PermissionError("request signature check failed")',
         'raise PermissionError("the token does not match the expected token")'),
    ],
}


def fix(project):
    for name, edits in FIXES.items():
        file = project / "shop" / name
        text = file.read_text()
        for old, new in edits:
            assert text.count(old) == 1, old
            text = text.replace(old, new)
        file.write_text(text)


def everything(project, *but):
    return Reader((s.statement, s.card) for s in scan(project / "shop").sites
                  if not any(b in s.statement for b in but))


@m("P5.2")
def test_scan_then_lineup_then_browser(installed, project, serve, page):
    installed.run("scan", "shop", cwd=project, code=1)
    url = serve("shop", cwd=project)
    page.goto(url)
    expect(page.get_by_role("heading", level=1)).to_have_text("No model has judged these 19 messages yet")
    expect(page.get_by_text("Found by reading the code")).to_be_visible()

    with FakeAI(everything(project, "coupon needs", "unsupported")) as ai:
        done = installed.run("lineup", "shop", "--model", "tiny", "--url", ai.url, cwd=project, code=1)
    assert "11 of 13 judged messages are clear." in done.stdout

    page.reload()
    expect(page.get_by_role("heading", level=1)).to_have_text("2 of 13 messages don't say what went wrong")
    entries = page.locator("section", has_text="Messages a reader can't place").locator("li")
    expect(entries).to_have_count(2)
    expect(entries.first).to_contain_text("ValueError: this coupon needs a bigger order")
    expect(entries.first).to_contain_text("shop/cart.py:43")
    expect(entries.first).to_contain_text("coupon.minimum > self.total()")

    tall = page.get_by_role("button", name=re.compile("11 messages picked right 4 of 4 times"))
    tall.click()
    expect(page.get_by_role("heading", name="Picked right 4 of 4 times")).to_be_visible()
    expect(page.get_by_text("LookupError: no warehouse can ship the whole order")).to_be_visible()

    page.get_by_text("6 messages not judged").click()
    expect(page.get_by_text("Not judged because it has no message.")).to_be_visible()


@m("P5.2")
def test_the_page_follows_the_code(project, serve, page):
    page.goto(serve("shop", cwd=project))
    expect(page.get_by_text("ValueError: invalid input").first).to_be_visible()
    fix(project)
    page.get_by_role("button", name="Read the code again").click()
    expect(page.get_by_text("Reading the code turned up nothing to fix.")).to_be_visible()
    expect(page.get_by_text("ValueError: invalid input")).to_have_count(0)


@m("P5.2")
def test_an_unqualified_model_is_explained_in_the_browser(installed, project, serve, page):
    with FakeAI(Reader(competent=False), model="toy") as ai:
        installed.run("lineup", "shop", "--model", "toy", "--url", ai.url, cwd=project, code=3)
    page.goto(serve("shop", cwd=project))
    expect(page.get_by_role("heading", level=1)).to_have_text("toy can't judge these messages")
    expect(page.get_by_text("It solved 6 of 24 control lineups and needs 21.")).to_be_visible()


@m("P5.3")
def test_taking_the_stand(installed, project, serve, page):
    with FakeAI(everything(project)) as ai:
        installed.run("lineup", "shop", "--model", "tiny", "--url", ai.url, cwd=project, code=1)
    cards: dict[str, list[str]] = {}
    for s in scan(project / "shop").sites:
        cards.setdefault(s.statement, []).append(s.card.replace("`", ""))
    page.goto(serve("shop", cwd=project))
    page.get_by_role("link", name="Take the stand").click()

    boards = page.locator(".boards button")
    for n in range(1, 5):
        expect(boards).to_have_count(4)
        statement = page.get_by_role("heading", level=1).inner_text()
        texts = [" ".join(b.inner_text().split()) for b in boards.all()]
        truth = next(i for i, t in enumerate(texts) if any(card in t for card in cards[statement]))
        pick = truth if n != 2 else (truth + 1) % 4
        if n % 2:
            page.keyboard.press("abcd"[pick])
        else:
            boards.nth(pick).click()
        status = page.get_by_role("status")
        expect(status).to_contain_text("Right." if n != 2 else f"No, it was {'ABCD'[truth]}.")
        expect(status).to_contain_text(f"You: {n if n < 2 else n - 1} of {n}.")
        expect(status).to_contain_text(f"The model on the same messages: about {n} of {n}.")
        expect(boards.nth(truth)).to_contain_text("the real cause" if n != 2 else "The real cause")
        page.keyboard.press("Enter")
        expect(page.locator(".next")).to_have_count(0)


@m("P5.4")
def test_fixing_the_messages_turns_red_into_green(installed, project):
    strict = ("lineup", "shop", "--model", "tiny", "--strict", "--url")
    installed.run("scan", "shop", "--strict", cwd=project, code=1)
    with FakeAI(everything(project)) as ai:
        installed.run(*strict, ai.url, cwd=project, code=1)
    fix(project)
    installed.run("scan", "shop", "--strict", cwd=project, code=0)
    with FakeAI(everything(project)) as ai:
        done = installed.run(*strict, ai.url, cwd=project, code=0)
    assert "18 of 18 judged messages are clear." in done.stdout


@m("P5.4")
def test_better_words_help_a_reader_that_has_no_answers(installed, project):
    """This reader only matches words, so nothing but the new text can make the difference."""

    def verdicts(ai):
        done = installed.run("lineup", "shop", "--model", "tiny", "--url", ai.url, "--format", "json", cwd=project)
        return {v["site"]["statement"]: v["clear"] for v in json.loads(done.stdout)["trial"]["verdicts"]}

    with FakeAI(WordReader()) as ai:
        before = verdicts(ai)
        fix(project)
        after = verdicts(ai)
    assert not before["ValueError: this coupon needs a bigger order"]
    assert after["ValueError: coupon minimum is <value>, the order total is only <value>"]
    assert not before["PermissionError: request signature check failed"]
    assert after["PermissionError: the token does not match the expected token"]
    assert sum(after.values()) >= sum(before.values()) + 5
    assert len(after) == len(before) + 5, "twins and the silent error can be judged once they say something"


HOSTILE = '''
def f(a):
    if a.x == "<img src=x onerror=alert(1)>":
        raise ValueError("<script>window.pwned = 1</script><b>bold</b>")
    if a.y == "`</code><svg onload=alert(2)>`":
        raise ValueError("&lt;i&gt; \\\\u003cimg src=x onerror=alert(3)\\\\u003e")
    if a.z == "'\\"><iframe src=javascript:alert(4)>":
        raise ValueError("javascript:alert(5)")
    if a.w:
        raise ValueError("<style>*{display:none}</style>")
    if a.v > a.limit:
        raise ValueError("${alert(6)} {{7*7}}")
    if a.u:
        raise ValueError
'''


@m("P5.5")
def test_hostile_text_stays_text(installed, project, serve, page):
    folder = project / "<img src=x onerror=alert(0)>"
    folder.mkdir()
    (folder / "a.py").write_text(HOSTILE)
    with FakeAI(Reader()) as ai:
        installed.run("lineup", folder.name, "--model", "<img src=x onerror=alert(8)>", "--url", ai.url, cwd=project,
                      code=3)
        ai.model = "<b>m</b>"
        installed.run("lineup", folder.name, "--model", "<b>m</b>", "--url", ai.url, cwd=project, code=1)
    url = serve(folder.name, cwd=project)
    page.goto(url)
    expect(page.get_by_text("<script>window.pwned = 1</script><b>bold</b>").first).to_be_visible()
    expect(page.locator(".name")).to_have_text("errlineup <img src=x onerror=alert(0)>")
    for fold in page.locator("summary").all():
        fold.click()
    injected = "main img, main iframe, main svg, main style, main script, main b, main i, header img"
    assert page.locator(injected).count() == 0
    page.goto(f"{url}/#stand")
    for _ in range(5):
        expect(page.locator(".boards button")).to_have_count(4)
        page.keyboard.press("a")
        expect(page.locator(".next")).to_be_visible()
        assert page.locator(injected).count() == 0
        page.keyboard.press("Enter")
        expect(page.locator(".next")).to_have_count(0)
    assert page.evaluate("window.pwned") is None
