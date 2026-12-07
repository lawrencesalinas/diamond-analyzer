"""
Rare Carat Full Pipeline: Intercept + Decode + Save

One-shot script: give it a Rare Carat diamond URL, and it intercepts the
360 JSON, decodes all frames, saves key frames, and creates GIF + MP4.

Usage:
    python rc_capture_full.py <rarecarat_url> [output_name]
    python rc_capture_full.py "https://www.rarecarat.com/diamond/163481203/1.3ct-h-vvs1-rare-carat-ideal-cut-oval-natural-diamond"
"""
import asyncio
import json
import base64
import os
import re
import sys
import subprocess
import urllib.request
from PIL import Image
import io
from playwright.async_api import async_playwright


async def intercept_360_json(diamond_url: str) -> str | None:
    """Load page, intercept the 360 JSON URL."""
    found_url = None

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/131.0.0.0 Safari/537.36"
        )

        def handle_request(request):
            nonlocal found_url
            url = request.url
            if "media.rarecarat.com/video/" in url and url.endswith(".json"):
                found_url = url
                print(f"[INTERCEPTED] {url}")

        page.on("request", handle_request)
        print(f"Loading page...")
        try:
            await page.goto(diamond_url, wait_until="domcontentloaded", timeout=30000)
        except:
            pass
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

    return found_url


def download_and_decode(json_url: str) -> list[bytes]:
    """Download frames JSON and decode base64."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/131.0.0.0 Safari/537.36",
        "Referer": "https://www.rarecarat.com/",
    }
    req = urllib.request.Request(json_url, headers=headers)
    with urllib.request.urlopen(req) as r:
        frames_b64 = json.load(r)

    decoded = []
    for b64 in frames_b64:
        if isinstance(b64, str):
            if b64.startswith("data:"):
                b64 = b64.split(",", 1)[1]
            decoded.append(base64.b64decode(b64))
        else:
            decoded.append(bytes(b64))
    return decoded


def extract_name_from_url(url: str) -> str:
    """Extract a sensible name from the Rare Carat URL."""
    # e.g. /diamond/163481203/1.3ct-h-vvs1-rare-carat-ideal-cut-oval-natural-diamond
    match = re.search(r'/diamond/(\d+)/([^?]+)', url)
    if match:
        slug = match.group(2)
        # Extract carat, color, clarity from slug
        parts = slug.split('-')
        carat = parts[0] if parts else ""
        color = parts[1].upper() if len(parts) > 1 else ""
        clarity = parts[2].upper() if len(parts) > 2 else ""
        return f"rc_{match.group(1)}_{carat}_{color}_{clarity}"
    return "rc_diamond"


async def main():
    if len(sys.argv) < 2:
        print("Usage: python rc_capture_full.py <rarecarat_url> [output_name]")
        sys.exit(1)

    diamond_url = sys.argv[1]
    name = sys.argv[2] if len(sys.argv) > 2 else extract_name_from_url(diamond_url)
    desktop = os.path.expanduser("~/Desktop")
    if os.path.isdir(desktop):
        out_dir = os.path.join(desktop, name)
    else:
        out_dir = f"/tmp/{name}"
    os.makedirs(out_dir, exist_ok=True)

    # Step 1: Intercept
    print(f"\n--- Step 1: Intercepting 360 JSON ---")
    json_url = await intercept_360_json(diamond_url)
    if not json_url:
        print("No 360 JSON found! Diamond may not have a 360 viewer.")
        sys.exit(1)

    # Step 2: Download & decode
    print(f"\n--- Step 2: Downloading {json_url} ---")
    raw_frames = download_and_decode(json_url)
    print(f"Decoded {len(raw_frames)} frames")

    # Step 3: Save key frames
    print(f"\n--- Step 3: Saving key frames ---")
    key_indices = [0, 16, 32, 48, 64, 80, 96, 112, 128]
    for i in key_indices:
        if i < len(raw_frames):
            img = Image.open(io.BytesIO(raw_frames[i]))
            img.save(f"{out_dir}/f{i:03d}.jpg")

    # Step 4: Save all frames to tmp for ffmpeg
    tmp_dir = f"/tmp/{name}_frames"
    os.makedirs(tmp_dir, exist_ok=True)
    for i, raw in enumerate(raw_frames):
        img = Image.open(io.BytesIO(raw)).convert("RGB")
        img.save(f"{tmp_dir}/frame_{i:04d}.jpg")

    # Step 5: Create GIF
    print(f"\n--- Step 4: Creating GIF ---")
    pil_frames = [Image.open(io.BytesIO(r)).convert("RGB").resize((600, 600)) for r in raw_frames]
    gif_path = f"{out_dir}/{name}_360.gif"
    pil_frames[0].save(gif_path, save_all=True, append_images=pil_frames[1:], duration=40, loop=0)
    print(f"GIF: {os.path.getsize(gif_path)/1024/1024:.1f} MB")

    # Step 6: Create MP4 (optional — skip if ffmpeg not available)
    print(f"\n--- Step 5: Creating MP4 ---")
    mp4_path = f"{out_dir}/{name}_360.mp4"
    try:
        result = subprocess.run([
            "ffmpeg", "-y", "-framerate", "30",
            "-pattern_type", "glob", "-i", f"{tmp_dir}/frame_*.jpg",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
            mp4_path,
        ], capture_output=True, text=True)
        if result.returncode == 0:
            print(f"MP4: {os.path.getsize(mp4_path)/1024/1024:.1f} MB")
        else:
            print(f"ffmpeg failed — skipping MP4")
    except FileNotFoundError:
        print("ffmpeg not installed — skipping MP4")

    print(f"\n=== Done! Output: {out_dir} ===")
    print(f"  Key frames: f000.jpg - f128.jpg (9 angles)")

    # Open the GIF on macOS only
    if sys.platform == "darwin":
        os.system(f'open "{gif_path}"')


if __name__ == "__main__":
    asyncio.run(main())
