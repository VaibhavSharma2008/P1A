"""Exercise the running Motion Studio in Edge. Requires the optional Playwright package."""
import argparse
import re
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "evaluation_v04"


def studio(page):
    """Locate the component, including Streamlit's iframe-hosted implementation."""
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        for frame in page.frames:
            if frame.locator("#open").count():
                return frame
        page.wait_for_timeout(100)
    raise AssertionError("The studio did not mount")


def capture(page, target, destination, name):
    target.wait_for(state="visible")
    page.wait_for_timeout(400)
    page.screenshot(path=destination / f"{name}.png", animations="allow")


def open_history(frame, key):
    frame.locator(f"[data-key='{key}']").click()
    frame.locator("#open").click()
    expect(frame.locator("#linechart svg")).to_be_visible(timeout=90000)


def jump(frame, chapter):
    frame.locator(f".chapter-nav [href='#{chapter}']").click()
    expect(frame.locator(f".chapter-nav [href='#{chapter}']")).to_have_attribute(
        "aria-current", "location", timeout=5000
    )


def check_layout(page, frame):
    for surface in (page.main_frame, frame):
        size = surface.evaluate("""() => ({
            viewport: document.documentElement.clientWidth,
            content: document.documentElement.scrollWidth
        })""")
        assert size["content"] <= size["viewport"] + 1, size


def run_desktop(page, destination):
    frame = studio(page)
    at = frame.locator
    capture(page, at("#landing"), destination, "01-landing")
    at("[data-key='upload']").click()
    capture(page, at("#csv"), destination, "02-dataset-selection")
    open_history(frame, "injected")
    capture(page, at("#summary"), destination, "03-completed-results")
    check_layout(page, frame)
    expect(at("#summary")).to_contain_text("1 of 3")
    expect(at("#summary")).to_contain_text("0 of 2")
    chart = at("#linechart")
    chart.hover()
    expect(chart.locator("output")).to_have_text(re.compile(r"\d{4}-\d{2}-\d{2} · ₹"))
    frozen = at("#effect").inner_text()
    at("#range").select_option("discovery")
    chart.press("Home")
    first = chart.locator("output").inner_text()
    chart.press("End")
    assert chart.locator("output").inner_text() != first
    at("#range").select_option("held")
    chart.press("Home")
    assert chart.locator("output").inner_text() != first
    capture(page, chart, destination, "04-observe")
    at("#range").select_option("all")
    at("#zoom").press("Home")
    at("#pan").press("End")
    assert int(at("#pan").input_value()) > 0
    assert at("#effect").inner_text() == frozen
    at("#focus").click()
    expect(at("#focus")).to_have_attribute("aria-expanded", "true")
    chart.press("ArrowRight")
    expect(chart.locator("output")).to_be_visible()
    capture(page, chart, destination, "09-chart-focus")
    chart.press("Escape")
    expect(at("#focus")).to_have_attribute("aria-expanded", "false")
    jump(frame, "discover")
    cells = at("#heat rect[tabindex]")
    cells.first.focus()
    expect(at("#cellhint")).to_have_text(re.compile(r"\d"))
    capture(page, at("#heat"), destination, "05-discover")
    rules = at("#rules [data-rule]")
    assert rules.count() >= 2
    original = at("#candidate").input_value()
    rules.nth(1).click()
    selected = at("#candidate").input_value()
    assert original != selected
    expect(at("#selname")).to_contain_text(selected)
    expect(at("#refRule")).to_contain_text(selected)
    capture(page, rules.nth(1), destination, "08-linked-rule-selection")
    jump(frame, "validate")
    expect(at("#ciHero svg")).to_be_visible()
    expect(at("#boxes svg")).to_be_visible()
    expect(at("#forest svg")).to_be_visible()
    capture(page, at("#effect"), destination, "06-validate")
    at("#candidate").select_option(original)
    expect(rules.first).to_have_attribute("aria-pressed", "true")
    at("#candidate").select_option(selected)
    jump(frame, "explain")
    at("#generate").click()
    expect(at("#reportBody")).to_have_text(re.compile(r"\S"), timeout=90000)
    expect(at("#reportLabel")).to_contain_text("Rule-based report · offline fallback · not AI-generated")
    expect(at("#candidate")).to_have_value(selected)
    expect(at(".chapter-nav [href='#explain']")).to_have_attribute("aria-current", "location")
    capture(page, at("#reportBody"), destination, "07-explain")
    at("#back").click()
    open_history(frame, "null")
    expect(at("#summary")).to_contain_text(re.compile("no sufficiently supported|zero supported|0.*supported", re.I))
    expect(at("#generate")).to_be_visible()
    assert not at("#reportBody").is_visible() or not at("#reportBody").inner_text().strip()
    at("#back").click()
    at("[data-key='upload']").click()
    at("#csv").set_input_files({"name": "invalid.csv", "mimeType": "text/csv", "buffer": b"wrong\n1\n"})
    at("#open").click()
    expect(at("#error")).to_have_text(re.compile(r"\S"), timeout=30000)
    expect(at("#work")).to_be_hidden()
    at("#csv").set_input_files(FIXTURES / "injected_patterns.csv")
    at("#open").click()
    expect(chart.locator("svg")).to_be_visible(timeout=90000)
    expect(at("#error")).to_be_hidden()
    expect(rules.first).to_be_visible()
    print("Desktop presets, uploaded CSV validation/recovery, linked charts and report lifecycle passed.", flush=True)


def run_small(page, destination, mobile):
    frame = studio(page)
    open_history(frame, "injected")
    check_layout(page, frame)
    if mobile:
        capture(page, frame.locator("#summary"), destination, "10-mobile-results")
        assert frame.evaluate("matchMedia('(prefers-reduced-motion: reduce)').matches")
    for chapter in ("discover", "validate", "explain", "observe"):
        jump(frame, chapter)
        check_layout(page, frame)
    if mobile:
        jump(frame, "discover")
        cell = frame.locator("#heat rect[tabindex]").first
        cell.tap()
        expect(frame.locator("#cellhint")).to_have_text(re.compile(r"\d"))
    print(f"Responsive navigation and layout passed at {page.viewport_size}.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8526")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--channel", default="msedge")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=args.channel)
        for width, height in [(1440, 900), (1024, 768), (390, 844)]:
            mobile = width == 390
            context = browser.new_context(viewport={"width": width, "height": height},
                                          has_touch=mobile, reduced_motion="reduce" if mobile else "no-preference")
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
            page.goto(args.url)
            if width == 1440:
                run_desktop(page, args.output)
            else:
                run_small(page, args.output, mobile)
            context.close()
        browser.close()
    assert not errors, errors
    print("All browser scenarios passed with no JavaScript errors.")


if __name__ == "__main__":
    main()
