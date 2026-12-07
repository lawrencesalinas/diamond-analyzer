"""
Diamond AI Comparator — Side-by-Side Analysis

Compare 2-3 diamonds using AI vision. Sends all diamonds' frames
in one API call for direct head-to-head grading.

Supports Gemini (free, default) and Claude (paid) backends.

Usage:
    python ai_compare.py ~/Desktop/d3_G_VVS1/ ~/Desktop/d4_H_IF/
    python ai_compare.py ~/Desktop/d3_G_VVS1/ ~/Desktop/d4_H_IF/ --prices 8500 9200
    python ai_compare.py ~/Desktop/d3_G_VVS1/ ~/Desktop/d4_H_IF/ --labels "G VVS1" "H IF"
    python ai_compare.py ~/Desktop/d3_G_VVS1/ ~/Desktop/d4_H_IF/ --provider claude
"""
import argparse
import base64
import json
import os
import sys

from ai_analyze import discover_frames
from ai_prompts import COMPARISON_SYSTEM_PROMPT
from ai_report import (
    extract_json_block,
    save_text_report,
    save_json_report,
    print_comparison_summary,
)


# ---------------------------------------------------------------------------
# Gemini backend
# ---------------------------------------------------------------------------

def compare_with_gemini(
    diamond_sets: list[dict],
    system_prompt: str,
    model: str = "gemini-3.8-flash",
    max_tokens: int = 8192,
) -> str:
    """Send all diamonds' frames to Gemini for comparison."""
    from google import genai
    from google.genai import types
    from PIL import Image

    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        print("Error: Set GEMINI_API_KEY or GOOGLE_API_KEY environment variable")
        print("Get a free key at: https://aistudio.google.com/apikey")
        sys.exit(1)

    client = genai.Client(api_key=api_key)

    content_parts = []
    for diamond in diamond_sets:
        label = diamond["label"]
        content_parts.append(types.Part.from_text(text=f"\n=== {label} ==="))
        if diamond.get("price"):
            content_parts.append(types.Part.from_text(text=f"Asking price: ${diamond['price']:,.0f}"))
        if diamond.get("specs"):
            content_parts.append(types.Part.from_text(text=f"Specs: {diamond['specs']}"))

        for path in diamond["frames"]:
            frame_name = os.path.basename(path)
            ext = os.path.splitext(path)[1].lower()
            mime = {".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                    ".png": "image/png", ".webp": "image/webp"}.get(ext, "image/jpeg")
            content_parts.append(types.Part.from_text(text=f"{label} — {frame_name}:"))
            with open(path, "rb") as f_img:
                content_parts.append(types.Part.from_bytes(data=f_img.read(), mime_type=mime))

    content_parts.append(types.Part.from_text(
        text="Compare these diamonds using all rotation frames. "
             "Provide individual grades and a direct head-to-head comparison."
    ))

    total = sum(len(d["frames"]) for d in diamond_sets)
    print(f"Sending {total} frames ({len(diamond_sets)} diamonds) to {model}...")
    response = client.models.generate_content(
        model=model,
        contents=content_parts,
        config=types.GenerateContentConfig(
            system_instruction=system_prompt,
            max_output_tokens=max_tokens,
        ),
    )
    return response.text


# ---------------------------------------------------------------------------
# Claude backend
# ---------------------------------------------------------------------------

def compare_with_claude(
    diamond_sets: list[dict],
    system_prompt: str,
    model: str = "claude-sonnet-4-20250514",
    max_tokens: int = 8192,
) -> str:
    """Send all diamonds' frames to Claude for comparison."""
    import anthropic

    client = anthropic.Anthropic()

    content = []
    for diamond in diamond_sets:
        label = diamond["label"]
        content.append({"type": "text", "text": f"\n=== {label} ==="})
        if diamond.get("price"):
            content.append({"type": "text", "text": f"Asking price: ${diamond['price']:,.0f}"})
        if diamond.get("specs"):
            content.append({"type": "text", "text": f"Specs: {diamond['specs']}"})

        for path in diamond["frames"]:
            frame_name = os.path.basename(path)
            with open(path, "rb") as f:
                image_data = base64.standard_b64encode(f.read()).decode("utf-8")
            ext = os.path.splitext(path)[1].lower()
            media_type = {
                ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                ".png": "image/png", ".webp": "image/webp",
            }.get(ext, "image/jpeg")

            content.append({"type": "text", "text": f"{label} — {frame_name}:"})
            content.append({
                "type": "image",
                "source": {"type": "base64", "media_type": media_type, "data": image_data},
            })

    content.append({
        "type": "text",
        "text": "Compare these diamonds using all rotation frames. "
                "Provide individual grades and a direct head-to-head comparison.",
    })

    total = sum(len(d["frames"]) for d in diamond_sets)
    print(f"Sending {total} frames ({len(diamond_sets)} diamonds) to {model}...")
    response = client.messages.create(
        model=model, max_tokens=max_tokens, system=system_prompt,
        messages=[{"role": "user", "content": content}],
    )
    return response.content[0].text


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def compare_diamonds(
    diamond_sets: list[dict],
    provider: str = "gemini",
    model: str | None = None,
    max_tokens: int = 8192,
) -> str:
    """Run comparison with the selected AI provider."""
    n = len(diamond_sets)
    system = COMPARISON_SYSTEM_PROMPT.format(n=n)

    if provider == "gemini":
        return compare_with_gemini(
            diamond_sets, system,
            model=model or "gemini-3.8-flash",
            max_tokens=max_tokens,
        )
    elif provider == "claude":
        return compare_with_claude(
            diamond_sets, system,
            model=model or "claude-sonnet-4-20250514",
            max_tokens=max_tokens,
        )
    else:
        print(f"Unknown provider: {provider}")
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description="Diamond AI Comparator — Side-by-side analysis via AI Vision"
    )
    parser.add_argument("folders", nargs="+", help="2+ folders containing diamond frame images")
    parser.add_argument("--prices", type=float, nargs="+", help="Asking prices (same order as folders)")
    parser.add_argument("--specs", nargs="+", help="Specs for each diamond")
    parser.add_argument("--labels", nargs="+", help="Display names (default: folder names)")
    parser.add_argument("-o", "--output", help="Output directory for reports")
    parser.add_argument(
        "--provider", default="gemini", choices=["gemini", "claude"],
        help="AI provider: gemini (free, default) or claude (paid)",
    )
    parser.add_argument("--model", help="Model override")
    parser.add_argument("--max-tokens", type=int, default=8192)

    args = parser.parse_args()

    if len(args.folders) < 2:
        parser.error("Need at least 2 diamond folders to compare")
    if len(args.folders) > 3:
        parser.error("Max 3 diamonds per comparison (API image limits)")

    diamond_sets = []
    for i, folder in enumerate(args.folders):
        folder = os.path.expanduser(folder)
        if not os.path.isdir(folder):
            print(f"Error: {folder} is not a directory")
            sys.exit(1)

        frames = discover_frames(folder)
        if not frames:
            print(f"Error: No frames found in {folder}")
            sys.exit(1)

        label = (
            args.labels[i] if args.labels and i < len(args.labels)
            else os.path.basename(folder.rstrip("/"))
        )
        price = args.prices[i] if args.prices and i < len(args.prices) else None
        specs = args.specs[i] if args.specs and i < len(args.specs) else None

        diamond_sets.append({
            "label": label, "frames": frames,
            "price": price, "specs": specs,
        })
        print(f"  {label}: {len(frames)} frames" + (f" (${price:,.0f})" if price else ""))

    response_text = compare_diamonds(
        diamond_sets, provider=args.provider,
        model=args.model, max_tokens=args.max_tokens,
    )

    grades = extract_json_block(response_text)
    out_dir = args.output or os.path.expanduser(args.folders[0])
    model_used = args.model or ("gemini-3.8-flash" if args.provider == "gemini" else "claude-sonnet-4-20250514")

    print(f"\nSaving reports to {out_dir}/")
    save_text_report(response_text, os.path.join(out_dir, "comparison_report.txt"))
    save_json_report(
        grades,
        metadata={
            "source": [os.path.expanduser(f) for f in args.folders],
            "labels": [d["label"] for d in diamond_sets],
            "model": model_used,
            "frame_count": sum(len(d["frames"]) for d in diamond_sets),
        },
        output_path=os.path.join(out_dir, "comparison_report.json"),
    )
    print_comparison_summary(grades)


if __name__ == "__main__":
    main()
