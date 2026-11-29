"""Exercise native scrolling in the running Streamlit app using the existing browser QA tools."""
import argparse

from playwright.sync_api import expect, sync_playwright

from browser_studio import check_layout, jump, open_history, studio


def verify(page, mobile):
    frame = studio(page)
    position = "() => Math.max(scrollY, document.body.scrollTop)"
    maximum = "() => Math.max(document.body.scrollHeight, document.documentElement.scrollHeight) - innerHeight"
    width, height = page.viewport_size["width"], page.viewport_size["height"]
    pointer = page.context.new_cdp_session(page) if mobile else None

    def move(direction):
        x, y = width // 2, height // 2
        if pointer:
            start = y + direction * 130
            pointer.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": start}]})
            for step in range(1, 6):
                pointer.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [
                    {"x": x, "y": start - direction * step * 50}]})
                page.wait_for_timeout(45)
            pointer.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        else:
            page.mouse.move(x, y)
            page.mouse.wheel(0, direction * 500)
        page.wait_for_timeout(300)

    def reach(edge):
        for _ in range(32):
            pos, limit = frame.evaluate(position), frame.evaluate(maximum)
            if edge > 0 and pos >= limit - 2 or edge < 0 and pos <= 1:
                return pos
            move(edge)
            assert frame.evaluate(position) != pos, ("scroll blocked", pos, limit, edge)
        raise AssertionError("Scroll boundary unreachable")

    # The upload instructions create scrollable landing content at these sizes.
    frame.locator("[data-key=upload]").click()
    print(page.viewport_size, "landing bottom", reach(1), flush=True)
    reach(-1)
    open_history(frame, "injected")
    start = frame.evaluate(position)
    frame.locator("#workspaceTitle").focus()
    move(1)
    advanced = frame.evaluate(position)
    assert advanced > start, (start, advanced)
    # Observe real chapter geometry while travelling, independently of anchor clicks.
    seen = set()
    for _ in range(32):
        seen.update(frame.locator(".chapter").evaluate_all(
            "(els)=>els.filter(e=>e.getBoundingClientRect().top<innerHeight && e.getBoundingClientRect().bottom>64).map(e=>e.id)"))
        if frame.evaluate(position) >= frame.evaluate(maximum) - 2:
            break
        move(1)
    assert seen >= {"discover", "validate", "explain"}, seen
    bottom = reach(1)
    assert reach(-1) <= 1
    assert frame.locator("#observe").bounding_box()["y"] < height
    print("workspace first input", start, advanced, "bottom", bottom, flush=True)
    if not mobile:
        frame.locator("#workspaceTitle").focus()
        for key, direction in [("PageDown", 1), ("PageUp", -1), ("Space", 1), ("ArrowDown", 1), ("ArrowUp", -1)]:
            before = frame.evaluate(position)
            page.keyboard.press(key)
            page.wait_for_timeout(400)
            assert direction * (frame.evaluate(position) - before) > 0, key
    for chapter in ("discover", "validate", "explain", "observe"):
        jump(frame, chapter)
        assert frame.locator("#"+chapter).bounding_box()["y"] < height
    frame.locator("#focus").click()
    page.keyboard.press("Escape")
    expect(frame.locator("#focus")).to_have_attribute("aria-expanded", "false")
    jump(frame, "explain")
    frame.locator("#generate").click()
    expect(frame.locator("#reportBody")).to_be_visible(timeout=30000)
    frame.locator("#reportBody details").last.locator("summary").click()
    reach(1)
    reach(-1)
    check_layout(page, frame)
    assert frame.evaluate("document.body.scrollWidth <= document.body.clientWidth + 1")
    page.set_viewport_size({"width": width, "height": height - 100})
    frame.wait_for_function("height => innerHeight === height", arg=height - 100)
    reach(1)
    frame.locator("#back").click()
    open_history(frame, "null")
    expect(frame.locator("#summary")).to_contain_text("0 of 3")
    assert reach(1) > 0
    assert reach(-1) <= 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8531")
    args = parser.parse_args()
    errors = []
    with sync_playwright() as automation:
        browser = automation.chromium.launch(channel="msedge")
        for width, height in [(1440, 900), (1024, 768), (390, 844)]:
            page = browser.new_page(viewport={"width": width, "height": height}, has_touch=width==390,
                                    reduced_motion="reduce" if width==390 else "no-preference")
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text) if m.type=="error" else None)
            page.goto(args.url)
            verify(page, width==390)
            page.close()
        browser.close()
    assert not errors, errors
