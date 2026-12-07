"""
Rare Carat Page Scraper

Loads a Rare Carat diamond page and extracts all available images:
main photo, light photo, 360 stills, and any other diamond media.

Usage:
    python rc_page_scraper.py <rarecarat_diamond_url> [output_name]
"""
import asyncio
import os
import re
import sys
import urllib.request
from playwright.async_api import async_playwright


async def scrape_diamond_page(diamond_url: str, name: str = "rc_diamond"):
    """Scrape all diamond images from a Rare Carat page."""
    out_dir = os.path.expanduser(f"~/Desktop/{name}")
    os.makedirs(out_dir, exist_ok=True)

    captured = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/131.0.0.0 Safari/537.36",
            viewport={"width": 1400, "height": 900},
        )

        def handle_response(response):
            url = response.url
            ct = response.headers.get("content-type", "")
            if response.status == 200 and "image" in ct:
                if any(x in url for x in ["media.rarecarat", "media360", "diamond", "stone"]):
                    captured.append(url)

        page.on("response", handle_response)

        print(f"Loading {diamond_url} ...")
        await page.goto(diamond_url, wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(5000)

        # Scroll to trigger lazy loading
        await page.evaluate("window.scrollTo(0, 500)")
        await page.wait_for_timeout(2000)

        # Click main viewer to trigger 360 load
        viewer = await page.query_selector("#main-viewer, .main-viewer--fill")
        if viewer:
            bbox = await viewer.bounding_box()
            if bbox:
                await page.mouse.click(
                    bbox["x"] + bbox["width"] / 2,
                    bbox["y"] + bbox["height"] / 2,
                )
                await page.wait_for_timeout(3000)

        # Also extract image URLs from the DOM
        img_urls = await page.evaluate("""() => {
            return Array.from(document.querySelectorAll('img'))
                .map(img => img.src || img.dataset.src || '')
                .filter(src => src && (src.includes('diamond') || src.includes('media') || src.includes('stone')));
        }""")

        await page.screenshot(path=f"{out_dir}/page_screenshot.png", full_page=False)
        await browser.close()

    all_urls = list(set(captured + img_urls))
    print(f"\nFound {len(all_urls)} image URLs")

    # Download them
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
        "Referer": "https://www.rarecarat.com/",
    }
    for i, url in enumerate(all_urls):
        try:
            ext = "jpg"
            if ".webp" in url:
                ext = "webp"
            elif ".png" in url:
                ext = "png"
            path = f"{out_dir}/img_{i:03d}.{ext}"
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req) as r:
                with open(path, "wb") as f:
                    f.write(r.read())
            print(f"  Saved: {path}")
        except Exception as e:
            print(f"  Failed ({url[:60]}...): {e}")

    print(f"\nDone! Output: {out_dir}")


async def main():
    if len(sys.argv) < 2:
        print("Usage: python rc_page_scraper.py <rarecarat_url> [output_name]")
        sys.exit(1)

    url = sys.argv[1]
    name = sys.argv[2] if len(sys.argv) > 2 else "rc_diamond"
    await scrape_diamond_page(url, name)


if __name__ == "__main__":
    asyncio.run(main())
