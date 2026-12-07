"""
Blue Nile Diamond Search & Image Scraper

Searches Blue Nile for diamonds matching criteria and captures product images
and setting/ring images via Playwright.

Usage:
    python bn_scraper.py                              # Interactive mode
    python bn_scraper.py --shape OV --carat-min 1.30 --carat-max 1.35 --color H --clarity IF
"""
import asyncio
import os
import sys
import argparse
from playwright.async_api import async_playwright


async def search_diamonds(shape="OV", carat_min=1.30, carat_max=1.35,
                          color_min="H", color_max="H",
                          clarity_min="IF", clarity_max="IF"):
    """Search Blue Nile and return diamond listings."""
    url = (
        f"https://www.bluenile.com/diamond-search?"
        f"shp={shape}&mnc={carat_min}&mxc={carat_max}"
        f"&mnclr={color_min}&mxclr={color_max}"
        f"&mncl={clarity_min}&mxcl={clarity_max}"
    )

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        ctx = await browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/131.0.0.0 Safari/537.36"
        )
        page = await ctx.new_page()

        print(f"Searching: {url}")
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(8000)

        text = await page.inner_text("body")

        # Extract relevant lines
        results = []
        for line in text.split("\n"):
            line = line.strip()
            if line and any(k in line.lower() for k in
                           ["oval", "round", "result", "found", "$", "price",
                            "carat", "color", "clarity", "cut"]):
                if len(line) < 300:
                    results.append(line)

        print(f"\n--- Search Results ---")
        for r in results[:50]:
            print(r)

        await browser.close()
        return results


async def scrape_ring_images(ring_url: str, name: str, output_dir: str = None):
    """Scrape ring/setting images from a Blue Nile product page."""
    if output_dir is None:
        output_dir = os.path.expanduser(f"~/Desktop/bn_{name}")
    os.makedirs(output_dir, exist_ok=True)

    captured_images = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        ctx = await browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/131.0.0.0 Safari/537.36"
        )
        page = await ctx.new_page()

        def on_response(response):
            url = response.url
            ct = response.headers.get("content-type", "")
            if "image" in ct and "1600" in url:
                captured_images.append(url)

        page.on("response", on_response)

        await page.goto(ring_url, wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(5000)

        # Get specs
        text = await page.inner_text("body")
        for line in text.split("\n"):
            line = line.strip()
            if line and any(k in line.lower() for k in
                           ["width", "price", "$", "product detail", "stock"]):
                if len(line) < 200:
                    print(f"  SPEC: {line}")

        await browser.close()

    # Download captured images
    import urllib.request
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                       "AppleWebKit/537.36",
        "Referer": "https://www.bluenile.com/",
    }
    for i, img_url in enumerate(set(captured_images)):
        try:
            req = urllib.request.Request(img_url, headers=headers)
            ext = "jpg" if "jpg" in img_url else "webp"
            path = f"{output_dir}/{name}_{i:03d}.{ext}"
            urllib.request.urlretrieve(img_url, path)
            print(f"  Saved: {path}")
        except Exception as e:
            print(f"  Failed: {e}")

    print(f"\nDone! {len(captured_images)} images saved to {output_dir}")


def main():
    parser = argparse.ArgumentParser(description="Blue Nile Diamond Scraper")
    parser.add_argument("--shape", default="OV", help="Diamond shape (OV, RD, etc)")
    parser.add_argument("--carat-min", type=float, default=1.30)
    parser.add_argument("--carat-max", type=float, default=1.35)
    parser.add_argument("--color", default="H", help="Color grade")
    parser.add_argument("--clarity", default="IF", help="Clarity grade")
    parser.add_argument("--ring-url", help="Scrape images from a specific ring URL")
    parser.add_argument("--ring-name", default="ring", help="Name for ring output folder")
    args = parser.parse_args()

    if args.ring_url:
        asyncio.run(scrape_ring_images(args.ring_url, args.ring_name))
    else:
        asyncio.run(search_diamonds(
            shape=args.shape,
            carat_min=args.carat_min,
            carat_max=args.carat_max,
            color_min=args.color,
            color_max=args.color,
            clarity_min=args.clarity,
            clarity_max=args.clarity,
        ))


if __name__ == "__main__":
    main()
