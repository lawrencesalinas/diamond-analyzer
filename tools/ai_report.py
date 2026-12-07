"""
Report parsing and formatting for diamond AI analysis.

Extracts structured JSON from Claude's response, saves text and JSON reports,
and prints a visual terminal summary with score bars.
"""
import json
import os
import re
from datetime import datetime


CATEGORIES = [
    "bowtie", "brilliance", "fire", "scintillation", "transparency",
]

# Legacy categories from v1 (still display if present)
LEGACY_CATEGORIES = [
    "symmetry", "color", "inclusions", "cut_quality",
]


def extract_json_block(response_text: str) -> dict:
    """Extract the JSON block from Claude's fenced ```json ``` response."""
    match = re.search(r"```json\s*(.*?)\s*```", response_text, re.DOTALL)
    if not match:
        return {}

    raw = match.group(1)

    # Try direct parse first
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass

    # Common fixups: trailing commas before } or ]
    fixed = re.sub(r",\s*([}\]])", r"\1", raw)
    try:
        return json.loads(fixed)
    except json.JSONDecodeError:
        pass

    # Last resort: try to find the outermost { }
    brace_match = re.search(r"\{.*\}", fixed, re.DOTALL)
    if brace_match:
        try:
            return json.loads(brace_match.group(0))
        except json.JSONDecodeError:
            pass

    return {}


def save_text_report(response_text: str, output_path: str):
    """Save the full text analysis (stripped of JSON block) as a .txt file."""
    # Remove the JSON block for the readable text version
    text = re.sub(r"```json\s*.*?\s*```", "", response_text, flags=re.DOTALL).strip()
    with open(output_path, "w") as f:
        f.write(text)
    print(f"  Text report: {output_path}")


def save_json_report(grades: dict, metadata: dict, output_path: str):
    """Save structured JSON report with metadata."""
    report = {
        "analysis_date": datetime.now().isoformat(),
        "source_folder": metadata.get("source"),
        "diamond_specs": metadata.get("specs"),
        "asking_price": metadata.get("price"),
        "model_used": metadata.get("model"),
        "frame_count": metadata.get("frame_count"),
        "grades": grades,
    }
    with open(output_path, "w") as f:
        json.dump(report, f, indent=2)
    print(f"  JSON report: {output_path}")


def print_summary(grades: dict):
    """Print a visual terminal summary with score bars."""
    print()
    print("=" * 60)
    print("  DIAMOND ANALYSIS SUMMARY")
    print("=" * 60)

    all_cats = CATEGORIES + LEGACY_CATEGORIES
    for cat in all_cats:
        entry = grades.get(cat, {})
        if not entry:
            continue
        score = int(entry.get("score", 0))
        grade = entry.get("grade", entry.get("severity", "N/A"))
        conf = entry.get("confidence", "")
        conf_tag = f" [{conf}]" if conf and conf != "high" else ""
        bar = "\u2588" * score + "\u2591" * (10 - score)
        print(f"  {cat.upper():20s} {bar} {score:>2}/10  ({grade}){conf_tag}")

    overall = grades.get("overall", {})
    if overall:
        print("-" * 60)
        score = int(overall.get("score", 0))
        grade = overall.get("grade", "N/A")
        rec = overall.get("recommendation", overall.get("buy_signal", "N/A"))
        verdict = overall.get("verdict", "N/A")
        perf = overall.get("performance_vs_paper", "")
        bar = "\u2588" * score + "\u2591" * (10 - score)
        print(f"  {'OVERALL':20s} {bar} {score:>2}/10  ({grade})")
        print(f"  BUY SIGNAL:        {rec}")
        if perf:
            print(f"  vs PAPER GRADE:    {perf}")
        print(f"  VERDICT:           {verdict}")

    # Strengths and red flags
    strengths = grades.get("strengths", [])
    concerns = grades.get("concerns", grades.get("red_flags", []))
    if strengths:
        print()
        print("  STRENGTHS:")
        for s in strengths:
            print(f"    + {s}")
    if concerns:
        print("  CONCERNS:")
        for c in concerns:
            print(f"    - {c}")

    # Price analysis if present
    price = grades.get("price_analysis", {})
    if price:
        print()
        print("  PRICE ANALYSIS:")
        if price.get("fair_wholesale_range"):
            print(f"    Wholesale range: {price['fair_wholesale_range']}")
        if price.get("retail_range"):
            print(f"    Retail range:    {price['retail_range']}")
        if price.get("broker_margin"):
            print(f"    Broker margin:   {price['broker_margin']}")
        if price.get("value_rating"):
            print(f"    Value rating:    {price['value_rating']}")
        if price.get("summary"):
            print(f"    Summary:         {price['summary']}")

    print("=" * 60)


def print_comparison_summary(grades: dict):
    """Print a visual comparison summary for multiple diamonds."""
    diamonds = grades.get("diamonds", {})
    if not diamonds:
        print("No comparison data found.")
        return

    labels = list(diamonds.keys())

    print()
    print("=" * 70)
    print("  DIAMOND COMPARISON")
    print("=" * 70)

    # Header
    header = f"  {'CATEGORY':20s}"
    for label in labels:
        header += f" {label:>15s}"
    print(header)
    print("-" * 70)

    # Rows
    for cat in CATEGORIES:
        row = f"  {cat.upper():20s}"
        for label in labels:
            entry = diamonds[label].get(cat, {})
            score = int(entry.get("score", 0))
            grade = entry.get("grade", "?")
            row += f" {score:>2}/10 ({grade[:2]:>2s})"
        print(row)

    # Overall
    print("-" * 70)
    row = f"  {'OVERALL':20s}"
    for label in labels:
        entry = diamonds[label].get("overall", {})
        score = int(entry.get("score", 0))
        grade = entry.get("grade", "?")
        row += f" {score:>2}/10 ({grade[:2]:>2s})"
    print(row)

    # Winner
    winner = grades.get("winner", "N/A")
    value_pick = grades.get("value_pick", "N/A")
    verdict = grades.get("verdict", "N/A")
    print()
    print(f"  WINNER:     {winner}")
    print(f"  VALUE PICK: {value_pick}")
    print(f"  VERDICT:    {verdict}")
    print("=" * 70)
