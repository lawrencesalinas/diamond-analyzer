"""
Diamond Analyzer — Streamlit Web Application

Usage:
    /opt/anaconda3/bin/python3 -m streamlit run app.py
"""

import asyncio
import base64
import glob
import os
import subprocess
import sys
import tempfile

import html as html_module
import streamlit as st

# ---------------------------------------------------------------------------
# Page config
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="Diamond Analyzer",
    page_icon="💎",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ---------------------------------------------------------------------------
# Ensure tools directory is on the path
# ---------------------------------------------------------------------------
TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

from pixel_scoring import measure_frames, score_diamond, _grade_label, _buy_signal
from proportion_scoring import parse_specs_string, score_proportions
from visual_report import generate_visual_report
from rc_scrape_specs import scrape_specs, format_specs_for_prompt

# Example diamond URL for "Try an Example" button
EXAMPLE_URL = "https://www.rarecarat.com/diamond/149777208"

# ---------------------------------------------------------------------------
# Metric explanations (for hover tooltips) — plain English
# ---------------------------------------------------------------------------
METRIC_HELP = {
    "brilliance": (
        "Brilliance",
        "How much white light bounces back to your eye. This is the #1 thing "
        "most people notice — a brilliant diamond looks bright, alive, and sparkly."
    ),
    "scintillation": (
        "Sparkle",
        "How much the light pattern flashes as the diamond moves. High sparkle "
        "means lots of on-off flashing as you tilt your hand — the 'wow' factor."
    ),
    "fire": (
        "Fire",
        "The rainbow color flashes (red, blue, green) you see under spotlights "
        "and candlelight. Note: studio lighting in vendor photos suppresses fire, "
        "so this score may understate real-world fire."
    ),
    "transparency": (
        "Clarity",
        "How sharp and crisp the facet edges appear. A transparent diamond looks "
        "glassy and clean, not hazy or milky."
    ),
    "brightness_level": (
        "Overall Brightness",
        "The raw brightness level of the diamond across all angles. A bright "
        "diamond catches your eye from across the room."
    ),
    "bowtie": (
        "Bow-Tie",
        "A dark band across the center of oval diamonds. ALL ovals have some — "
        "it's physics. A mild bow-tie (7+) adds contrast and life. A heavy one "
        "(3-4) looks like a dark stripe through the middle."
    ),
    "depth": (
        "Depth",
        "How deep the diamond is relative to its width. For ovals, 59-62% is ideal. "
        "Too deep means light leaks out the bottom instead of back to your eye."
    ),
    "table": (
        "Table",
        "The flat top facet size. For ovals, 54-58% is ideal. Bigger table = more "
        "brilliance but less fire. Smaller table = more fire but slightly dimmer."
    ),
    "lw_ratio": (
        "Length/Width",
        "How elongated the oval looks. 1.30-1.45 is classic. Under 1.25 looks "
        "chunky. Over 1.55 looks stretched. This is personal preference."
    ),
    "polish": (
        "Polish",
        "How smooth the surface is. Excellent means no visible defects even "
        "under 10x magnification. Very Good is still great for the naked eye."
    ),
    "symmetry": (
        "Symmetry",
        "How precisely the facets align. Excellent means perfect placement. "
        "Affects how evenly light returns across the stone."
    ),
    "fluorescence": (
        "Fluorescence",
        "How the diamond glows under UV light. None is safest. Faint is fine. "
        "Strong can make diamonds look hazy — approach with caution."
    ),
}


# ---------------------------------------------------------------------------
# Custom CSS
# ---------------------------------------------------------------------------
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Cormorant+Garamond:wght@300;400;500;600&family=Inter:wght@200;300;400;500;600&display=swap');

    /* === GLOBALS === */
    :root {
        --gold: #B8A88A;
        --gold-light: #C8BBAA;
        --gold-dark: #9E9070;
        --bg-deep: #111111;
        --bg-card: #191919;
        --bg-card-hover: #1e1e1e;
        --border-subtle: #2a2a2a;
        --border-gold: rgba(184, 168, 138, 0.3);
        --text-white: #f0ece4;
        --text-body: #b5afa9;
        --text-muted: #9a9490;
        --rose-muted: #c47a7a;
    }

    /* Base overrides */
    .stApp {
        background-color: var(--bg-deep) !important;
    }
    .block-container {
        padding-top: 1rem;
        max-width: 1100px;
    }

    /* Remove Streamlit branding */
    #MainMenu, footer, header { visibility: hidden; }

    /* ===== HERO ===== */
    .lux-hero {
        text-align: center !important;
        padding: 3.5rem 1rem 2.5rem 1rem;
        display: flex;
        flex-direction: column;
        align-items: center;
    }
    .lux-hero-eyebrow {
        font-family: 'Inter', sans-serif;
        font-size: 0.7rem;
        font-weight: 400;
        letter-spacing: 4px;
        text-transform: uppercase;
        color: var(--gold);
        margin-bottom: 1.5rem;
    }
    .lux-hero-headline {
        font-family: 'Cormorant Garamond', serif;
        font-size: 3.2rem;
        font-weight: 300;
        color: var(--text-white);
        margin-bottom: 1.2rem;
        line-height: 1.2;
        letter-spacing: 0.5px;
    }
    .lux-hero-headline em {
        font-style: italic;
        color: var(--gold);
    }
    .lux-hero-sub {
        font-family: 'Inter', sans-serif;
        font-size: 1rem;
        color: var(--text-body);
        max-width: 560px;
        margin: 0 auto 1rem auto;
        line-height: 1.65;
        font-weight: 300;
        text-align: center !important;
    }
    .lux-helper {
        font-family: 'Inter', sans-serif;
        font-size: 0.82rem;
        color: var(--text-muted);
        text-align: center !important;
        margin-top: 0.5rem;
    }
    .lux-divider {
        width: 70px;
        height: 1px;
        background: var(--gold);
        margin: 2rem auto;
        opacity: 0.6;
    }

    /* ===== URL INPUT AREA ===== */
    .stTextInput > div > div > input {
        background: var(--bg-card) !important;
        border: 1px solid var(--border-gold) !important;
        border-radius: 0px !important;
        color: var(--text-white) !important;
        font-family: 'Inter', sans-serif !important;
        font-size: 0.88rem !important;
        font-weight: 300 !important;
        letter-spacing: 0.3px !important;
        padding: 0.85rem 1rem !important;
    }
    .stTextInput > div > div > input::placeholder {
        color: #8a8480 !important;
    }
    .stTextInput > div > div > input:focus {
        border-color: var(--gold) !important;
        box-shadow: 0 0 0 1px var(--gold-dark) !important;
    }

    /* Primary button — filled gold */
    .stButton > button[kind="primary"],
    .stButton > button[data-testid="stBaseButton-primary"] {
        background: var(--gold) !important;
        color: var(--bg-deep) !important;
        border: 1px solid var(--gold) !important;
        border-radius: 0px !important;
        font-family: 'Inter', sans-serif !important;
        font-size: 0.75rem !important;
        font-weight: 600 !important;
        letter-spacing: 2.5px !important;
        text-transform: uppercase !important;
        padding: 0.8rem 2rem !important;
        transition: all 0.3s ease !important;
    }
    .stButton > button[kind="primary"]:hover,
    .stButton > button[data-testid="stBaseButton-primary"]:hover {
        background: var(--gold-light) !important;
        color: var(--bg-deep) !important;
    }

    /* Secondary button */
    .stButton > button[kind="secondary"],
    .stButton > button[data-testid="stBaseButton-secondary"] {
        background: transparent !important;
        color: var(--gold-light) !important;
        border: 1px solid #3d3d3d !important;
        border-radius: 0px !important;
        font-family: 'Inter', sans-serif !important;
        font-size: 0.75rem !important;
        font-weight: 400 !important;
        letter-spacing: 2px !important;
        text-transform: uppercase !important;
        transition: all 0.3s ease !important;
    }
    .stButton > button[kind="secondary"]:hover,
    .stButton > button[data-testid="stBaseButton-secondary"]:hover {
        border-color: var(--gold) !important;
        color: var(--gold) !important;
    }

    /* ===== FEATURES ===== */
    .lux-features {
        display: grid;
        grid-template-columns: repeat(2, 1fr);
        gap: 2rem 3rem;
        margin: 2rem auto;
        max-width: 700px;
    }
    .lux-feature {
        text-align: center;
        padding: 1.2rem 1rem;
        border: 1px solid var(--border-subtle);
        background: var(--bg-card);
    }
    .lux-feature-title {
        font-family: 'Cormorant Garamond', serif;
        font-size: 1.2rem;
        font-weight: 500;
        color: var(--text-white);
        margin-bottom: 0.5rem;
    }
    .lux-feature-desc {
        font-family: 'Inter', sans-serif;
        font-size: 0.82rem;
        color: var(--text-muted);
        line-height: 1.7;
        font-weight: 400;
    }

    /* ===== EXAMPLE PREVIEW ===== */
    .lux-preview {
        text-align: center;
        margin: 2rem auto;
        max-width: 550px;
    }
    .lux-preview-label {
        font-family: 'Inter', sans-serif;
        font-size: 0.65rem;
        color: var(--text-muted);
        text-transform: uppercase;
        letter-spacing: 2.5px;
        margin-bottom: 1rem;
    }
    .lux-preview-frame {
        border: 1px solid var(--border-subtle);
        padding: 6px;
        display: inline-block;
        background: var(--bg-card);
    }
    .lux-preview-frame img {
        display: block;
        width: 100%;
    }

    /* ===== DISCLAIMER ===== */
    .lux-disclaimer {
        text-align: left;
        max-width: 600px;
        margin: 2.5rem auto 2rem auto;
        padding: 1.2rem 1.5rem;
        border-left: 2px solid var(--gold-dark);
    }
    .lux-disclaimer p {
        font-family: 'Inter', sans-serif;
        font-size: 0.78rem;
        color: var(--text-body);
        line-height: 1.8;
        font-weight: 300;
    }
    .lux-disclaimer strong {
        color: var(--text-white);
        font-weight: 500;
    }

    /* ===== RESULTS PAGE ===== */
    .lux-section-title {
        font-family: 'Cormorant Garamond', serif;
        font-size: 1.6rem;
        font-weight: 400;
        color: var(--text-white);
        letter-spacing: 0.5px;
        margin-bottom: 0.3rem;
    }
    .lux-section-sub {
        font-family: 'Inter', sans-serif;
        font-size: 0.78rem;
        color: var(--text-muted);
        font-weight: 300;
        margin-bottom: 1.5rem;
    }
    .lux-diamond-title {
        font-family: 'Cormorant Garamond', serif;
        font-size: 2.2rem;
        font-weight: 400;
        color: var(--text-white);
        margin-bottom: 0.3rem;
    }
    .lux-diamond-price {
        font-family: 'Inter', sans-serif;
        font-size: 0.85rem;
        color: var(--gold);
        font-weight: 400;
        letter-spacing: 1.5px;
    }

    /* Combined score card */
    .lux-score-card {
        text-align: center;
        padding: 2.5rem 2rem;
        background: var(--bg-card);
        border: 1px solid var(--border-gold);
        margin-bottom: 1.5rem;
    }
    .lux-score-number {
        font-family: 'Cormorant Garamond', serif;
        font-size: 4rem;
        font-weight: 300;
        color: var(--text-white);
        line-height: 1;
        margin-bottom: 0.5rem;
    }
    .lux-score-signal {
        font-family: 'Inter', sans-serif;
        font-size: 0.75rem;
        font-weight: 500;
        letter-spacing: 3px;
        text-transform: uppercase;
        margin-bottom: 0.3rem;
    }
    .lux-score-grade {
        font-family: 'Inter', sans-serif;
        font-size: 0.78rem;
        color: var(--text-body);
        font-weight: 300;
    }
    .lux-score-method {
        font-family: 'Inter', sans-serif;
        font-size: 0.7rem;
        color: var(--text-muted);
        margin-top: 0.8rem;
        font-weight: 300;
    }

    /* Summary card */
    .lux-summary-card {
        background: var(--bg-card);
        border: 1px solid var(--border-subtle);
        border-radius: 0px;
        padding: 1.2rem 1.5rem;
        margin: 0 auto 1.5rem auto;
        max-width: 700px;
    }
    .lux-summary-title {
        font-family: 'Inter', sans-serif;
        font-size: 0.65rem;
        font-weight: 600;
        letter-spacing: 0.12em;
        text-transform: uppercase;
        color: var(--gold);
        margin-bottom: 0.6rem;
    }
    .lux-summary-verdict {
        font-family: 'Inter', sans-serif;
        font-size: 1rem;
        font-weight: 500;
        color: var(--text-heading);
        margin-bottom: 0.8rem;
        line-height: 1.4;
    }
    .lux-summary-pills {
        display: flex;
        flex-wrap: wrap;
        gap: 0.4rem;
        margin-bottom: 0.6rem;
    }
    .lux-pill {
        font-family: 'Inter', sans-serif;
        font-size: 0.72rem;
        font-weight: 400;
        padding: 0.25rem 0.65rem;
        border-radius: 2px;
        display: inline-flex;
        align-items: center;
        gap: 0.3rem;
    }
    .lux-pill-good {
        background: rgba(76, 175, 80, 0.12);
        color: #81c784;
        border: 1px solid rgba(76, 175, 80, 0.25);
    }
    .lux-pill-warn {
        background: rgba(255, 167, 38, 0.12);
        color: #ffb74d;
        border: 1px solid rgba(255, 167, 38, 0.25);
    }
    .lux-pill-bad {
        background: rgba(239, 83, 80, 0.12);
        color: #ef9a9a;
        border: 1px solid rgba(239, 83, 80, 0.25);
    }
    .lux-summary-note {
        font-family: 'Inter', sans-serif;
        font-size: 0.75rem;
        color: var(--text-muted);
        font-weight: 300;
        line-height: 1.6;
        margin-top: 0.4rem;
    }

    /* Best / Worst angle comparison */
    .lux-angle-label {
        font-family: 'Inter', sans-serif;
        font-size: 0.65rem;
        font-weight: 600;
        letter-spacing: 0.1em;
        text-transform: uppercase;
        text-align: center;
        margin-bottom: 0.3rem;
    }
    .lux-angle-label-best { color: #81c784; }
    .lux-angle-label-worst { color: #ef9a9a; }
    .lux-angle-caption {
        font-family: 'Inter', sans-serif;
        font-size: 0.7rem;
        color: var(--text-muted);
        text-align: center;
        font-weight: 300;
        margin-top: 0.2rem;
    }

    /* Metric cards */
    div[data-testid="stMetric"] {
        background: var(--bg-card) !important;
        border: 1px solid var(--border-subtle) !important;
        border-left: 2px solid var(--gold) !important;
        border-radius: 0px !important;
        padding: 1rem 1rem 1rem 1.2rem !important;
        transition: border-color 0.2s ease !important;
    }
    div[data-testid="stMetric"]:hover {
        border-color: var(--gold) !important;
        border-left: 2px solid var(--gold) !important;
    }
    div[data-testid="stMetric"] label {
        font-family: 'Inter', sans-serif !important;
        font-size: 0.68rem !important;
        font-weight: 400 !important;
        letter-spacing: 1px !important;
        text-transform: uppercase !important;
        color: var(--text-muted) !important;
    }
    div[data-testid="stMetric"] [data-testid="stMetricValue"] {
        font-family: 'Cormorant Garamond', serif !important;
        font-size: 1.6rem !important;
        font-weight: 400 !important;
        color: var(--text-white) !important;
    }
    div[data-testid="stMetric"] [data-testid="stMetricDelta"] {
        font-family: 'Inter', sans-serif !important;
        font-size: 0.65rem !important;
        letter-spacing: 0.5px !important;
    }

    /* Hide delta arrows */
    div[data-testid="stMetric"] [data-testid="stMetricDelta"] svg {
        display: none !important;
    }

    /* h2, h3 overrides */
    h2, h3 {
        font-family: 'Cormorant Garamond', serif !important;
        font-weight: 400 !important;
        color: var(--text-white) !important;
    }
    h2 { font-size: 1.8rem !important; }
    h3 { font-size: 1.4rem !important; }

    /* Captions */
    .stCaption, [data-testid="stCaptionContainer"] {
        font-family: 'Inter', sans-serif !important;
        font-size: 0.72rem !important;
        color: var(--text-muted) !important;
        font-weight: 300 !important;
    }

    /* Expander */
    .streamlit-expanderHeader {
        font-family: 'Inter', sans-serif !important;
        font-size: 0.75rem !important;
        font-weight: 400 !important;
        letter-spacing: 1px !important;
        text-transform: uppercase !important;
        color: var(--text-body) !important;
    }

    /* Dividers, alerts, scrollbar */
    hr { border-color: var(--border-subtle) !important; opacity: 0.5 !important; }
    .stAlert { font-family: 'Inter', sans-serif !important; border-radius: 0 !important; }
    div[data-testid="stStatusWidget"] { font-family: 'Inter', sans-serif !important; }
    ::-webkit-scrollbar { width: 6px; }
    ::-webkit-scrollbar-track { background: var(--bg-deep); }
    ::-webkit-scrollbar-thumb { background: #2a2a2a; border-radius: 3px; }
</style>


""", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Auto-scroll: observe DOM for status widget (scroll down) or results (scroll top)
# Uses components.html iframe with window.parent to access the main page.
# The guard on window.parent.document._diamondScrollObserver prevents duplicates.
# ---------------------------------------------------------------------------
import streamlit.components.v1 as components
components.html("""
<script>
(function(){
    var doc = window.parent.document;
    if (doc._diamondScrollObserver) return;
    doc._diamondScrollObserver = true;
    var scrolled = false;
    var observer = new MutationObserver(function(){
        var main = doc.querySelector('[data-testid="stMain"]');
        if (!main) return;
        var status = doc.querySelector('[data-testid="stStatusWidget"]');
        if (status && !scrolled) {
            scrolled = true;
            main.scrollTo({top: main.scrollHeight, behavior: 'smooth'});
        }
        var score = doc.querySelector('.lux-score-card');
        if (score && scrolled) {
            scrolled = false;
            main.scrollTo({top: 0, behavior: 'smooth'});
        }
    });
    observer.observe(doc.body, {childList: true, subtree: true});
})();
</script>
""", height=0)

# ---------------------------------------------------------------------------
# Pipeline helpers (unchanged)
# ---------------------------------------------------------------------------

def run_capture(url: str) -> str:
    capture_script = os.path.join(TOOLS_DIR, "rc_capture_full.py")
    result = subprocess.run(
        [sys.executable, capture_script, url],
        capture_output=True, text=True, timeout=120, cwd=TOOLS_DIR,
    )
    if result.returncode != 0:
        raise RuntimeError("Could not capture this diamond's 360 video. "
                           "Please check the URL and try again.")
    for line in result.stdout.splitlines():
        if "Output:" in line:
            parts = line.split("Output:")
            if len(parts) > 1:
                frames_dir = parts[1].strip().rstrip("/").rstrip("=").strip()
                if os.path.isdir(frames_dir):
                    return frames_dir
    raise RuntimeError("Could not capture frames. The listing may not have a 360 viewer.")


def run_scrape(url: str) -> dict:
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(scrape_specs(url))
    finally:
        loop.close()


def run_analysis(frames_dir: str, scraped_data: dict, output_dir: str) -> dict:
    results = {}
    metrics = measure_frames(frames_dir)
    if not metrics:
        raise RuntimeError("Could not measure frames.")

    shape = (scraped_data.get("shape") or "oval").lower()
    pixel_scores = score_diamond(metrics, shape=shape)
    results["pixel_scores"] = pixel_scores
    results["metrics"] = metrics

    specs_str = format_specs_for_prompt(scraped_data)
    parsed_specs = parse_specs_string(specs_str)
    for k in ["depth", "table", "carat", "shape", "color", "clarity",
              "polish", "symmetry", "fluorescence", "lw_ratio"]:
        if k in scraped_data and scraped_data[k] is not None:
            val = scraped_data[k]
            if isinstance(val, str) and k in ("polish", "symmetry", "fluorescence"):
                val = val.lower()
            parsed_specs[k] = val

    prop_scores = score_proportions(parsed_specs, shape=shape)
    results["prop_scores"] = prop_scores
    results["parsed_specs"] = parsed_specs

    combined = pixel_scores["overall"]["score"]
    if prop_scores and "overall" in prop_scores:
        px = pixel_scores["overall"]["score"]
        pr = prop_scores["overall"]["score"]
        combined = round(px * 0.6 + pr * 0.4, 1)
    results["combined_score"] = combined
    results["combined_grade"] = _grade_label(combined)
    results["combined_signal"] = _buy_signal(combined)

    visual_paths = generate_visual_report(frames_dir, output_dir=output_dir)
    results["visual_paths"] = visual_paths
    return results


def signal_color(signal: str) -> str:
    s = signal.lower()
    if "strong buy" in s: return "#B8A88A"
    if "buy" in s: return "#C8BBAA"
    if "neutral" in s: return "#a09a94"
    if "caution" in s: return "#c47a7a"
    if "avoid" in s: return "#a05252"
    return "#a09a94"


def get_image_base64(path: str) -> str:
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()


def generate_summary(pixel_scores, prop_scores, scraped_data, combined_score):
    """Generate a structured HTML summary card for the diamond."""
    shape = (scraped_data.get("shape") or "diamond").capitalize()

    # Verdict — 2-3 lines, conversational
    carat = scraped_data.get("carat", "")
    color = scraped_data.get("color", "")
    clarity = scraped_data.get("clarity", "")
    spec_str = " ".join(filter(None, [str(carat) + "ct" if carat else "", color, clarity, shape.lower()])).strip()

    if combined_score >= 8.5:
        verdict = (f"This {spec_str} is an exceptional stone. "
                   "Light return is strong from nearly every angle, and the proportions are dialed in. "
                   "Buy with confidence.")
    elif combined_score >= 7.5:
        verdict = (f"This {spec_str} performs well overall. "
                   "No major red flags — it should face up bright and lively in person. "
                   "A solid choice at the right price.")
    elif combined_score >= 6.5:
        verdict = (f"This {spec_str} is decent but has a few areas to watch. "
                   "Check the yellow and red flags below — they may or may not matter depending on the setting and your priorities.")
    else:
        verdict = (f"This {spec_str} has some notable weak spots. "
                   "The scores suggest it may underperform in person. "
                   "Compare it against other options before committing.")

    # Build pills
    pills = []

    # Visual metric pills
    for key, label in [("brilliance", "Brilliance"), ("scintillation", "Sparkle"),
                       ("fire", "Fire"), ("bowtie", "Bow-tie")]:
        entry = pixel_scores.get(key, {})
        if not entry:
            continue
        s = entry.get("score", 0)
        if s >= 8:
            pills.append(f'<span class="lux-pill lux-pill-good">{label} {s}/10</span>')
        elif s <= 4:
            pills.append(f'<span class="lux-pill lux-pill-bad">{label} {s}/10</span>')
        elif s <= 6:
            pills.append(f'<span class="lux-pill lux-pill-warn">{label} {s}/10</span>')

    # Proportion pills
    if prop_scores:
        for key, label in [("depth", "Depth"), ("table", "Table")]:
            entry = prop_scores.get(key, {})
            if not entry:
                continue
            s = entry.get("score", 0)
            val = entry.get("value", "")
            if s >= 9:
                pills.append(f'<span class="lux-pill lux-pill-good">{label} {val}%</span>')
            elif s <= 6:
                ideal = entry.get("ideal_range", "")
                pills.append(f'<span class="lux-pill lux-pill-warn">{label} {val}% (ideal {ideal})</span>')

        ps = prop_scores.get("overall", {}).get("score", 0)
        if ps >= 9:
            pills.append('<span class="lux-pill lux-pill-good">Proportions Ideal</span>')
        elif ps >= 7.5:
            pills.append('<span class="lux-pill lux-pill-good">Proportions Good</span>')

    pills_html = "\n".join(pills) if pills else ""

    # Note
    note = ""
    good_pills = [p for p in pills if "lux-pill-good" in p]
    bad_pills = [p for p in pills if "lux-pill-bad" in p]
    warn_pills = [p for p in pills if "lux-pill-warn" in p]
    if bad_pills and not good_pills:
        note = "Multiple weak areas. This stone may underperform in person."
    elif bad_pills and good_pills:
        note = "Mixed performance — strong in some areas but weak in others."
    elif not bad_pills and not warn_pills and good_pills:
        note = "No red flags. This stone checks all the boxes."

    html = f'''<div class="lux-summary-card">
        <div class="lux-summary-title">Quick Summary</div>
        <div class="lux-summary-verdict">{verdict}</div>
        <div class="lux-summary-pills">{pills_html}</div>
        {"<div class='lux-summary-note'>" + note + "</div>" if note else ""}
    </div>'''
    return html


# ---------------------------------------------------------------------------
# Landing page
# ---------------------------------------------------------------------------

if "results" not in st.session_state:

    # === HERO ===
    st.markdown("""
    <div class="lux-hero">
        <div class="lux-hero-eyebrow">Diamond Analyzer</div>
        <div class="lux-hero-headline">
            Check Any Diamond<br><em>Before You Buy</em>
        </div>
        <p class="lux-hero-sub">
            Paste a listing URL. Get instant visual analysis and a quality
            score based on how the diamond actually performs.
        </p>
        <div style="font-family:'Inter',sans-serif; font-size:0.72rem;
                    color:var(--gold-dark); letter-spacing:1.5px;
                    text-transform:uppercase; margin-top:0.5rem;">
            Built on GIA-standard cut grading mathematics
        </div>
    </div>
    """, unsafe_allow_html=True)

    # === URL INPUT ===
    col_l, col_m, col_r = st.columns([1, 2.5, 1])
    with col_m:
        url = st.text_input(
            "Diamond URL",
            placeholder="Paste a Rare Carat diamond URL here...",
            label_visibility="collapsed",
        )
        btn_col1, btn_col2 = st.columns(2)
        with btn_col1:
            analyze_clicked = st.button("Analyze Diamond", type="primary",
                                        use_container_width=True)
        with btn_col2:
            example_clicked = st.button("Try an Example", type="secondary",
                                        use_container_width=True)

        st.markdown("""
        <p class="lux-helper">
            Currently supports Rare Carat listings. Blue Nile, James Allen,
            and Brilliant Earth coming soon.
        </p>
        """, unsafe_allow_html=True)

    # === HOW IT WORKS — 3 steps ===
    st.markdown('<div class="lux-divider"></div>', unsafe_allow_html=True)

    st.markdown("""
    <div style="text-align:center; margin:1rem auto 2rem auto; max-width:750px;">
        <div style="font-family:'Inter',sans-serif; font-size:0.65rem; color:var(--gold);
                    letter-spacing:3px; text-transform:uppercase; margin-bottom:1.5rem;">
            How It Works
        </div>
        <div style="display:flex; justify-content:center; gap:3rem; flex-wrap:wrap;">
            <div style="max-width:200px;">
                <div style="font-family:'Cormorant Garamond',serif; font-size:2rem;
                            color:var(--gold); font-weight:300; margin-bottom:0.3rem;">1</div>
                <div style="font-family:'Inter',sans-serif; font-size:0.82rem;
                            color:var(--text-white); font-weight:400; margin-bottom:0.3rem;">Paste a URL</div>
                <div style="font-family:'Inter',sans-serif; font-size:0.78rem;
                            color:var(--text-muted); font-weight:300; line-height:1.6;">
                    From any supported diamond listing
                </div>
            </div>
            <div style="max-width:200px;">
                <div style="font-family:'Cormorant Garamond',serif; font-size:2rem;
                            color:var(--gold); font-weight:300; margin-bottom:0.3rem;">2</div>
                <div style="font-family:'Inter',sans-serif; font-size:0.82rem;
                            color:var(--text-white); font-weight:400; margin-bottom:0.3rem;">We Analyze</div>
                <div style="font-family:'Inter',sans-serif; font-size:0.78rem;
                            color:var(--text-muted); font-weight:300; line-height:1.6;">
                    360° video + GIA proportions scored in 30 seconds
                </div>
            </div>
            <div style="max-width:200px;">
                <div style="font-family:'Cormorant Garamond',serif; font-size:2rem;
                            color:var(--gold); font-weight:300; margin-bottom:0.3rem;">3</div>
                <div style="font-family:'Inter',sans-serif; font-size:0.82rem;
                            color:var(--text-white); font-weight:400; margin-bottom:0.3rem;">Get Your Report</div>
                <div style="font-family:'Inter',sans-serif; font-size:0.78rem;
                            color:var(--text-muted); font-weight:300; line-height:1.6;">
                    Scores, heatmaps, and a plain-English summary
                </div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # === FEATURES (plain English) ===
    st.markdown('<div class="lux-divider"></div>', unsafe_allow_html=True)

    st.markdown("""
    <div class="lux-features">
        <div class="lux-feature">
            <div class="lux-feature-title">Every Angle</div>
            <div class="lux-feature-desc">We capture every frame of the 360° video, not just the pretty one</div>
        </div>
        <div class="lux-feature">
            <div class="lux-feature-title">Real Measurements</div>
            <div class="lux-feature-desc">Brightness, sparkle, and fire measured from actual pixels, not opinions</div>
        </div>
        <div class="lux-feature">
            <div class="lux-feature-title">Visual Maps</div>
            <div class="lux-feature-desc">Color-coded heatmaps show where the diamond shines and where it goes dark</div>
        </div>
        <div class="lux-feature">
            <div class="lux-feature-title">Expert Math</div>
            <div class="lux-feature-desc">Proportions checked against what gemologists say produces the best light return</div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # === EXAMPLE RESULT PREVIEW ===
    example_frame = os.path.join(TOOLS_DIR, "static", "example_diamond.jpg")
    if os.path.isfile(example_frame):
        st.markdown('<div class="lux-divider"></div>', unsafe_allow_html=True)
        img_b64 = get_image_base64(example_frame)
        st.markdown(f"""
        <div style="text-align:center; margin:2rem auto; max-width:650px;">
            <div class="lux-preview-label">Example Result</div>
            <div style="display:flex; align-items:center; justify-content:center;
                        gap:2.5rem; flex-wrap:wrap; margin-top:1rem;">
                <div style="flex-shrink:0;">
                    <div style="border:1px solid var(--border-subtle); padding:4px;
                                background:var(--bg-card); display:inline-block;">
                        <img src="data:image/jpeg;base64,{img_b64}"
                             style="width:220px; display:block;"
                             alt="Diamond photo">
                    </div>
                </div>
                <div style="text-align:left;">
                    <div style="font-family:'Cormorant Garamond',serif; font-size:2.8rem;
                                font-weight:300; color:var(--text-white); line-height:1;">
                        8.1<span style="font-size:1.2rem; color:var(--text-muted);">/10</span>
                    </div>
                    <div style="font-family:'Inter',sans-serif; font-size:0.72rem;
                                font-weight:500; color:var(--gold); letter-spacing:2px;
                                text-transform:uppercase; margin:0.4rem 0;">
                        Buy
                    </div>
                    <div style="font-family:'Inter',sans-serif; font-size:0.78rem;
                                color:var(--text-body); line-height:1.6; max-width:250px;">
                        1.32ct H IF Oval<br>
                        Brilliance 8/10 · Sparkle 6/10<br>
                        Proportions 9.6/10
                    </div>
                </div>
            </div>
        </div>
        """, unsafe_allow_html=True)

    # === DISCLAIMER ===
    st.markdown("""
    <div class="lux-disclaimer">
        <p>
            <strong>How it works:</strong> Proportion scores use GIA-standard cut grading
            math — the same ranges gemologists rely on. Visual scores are measured from
            the vendor's 360° video using computer vision, not from the diamond itself.
            Vendor studio lighting can suppress fire and exaggerate brightness, so the
            diamond may look different in person — often better. Use this to narrow your
            search, not as a final verdict. Nothing replaces seeing the stone in person.
        </p>
    </div>
    """, unsafe_allow_html=True)

    # Handle clicks
    target_url = None
    if analyze_clicked and url:
        if "rarecarat.com" not in url:
            st.error("Only Rare Carat URLs are supported right now. "
                     "Find your diamond at rarecarat.com and paste that link.")
            st.stop()
        target_url = url
    elif example_clicked:
        target_url = EXAMPLE_URL

    if target_url:
        import threading, time as _time
        tmp_dir = tempfile.mkdtemp(prefix="diamond_analyzer_")
        progress = st.progress(0, text="Starting analysis...")

        capture_steps = [
            (5, "Connecting to listing page..."),
            (10, "Loading diamond viewer..."),
            (18, "Waiting for 360° video to start..."),
            (25, "Intercepting video frames..."),
            (33, "Downloading frame data..."),
            (40, "Decoding frames..."),
            (45, "Saving key frames..."),
        ]

        try:
            # Run capture in background thread while progress ticks
            capture_result = [None]
            capture_error = [None]
            def _run_capture():
                try:
                    capture_result[0] = run_capture(target_url)
                except Exception as exc:
                    capture_error[0] = exc
            t = threading.Thread(target=_run_capture)
            t.start()

            step_idx = 0
            while t.is_alive():
                if step_idx < len(capture_steps):
                    pct, msg = capture_steps[step_idx]
                    progress.progress(pct, text=msg)
                    step_idx += 1
                _time.sleep(2.5)
            t.join()

            if capture_error[0]:
                raise capture_error[0]
            frames_dir = capture_result[0]

            progress.progress(50, text="Frames captured. Reading diamond specifications...")
            scraped_data = run_scrape(target_url)
            progress.progress(70, text="Specs found. Scoring visual performance...")
            results = run_analysis(frames_dir, scraped_data, tmp_dir)
            progress.progress(90, text="Generating report...")
            _time.sleep(0.3)
            progress.progress(100, text="Analysis complete!")
        except Exception as e:
            progress.empty()
            st.error(f"Analysis failed: {e}")
            st.stop()

        st.session_state["results"] = results
        st.session_state["scraped_data"] = scraped_data
        st.session_state["url"] = target_url
        st.session_state["tmp_dir"] = tmp_dir
        st.rerun()

    elif analyze_clicked and not url:
        st.warning("Paste a diamond URL above, or click 'Try an Example.'")

    st.stop()  # Don't render results page below when on landing page


# ---------------------------------------------------------------------------
# Results page
# ---------------------------------------------------------------------------

if "results" in st.session_state:
    results = st.session_state["results"]
    scraped_data = st.session_state["scraped_data"]
    tmp_dir = st.session_state["tmp_dir"]
    original_url = st.session_state.get("url", "")

    pixel_scores = results["pixel_scores"]
    prop_scores = results["prop_scores"]
    combined_score = results["combined_score"]
    combined_grade = results["combined_grade"]
    combined_signal = results["combined_signal"]
    visual_paths = results["visual_paths"]

    # --- Back button ---
    if st.button("Analyze Another Diamond"):
        for key in ["results", "scraped_data", "tmp_dir", "url"]:
            st.session_state.pop(key, None)
        st.rerun()

    # --- Diamond title ---
    carat = scraped_data.get("carat", "")
    color = scraped_data.get("color", "")
    clarity = scraped_data.get("clarity", "")
    shape = scraped_data.get("shape", "")
    cut = scraped_data.get("cut", "")
    price = scraped_data.get("price")
    title = f"{carat}ct {color} {clarity} {shape}"
    if cut:
        title += f" — {cut}"

    price_html = ""
    if price:
        price_html = f'<div class="lux-diamond-price">${price:,.0f}</div>'

    st.markdown(f"""
    <div style="text-align:center; padding:1.5rem 0 0.5rem 0;">
        <div class="lux-diamond-title">{title}</div>
        {price_html}
    </div>
    """, unsafe_allow_html=True)

    if original_url:
        # Use Streamlit's native link button instead of raw HTML
        link_col_l, link_col_m, link_col_r = st.columns([2, 1, 2])
        with link_col_m:
            st.link_button("VIEW ON RARE CARAT →", original_url,
                           use_container_width=True)

    st.markdown('<div class="lux-divider"></div>', unsafe_allow_html=True)

    # === COMBINED SCORE ===
    score_l, score_m, score_r = st.columns([1, 2, 1])
    with score_m:
        color_hex = signal_color(combined_signal)
        st.markdown(f"""
        <div class="lux-score-card">
            <div class="lux-score-number">
                {combined_score}<span style="font-size:1.5rem; color:var(--text-muted);">/10</span>
            </div>
            <div class="lux-score-signal" style="color:{color_hex};">
                {combined_signal}
            </div>
            <div class="lux-score-grade">
                {combined_grade}
            </div>
            <div class="lux-score-method">
                60% from vendor video analysis · 40% from GIA proportion math
            </div>
        </div>
        """, unsafe_allow_html=True)

    # === QUICK SUMMARY ===
    summary_html = generate_summary(pixel_scores, prop_scores, scraped_data, combined_score)
    st.markdown(summary_html, unsafe_allow_html=True)

    # === BEST ANGLE vs MOST BOW-TIE ===
    best_path = visual_paths.get("best_frame.jpg")
    bowtie_path = visual_paths.get("bowtie_frame.jpg")
    if best_path and os.path.isfile(best_path):
        angle_l, angle_r = st.columns(2)
        with angle_l:
            st.markdown('<div class="lux-angle-label lux-angle-label-best">Best Angle</div>', unsafe_allow_html=True)
            st.image(best_path, use_container_width=True)
            st.markdown('<div class="lux-angle-caption">Brightest rotation angle — this is how it looks at its best</div>', unsafe_allow_html=True)
        with angle_r:
            if bowtie_path and os.path.isfile(bowtie_path):
                st.markdown('<div class="lux-angle-label lux-angle-label-worst">Most Bow-Tie</div>', unsafe_allow_html=True)
                st.image(bowtie_path, use_container_width=True)
                st.markdown('<div class="lux-angle-caption">The angle where the center dark band is most visible — every oval has one</div>', unsafe_allow_html=True)

    # Pixel vs Proportion side by side
    bd_l, bd_r = st.columns(2)
    with bd_l:
        px = pixel_scores["overall"]
        st.metric(
            "Visual Score",
            f"{px['score']}/10",
            delta=px["buy_signal"],
            help="Measured from the vendor's 360° video using computer vision. Reflects how the diamond photographs — the real thing may look different (often better).",
        )
    with bd_r:
        if prop_scores and "overall" in prop_scores:
            pr = prop_scores["overall"]
            st.metric(
                "Proportion Score",
                f"{pr['score']}/10",
                delta=pr["grade"],
                help="Based on GIA-standard proportion math — the same ranges professional gemologists use. This is the most reliable part of the analysis.",
            )

    st.markdown('<div class="lux-divider"></div>', unsafe_allow_html=True)

    # === SPECS ===
    # Generate contextual spec commentary
    spec_notes = []
    color_val = scraped_data.get("color", "")
    clarity_val = scraped_data.get("clarity", "")
    carat_val = scraped_data.get("carat", 0)
    price_val = scraped_data.get("price", 0)

    if color_val in ("D", "E", "F"):
        spec_notes.append(f"{color_val} is colorless — top tier")
    elif color_val in ("G", "H"):
        spec_notes.append(f"{color_val} color faces up white to most people")
    elif color_val in ("I", "J"):
        spec_notes.append(f"{color_val} color may show slight warmth — often a smart value buy")

    if clarity_val in ("FL", "IF"):
        spec_notes.append(f"{clarity_val} clarity is flawless")
    elif clarity_val in ("VVS1", "VVS2"):
        spec_notes.append(f"{clarity_val} is eye-clean with no visible inclusions")
    elif clarity_val in ("VS1", "VS2"):
        spec_notes.append(f"{clarity_val} is eye-clean — inclusions only visible under 10x magnification")
    elif clarity_val in ("SI1", "SI2"):
        spec_notes.append(f"{clarity_val} may have visible inclusions depending on placement")

    if price_val and carat_val:
        try:
            ppc = price_val / float(carat_val)
            spec_notes.append(f"${ppc:,.0f}/carat")
        except (ValueError, ZeroDivisionError):
            pass

    spec_comment = " · ".join(spec_notes) if spec_notes else ""
    st.markdown(f'<div class="lux-section-title">Specifications</div>', unsafe_allow_html=True)
    if spec_comment:
        st.markdown(f'<div class="lux-section-sub">{spec_comment}</div>', unsafe_allow_html=True)

    spec_cols = st.columns(6)
    spec_items = [
        ("Carat", scraped_data.get("carat", "—")),
        ("Color", scraped_data.get("color", "—")),
        ("Clarity", scraped_data.get("clarity", "—")),
        ("Cut", scraped_data.get("cut", "—")),
        ("Shape", scraped_data.get("shape", "—")),
        ("Price", f"${scraped_data['price']:,.0f}" if scraped_data.get("price") else "—"),
    ]
    for col, (label, value) in zip(spec_cols, spec_items):
        col.metric(label, value)

    extras = []
    if scraped_data.get("depth"): extras.append(("Depth", f"{scraped_data['depth']}%"))
    if scraped_data.get("table"): extras.append(("Table", f"{scraped_data['table']}%"))
    if scraped_data.get("lw_ratio"): extras.append(("L/W Ratio", f"{scraped_data['lw_ratio']}"))
    if scraped_data.get("polish"): extras.append(("Polish", scraped_data["polish"]))
    if scraped_data.get("symmetry"): extras.append(("Symmetry", scraped_data["symmetry"]))
    if scraped_data.get("fluorescence"): extras.append(("Fluorescence", scraped_data["fluorescence"]))

    if extras:
        extra_cols = st.columns(len(extras))
        for col, (label, value) in zip(extra_cols, extras):
            col.metric(label, value)

    st.markdown('<div class="lux-divider"></div>', unsafe_allow_html=True)

    # === VISUAL SCORES ===
    # Generate contextual commentary for visual scores
    vis_overall = pixel_scores.get("overall", {}).get("score", 0)
    vis_strengths = [k for k in ["brilliance", "scintillation", "fire"]
                     if pixel_scores.get(k, {}).get("score", 0) >= 8]
    vis_weaknesses = [k for k in ["brilliance", "scintillation", "fire", "bowtie"]
                      if pixel_scores.get(k, {}).get("score", 0) <= 4]
    if vis_overall >= 8:
        vis_comment = "This diamond photographs very well — strong light return across most angles."
    elif vis_overall >= 6:
        if vis_strengths and vis_weaknesses:
            vis_comment = (f"Mixed visual performance. {', '.join(s.title() for s in vis_strengths)} "
                          f"{'looks' if len(vis_strengths) == 1 else 'look'} strong, but "
                          f"{', '.join(w.replace('bowtie', 'bow-tie').title() for w in vis_weaknesses)} "
                          f"{'is' if len(vis_weaknesses) == 1 else 'are'} a concern.")
        elif vis_strengths:
            vis_comment = f"Decent visual performance overall. {', '.join(s.title() for s in vis_strengths)} stands out."
        else:
            vis_comment = "Average visual performance — nothing jumps out as exceptional, but no major issues either."
    else:
        vis_comment = "Below average visually. The vendor video shows weak light performance — though real life may be better."

    st.markdown(f"""
    <div class="lux-section-title">Visual Analysis</div>
    <div class="lux-section-sub">{vis_comment}</div>
    """, unsafe_allow_html=True)

    pixel_categories = [
        "brilliance", "scintillation", "fire",
        "transparency", "brightness_level", "bowtie",
    ]

    pixel_cols = st.columns(3)
    idx = 0
    for key in pixel_categories:
        entry = pixel_scores.get(key, {})
        if not entry:
            continue
        label, explanation = METRIC_HELP.get(key, (key.title(), ""))
        with pixel_cols[idx % 3]:
            st.metric(
                label,
                f"{entry['score']}/10",
                delta=entry["grade"],
                help=explanation,
            )
        idx += 1

    st.markdown('<div class="lux-divider"></div>', unsafe_allow_html=True)

    # === PROPORTION SCORES ===
    if prop_scores and len(prop_scores) > 1:
        # Generate contextual commentary for proportions
        prop_overall = prop_scores.get("overall", {}).get("score", 0)
        depth_score = prop_scores.get("depth", {}).get("score", 0)
        table_score = prop_scores.get("table", {}).get("score", 0)
        depth_val = prop_scores.get("depth", {}).get("value", "")
        table_val = prop_scores.get("table", {}).get("value", "")

        if prop_overall >= 9:
            prop_comment = "Excellent proportions — this diamond is cut within ideal ranges. The geometry should maximize light return."
        elif prop_overall >= 7.5:
            prop_issues = []
            if depth_score <= 7 and depth_val:
                prop_issues.append(f"depth ({depth_val}%) is slightly outside ideal")
            if table_score <= 7 and table_val:
                prop_issues.append(f"table ({table_val}%) could be better")
            if prop_issues:
                prop_comment = f"Good proportions overall, though {' and '.join(prop_issues)}. Still a well-cut stone."
            else:
                prop_comment = "Good proportions — within recommended ranges. This stone is well-cut by industry standards."
        else:
            prop_comment = "Proportions are below ideal. This may affect how the diamond handles light — compare against other options."

        st.markdown(f"""
        <div class="lux-section-title">Proportion Analysis</div>
        <div class="lux-section-sub">{prop_comment}</div>
        """, unsafe_allow_html=True)

        prop_keys = ["depth", "table", "lw_ratio", "crown_angle", "pavilion_angle",
                     "polish", "symmetry", "fluorescence"]
        prop_items = [(k, prop_scores[k]) for k in prop_keys if k in prop_scores]

        if prop_items:
            ncols = min(len(prop_items), 4)
            prop_cols = st.columns(ncols)
            for i, (key, entry) in enumerate(prop_items):
                label, explanation = METRIC_HELP.get(key, (key.replace("_", " ").title(), ""))
                value = entry.get("value", "")
                ideal = entry.get("ideal_range", "")
                # Show value vs ideal inline in the help text
                full_help = explanation
                if ideal and value:
                    full_help += f"\n\nThis diamond: {value}  |  Ideal range: {ideal}"
                elif ideal:
                    full_help += f"\n\nIdeal range: {ideal}"
                with prop_cols[i % ncols]:
                    st.metric(
                        label,
                        f"{entry['score']}/10",
                        delta=entry["grade"],
                        help=full_help,
                    )

        st.markdown('<div class="lux-divider"></div>', unsafe_allow_html=True)

    # === LIGHT PERFORMANCE HEATMAPS ===
    # Generate contextual commentary for heatmaps
    brill_score = pixel_scores.get("brilliance", {}).get("score", 0)
    bowtie_score = pixel_scores.get("bowtie", {}).get("score", 0)
    fire_score = pixel_scores.get("fire", {}).get("score", 0)

    heatmap_insights = []
    if brill_score >= 8:
        heatmap_insights.append("the brilliance map is mostly red/orange — strong light return")
    elif brill_score <= 4:
        heatmap_insights.append("the brilliance map shows significant blue zones — light is leaking")
    if bowtie_score <= 5:
        heatmap_insights.append("the bow-tie chart shows a noticeable center dip")
    elif bowtie_score >= 8:
        heatmap_insights.append("the bow-tie chart is nearly flat — minimal dark band")
    if fire_score <= 4:
        heatmap_insights.append("limited color flashes in the fire map (common in studio lighting)")

    if heatmap_insights:
        heatmap_comment = "What to look for below: " + ", and ".join(heatmap_insights) + "."
    else:
        heatmap_comment = "These maps show where the diamond returns, scatters, and loses light across all rotation angles."

    st.markdown(f"""
    <div class="lux-section-title">Light Performance Report</div>
    <div class="lux-section-sub">{heatmap_comment}</div>
    """, unsafe_allow_html=True)

    composite = visual_paths.get("light_performance.jpg")
    if composite and os.path.isfile(composite):
        st.image(composite, use_container_width=True)

    with st.expander("View Individual Heatmaps", expanded=False):
        heatmap_items = [
            ("brilliance_map.jpg", "Brilliance",
             "Red = strong light return. Blue = dark areas. A good diamond is mostly red/orange."),
            ("scintillation_map.jpg", "Sparkle",
             "Red = high sparkle (changes between frames). Blue = static. More red = more lively."),
            ("fire_map.jpg", "Fire",
             "Bright spots = rainbow color flashes. More spots = more fire. Studio lighting suppresses this."),
            ("bowtie_map.jpg", "Bow-Tie",
             "The graph shows brightness across the center. A dip in the middle = bow-tie."),
            ("best_frame.jpg", "Best Angle",
             "The single rotation angle where the diamond looks brightest — its best face."),
        ]

        img_cols = st.columns(3)
        for i, (filename, caption, desc) in enumerate(heatmap_items):
            path = visual_paths.get(filename)
            if path and os.path.isfile(path):
                with img_cols[i % 3]:
                    st.image(path, caption=caption, use_container_width=True)
                    st.caption(desc)

    # === DISCLAIMER ===
    st.markdown("""
    <div class="lux-disclaimer">
        <p>
            Visual scores are from the vendor's video, not the diamond itself — it will look different in person (often better).
            Proportion scores use GIA-standard math and are more reliable. When they disagree, trust the proportions.
        </p>
    </div>
    """, unsafe_allow_html=True)
