# Diamond Analyzer Tools

Toolkit for capturing and analyzing 360-degree diamond videos from online retailers (Rare Carat, Blue Nile) for AI-powered diamond quality analysis.

## Setup

```bash
pip install -r requirements.txt
playwright install chromium
brew install ffmpeg
export ANTHROPIC_API_KEY="your-key-here"  # Required for AI analysis
```

## AI Analysis Tools

### `tools/ai_analyze.py` - AI Diamond Grading (THE MONEY MAKER)
Sends key-angle frames to Claude's vision API for expert gemological analysis. Returns grades, buy/avoid recommendation, and price analysis.

```bash
# Analyze existing frames
cd tools && python ai_analyze.py ~/Desktop/d3_G_VVS1/

# Auto-capture from URL then analyze
python ai_analyze.py --url "https://www.rarecarat.com/diamond/163481203/..."

# With price analysis
python ai_analyze.py ~/Desktop/d3_G_VVS1/ --price 8500 --specs "1.3ct G VVS1 Oval Ideal"

# Use Opus for high-value stones
python ai_analyze.py ~/Desktop/d3_G_VVS1/ --model claude-opus-4-0-20250514
```

Output: `analysis_report.txt` + `analysis_report.json` in the diamond folder, plus a terminal summary with score bars.

### `tools/ai_compare.py` - Side-by-Side Comparison
Compare 2-3 diamonds head-to-head in a single API call.

```bash
cd tools && python ai_compare.py ~/Desktop/d3_G_VVS1/ ~/Desktop/d4_H_IF/
python ai_compare.py ~/Desktop/d3_G_VVS1/ ~/Desktop/d4_H_IF/ --prices 8500 9200
python ai_compare.py ~/Desktop/d3_G_VVS1/ ~/Desktop/d4_H_IF/ --labels "G VVS1" "H IF"
```

Output: `comparison_report.txt` + `comparison_report.json` with winner, value pick, and head-to-head table.

## Capture Tools

### `tools/rc_capture_full.py` - Rare Carat Full Pipeline (START HERE)
One command: give it a Rare Carat diamond URL → intercepts 360 JSON → decodes frames → saves key angles → creates GIF + MP4.

```bash
python tools/rc_capture_full.py "https://www.rarecarat.com/diamond/163481203/1.3ct-h-vvs1-rare-carat-ideal-cut-oval-natural-diamond"
```

### `tools/rc_intercept_360.py` - Rare Carat 360 JSON Interceptor
Just intercepts the 360 viewer JSON URL (useful if you want to process separately).

```bash
python tools/rc_intercept_360.py "https://www.rarecarat.com/diamond/163481203/..."
```

### `tools/rc_decode_frames.py` - Frame Decoder
Takes a JSON URL and decodes it into frames + GIF + MP4.

```bash
python tools/rc_decode_frames.py "https://media.rarecarat.com/video/XXXXX.json" "my_diamond"
```

### `tools/rc_page_scraper.py` - Rare Carat Page Image Scraper
Scrapes all diamond images (main, light, stills) from a product page.

```bash
python tools/rc_page_scraper.py "https://www.rarecarat.com/diamond/158592917/..." "rc_153_diamond"
```

### `tools/bn_scraper.py` - Blue Nile Search & Image Scraper
Search for diamonds on Blue Nile and scrape ring/setting images.

```bash
# Search diamonds
python tools/bn_scraper.py --shape OV --carat-min 1.30 --carat-max 1.35 --color H --clarity IF

# Scrape ring images
python tools/bn_scraper.py --ring-url "https://www.bluenile.com/engagement-rings/..." --ring-name "petite_twist"
```

## Output

All outputs go to `~/Desktop/<name>/` by default:
- `f000.jpg` through `f128.jpg` — Key rotation angles for AI analysis
- `<name>_360.gif` — Animated 360 rotation
- `<name>_360.mp4` — Video version
- `analysis_report.txt` — Full AI gemological analysis (after running ai_analyze.py)
- `analysis_report.json` — Structured grades + scores + recommendation

## How the 360 capture works

Rare Carat serves diamond 360 videos as a JSON file containing ~256 base64-encoded JPEG frames. The tools use Playwright to intercept the network request for this JSON, then decode and reassemble the frames.
