"""Bugs from the code review that only show in a browser. See docs/CODE_REVIEW.md."""

from playwright.sync_api import expect


def test_cr16_a_slow_reply_does_not_replace_the_view_you_moved_to(project, serve, page):
    url = serve("shop", cwd=project)
    page.goto(f"{url}/#stand")
    expect(page.locator(".boards")).to_be_visible()
    page.evaluate("""() => {
        const real = window.fetch;
        let first = true;
        window.fetch = async (...args) => {
            const slow = first && String(args[0]).includes("/api/answer");
            if (slow) first = false;
            const reply = await real(...args);
            if (slow) await new Promise((done) => setTimeout(done, 700));
            return reply;
        };
    }""")
    page.keyboard.press("a")
    page.get_by_role("link", name="Results").click()
    expect(page.get_by_text("Found by reading the code")).to_be_visible()
    page.wait_for_timeout(1000)
    expect(page.get_by_text("Found by reading the code")).to_be_visible()
    expect(page.locator(".boards")).to_have_count(0)
