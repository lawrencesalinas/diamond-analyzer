"""
Rare Carat Spec Scraper v2

Loads a Rare Carat diamond page and extracts the GIA specifications.
Understands the two-column layout where "ideal range" and "your diamond"
values appear on adjacent lines.

Page structure (as of late 2026):
  Line N:   "Excellent"           ← your diamond's value
  Line N+1: "Polish"              ← label
  Line N+2: "Very Good or better" ← ideal range (ignore this)

  Line N:   "60.0%"               ← your diamond's value
  Line N+1: "Table"               ← label
  Line N+2: "53% - 64%"           ← ideal range (ignore this)

The pattern is: VALUE appears BEFORE the label, ideal range AFTER.

Usage:
    python rc_scrape_specs.py "https://www.rarecarat.com/diamond/149777208/..."
"""
import asyncio
import json
import re
import sys
from playwright.async_api import async_playwright


async def scrape_specs(diamond_url: str) -> dict:
    """Scrape diamond specifications from a Rare Carat product page."""
    specs = {
        "source": "rarecarat",
        "url": diamond_url,
    }

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/131.0.0.0 Safari/537.36"
        )

        # Intercept API calls that may contain diamond data
        api_data = {}

        def handle_response(response):
            url = response.url
            if "/api/" in url and response.status == 200:
                ct = response.headers.get("content-type", "")
                if "json" in ct:
                    try:
                        asyncio.ensure_future(_capture_json(response, api_data))
                    except Exception:
                        pass

        async def _capture_json(response, store):
            try:
                data = await response.json()
                if isinstance(data, dict):
                    for key in ["carat", "color", "clarity", "price", "shape"]:
                        if key in data or key in str(data.get("data", {})):
                            store.update(data if "carat" in data else data.get("data", {}))
                            break
            except Exception:
                pass

        page.on("response", handle_response)

        print(f"Loading {diamond_url} ...")
        try:
            await page.goto(diamond_url, wait_until="domcontentloaded", timeout=30000)
        except Exception as e:
            print(f"Navigation warning: {e}")

        await page.wait_for_timeout(5000)

        body_text = await page.inner_text("body")
        await browser.close()

    # Extract diamond ID from URL
    id_match = re.search(r"/diamond/(\d+)", diamond_url)
    if id_match:
        specs["diamond_id"] = id_match.group(1)

    # Split into lines for structured parsing
    lines = [l.strip() for l in body_text.split("\n") if l.strip()]

    # --- Parse the two-column specs table ---
    # Pattern: the VALUE line appears BEFORE the label line.
    # We look for known labels and grab the value from the line above.

    # Rare Carat specs table layout (as of late 2026):
    #   [i]   Label (e.g. "Table", "Depth", "Symmetry")
    #   [i+1] Ideal range (e.g. "53% - 64%", "Very Good or better")
    #   [i+2] YOUR diamond's value (e.g. "60.0%", "Excellent")
    spec_labels = {
        "Table": "table",
        "Depth": "depth",
        "Symmetry": "symmetry",
        "Polish": "polish",
        "Girdle Thickness": "girdle",
        "Fluorescence Color": "fluorescence_color",
        "Fluorescence Strength": "fluorescence",
    }

    for i, line in enumerate(lines):
        for label, key in spec_labels.items():
            if line == label and i + 2 < len(lines):
                # Value is 2 lines after the label (skip the ideal range line)
                value_line = lines[i + 2]

                # Sanity check: skip if value looks like another label
                if value_line in spec_labels:
                    continue

                if key in ("table", "depth"):
                    m = re.search(r"(\d+\.?\d*)%?", value_line)
                    if m:
                        specs[key] = float(m.group(1))
                elif key in ("symmetry", "polish"):
                    specs[key] = value_line.strip()
                elif key == "girdle":
                    specs[key] = value_line.strip()
                elif key == "fluorescence":
                    specs[key] = value_line.strip()
                elif key == "fluorescence_color":
                    specs["fluorescence_color"] = value_line.strip()

    # --- Parse header info (title area) ---
    # Look for "X.XX Carat Shape Natural Diamond" pattern
    for line in lines[:60]:
        m = re.match(r"(\d+\.?\d*)\s+Carat\s+(\w+)\s+(?:Natural|Lab)", line)
        if m:
            specs["carat"] = float(m.group(1))
            specs["shape"] = m.group(2)
            break

    # Color: "H Color" or "Color: H"
    for line in lines:
        m = re.match(r"([D-Z])\s+Color$", line)
        if m:
            specs["color"] = m.group(1)
            break
        m = re.match(r"Color:\s+([D-Z])$", line)
        if m:
            specs["color"] = m.group(1)
            break

    # Clarity: "IF Clarity" or "Clarity: IF"
    for line in lines:
        m = re.match(r"(FL|IF|VVS1|VVS2|VS1|VS2|SI1|SI2|I1|I2|I3)\s+Clarity", line)
        if m:
            specs["clarity"] = m.group(1)
            break
        m = re.match(r"Clarity:\s+(FL|IF|VVS1|VVS2|VS1|VS2|SI1|SI2|I1|I2|I3)", line)
        if m:
            specs["clarity"] = m.group(1)
            break

    # Price: look for the diamond's own price, not suggested diamonds
    # The main price is usually near the diamond title or in a prominent position
    # Look for price near "Add to" or "Buy" buttons, or the first price after the title
    # Strategy: find all prices, then pick the one most likely to be this diamond
    # For now, look for price on a line by itself (not part of a suggestion card)
    prices = []
    for i, line in enumerate(lines):
        m = re.match(r"^\$\s*([\d,]+(?:\.\d{2})?)$", line)
        if m:
            price_val = float(m.group(1).replace(",", ""))
            # Check context: is this near the diamond title or a suggestion?
            # Suggested diamonds have "X.X Carat · Color · Clarity" nearby
            context = " ".join(lines[max(0, i-3):i])
            is_suggestion = "·" in context or "Cyber" in context
            prices.append((price_val, i, is_suggestion))

    if prices:
        # Prefer non-suggestion prices; if all are suggestions, take first
        non_suggestion = [p for p in prices if not p[2]]
        if non_suggestion:
            specs["price"] = non_suggestion[0][0]
        else:
            # All prices look like suggestions — don't set a price
            # to avoid grabbing wrong one
            pass

    # Measurements: "X.XX x X.XX x X.XX mm"
    for line in lines:
        m = re.search(r"(\d+\.?\d*)\s*[x×]\s*(\d+\.?\d*)\s*[x×]\s*(\d+\.?\d*)\s*(?:mm)?", line)
        if m:
            l, w, d = float(m.group(1)), float(m.group(2)), float(m.group(3))
            specs["length_mm"] = l
            specs["width_mm"] = w
            specs["depth_mm"] = d
            specs["lw_ratio"] = round(l / w, 2) if w > 0 else None
            break

    # Cut grade: "Cut: Rare Carat Ideal" or "Excellent Cut"
    for line in lines:
        m = re.match(r"Cut:\s+(.+)", line)
        if m:
            specs["cut"] = m.group(1).strip()
            break

    # GIA report number
    for line in lines:
        m = re.search(r"(?:GIA|report)[:\s#]*(\d{10})", line, re.IGNORECASE)
        if m:
            specs["gia_report"] = m.group(1)
            break

    # Merge any API data we captured (API data is most reliable)
    if api_data:
        for k, v in api_data.items():
            if v is not None:
                # API data overrides scraped data
                specs[k] = v

    # Clean up fluorescence: combine color and strength
    if specs.get("fluorescence", "").lower() == "none":
        specs.pop("fluorescence_color", None)
    elif specs.get("fluorescence_color"):
        color = specs.pop("fluorescence_color")
        strength = specs.get("fluorescence", "")
        if color.lower() != "none" and strength.lower() != "none":
            specs["fluorescence"] = f"{strength} {color}".strip()

    return specs


def format_specs_for_prompt(specs: dict) -> str:
    """Format specs dict into a readable string for the AI prompt."""
    lines = []
    if specs.get("carat"):
        lines.append(f"Carat: {specs['carat']}")
    if specs.get("color"):
        lines.append(f"Color: {specs['color']}")
    if specs.get("clarity"):
        lines.append(f"Clarity: {specs['clarity']}")
    if specs.get("cut"):
        lines.append(f"Cut: {specs['cut']}")
    if specs.get("shape"):
        lines.append(f"Shape: {specs['shape']}")
    if specs.get("depth"):
        lines.append(f"Depth: {specs['depth']}%")
    if specs.get("table"):
        lines.append(f"Table: {specs['table']}%")
    if specs.get("lw_ratio"):
        lines.append(f"L/W Ratio: {specs['lw_ratio']}")
    if specs.get("length_mm"):
        lines.append(f"Measurements: {specs['length_mm']} x {specs['width_mm']} x {specs['depth_mm']} mm")
    if specs.get("polish"):
        lines.append(f"Polish: {specs['polish']}")
    if specs.get("symmetry"):
        lines.append(f"Symmetry: {specs['symmetry']}")
    if specs.get("fluorescence"):
        lines.append(f"Fluorescence: {specs['fluorescence']}")
    if specs.get("girdle"):
        lines.append(f"Girdle: {specs['girdle']}")
    if specs.get("gia_report"):
        lines.append(f"GIA Report: {specs['gia_report']}")
    if specs.get("price"):
        lines.append(f"Price: ${specs['price']:,.0f}")
    return "\n".join(lines)


async def main():
    if len(sys.argv) < 2:
        print("Usage: python rc_scrape_specs.py <rarecarat_url>")
        sys.exit(1)

    url = sys.argv[1]
    specs = await scrape_specs(url)

    print("\n--- Extracted Specs ---")
    print(json.dumps(specs, indent=2))
    print("\n--- Formatted for AI ---")
    print(format_specs_for_prompt(specs))


if __name__ == "__main__":
    asyncio.run(main())
