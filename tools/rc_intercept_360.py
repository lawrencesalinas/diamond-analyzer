"""
Rare Carat 360 Video Interceptor

Uses Playwright to load a Rare Carat diamond page and intercept
the 360-viewer JSON URL (base64-encoded frames served from media.rarecarat.com).

Usage:
    python rc_intercept_360.py <rarecarat_diamond_url>
    python rc_intercept_360.py https://www.rarecarat.com/diamond/163481203/1.3ct-h-vvs1-rare-carat-ideal-cut-oval-natural-diamond
"""
import asyncio
import sys
from playwright.async_api import async_playwright


async def intercept_360_json(diamond_url: str) -> list[str]:
    """Load a Rare Carat diamond page and capture the 360 JSON URLs."""
    json_urls = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/131.0.0.0 Safari/537.36"
        )

        def handle_request(request):
            url = request.url
            if "media.rarecarat.com/video/" in url and url.endswith(".json"):
                print(f"[INTERCEPTED] {url}")
                json_urls.append(url)

        page.on("request", handle_request)

        print(f"Loading {diamond_url} ...")
        try:
            await page.goto(diamond_url, wait_until="domcontentloaded", timeout=30000)
        except Exception as e:
            print(f"Navigation warning (may still work): {e}")

        await page.wait_for_timeout(3000)

        # Click the main viewer to trigger 360 video load
        for selector in [".main-viewer", ".main-viewer-normalized-preview", ".main-viewer-normalized-preview__play-icon"]:
            try:
                el = await page.query_selector(selector)
                if el:
                    await el.click()
                    print(f"[CLICK] {selector}")
                    break
            except Exception:
                pass

        await page.wait_for_timeout(6000)
        await browser.close()

    return list(set(json_urls))


async def main():
    if len(sys.argv) < 2:
        print("Usage: python rc_intercept_360.py <rarecarat_diamond_url>")
        sys.exit(1)

    url = sys.argv[1]
    json_urls = await intercept_360_json(url)

    if json_urls:
        print(f"\nFound {len(json_urls)} 360 JSON URL(s):")
        for u in json_urls:
            print(f"  {u}")
    else:
        print("\nNo 360 JSON URLs found. The diamond may not have a 360 viewer.")


if __name__ == "__main__":
    asyncio.run(main())
