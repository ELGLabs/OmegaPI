#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the offline wizard without a network, serial port or card writer."""

import argparse
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def run(browser, options, width, language):
    errors = []
    page = browser.new_page(viewport={"width": width, "height": 800}, locale=language)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "request", lambda r: errors.append(r.url) if r.url.startswith("http") else None
    )
    page.set_default_timeout(9000)
    page.goto((ROOT / "docs/setup.html").as_uri() + "#" + language)

    def check(step):
        assert page.locator("li[aria-current=step] span").inner_text() == str(step)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (
            step,
            width,
            language,
        )
        assert page.evaluate("document.documentElement.lang") == language
        assert not errors, errors
        if options.screens:
            page.screenshot(
                path=options.screens / f"{width}-{language}-{step}.png", full_page=True
            )

    step = page.locator("#next")
    assert step.is_disabled()
    page.select_option("#board", "small")
    assert step.is_disabled() and page.locator(".notice").is_visible()
    page.select_option("#board", "2S+")
    page.check("[value=custom]")
    assert "OpenWrt" in page.locator(".notice").inner_text()
    page.check("[value=stock]")
    check(1)
    step.click()
    page.check("[value=ram]")
    assert page.locator(".button").get_attribute("href").endswith("OmegaPI-ram.img.zip")
    assert step.is_disabled()
    picker = page.locator("#archive")
    picker.set_input_files(
        {"name": "wrong.zip", "mimeType": "application/zip", "buffer": b"incomplete"}
    )
    assert step.is_disabled()
    assert page.locator(".error").is_visible()
    page.check("[value=persistent]")
    assert step.is_disabled()
    check(2)
    # Use a known synthetic digest so every CI run can exercise all screens.
    page.evaluate("""async () => {
        const b = new TextEncoder().encode("test card");
        const digest = new Uint8Array(await crypto.subtle.digest("SHA-256",b));
        downloads.persistent[1] = b.length;
        downloads.persistent[2] = Array.from(digest,x=>x.toString(16).padStart(2,"0")).join("");
    }""")
    for content in (b"tEst card", b"test card"):
        picker.set_input_files(
            {"name": "check.zip", "mimeType": "application/zip", "buffer": content}
        )
        if content == b"tEst card":
            page.wait_for_selector(".error")
            assert step.is_disabled()
        else:
            page.wait_for_selector(".good")
    step.click()
    check(3)
    assert step.is_disabled()
    page.check("input[type=checkbox]")
    step.click()
    check(4)
    assert "SW_RST" in page.locator("#panel").inner_text()
    page.click("#lang")
    assert page.evaluate("document.documentElement.lang") != language
    page.click("#lang")
    for i in range(3):
        page.click("#back")
    page.check("[value=matched]")
    for i in range(3):
        step.click()
    assert "SW_RST" not in page.locator("#panel").inner_text()
    step.click()
    assert step.is_disabled()
    assert not errors, errors
    page.close()


def check_downloads(browser, folder):
    page = browser.new_page()
    page.goto((ROOT / "docs/setup.html").as_uri() + "#en")
    page.select_option("#board", "2+")
    page.check("[value=matched]")
    page.click("#next")
    for kind in ("persistent", "ram"):
        page.check("[value=" + kind + "]")
        page.locator("#archive").set_input_files(folder / f"OmegaPI-{kind}.img.zip")
        page.wait_for_selector(".good", timeout=60000)
        assert page.locator("#next").is_enabled()
        print("Verified official", kind, "archive")
    page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--screens", type=Path)
    parser.add_argument("--downloads", type=Path)
    options = parser.parse_args()
    if options.screens:
        options.screens.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.environ.get("CHROMIUM"), headless=True
        )
        for width in (320, 390, 768, 1280):
            for lang in ("vi", "en"):
                run(browser, options, width, lang)
                print("Wizard OK", width, lang)
        if options.downloads:
            check_downloads(browser, options.downloads)
        browser.close()
