"""
CaratCheck — FastAPI Diamond Analyzer

Usage:
    uvicorn tools.main:app --reload --port 8000
"""

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(TOOLS_DIR, "static")
DATA_DIR = os.path.join(TOOLS_DIR, "data", "results")
RESULTS_STATIC = os.path.join(STATIC_DIR, "results")

os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(RESULTS_STATIC, exist_ok=True)

# Ensure tools dir is importable
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

from pixel_scoring import measure_frames, score_diamond, _grade_label, _buy_signal
from proportion_scoring import parse_specs_string, score_proportions
from visual_report import generate_visual_report
from rc_scrape_specs import scrape_specs, format_specs_for_prompt

# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
app = FastAPI(title="CaratCheck", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
templates = Jinja2Templates(directory=os.path.join(TOOLS_DIR, "templates"))

# In-memory job tracker: {job_id: {status, progress, message, ...}}
jobs: dict = {}

EXAMPLE_URL = "https://www.rarecarat.com/diamond/149777208"

# ---------------------------------------------------------------------------
# Metric explanations
# ---------------------------------------------------------------------------
METRIC_HELP = {
    "brilliance": "Brilliance",
    "scintillation": "Sparkle",
    "fire": "Fire",
    "transparency": "Clarity",
    "brightness_level": "Overall Brightness",
    "bowtie": "Bow-Tie",
    "depth": "Depth",
    "table": "Table",
    "lw_ratio": "Length/Width",
    "crown_angle": "Crown Angle",
    "pavilion_angle": "Pavilion Angle",
    "polish": "Polish",
    "symmetry": "Symmetry",
    "fluorescence": "Fluorescence",
}


# ---------------------------------------------------------------------------
# Pipeline helpers (same logic as app.py)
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
    if "strong buy" in s:
        return "#B8A88A"
    if "buy" in s:
        return "#C8BBAA"
    if "neutral" in s:
        return "#a09a94"
    if "caution" in s:
        return "#c47a7a"
    if "avoid" in s:
        return "#a05252"
    return "#a09a94"


def generate_summary_data(pixel_scores, prop_scores, scraped_data, combined_score):
    """Return verdict, pills list, and note for the template."""
    shape = (scraped_data.get("shape") or "diamond").capitalize()
    carat = scraped_data.get("carat", "")
    color = scraped_data.get("color", "")
    clarity = scraped_data.get("clarity", "")
    spec_str = " ".join(
        filter(None, [str(carat) + "ct" if carat else "", color, clarity, shape.lower()])
    ).strip()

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
                   "Check the yellow and red flags below — they may or may not matter "
                   "depending on the setting and your priorities.")
    else:
        verdict = (f"This {spec_str} has some notable weak spots. "
                   "The scores suggest it may underperform in person. "
                   "Compare it against other options before committing.")

    pills = []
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

    good_pills = [p for p in pills if "lux-pill-good" in p]
    bad_pills = [p for p in pills if "lux-pill-bad" in p]
    warn_pills = [p for p in pills if "lux-pill-warn" in p]
    note = ""
    if bad_pills and not good_pills:
        note = "Multiple weak areas. This stone may underperform in person."
    elif bad_pills and good_pills:
        note = "Mixed performance — strong in some areas but weak in others."
    elif not bad_pills and not warn_pills and good_pills:
        note = "No red flags. This stone checks all the boxes."

    return verdict, pills, note


def generate_commentaries(pixel_scores, prop_scores, scraped_data):
    """Generate spec_comment, vis_comment, prop_comment, heatmap_comment."""
    # Spec notes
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

    # Visual comment
    vis_overall = pixel_scores.get("overall", {}).get("score", 0)
    vis_strengths = [k for k in ["brilliance", "scintillation", "fire"]
                     if pixel_scores.get(k, {}).get("score", 0) >= 8]
    vis_weaknesses = [k for k in ["brilliance", "scintillation", "fire", "bowtie"]
                      if pixel_scores.get(k, {}).get("score", 0) <= 4]
    if vis_overall >= 8:
        vis_comment = "This diamond photographs very well — strong light return across most angles."
    elif vis_overall >= 6:
        if vis_strengths and vis_weaknesses:
            vis_comment = (f"Mixed visual performance. "
                           f"{', '.join(s.title() for s in vis_strengths)} "
                           f"{'looks' if len(vis_strengths) == 1 else 'look'} strong, but "
                           f"{', '.join(w.replace('bowtie', 'bow-tie').title() for w in vis_weaknesses)} "
                           f"{'is' if len(vis_weaknesses) == 1 else 'are'} a concern.")
        elif vis_strengths:
            vis_comment = f"Decent visual performance overall. {', '.join(s.title() for s in vis_strengths)} stands out."
        else:
            vis_comment = "Average visual performance — nothing jumps out as exceptional, but no major issues either."
    else:
        vis_comment = "Below average visually. The vendor video shows weak light performance — though real life may be better."

    # Proportion comment
    prop_comment = ""
    if prop_scores and len(prop_scores) > 1:
        prop_overall = prop_scores.get("overall", {}).get("score", 0)
        depth_score = prop_scores.get("depth", {}).get("score", 0)
        table_score = prop_scores.get("table", {}).get("score", 0)
        depth_val = prop_scores.get("depth", {}).get("value", "")
        table_val = prop_scores.get("table", {}).get("value", "")

        if prop_overall >= 9:
            prop_comment = "Excellent proportions — this diamond is cut within ideal ranges. The geometry should maximize light return."
        elif prop_overall >= 7.5:
            issues = []
            if depth_score <= 7 and depth_val:
                issues.append(f"depth ({depth_val}%) is slightly outside ideal")
            if table_score <= 7 and table_val:
                issues.append(f"table ({table_val}%) could be better")
            if issues:
                prop_comment = f"Good proportions overall, though {' and '.join(issues)}. Still a well-cut stone."
            else:
                prop_comment = "Good proportions — within recommended ranges. This stone is well-cut by industry standards."
        else:
            prop_comment = "Proportions are below ideal. This may affect how the diamond handles light — compare against other options."

    # Heatmap comment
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

    return spec_comment, vis_comment, prop_comment, heatmap_comment


# ---------------------------------------------------------------------------
# Background analysis runner
# ---------------------------------------------------------------------------

def _run_job(job_id: str, url: str):
    """Run the full analysis pipeline in a background thread."""
    job = jobs[job_id]
    output_dir = os.path.join(RESULTS_STATIC, job_id)
    os.makedirs(output_dir, exist_ok=True)

    try:
        # Capture frames
        job.update(progress=5, message="Connecting to listing page...")
        steps = [
            (10, "Loading diamond viewer..."),
            (18, "Waiting for 360° video to start..."),
            (25, "Intercepting video frames..."),
            (33, "Downloading frame data..."),
            (40, "Decoding frames..."),
            (45, "Saving key frames..."),
        ]

        capture_result = [None]
        capture_error = [None]

        def _capture():
            try:
                capture_result[0] = run_capture(url)
            except Exception as exc:
                capture_error[0] = exc

        t = threading.Thread(target=_capture)
        t.start()

        step_idx = 0
        while t.is_alive():
            if step_idx < len(steps):
                pct, msg = steps[step_idx]
                job.update(progress=pct, message=msg)
                step_idx += 1
            time.sleep(2.5)
        t.join()

        if capture_error[0]:
            raise capture_error[0]
        frames_dir = capture_result[0]

        # Scrape specs
        job.update(progress=50, message="Frames captured. Reading diamond specifications...")
        scraped_data = run_scrape(url)

        # Run analysis
        job.update(progress=70, message="Specs found. Scoring visual performance...")
        results = run_analysis(frames_dir, scraped_data, output_dir)

        job.update(progress=90, message="Generating report...")

        # Persist to JSON
        save_data = {
            "url": url,
            "scraped": scraped_data,
            "pixel_scores": results["pixel_scores"],
            "prop_scores": results["prop_scores"],
            "combined_score": results["combined_score"],
            "combined_grade": results["combined_grade"],
            "combined_signal": results["combined_signal"],
            "visual_files": list(results["visual_paths"].keys()),
        }

        json_path = os.path.join(DATA_DIR, f"{job_id}.json")
        with open(json_path, "w") as f:
            json.dump(save_data, f, indent=2, default=str)

        job.update(status="complete", progress=100, message="Analysis complete!")

    except Exception as e:
        job.update(status="error", message=str(e))


# ---------------------------------------------------------------------------
# Routes — Pages
# ---------------------------------------------------------------------------

@app.get("/", response_class=HTMLResponse)
async def landing(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/waiting/{job_id}", response_class=HTMLResponse)
async def waiting_page(request: Request, job_id: str):
    if job_id not in jobs:
        return templates.TemplateResponse("index.html", {"request": request})
    return templates.TemplateResponse("waiting.html", {"request": request, "job_id": job_id})


@app.get("/results/{job_id}", response_class=HTMLResponse)
async def results_page(request: Request, job_id: str):
    json_path = os.path.join(DATA_DIR, f"{job_id}.json")
    if not os.path.isfile(json_path):
        return templates.TemplateResponse("index.html", {"request": request})

    with open(json_path) as f:
        data = json.load(f)

    scraped = data["scraped"]
    pixel_scores = data["pixel_scores"]
    prop_scores = data["prop_scores"]
    combined_score = data["combined_score"]
    combined_grade = data["combined_grade"]
    combined_signal = data["combined_signal"]

    carat = scraped.get("carat", "")
    color = scraped.get("color", "")
    clarity = scraped.get("clarity", "")
    shape = scraped.get("shape", "")
    cut = scraped.get("cut", "")
    diamond_title = f"{carat}ct {color} {clarity} {shape}"
    if cut:
        diamond_title += f" — {cut}"

    verdict, pills, summary_note = generate_summary_data(
        pixel_scores, prop_scores, scraped, combined_score
    )
    spec_comment, vis_comment, prop_comment, heatmap_comment = generate_commentaries(
        pixel_scores, prop_scores, scraped
    )

    # Extras row
    extras = []
    if scraped.get("depth"):
        extras.append(("Depth", f"{scraped['depth']}%"))
    if scraped.get("table"):
        extras.append(("Table", f"{scraped['table']}%"))
    if scraped.get("lw_ratio"):
        extras.append(("L/W Ratio", str(scraped["lw_ratio"])))
    if scraped.get("polish"):
        extras.append(("Polish", scraped["polish"]))
    if scraped.get("symmetry"):
        extras.append(("Symmetry", scraped["symmetry"]))
    if scraped.get("fluorescence"):
        extras.append(("Fluorescence", scraped["fluorescence"]))

    # Proportion items
    prop_keys = ["depth", "table", "lw_ratio", "crown_angle", "pavilion_angle",
                 "polish", "symmetry", "fluorescence"]
    prop_items = [(k, prop_scores[k]) for k in prop_keys if k in prop_scores]

    # Visual categories
    visual_categories = [
        ("brilliance", "Brilliance"),
        ("scintillation", "Sparkle"),
        ("fire", "Fire"),
        ("transparency", "Clarity"),
        ("brightness_level", "Overall Brightness"),
        ("bowtie", "Bow-Tie"),
    ]

    # Heatmap items
    heatmap_items = [
        ("brilliance_map.jpg", "Brightness",
         "How much light bounces back to your eye. Red and orange = bright and lively. Blue = light is leaking out. You want mostly warm colors."),
        ("scintillation_map.jpg", "Sparkle",
         "How much the diamond flashes as it rotates. Red = lots of on-off flashing (the 'wow' factor). Blue = that area stays still. More red = more sparkle."),
        ("fire_map.jpg", "Rainbow Fire",
         "The colorful flashes you see under spotlights — reds, blues, greens. Bright spots = rainbow fire. Note: the vendor's studio lighting can hide fire, so your diamond may show more in person."),
        ("bowtie_map.jpg", "Dark Band (Bow-Tie)",
         "All oval diamonds have a dark band across the middle — it's normal physics. The graph at the bottom shows if the center is darker than the edges. A flat line = even brightness. A dip in the middle = visible dark band."),
        ("best_frame.jpg", "Best Angle",
         "This is the single angle where the diamond looks its brightest and most alive — the photo the retailer would pick."),
    ]

    results_dir = os.path.join(RESULTS_STATIC, job_id)
    heatmap_exists = {fn: os.path.isfile(os.path.join(results_dir, fn))
                      for fn, _, _ in heatmap_items}

    composite_path = os.path.isfile(os.path.join(results_dir, "light_performance.jpg"))
    best_frame_path = os.path.isfile(os.path.join(results_dir, "best_frame.jpg"))
    bowtie_frame_path = os.path.isfile(os.path.join(results_dir, "bowtie_frame.jpg"))

    return templates.TemplateResponse("results.html", {
        "request": request,
        "job_id": job_id,
        "scraped": scraped,
        "pixel_scores": pixel_scores,
        "prop_scores": prop_scores,
        "combined_score": combined_score,
        "combined_grade": combined_grade,
        "combined_signal": combined_signal,
        "signal_color": signal_color(combined_signal),
        "diamond_title": diamond_title,
        "original_url": data.get("url", ""),
        "verdict": verdict,
        "pills": pills,
        "summary_note": summary_note,
        "spec_comment": spec_comment,
        "vis_comment": vis_comment,
        "prop_comment": prop_comment,
        "heatmap_comment": heatmap_comment,
        "extras": extras,
        "visual_categories": visual_categories,
        "prop_items": prop_items,
        "prop_labels": METRIC_HELP,
        "heatmap_items": heatmap_items,
        "heatmap_exists": heatmap_exists,
        "composite_path": composite_path,
        "best_frame_path": best_frame_path,
        "bowtie_frame_path": bowtie_frame_path,
    })


# ---------------------------------------------------------------------------
# Routes — API
# ---------------------------------------------------------------------------

@app.post("/api/analyze")
async def api_analyze(request: Request):
    body = await request.json()
    url = body.get("url", "").strip()

    if not url:
        return JSONResponse({"error": "No URL provided."}, status_code=400)
    if "rarecarat.com" not in url:
        return JSONResponse({"error": "Only Rare Carat URLs are supported right now."}, status_code=400)

    job_id = uuid.uuid4().hex[:12]
    jobs[job_id] = {"status": "running", "progress": 0, "message": "Starting analysis..."}

    thread = threading.Thread(target=_run_job, args=(job_id, url), daemon=True)
    thread.start()

    return JSONResponse({"job_id": job_id})


@app.get("/api/status/{job_id}")
async def api_status(job_id: str):
    job = jobs.get(job_id)
    if not job:
        return JSONResponse({"status": "not_found"}, status_code=404)
    return JSONResponse({
        "status": job.get("status", "running"),
        "progress": job.get("progress", 0),
        "message": job.get("message", ""),
    })


# ---------------------------------------------------------------------------
# Routes — SEO
# ---------------------------------------------------------------------------

@app.get("/sitemap.xml", response_class=Response)
async def sitemap(request: Request):
    base = str(request.base_url).rstrip("/")
    urls = [f"  <url><loc>{base}/</loc><priority>1.0</priority></url>"]

    for fname in sorted(os.listdir(DATA_DIR)):
        if fname.endswith(".json"):
            job_id = fname[:-5]
            urls.append(f"  <url><loc>{base}/results/{job_id}</loc><priority>0.8</priority></url>")

    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
           + "\n".join(urls) + "\n</urlset>")
    return Response(content=xml, media_type="application/xml")


@app.get("/robots.txt", response_class=PlainTextResponse)
async def robots():
    return ("User-agent: *\n"
            "Allow: /\n"
            "Disallow: /waiting/\n"
            "Disallow: /api/\n"
            f"Sitemap: /sitemap.xml\n")
