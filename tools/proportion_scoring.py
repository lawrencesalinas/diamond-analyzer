"""
Diamond Proportion Scoring — Mathematical Cut Quality from GIA Numbers

Scores diamond proportions based on well-established gemological relationships
between crown angle, pavilion angle, table %, depth %, and light performance.

For OVAL diamonds, the key proportions are:
  - Depth %: ideal 59-62%, acceptable 58-64%
  - Table %: ideal 54-58%, acceptable 52-62%
  - L/W Ratio: personal preference, but affects light distribution
  - Polish/Symmetry: Excellent > Very Good > Good

For ROUND diamonds, additional factors:
  - Crown angle: ideal 34-35°, good 33.5-35.5°
  - Pavilion angle: ideal 40.6-40.8°, critical factor
  - Star length, lower half length

Sources:
  - GIA cut grading system
  - AGS angular spectrum evaluation
  - HCA (Holloway Cut Advisor) principles
  - Industry proportion windows from Rapaport, Pricescope
"""
import re


# ---------------------------------------------------------------------------
# Proportion windows for oval diamonds
# Format: list of (min, max, score) — first match wins
# ---------------------------------------------------------------------------

OVAL_DEPTH = [
    # (min%, max%, score)
    (59.0, 62.0, 10),   # Ideal window
    (58.0, 63.0, 8),    # Very good
    (57.0, 64.0, 6),    # Good
    (55.0, 66.0, 4),    # Fair
    (0.0, 100.0, 2),    # Outside all windows
]

OVAL_TABLE = [
    (54.0, 58.0, 10),   # Ideal
    (53.0, 60.0, 8),    # Very good
    (52.0, 62.0, 6),    # Good
    (50.0, 64.0, 4),    # Fair
    (0.0, 100.0, 2),
]

OVAL_LW_RATIO = [
    # Classic oval proportions
    (1.30, 1.45, 10),   # Classic ideal
    (1.25, 1.50, 9),    # Excellent range
    (1.20, 1.55, 7),    # Good — slightly chunky or elongated
    (1.15, 1.60, 5),    # Noticeable deviation
    (1.00, 2.00, 3),    # Extreme
]

# Round brilliant windows (based on GIA Excellent and AGS Ideal)
ROUND_DEPTH = [
    (59.0, 62.5, 10),
    (58.0, 63.0, 8),
    (57.0, 64.5, 6),
    (55.0, 66.0, 4),
    (0.0, 100.0, 2),
]

ROUND_TABLE = [
    (54.0, 57.0, 10),
    (53.0, 58.0, 8),
    (52.0, 60.0, 6),
    (50.0, 62.0, 4),
    (0.0, 100.0, 2),
]

ROUND_CROWN_ANGLE = [
    (34.0, 35.0, 10),    # Sweet spot
    (33.5, 35.5, 8),
    (33.0, 36.0, 6),
    (32.0, 37.0, 4),
    (0.0, 90.0, 2),
]

ROUND_PAVILION_ANGLE = [
    (40.6, 40.8, 10),    # Critical sweet spot
    (40.4, 41.0, 8),
    (40.0, 41.2, 6),
    (39.5, 41.6, 4),     # Light leakage starts
    (0.0, 90.0, 2),
]

# Polish / Symmetry grades
FINISH_GRADES = {
    "excellent": 10, "ex": 10, "ideal": 10, "super ideal": 10,
    "very good": 8, "vg": 8,
    "good": 6, "g": 6, "gd": 6,
    "fair": 4, "f": 4, "fr": 4,
    "poor": 2, "p": 2, "pr": 2,
}

# Fluorescence impact
FLUOR_SCORES = {
    "none": 10, "nil": 10,
    "faint": 9,
    "medium": 7, "medium blue": 7,
    "strong": 4, "strong blue": 4,
    "very strong": 2,
}


def _score_in_window(value, windows):
    """Score a value using proportion windows."""
    for min_val, max_val, score in windows:
        if min_val <= value <= max_val:
            return score
    return 2  # Default poor


def _grade_label(score):
    if score >= 9.5: return "Exceptional"
    if score >= 8.5: return "Excellent"
    if score >= 7.5: return "Very Good"
    if score >= 6.5: return "Good"
    if score >= 5.5: return "Above Average"
    if score >= 4.5: return "Average"
    if score >= 3.5: return "Below Average"
    if score >= 2.5: return "Poor"
    return "Very Poor"


def parse_specs_string(specs_str):
    """Parse a specs string into structured data."""
    specs = {}
    s = specs_str.lower()

    # Carat
    m = re.search(r"(\d+\.?\d*)\s*(?:ct|carat)", s)
    if m: specs["carat"] = float(m.group(1))

    # Depth %
    m = re.search(r"depth\s*:?\s*(\d+\.?\d*)%?", s)
    if m: specs["depth"] = float(m.group(1))

    # Table %
    m = re.search(r"table\s*:?\s*(\d+\.?\d*)%?", s)
    if m: specs["table"] = float(m.group(1))

    # L/W ratio
    m = re.search(r"l/?w\s*:?\s*(\d+\.?\d*)", s)
    if m: specs["lw_ratio"] = float(m.group(1))

    # Crown angle
    m = re.search(r"crown\s*(?:angle)?\s*:?\s*(\d+\.?\d*)°?", s)
    if m: specs["crown_angle"] = float(m.group(1))

    # Pavilion angle
    m = re.search(r"pavilion\s*(?:angle)?\s*:?\s*(\d+\.?\d*)°?", s)
    if m: specs["pavilion_angle"] = float(m.group(1))

    # Polish
    m = re.search(r"polish\s*:?\s*(excellent|very good|good|fair|poor|ideal)", s)
    if m: specs["polish"] = m.group(1)

    # Symmetry
    m = re.search(r"symmetry\s*:?\s*(excellent|very good|good|fair|poor|ideal)", s)
    if m: specs["symmetry"] = m.group(1)

    # Fluorescence
    m = re.search(r"fluor(?:escence)?\s*:?\s*(none|faint|medium|strong|very strong)", s)
    if m: specs["fluorescence"] = m.group(1)

    # Shape
    for shape in ["round", "oval", "cushion", "princess", "emerald",
                  "pear", "marquise", "radiant", "asscher", "heart"]:
        if shape in s:
            specs["shape"] = shape
            break

    # Color
    m = re.search(r"\b([D-Z])\b", specs_str)  # Case-sensitive on original
    if m: specs["color"] = m.group(1)

    # Clarity
    m = re.search(r"\b(FL|IF|VVS1|VVS2|VS1|VS2|SI1|SI2|I1|I2|I3)\b", specs_str)
    if m: specs["clarity"] = m.group(1)

    return specs


def score_proportions(specs, shape="oval"):
    """Score diamond proportions from parsed specs dict."""
    scores = {}
    scored_count = 0

    is_round = shape.lower() in ["round", "round brilliant"]
    is_oval = shape.lower() in ["oval", "marquise", "pear"]

    # Depth
    if "depth" in specs:
        windows = ROUND_DEPTH if is_round else OVAL_DEPTH
        s = _score_in_window(specs["depth"], windows)
        scores["depth"] = {
            "score": s, "grade": _grade_label(s),
            "value": specs["depth"],
            "ideal_range": "59-62%" if is_oval else "59-62.5%",
        }
        scored_count += 1

    # Table
    if "table" in specs:
        windows = ROUND_TABLE if is_round else OVAL_TABLE
        s = _score_in_window(specs["table"], windows)
        scores["table"] = {
            "score": s, "grade": _grade_label(s),
            "value": specs["table"],
            "ideal_range": "54-58%" if is_oval else "54-57%",
        }
        scored_count += 1

    # L/W Ratio (ovals only)
    if "lw_ratio" in specs and is_oval:
        s = _score_in_window(specs["lw_ratio"], OVAL_LW_RATIO)
        scores["lw_ratio"] = {
            "score": s, "grade": _grade_label(s),
            "value": specs["lw_ratio"],
            "ideal_range": "1.30-1.45",
        }
        scored_count += 1

    # Crown angle (rounds)
    if "crown_angle" in specs and is_round:
        s = _score_in_window(specs["crown_angle"], ROUND_CROWN_ANGLE)
        scores["crown_angle"] = {
            "score": s, "grade": _grade_label(s),
            "value": specs["crown_angle"],
            "ideal_range": "34.0-35.0°",
        }
        scored_count += 1

    # Pavilion angle (rounds)
    if "pavilion_angle" in specs and is_round:
        s = _score_in_window(specs["pavilion_angle"], ROUND_PAVILION_ANGLE)
        scores["pavilion_angle"] = {
            "score": s, "grade": _grade_label(s),
            "value": specs["pavilion_angle"],
            "ideal_range": "40.6-40.8°",
        }
        scored_count += 1

    # Polish
    if "polish" in specs:
        s = FINISH_GRADES.get(specs["polish"].lower(), 6)
        scores["polish"] = {"score": s, "grade": _grade_label(s), "value": specs["polish"]}
        scored_count += 1

    # Symmetry
    if "symmetry" in specs:
        s = FINISH_GRADES.get(specs["symmetry"].lower(), 6)
        scores["symmetry"] = {"score": s, "grade": _grade_label(s), "value": specs["symmetry"]}
        scored_count += 1

    # Fluorescence
    if "fluorescence" in specs:
        s = FLUOR_SCORES.get(specs["fluorescence"].lower(), 7)
        scores["fluorescence"] = {"score": s, "grade": _grade_label(s), "value": specs["fluorescence"]}
        scored_count += 1

    # Overall proportion score (average of available)
    if scored_count > 0:
        avg = sum(entry["score"] for entry in scores.values()) / scored_count
        avg = round(avg, 1)
        scores["overall"] = {
            "score": avg,
            "grade": _grade_label(avg),
            "categories_scored": scored_count,
        }

    return scores


def print_proportion_report(scores, specs):
    """Print proportion scoring report."""
    print()
    print("=" * 60)
    print("  PROPORTION SCORING — GIA REPORT MATHEMATICS")
    print("=" * 60)

    for cat in ["depth", "table", "lw_ratio", "crown_angle", "pavilion_angle",
                 "polish", "symmetry", "fluorescence"]:
        entry = scores.get(cat)
        if not entry:
            continue
        s = entry["score"]
        grade = entry["grade"]
        value = entry["value"]
        ideal = entry.get("ideal_range", "")
        bar = "\u2588" * s + "\u2591" * (10 - s)
        ideal_str = f" (ideal: {ideal})" if ideal else ""
        print(f"  {cat.upper():20s} {bar} {s:>2}/10  {value}{ideal_str}")

    overall = scores.get("overall")
    if overall:
        s = int(overall["score"])
        bar = "\u2588" * s + "\u2591" * (10 - s)
        print("-" * 60)
        print(f"  {'PROPORTIONS':20s} {bar} {overall['score']:>4}/10  ({overall['grade']})")
        print(f"  {'':20s} ({overall['categories_scored']} factors scored)")

    print("=" * 60)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Diamond Proportion Scorer — Mathematical cut quality"
    )
    parser.add_argument("specs", help="Specs string or 'interactive'")
    parser.add_argument("--shape", default="oval")
    parser.add_argument("--json", action="store_true")

    args = parser.parse_args()

    parsed = parse_specs_string(args.specs)
    shape = parsed.get("shape", args.shape)

    if not parsed:
        print("Could not parse any specs from input string")
        exit(1)

    print(f"Parsed specs: {parsed}")
    scores = score_proportions(parsed, shape=shape)

    if args.json:
        print(json.dumps({"parsed_specs": parsed, "scores": scores}, indent=2))
    else:
        print_proportion_report(scores, parsed)
