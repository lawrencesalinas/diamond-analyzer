"""
Diamond Analyzer v3 — Hybrid Pixel + AI Analysis

Architecture:
  1. PIXEL SCORING (objective) — measures brightness, scintillation, fire,
     transparency, bow-tie from rotation frames using OpenCV. These are the
     REAL scores. Deterministic, repeatable, no AI opinion.

  2. AI NARRATIVE (subjective) — sends frames + pixel scores to Gemini/Claude.
     The AI's job is to WRITE A REPORT explaining the pixel findings in
     human-readable gemological language. It does NOT set the scores.

  3. PROPORTION SCORING (when specs available) — mathematical cut quality
     from GIA report numbers. Strongest signal for predicting performance.

Usage:
    # Basic analysis (pixel scoring only — fast, free, no API key needed)
    python ai_analyze.py ~/Desktop/d4_H_IF/ --specs "1.32ct H IF Oval"

    # Full hybrid (pixel + AI narrative)
    python ai_analyze.py ~/Desktop/d4_H_IF/ --specs "1.32ct H IF Oval" --narrative

    # From URL (auto-capture + scrape + analyze)
    python ai_analyze.py --url "https://www.rarecarat.com/diamond/149777208/..."

    # With price analysis
    python ai_analyze.py ~/Desktop/d4_H_IF/ --specs "1.32ct H IF Oval" --price 6925 --narrative

    # Pixel scores only as JSON
    python ai_analyze.py ~/Desktop/d4_H_IF/ --json
"""
import argparse
import base64
import glob
import json
import os
import subprocess
import sys
import time

from ai_report import extract_json_block, save_text_report, save_json_report
from pixel_scoring import measure_frames, score_diamond, print_pixel_report, save_pixel_report
from proportion_scoring import parse_specs_string, score_proportions, print_proportion_report
from visual_report import generate_visual_report


def discover_frames(source_dir: str) -> list[str]:
    """Find all key-angle frame files in a directory."""
    patterns = [
        os.path.join(source_dir, "f*.jpg"),
        os.path.join(source_dir, "f*.jpeg"),
        os.path.join(source_dir, "f*.png"),
    ]
    frames = []
    for pat in patterns:
        frames.extend(sorted(glob.glob(pat)))

    if not frames:
        frames = sorted(glob.glob(os.path.join(source_dir, "frame_*.jpg")))
        if len(frames) > 20:
            step = len(frames) // 9
            frames = [frames[i * step] for i in range(9)]

    return frames


# ---------------------------------------------------------------------------
# AI Narrative — the AI explains the pixel findings, it doesn't score
# ---------------------------------------------------------------------------

NARRATIVE_PROMPT = """\
You are a GIA Graduate Gemologist writing a report for a client evaluating a diamond.

You have been given:
1. Rotation frames from the diamond's 360-degree video
2. OBJECTIVE pixel measurements and scores computed from those frames

Your job is to WRITE A NARRATIVE REPORT that explains the pixel findings in
plain gemological language. You are the WRITER, not the JUDGE — the pixel
measurements are the ground truth. Your report should:

- Explain what each score means in practical terms
- Reference specific frames where you can see the measured characteristics
- Highlight strengths and concerns
- Give an overall recommendation consistent with the pixel scores
- Be concise (3-5 paragraphs max)

DO NOT override the pixel scores. If the pixel brilliance score is 3/10,
do not write that the diamond is "brilliant." Trust the measurements.

{specs_section}
{price_section}

## PIXEL MEASUREMENT RESULTS (ground truth — do not contradict these)
{pixel_results}

Write your narrative report. End with a brief JSON summary:
```json
{{
  "strengths": ["...", "..."],
  "concerns": ["...", "..."],
  "one_line_verdict": "...",
  "best_for": "..."
}}
```
"""


def _build_narrative_prompt(pixel_scores, metrics, specs=None, price=None):
    """Build the prompt for AI narrative generation."""
    # Format pixel results as text
    lines = []
    for cat in ["brilliance", "scintillation", "fire", "transparency",
                 "brightness_level", "bowtie"]:
        entry = pixel_scores.get(cat, {})
        if not entry:
            continue
        s = entry["score"]
        grade = entry["grade"]
        measured = entry.get("measured_value", "")
        lines.append(f"  {cat.upper()}: {s}/10 ({grade}) — measured: {measured}")

    overall = pixel_scores.get("overall", {})
    if overall:
        lines.append(f"  OVERALL: {overall['score']}/10 ({overall['grade']})")
        lines.append(f"  BUY SIGNAL: {overall['buy_signal']}")

    pixel_text = "\n".join(lines)

    specs_section = ""
    if specs:
        specs_section = f"## DIAMOND SPECIFICATIONS\n{specs}"

    price_section = ""
    if price:
        price_section = (
            f"## PRICE\nAsking price: ${price:,.0f}\n"
            "Comment on whether the visual quality justifies this price."
        )

    return NARRATIVE_PROMPT.format(
        specs_section=specs_section,
        price_section=price_section,
        pixel_results=pixel_text,
    )


def _call_gemini(frame_paths, prompt, model, max_tokens):
    """Single Gemini API call for narrative."""
    from google import genai
    from google.genai import types

    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        print("Error: Set GEMINI_API_KEY or GOOGLE_API_KEY")
        sys.exit(1)

    client = genai.Client(api_key=api_key)

    content_parts = []
    for path in frame_paths:
        frame_name = os.path.basename(path)
        ext = os.path.splitext(path)[1].lower()
        mime = {".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                ".png": "image/png", ".webp": "image/webp"}.get(ext, "image/jpeg")
        content_parts.append(types.Part.from_text(text=f"Frame {frame_name}:"))
        with open(path, "rb") as f:
            content_parts.append(types.Part.from_bytes(data=f.read(), mime_type=mime))

    content_parts.append(types.Part.from_text(text=prompt))

    response = client.models.generate_content(
        model=model,
        contents=content_parts,
        config=types.GenerateContentConfig(max_output_tokens=max_tokens),
    )
    return response.text


def _call_claude(frame_paths, prompt, model, max_tokens):
    """Single Claude API call for narrative."""
    import anthropic

    client = anthropic.Anthropic()

    content = []
    for path in frame_paths:
        frame_name = os.path.basename(path)
        with open(path, "rb") as f:
            image_data = base64.standard_b64encode(f.read()).decode("utf-8")

        ext = os.path.splitext(path)[1].lower()
        media_type = {
            ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".png": "image/png", ".webp": "image/webp",
        }.get(ext, "image/jpeg")

        content.append({"type": "text", "text": f"Frame {frame_name}:"})
        content.append({
            "type": "image",
            "source": {"type": "base64", "media_type": media_type, "data": image_data},
        })

    content.append({"type": "text", "text": prompt})

    response = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": content}],
    )
    return response.content[0].text


def generate_narrative(
    frame_paths, pixel_scores, metrics,
    specs=None, price=None,
    provider="gemini", model=None, max_tokens=4096,
):
    """Generate AI narrative report based on pixel scores."""
    prompt = _build_narrative_prompt(pixel_scores, metrics, specs=specs, price=price)

    default_models = {"gemini": "gemini-3.8-flash", "claude": "claude-sonnet-4-20250514"}
    model = model or default_models.get(provider, "gemini-3.8-flash")
    call_fn = _call_gemini if provider == "gemini" else _call_claude

    for attempt in range(3):
        try:
            print(f"  Generating narrative with {model}...")
            text = call_fn(frame_paths, prompt, model, max_tokens)
            # Extract any JSON the AI included
            ai_extras = extract_json_block(text)
            return text, ai_extras
        except Exception as e:
            err = str(e)
            if "503" in err or "429" in err or "UNAVAILABLE" in err:
                wait = 10 * (attempt + 1)
                print(f"  Rate limited, waiting {wait}s...")
                time.sleep(wait)
            else:
                print(f"  Narrative generation failed: {e}")
                return None, {}

    print("  Could not generate narrative after 3 attempts.")
    return None, {}


# ---------------------------------------------------------------------------
# URL capture + scrape
# ---------------------------------------------------------------------------

def capture_and_scrape(url):
    """Capture 360 frames AND scrape specs from a Rare Carat URL."""
    tools_dir = os.path.dirname(os.path.abspath(__file__))

    print("--- Capturing 360 frames ---")
    result = subprocess.run(
        [sys.executable, os.path.join(tools_dir, "rc_capture_full.py"), url],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        print(f"Capture failed:\n{result.stderr}")
        sys.exit(1)

    frames_dir = None
    for line in result.stdout.splitlines():
        if "Output:" in line:
            parts = line.split("Output:")
            if len(parts) > 1:
                # Strip whitespace and trailing === from "=== Done! Output: /path ==="
                frames_dir = parts[1].strip().rstrip("/").rstrip("=").strip()
                break

    if not frames_dir:
        print(result.stdout)
        print("Could not determine output directory.")
        sys.exit(1)

    print("\n--- Scraping specs from listing ---")
    scraped = {}
    try:
        import asyncio
        sys.path.insert(0, tools_dir)
        from rc_scrape_specs import scrape_specs, format_specs_for_prompt

        scraped = asyncio.run(scrape_specs(url))
        specs_str = format_specs_for_prompt(scraped)
        print(f"Specs:\n{specs_str}")
    except Exception as e:
        print(f"Spec scraping failed ({e}), continuing without specs")
        specs_str = None

    return frames_dir, specs_str, scraped


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Diamond Analyzer v3 — Hybrid Pixel + AI Analysis"
    )
    parser.add_argument("source", nargs="?", help="Folder with diamond frames")
    parser.add_argument("--url", help="Rare Carat URL (auto-captures + scrapes specs)")
    parser.add_argument("--specs", help='Diamond specs string')
    parser.add_argument("--shape", default="oval", help="Diamond shape (default: oval)")
    parser.add_argument("--price", type=float, help="Asking price in USD")
    parser.add_argument("--json", action="store_true", help="JSON output only")
    parser.add_argument("-o", "--output", help="Output directory")
    parser.add_argument(
        "--narrative", action="store_true",
        help="Generate AI narrative report (requires API key)",
    )
    parser.add_argument(
        "--provider", default="gemini", choices=["gemini", "claude"],
        help="AI provider for narrative (default: gemini)",
    )
    parser.add_argument("--model", help="Model override for narrative")
    parser.add_argument("--max-tokens", type=int, default=4096)

    args = parser.parse_args()

    # Resolve source directory
    specs_str = args.specs
    scraped_data = {}
    if args.url:
        source_dir, scraped_specs, scraped_data = capture_and_scrape(args.url)
        if not specs_str and scraped_specs:
            specs_str = scraped_specs
        # Use scraped price if not provided via CLI
        if not args.price and scraped_data.get("price"):
            args.price = scraped_data["price"]
    elif args.source:
        source_dir = os.path.expanduser(args.source)
    else:
        parser.error("Provide a source folder or --url")

    if not os.path.isdir(source_dir):
        print(f"Error: {source_dir} is not a directory")
        sys.exit(1)

    frames = discover_frames(source_dir)
    if not frames:
        print(f"Error: No frames found in {source_dir}")
        sys.exit(1)

    print(f"Found {len(frames)} frames in {source_dir}")
    if specs_str:
        print(f"Specs: {specs_str}")
    print()

    # === STEP 1: Pixel Scoring (always runs, free, fast) ===
    print("--- Step 1: Pixel Measurement ---")
    metrics = measure_frames(source_dir)
    if not metrics:
        print("Error: Could not measure frames")
        sys.exit(1)

    pixel_scores = score_diamond(metrics, shape=args.shape)

    # === STEP 1b: Proportion Scoring (when specs available) ===
    prop_scores = None
    if specs_str:
        parsed_specs = parse_specs_string(specs_str)
        # Merge scraped structured data (more reliable than string parsing)
        if scraped_data:
            for k in ["depth", "table", "carat", "shape", "color", "clarity",
                       "polish", "symmetry", "fluorescence", "lw_ratio"]:
                if k in scraped_data and scraped_data[k] is not None:
                    val = scraped_data[k]
                    # Normalize string values to lowercase for scoring lookup
                    if isinstance(val, str) and k in ("polish", "symmetry", "fluorescence"):
                        val = val.lower()
                    parsed_specs[k] = val
        shape = parsed_specs.get("shape", args.shape)
        if isinstance(shape, str):
            shape = shape.lower()
        prop_scores = score_proportions(parsed_specs, shape=shape)

    out_dir = args.output or source_dir
    os.makedirs(out_dir, exist_ok=True)

    # Compute combined score
    combined_overall = pixel_scores["overall"]["score"]
    if prop_scores and "overall" in prop_scores:
        # Weight: 60% pixel (what you see), 40% proportions (what the numbers say)
        px = pixel_scores["overall"]["score"]
        pr = prop_scores["overall"]["score"]
        combined_overall = round(px * 0.6 + pr * 0.4, 1)

    if args.json and not args.narrative:
        output = {
            "source": source_dir,
            "specs": specs_str,
            "shape": args.shape,
            "frame_count": len(frames),
            "methodology": "hybrid_pixel_proportion",
            "raw_metrics": metrics,
            "pixel_scores": pixel_scores,
            "proportion_scores": prop_scores,
            "combined_overall": combined_overall,
        }
        print(json.dumps(output, indent=2))
        return

    # Print pixel report
    print_pixel_report(pixel_scores, metrics, specs=specs_str)
    save_pixel_report(
        pixel_scores, metrics,
        os.path.join(out_dir, "pixel_report.json"),
        specs=specs_str,
    )

    # === Generate Visual Report (always, free) ===
    print("\n--- Visual Report ---")
    try:
        visual_paths = generate_visual_report(source_dir, output_dir=out_dir)
        print(f"  Generated {len(visual_paths)} images in {out_dir}")
        if "light_performance" in str(visual_paths):
            print(f"  Composite: {os.path.join(out_dir, 'light_performance.jpg')}")
    except Exception as e:
        print(f"  Visual report failed: {e}")

    # Print proportion report
    if prop_scores:
        print_proportion_report(prop_scores, parsed_specs)

    # Print combined score
    if prop_scores and "overall" in prop_scores:
        px = pixel_scores["overall"]
        pr = prop_scores["overall"]
        print()
        print("=" * 60)
        print("  COMBINED SCORE")
        print("=" * 60)
        print(f"  Pixel (what you see):     {px['score']}/10")
        print(f"  Proportions (the math):   {pr['score']}/10")
        s = int(combined_overall)
        bar = "\u2588" * s + "\u2591" * (10 - s)
        from pixel_scoring import _grade_label, _buy_signal
        grade = _grade_label(combined_overall)
        signal = _buy_signal(combined_overall)
        print(f"  {'COMBINED':20s} {bar} {combined_overall}/10  ({grade})")
        print(f"  {'RECOMMENDATION':20s} {signal}")
        print("=" * 60)

    # === STEP 2: AI Narrative (optional, requires API key) ===
    if args.narrative:
        print("\n--- Step 2: AI Narrative ---")
        narrative_text, ai_extras = generate_narrative(
            frames, pixel_scores, metrics,
            specs=specs_str, price=args.price,
            provider=args.provider, model=args.model,
            max_tokens=args.max_tokens,
        )

        if narrative_text:
            save_text_report(narrative_text, os.path.join(out_dir, "narrative_report.txt"))

            # Merge AI extras (strengths, concerns) into pixel scores for full report
            if ai_extras:
                full_report = {**pixel_scores}
                for key in ["strengths", "concerns", "one_line_verdict", "best_for"]:
                    if key in ai_extras:
                        full_report[key] = ai_extras[key]

                save_json_report(
                    full_report,
                    metadata={
                        "source": source_dir,
                        "specs": specs_str,
                        "price": args.price,
                        "model": args.model or "gemini-3.8-flash",
                        "frame_count": len(frames),
                        "methodology": "hybrid_pixel_plus_narrative",
                    },
                    output_path=os.path.join(out_dir, "analysis_report.json"),
                )

                # Print AI insights
                if ai_extras.get("strengths"):
                    print("\n  STRENGTHS:")
                    for s in ai_extras["strengths"]:
                        print(f"    + {s}")
                if ai_extras.get("concerns"):
                    print("  CONCERNS:")
                    for c in ai_extras["concerns"]:
                        print(f"    - {c}")
                if ai_extras.get("one_line_verdict"):
                    print(f"\n  VERDICT: {ai_extras['one_line_verdict']}")
                if ai_extras.get("best_for"):
                    print(f"  BEST FOR: {ai_extras['best_for']}")
        else:
            print("  Narrative generation failed. Pixel scores are still valid.")

    print()


if __name__ == "__main__":
    main()
