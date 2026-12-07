"""
Diamond Pixel Scoring Engine — Objective Visual Performance Metrics

Computes measurable pixel-based metrics from 360 rotation frames and maps
them to gemological scoring boundaries. These are OBJECTIVE measurements,
not AI opinions.

Metrics measured:
  - Brilliance: white light return (bright pixel ratio, mean brightness)
  - Scintillation: dynamic light play (frame-to-frame change)
  - Fire: spectral dispersion (saturated colored pixels)
  - Transparency: crystal clarity (edge sharpness / Laplacian variance)
  - Contrast: light distribution quality (Michelson contrast, uniformity)
  - Bow-tie: center darkness relative to overall (center brightness deficit)

Each metric is scored 1-10 using boundaries derived from gemological standards:
  - 9-10: Exceptional (top 10% of well-cut diamonds)
  - 7-8:  Very Good (most well-cut diamonds fall here)
  - 5-6:  Good (acceptable, minor issues)
  - 3-4:  Fair (noticeable problems)
  - 1-2:  Poor (significant visual problems)

IMPORTANT: Scores are based on pixel measurements from vendor 360 videos.
Different vendors use different lighting rigs, which affects absolute values.
Scores are most reliable when comparing diamonds from the SAME vendor.
"""
import cv2
import numpy as np
import glob
import json
import os


# ---------------------------------------------------------------------------
# Scoring boundaries
# ---------------------------------------------------------------------------
# These map measured values → 1-10 scores.
# Format: list of (threshold, score) tuples, checked top-down.
# Derived from analysis of known-good and known-bad diamonds on Rare Carat.
# Will be refined as more reference diamonds are analyzed.

SCORING_RULES = {
    # Brilliance: % of stone pixels above brightness 200
    # Good diamonds: 0.5-0.9, Bad diamonds: 0.05-0.15
    "brilliance": {
        "metric": "white_ratio_200",
        "thresholds": [
            (0.80, 10),  # Exceptional — almost all bright
            (0.65, 9),   # Excellent
            (0.50, 8),   # Very Good
            (0.35, 7),   # Good
            (0.25, 6),   # Above Average
            (0.18, 5),   # Average
            (0.12, 4),   # Below Average
            (0.08, 3),   # Poor
            (0.04, 2),   # Very Poor
            (0.00, 1),   # Dead
        ],
        "description": "White light return — percentage of bright areas across rotation",
    },

    # Scintillation: average pixel change between consecutive frames
    # Higher = more dynamic sparkle
    "scintillation": {
        "metric": "avg_delta",
        "thresholds": [
            (30.0, 10),  # Explosive sparkle
            (22.0, 9),
            (16.0, 8),
            (13.0, 7),   # Good dynamic play
            (11.0, 6),
            (9.0, 5),
            (7.0, 4),
            (5.0, 3),
            (3.0, 2),
            (0.0, 1),
        ],
        "description": "Dynamic light play — how much the pattern changes during rotation",
    },

    # Fire: % of stone pixels that are saturated + bright (colored flashes)
    # Even small amounts of fire are significant
    "fire": {
        "metric": "fire_ratio",
        "thresholds": [
            (0.050, 10),  # Exceptional fire
            (0.030, 9),
            (0.020, 8),
            (0.015, 7),
            (0.010, 6),
            (0.008, 5),   # Moderate
            (0.005, 4),
            (0.003, 3),
            (0.001, 2),
            (0.000, 1),
        ],
        "description": "Spectral dispersion — colored rainbow flashes during rotation",
    },

    # Transparency: edge sharpness via Laplacian variance
    # Crisp facet edges = clean crystal, hazy = milky/cloudy
    # NOTE: This metric is tricky — very high values can indicate harsh contrast
    # rather than good transparency. Best range is 80-180.
    "transparency": {
        "metric": "edge_sharpness",
        "thresholds": [
            (160.0, 10),  # Ultra-crisp
            (140.0, 9),
            (120.0, 8),
            (100.0, 7),
            (80.0, 6),
            (60.0, 5),
            (40.0, 4),
            (25.0, 3),
            (10.0, 2),
            (0.0, 1),
        ],
        "description": "Crystal clarity — sharpness of facet edges and light transitions",
    },

    # Overall brightness: mean pixel value within stone
    "brightness_level": {
        "metric": "mean_brightness",
        "thresholds": [
            (210.0, 10),
            (200.0, 9),
            (195.0, 8),
            (190.0, 7),
            (185.0, 6),
            (178.0, 5),
            (170.0, 4),
            (160.0, 3),
            (145.0, 2),
            (0.0, 1),
        ],
        "description": "Overall brightness level of the stone face-up",
    },
}

# Bow-tie scoring is special — uses center_brightness_deficit
# Positive = center darker than overall (potential bow-tie)
# Negative = center brighter (no bow-tie at all)
BOWTIE_RULES = {
    "metric": "center_brightness_deficit",
    "description": "Bow-tie darkness — center brightness relative to overall stone",
    # Bow-tie uses inverse scoring: LOWER deficit = BETTER score
    # NOTE: ALL ovals have some center darkening from pavilion main reflections.
    # A deficit of 5-10 is completely normal and expected. Only penalize heavily
    # when deficit exceeds ~12-15 (a real, persistent bow-tie problem).
    "boundaries": [
        # (max_deficit, score) — if deficit <= max, assign this score
        (-999, 10),   # Any negative = center brighter = no bow-tie at all
        (3.0, 9),     # Very even distribution
        (6.0, 8),     # Mild — normal facet contrast, good oval
        (9.0, 7),     # Moderate — expected for most ovals, still fine
        (12.0, 6),    # Noticeable — getting into real bow-tie territory
        (16.0, 5),    # Moderate-heavy bow-tie
        (20.0, 4),    # Heavy — problematic
        (25.0, 3),    # Severe
        (32.0, 2),    # Very severe
    ],
}


# Category weights for overall score
# Brilliance (white_ratio_200) is our strongest discriminator — give it most weight.
# Bow-tie measurement is noisy so weight it lower.
WEIGHTS = {
    "brilliance": 0.35,
    "scintillation": 0.15,
    "fire": 0.10,
    "transparency": 0.10,
    "brightness_level": 0.15,
    "bowtie": 0.15,
}

# For non-oval shapes, redistribute bow-tie weight
WEIGHTS_NON_OVAL = {
    "brilliance": 0.35,
    "scintillation": 0.20,
    "fire": 0.15,
    "transparency": 0.15,
    "brightness_level": 0.15,
    "bowtie": 0.00,
}


def _score_from_thresholds(value, thresholds):
    """Map a measured value to a 1-10 score using threshold list."""
    for threshold, score in thresholds:
        if value >= threshold:
            return score
    return 1


def _grade_label(score):
    """Convert numeric score to grade label."""
    if score >= 9.5: return "Exceptional"
    if score >= 8.5: return "Excellent"
    if score >= 7.5: return "Very Good"
    if score >= 6.5: return "Good"
    if score >= 5.5: return "Above Average"
    if score >= 4.5: return "Average"
    if score >= 3.5: return "Below Average"
    if score >= 2.5: return "Poor"
    return "Very Poor"


def _buy_signal(score):
    """Convert overall score to buy recommendation."""
    if score >= 8.5: return "Strong Buy"
    if score >= 7.5: return "Buy"
    if score >= 6.0: return "Neutral"
    if score >= 4.5: return "Caution"
    return "Avoid"


# ---------------------------------------------------------------------------
# Pixel measurement
# ---------------------------------------------------------------------------

def measure_frames(source_dir):
    """Extract all pixel metrics from rotation frames."""
    paths = sorted(glob.glob(os.path.join(source_dir, "f*.jpg")))
    if not paths:
        # Try frame_*.jpg pattern
        paths = sorted(glob.glob(os.path.join(source_dir, "frame_*.jpg")))
        if len(paths) > 20:
            step = len(paths) // 9
            paths = [paths[i * step] for i in range(9)]
    if not paths:
        return None

    frames = [cv2.imread(p) for p in paths]
    grays = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in frames]
    hsvs = [cv2.cvtColor(f, cv2.COLOR_BGR2HSV) for f in frames]

    # Segment stone from background
    blur = cv2.GaussianBlur(grays[0], (5, 5), 0)
    _, mask = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, k)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, k)
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return None
    biggest = max(cnts, key=cv2.contourArea)
    mask = np.zeros_like(mask)
    cv2.drawContours(mask, [biggest], -1, 255, -1)

    coords = cv2.findNonZero(mask)
    if coords is None:
        return None
    x, y, w, h = cv2.boundingRect(coords)
    stone_area = cv2.countNonZero(mask)

    # Center zone mask
    cm = np.zeros_like(mask)
    my, mx = int(h * 0.3), int(w * 0.25)
    cm[y + my:y + h - my, x + mx:x + w - mx] = 255
    cm = cv2.bitwise_and(cm, mask)

    # Brilliance
    mean_brightness = np.mean([cv2.mean(g, mask=mask)[0] for g in grays])
    white_ratio_200 = np.mean(
        [np.sum(g[mask > 0] > 200) / stone_area for g in grays]
    )
    dark_ratio = np.mean(
        [np.sum(g[mask > 0] < 80) / stone_area for g in grays]
    )

    # Scintillation
    deltas = [
        cv2.mean(cv2.absdiff(grays[i], grays[i + 1]), mask=mask)[0]
        for i in range(len(grays) - 1)
    ]
    avg_delta = np.mean(deltas)
    max_delta = np.max(deltas)

    # Fire
    fire_ratios = []
    for hsv in hsvs:
        s, v = hsv[:, :, 1], hsv[:, :, 2]
        fire_px = ((s > 40) & (v > 120) & (mask > 0))
        fire_ratios.append(np.sum(fire_px) / stone_area)
    fire_ratio = np.mean(fire_ratios)
    max_fire = np.max(fire_ratios)

    # Transparency (edge sharpness)
    edge_scores = []
    for g in grays:
        lap = cv2.Laplacian(g, cv2.CV_64F)
        edge_scores.append(np.var(lap[mask > 0]))
    edge_sharpness = np.mean(edge_scores)

    # Contrast
    contrasts = []
    for g in grays:
        sp = g[mask > 0].astype(float)
        if sp.max() > sp.min():
            contrasts.append((sp.max() - sp.min()) / (sp.max() + sp.min()))
    avg_contrast = np.mean(contrasts)

    # Bow-tie: center brightness deficit
    center_brights = [cv2.mean(g, mask=cm)[0] for g in grays]
    overall_brights = [cv2.mean(g, mask=mask)[0] for g in grays]
    center_brightness_deficit = np.mean(
        [o - c for o, c in zip(overall_brights, center_brights)]
    )

    # Brightness uniformity
    bright_uniformity = np.mean([np.std(g[mask > 0].astype(float)) for g in grays])

    return {
        "frame_count": len(frames),
        "stone_area_px": int(stone_area),
        "mean_brightness": float(mean_brightness),
        "white_ratio_200": float(white_ratio_200),
        "dark_ratio": float(dark_ratio),
        "bright_uniformity": float(bright_uniformity),
        "avg_delta": float(avg_delta),
        "max_delta": float(max_delta),
        "fire_ratio": float(fire_ratio),
        "max_fire": float(max_fire),
        "edge_sharpness": float(edge_sharpness),
        "avg_contrast": float(avg_contrast),
        "center_brightness_deficit": float(center_brightness_deficit),
    }


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------

def score_diamond(metrics, shape="oval"):
    """Score a diamond from its pixel metrics. Returns scored categories + overall."""
    scores = {}

    # Score each category
    for cat, rules in SCORING_RULES.items():
        metric_key = rules["metric"]
        value = metrics.get(metric_key, 0)
        s = _score_from_thresholds(value, rules["thresholds"])
        scores[cat] = {
            "score": s,
            "grade": _grade_label(s),
            "measured_value": round(value, 4),
            "metric": metric_key,
            "description": rules["description"],
        }

    # Bow-tie (only for applicable shapes)
    is_fancy = shape.lower() in ["oval", "marquise", "pear"]
    bt_value = metrics.get("center_brightness_deficit", 0)

    # Inverse scoring: lower deficit = better
    bt_score = 1  # default worst
    for max_deficit, score in BOWTIE_RULES["boundaries"]:
        if bt_value <= max_deficit:
            bt_score = score
            break

    scores["bowtie"] = {
        "score": bt_score,
        "grade": _grade_label(bt_score),
        "measured_value": round(bt_value, 2),
        "metric": "center_brightness_deficit",
        "description": BOWTIE_RULES["description"],
        "applies": is_fancy,
    }

    # Overall weighted score
    weights = WEIGHTS if is_fancy else WEIGHTS_NON_OVAL
    total_weight = sum(w for cat, w in weights.items() if w > 0)
    weighted_sum = sum(
        scores[cat]["score"] * w
        for cat, w in weights.items()
        if w > 0 and cat in scores
    )
    overall = round(weighted_sum / total_weight, 1)

    scores["overall"] = {
        "score": overall,
        "grade": _grade_label(overall),
        "buy_signal": _buy_signal(overall),
    }

    return scores


def print_pixel_report(scores, metrics, specs=None):
    """Print a visual terminal report."""
    print()
    print("=" * 60)
    print("  DIAMOND PIXEL ANALYSIS — OBJECTIVE MEASUREMENTS")
    print("=" * 60)
    if specs:
        print(f"  Specs: {specs}")
        print()

    categories = ["brilliance", "scintillation", "fire", "transparency",
                   "brightness_level", "bowtie"]

    for cat in categories:
        entry = scores.get(cat, {})
        if not entry:
            continue
        if cat == "bowtie" and not entry.get("applies", True):
            continue
        s = entry["score"]
        grade = entry["grade"]
        measured = entry.get("measured_value", "")
        bar = "\u2588" * s + "\u2591" * (10 - s)
        print(f"  {cat.upper():20s} {bar} {s:>2}/10  ({grade})")
        print(f"  {'':20s} measured: {measured}")

    overall = scores.get("overall", {})
    if overall:
        s = int(overall["score"])
        print("-" * 60)
        bar = "\u2588" * s + "\u2591" * (10 - s)
        print(f"  {'OVERALL':20s} {bar} {overall['score']:>4}/10  ({overall['grade']})")
        print(f"  {'BUY SIGNAL':20s} {overall['buy_signal']}")

    print()
    print("  NOTE: Scores are pixel-based measurements, not AI opinions.")
    print("  Most reliable when comparing diamonds from the same vendor.")
    print("=" * 60)


def save_pixel_report(scores, metrics, output_path, specs=None):
    """Save JSON report."""
    from datetime import datetime
    report = {
        "analysis_type": "pixel_measurement",
        "analysis_date": datetime.now().isoformat(),
        "specs": specs,
        "raw_metrics": metrics,
        "scores": scores,
        "methodology": "Objective pixel measurements from 360 rotation frames. "
                       "Not AI opinion. See pixel_scoring.py for scoring boundaries.",
    }
    with open(output_path, "w") as f:
        json.dump(report, f, indent=2)
    print(f"  Saved: {output_path}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Diamond Pixel Scorer — Objective visual measurements"
    )
    parser.add_argument("source", help="Folder with diamond rotation frames")
    parser.add_argument("--specs", help="Diamond specs string")
    parser.add_argument("--shape", default="oval", help="Diamond shape (default: oval)")
    parser.add_argument("--json", action="store_true", help="JSON output only")
    parser.add_argument("-o", "--output", help="Output directory for reports")

    args = parser.parse_args()
    source = os.path.expanduser(args.source)

    if not os.path.isdir(source):
        print(f"Error: {source} is not a directory")
        exit(1)

    print(f"Measuring {source} ...")
    metrics = measure_frames(source)
    if not metrics:
        print("Error: No frames found")
        exit(1)

    scores = score_diamond(metrics, shape=args.shape)

    if args.json:
        print(json.dumps({"metrics": metrics, "scores": scores}, indent=2))
    else:
        print_pixel_report(scores, metrics, specs=args.specs)
        if args.output:
            os.makedirs(args.output, exist_ok=True)
            save_pixel_report(
                scores, metrics,
                os.path.join(args.output, "pixel_report.json"),
                specs=args.specs,
            )
