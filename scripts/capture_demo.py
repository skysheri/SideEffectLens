"""Actual HTML report rendered in Chromium with a synthetic fixture."""
from pathlib import Path
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(args=["--no-sandbox"])
    context = browser.new_context(viewport={"width":1280,"height":800},record_video_dir="/tmp/lens-video",record_video_size={"width":1280,"height":800})
    page = context.new_page()
    page.goto(Path("docs/demo-report.html").resolve().as_uri())
    assert "Release comparison" in page.title() or page.get_by_role("heading",name="Release comparison").is_visible()
    page.wait_for_timeout(2000)
    page.screenshot(path="docs/screenshot.png")
    page.locator('button[data-kind="new"]').click()
    page.wait_for_timeout(2500)
    page.locator('tbody tr[data-kind="new"] summary').click()
    page.wait_for_timeout(3000)
    page.locator('#reset').click()
    page.locator('#search').fill('result')
    page.wait_for_timeout(2500)
    page.locator('#reset').click()
    page.wait_for_timeout(1800)
    video = page.video
    context.close()
    video.save_as("/tmp/SideEffectLens-demo.webm")
    browser.close()
