# Fix Gemini Scoring Bias

## Problem
Gemini consistently underscores diamonds by 2-3 points vs expert assessment:
- Bow-tie: scores 5 ("heavy") when experts say 9 ("very mild")
- Brilliance: scores 6 when experts say 8-9
- Overall: scores 6 "underperforms" when experts say 8-9 "strong buy"

Root causes identified:
1. The negative calibration example (Reference B "skip" diamond) biases Gemini to find problems
2. The bow-tie scoring anchor descriptions are too harsh — Gemini interprets normal oval facet contrast as "heavy bow-tie"
3. No baseline correction applied

## Fix: Two-part approach

### Part 1: Fix the prompt (ai_prompts.py)
- Remove Reference B (negative example) — it's making Gemini too pessimistic
- Soften bow-tie anchor descriptions. Current: "5 = Heavy — broad dark band." Fix: clarify that ALL ovals have some dark center contrast and that's normal, not a bow-tie problem
- Add explicit anchoring: "Most commercially available diamonds with Excellent/Very Good cut grades should score 7-9. Scores of 5 or below indicate genuinely problematic stones that would be rejected by a dealer."
- Add: "The presence of dark facet reflections is NORMAL and indicates good faceting contrast, not a problem."

### Part 2: Post-processing calibration (ai_analyze.py)
- After getting Gemini scores, apply a calibration correction based on our reference data
- Calibration offsets (derived from comparing Gemini vs expert on 2 known stones):
  - bowtie: +2.5 (Gemini 5 → corrected 7.5, vs expert 9 — still conservative)
  - brilliance: +2
  - fire: +1.5
  - scintillation: +2
  - transparency: 0 (Gemini is accurate here)
  - overall: +2
- Cap all scores at 10
- Label output as "calibrated" so user knows correction was applied
- Keep raw scores in JSON for transparency

### Files to modify
- `/Users/salinas/Projects/diamond-analyzer/tools/ai_prompts.py` — fix prompt bias
- `/Users/salinas/Projects/diamond-analyzer/tools/ai_analyze.py` — add post-processing calibration

### Verification
- Run on d4_H_IF with specs, check that calibrated scores align closer to 8-9 range
- Run on d3_G_VVS1 to make sure it doesn't over-correct good stones past 10
