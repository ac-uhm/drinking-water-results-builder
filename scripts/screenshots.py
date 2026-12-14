"""Take the self-check screenshots of Review, the rulebook and the Dataset, at the screen sizes the design brief names.

It starts nothing: run the app first, against a local database seeded by scripts/seed_local_review.py. It signs in
as the local reviewer (tsr), the local maintainer (tsm) and the practice reviewer, with the password in
SCREENSHOT_PASSWORD (read from the environment, never written to a file), and saves PNGs under the output folder,
one folder per size and per person:

    1440x900/reviewer/review-items-2.png

The browser asks for reduced motion, so the recorded run shows its last state at once. Each person starts in a new
browser, so their first visit to the batch is captured as it opens.

Run:
    uv run python scripts/screenshots.py [--base-url http://127.0.0.1:8000] [--out FOLDER] [--only items]
"""

import argparse
import os
import sys
from pathlib import Path

from playwright.sync_api import Browser, Page, sync_playwright

DEFAULT_OUT = Path(r"F:\ac-uhm\red-hill-drinking-water-results-builder\docs\_internal\polish\screenshots\auto")
SIZES = ((900, 800), (1440, 900), (1600, 1000))  # 900: a narrow editor pane, where the rulebook once overlapped
BATCH = "C22A016"
ITEMS = 9
PEOPLE = (("reviewer", "tsr"), ("maintainer", "tsm"), ("practice", ""))
RULEBOOK = (("rulebook-rules-r4", "/rulebook?rule=R4&batch=C22A016&item=1"), ("rulebook-rules-r14", "/rulebook?rule=R14"),
            ("rulebook-open", "/rulebook?tab=open"), ("rulebook-answers", "/rulebook?tab=answers"),
            ("rulebook-changes", "/rulebook?tab=changes"),
            # Pages that share the stylesheet, to catch a change that reaches them
            ("sign-in", "/sign-in"), ("document", f"/batches/{BATCH}/documents/DOC-0041"))
# The Dataset (slice 3). A third part, if any, is what to do before the shot: click a control, or hover over one.
# Before a batch is approved the first is the empty state; take them again after approving, into another --out.
DATASET = (("dataset", "/dataset", ""), ("dataset-waiting", "/dataset?reviewed=0", ""),
           ("dataset-waiting-hover", "/dataset?reviewed=0", "hover:.mk-wait"),
           ("dataset-filter-category", "/dataset?category=Total+organic+carbon", "click:summary:has-text('Category')"),
           ("dataset-filter-location", "/dataset?location=1809+Papaw+Place", "click:summary:has-text('Location')"),
           ("dataset-search", "/dataset?q=benzene", ""),
           ("dataset-columns", "/dataset", "click:summary:has-text('Columns')"),
           ("dataset-sorted-result", "/dataset?sort=result&dir=desc", ""),
           # The D-079 demo row: TOC above the ISP, its fixed method and the Fixed mark (hovering scrolls to them)
           ("dataset-toc-fixed", "/dataset?category=Total+organic+carbon", "hover:.mk-fixed"),
           ("dataset-export", "/dataset?export=1", ""), ("dataset-none-match", "/dataset?q=no+such+analyte", ""))
# The practice reviewer answers every item in their own copy, then opens Practice finished and the preview (D-128).
PRACTICE_END = (("review-practice-finished", f"/review/{BATCH}?tab=items&confirm=1", ""),
                ("dataset-practice", "/dataset/practice", ""))


def review_pages() -> list[tuple[str, str]]:
    """Each screen of one batch's Review, as (file name, path)."""
    base = f"/review/{BATCH}"
    # The first visit comes first: it is the only one that opens on the recorded run, replayed.
    pages = [("queue", "/review"), ("review-first-visit", base), ("review-run-replay", f"{base}?tab=run&replay=1")]
    pages += [(f"review-{tab}", f"{base}?tab={tab}") for tab in ("run", "facts", "rows")]
    pages += [(f"review-items-{n}", f"{base}?tab=items&item={n}") for n in range(1, ITEMS + 1)]
    pages += [("review-items-2-answering", f"{base}?tab=items&item=2&answer=match")]
    return pages


def sign_in(page: Page, base_url: str, who: str, username: str, password: str) -> None:
    page.goto(f"{base_url}/sign-in")
    if who == "practice":
        page.get_by_role("button", name="Try reviewing as a practice reviewer").click()
    else:
        page.fill("input[name=username]", username)
        page.fill("input[name=password]", password)
        page.get_by_role("button", name="Sign in").click()
    page.wait_for_load_state("networkidle")
    if "/sign-in" in page.url:
        sys.exit(f"Signing in as {username or 'the practice reviewer'} failed. Is the app seeded and running?")


def capture(page: Page, base_url: str, folder: Path, shots: list[tuple[str, ...]], full_page: bool) -> int:
    folder.mkdir(parents=True, exist_ok=True)
    for name, path, *before in shots:
        page.goto(base_url + path)
        page.wait_for_load_state("networkidle")
        action, _, target = (before[0] if before else "").partition(":")
        # A control that isn't on the page (the Dataset's menus before any approval) is skipped, not waited for.
        if action == "click" and page.locator(target).count():
            page.click(target)
        elif action == "hover" and page.locator(target).count():
            page.locator(target).first.hover()
        page.screenshot(path=str(folder / f"{name}.png"), full_page=full_page)
    return len(shots)


def finish_practice(page: Page, base_url: str) -> None:
    """Answer every item of the practice reviewer's own copy, as they would, so Practice finished opens."""
    for n in range(1, ITEMS + 1):
        page.request.post(f"{base_url}/review/{BATCH}/items/{n}/answer", form={"answer": "match", "note": ""})


def shots_for(who: str, only: str) -> list[tuple[str, ...]]:
    shots: list[tuple[str, ...]] = list(review_pages())
    if who == "reviewer":
        shots += [*RULEBOOK, *DATASET]
    return [s for s in shots if only in s[0]]


def run(browser: Browser, args: argparse.Namespace, password: str) -> int:
    taken = 0
    for width, height in SIZES:
        size = f"{width}x{height}"
        for who, username in PEOPLE:
            context = browser.new_context(viewport={"width": width, "height": height}, reduced_motion="reduce")
            page = context.new_page()
            sign_in(page, args.base_url, who, username, password)
            folder = args.out / size / who
            taken += capture(page, args.base_url, folder, shots_for(who, args.only), args.full_page)
            if who == "practice" and any(args.only in s[0] for s in PRACTICE_END):
                page.goto(f"{args.base_url}/review/{BATCH}?tab=items")  # makes the practice copy, as a visit does
                finish_practice(page, args.base_url)
                taken += capture(page, args.base_url, folder, [s for s in PRACTICE_END if args.only in s[0]],
                                 args.full_page)
            context.close()
    return taken


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="the running app")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="where to save the PNGs")
    parser.add_argument("--only", default="", help="only screens whose file name contains this, such as items-2")
    parser.add_argument("--full-page", action="store_true", help="the whole page, not only what fits on screen")
    args = parser.parse_args()
    password = os.getenv("SCREENSHOT_PASSWORD", "")
    if not password:
        sys.exit("Set SCREENSHOT_PASSWORD in this shell: the password scripts/seed_local_review.py gave tsr and tsm.")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        taken = run(browser, args, password)
        browser.close()
    print(f"{taken} screenshots saved under {args.out}")


if __name__ == "__main__":
    main()
