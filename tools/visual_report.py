#!/usr/bin/env /opt/anaconda3/bin/python3
"""
visual_report.py – Generate visual analysis images from diamond 360 rotation frames.

Produces:
    brilliance_map.jpg      – Average brightness heatmap (light return)
    scintillation_map.jpg   – Pixel-wise std-dev heatmap (sparkle)
    fire_map.jpg            – High-saturation pixel average (color dispersion)
    bowtie_map.jpg          – Horizontal brightness profile (bow-tie detection)
    best_frame.jpg          – Single brightest frame with label
    light_performance.jpg   – 2x3 composite grid of all visualizations

Usage:
    python visual_report.py <frames_dir> [--output dir]
"""

import argparse
import glob
import os
import sys

import cv2
import numpy as np


# ---------------------------------------------------------------------------
# Frame discovery (mirrors ai_analyze.py logic)
# ---------------------------------------------------------------------------

def discover_frames(source_dir: str) -> list:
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
# Utility helpers
# ---------------------------------------------------------------------------

def _load_frames(paths: list) -> list:
    """Load frames as BGR numpy arrays, skipping any that fail."""
    imgs = []
    for p in paths:
        img = cv2.imread(p)
        if img is not None:
            imgs.append(img)
    return imgs


def _resize_uniform(imgs: list, size: tuple = None) -> list:
    """Resize all images to the same dimensions (smallest common size)."""
    if not imgs:
        return imgs
    if size is None:
        h = min(im.shape[0] for im in imgs)
        w = min(im.shape[1] for im in imgs)
        size = (w, h)
    return [cv2.resize(im, size) for im in imgs]


def _add_label(img, text, pos=None, scale=0.7, thickness=2,
               color=(255, 255, 255), bg_color=(0, 0, 0)):
    """Draw a text label with a dark background rectangle."""
    font = cv2.FONT_HERSHEY_SIMPLEX
    (tw, th), baseline = cv2.getTextSize(text, font, scale, thickness)
    if pos is None:
        pos = (10, th + 14)
    x, y = pos
    # Background rectangle
    cv2.rectangle(img, (x - 4, y - th - 6), (x + tw + 4, y + baseline + 4),
                  bg_color, cv2.FILLED)
    cv2.putText(img, text, (x, y), font, scale, color, thickness, cv2.LINE_AA)
    return img


def _add_colorbar(img, colormap, label_low="Low", label_high="High"):
    """Add a vertical color-scale legend bar on the right side of the image."""
    h, w = img.shape[:2]
    bar_w = max(30, w // 20)
    bar_h = int(h * 0.6)
    bar_x = w - bar_w - 15
    bar_y = (h - bar_h) // 2

    # Build gradient strip
    gradient = np.linspace(255, 0, bar_h).astype(np.uint8).reshape(-1, 1)
    gradient = np.repeat(gradient, bar_w, axis=1)
    colored = cv2.applyColorMap(gradient, colormap)

    # Paste onto image
    img[bar_y:bar_y + bar_h, bar_x:bar_x + bar_w] = colored

    # Border
    cv2.rectangle(img, (bar_x - 1, bar_y - 1),
                  (bar_x + bar_w, bar_y + bar_h), (200, 200, 200), 1)

    # Labels
    font = cv2.FONT_HERSHEY_SIMPLEX
    sc = 0.45
    cv2.putText(img, label_high, (bar_x - 4, bar_y - 6),
                font, sc, (255, 255, 255), 1, cv2.LINE_AA)
    cv2.putText(img, label_low, (bar_x - 4, bar_y + bar_h + 16),
                font, sc, (255, 255, 255), 1, cv2.LINE_AA)
    return img


# ---------------------------------------------------------------------------
# Individual visualizations
# ---------------------------------------------------------------------------

def make_brilliance_map(frames: list) -> np.ndarray:
    """Average all frames, convert to grayscale, apply JET heatmap."""
    stack = np.stack(frames).astype(np.float32)
    avg = np.mean(stack, axis=0).astype(np.uint8)
    gray = cv2.cvtColor(avg, cv2.COLOR_BGR2GRAY)
    heatmap = cv2.applyColorMap(gray, cv2.COLORMAP_JET)
    _add_label(heatmap, "Brilliance Map (Light Return)")
    _add_colorbar(heatmap, cv2.COLORMAP_JET, "Dark", "Bright")
    return heatmap


def make_scintillation_map(frames: list) -> np.ndarray:
    """Pixel-wise standard deviation across frames -> heatmap."""
    stack = np.stack(frames).astype(np.float32)
    # Convert each to grayscale for a single-channel std
    grays = np.stack([cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float32)
                      for f in frames])
    std = np.std(grays, axis=0)
    # Normalize to 0-255
    std_norm = cv2.normalize(std, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    heatmap = cv2.applyColorMap(std_norm, cv2.COLORMAP_JET)
    _add_label(heatmap, "Scintillation Map (Sparkle)")
    _add_colorbar(heatmap, cv2.COLORMAP_JET, "Static", "Sparkle")
    return heatmap


def make_fire_map(frames: list) -> np.ndarray:
    """High-saturation, decent-brightness pixels averaged -> warm heatmap."""
    h, w = frames[0].shape[:2]
    accum = np.zeros((h, w), dtype=np.float32)
    count = 0
    for f in frames:
        hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV)
        mask = (hsv[:, :, 1] > 60) & (hsv[:, :, 2] > 100)
        accum += mask.astype(np.float32) * hsv[:, :, 1].astype(np.float32)
        count += 1
    if count > 0:
        accum /= count
    fire_norm = cv2.normalize(accum, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    heatmap = cv2.applyColorMap(fire_norm, cv2.COLORMAP_HOT)
    _add_label(heatmap, "Fire Map (Color Dispersion)")
    _add_colorbar(heatmap, cv2.COLORMAP_HOT, "None", "Fire")
    return heatmap


def make_bowtie_map(frames: list) -> np.ndarray:
    """Average all frames, show horizontal brightness profile across center."""
    stack = np.stack(frames).astype(np.float32)
    avg = np.mean(stack, axis=0).astype(np.uint8)
    gray = cv2.cvtColor(avg, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape

    # Brightness profile across horizontal center band (middle 20% of height)
    band_top = int(h * 0.4)
    band_bot = int(h * 0.6)
    center_band = gray[band_top:band_bot, :]
    profile = np.mean(center_band, axis=0)  # shape (w,)

    # Build visualization
    vis = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)

    # Draw the center band boundaries
    cv2.line(vis, (0, band_top), (w, band_top), (0, 255, 255), 1)
    cv2.line(vis, (0, band_bot), (w, band_bot), (0, 255, 255), 1)

    # Draw brightness profile as an overlay graph at the bottom
    graph_h = int(h * 0.25)
    graph_top = h - graph_h - 10
    # Dark background for graph area
    overlay = vis.copy()
    cv2.rectangle(overlay, (0, graph_top - 5), (w, h), (0, 0, 0), cv2.FILLED)
    vis = cv2.addWeighted(overlay, 0.6, vis, 0.4, 0)

    # Normalize profile to graph height
    p_min, p_max = profile.min(), profile.max()
    if p_max > p_min:
        p_norm = (profile - p_min) / (p_max - p_min)
    else:
        p_norm = np.zeros_like(profile)

    pts = []
    for x in range(w):
        y = int(graph_top + graph_h * (1 - p_norm[x]))
        pts.append((x, y))

    # Fill under curve with gradient color
    for i in range(len(pts) - 1):
        x1, y1 = pts[i]
        x2, y2 = pts[i + 1]
        # Color based on brightness: green=bright, red=dark
        brightness = p_norm[i]
        color = (0, int(255 * brightness), int(255 * (1 - brightness)))
        cv2.line(vis, (x1, y1), (x1, h - 10), color, 1)

    # Draw profile line on top
    for i in range(len(pts) - 1):
        cv2.line(vis, pts[i], pts[i + 1], (255, 255, 255), 2)

    # Gradient bar showing brightness level
    bar_y = graph_top - 25
    for x in range(w):
        val = int(profile[x])
        val = min(255, max(0, val))
        vis[bar_y:bar_y + 15, x] = cv2.applyColorMap(
            np.array([[val]], dtype=np.uint8), cv2.COLORMAP_JET)[0, 0]

    _add_label(vis, "Bow-Tie Analysis (Center Brightness)")

    # Detect bow-tie: check if center is darker than edges
    third = w // 3
    edge_avg = (np.mean(profile[:third]) + np.mean(profile[2 * third:])) / 2
    center_avg = np.mean(profile[third:2 * third])
    if center_avg < edge_avg * 0.85:
        _add_label(vis, "Bow-tie detected", pos=(10, h - 20),
                   scale=0.6, color=(0, 0, 255))
    else:
        _add_label(vis, "No significant bow-tie", pos=(10, h - 20),
                   scale=0.6, color=(0, 255, 0))

    return vis


def make_best_frame(frames: list, paths: list) -> np.ndarray:
    """Return the frame with the highest average brightness, labeled."""
    best_idx = 0
    best_brightness = 0
    for i, f in enumerate(frames):
        gray = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        avg_b = np.mean(gray)
        if avg_b > best_brightness:
            best_brightness = avg_b
            best_idx = i

    best = frames[best_idx].copy()
    name = os.path.basename(paths[best_idx])
    _add_label(best, f"Best Frame: {name}")
    _add_label(best, f"Avg brightness: {best_brightness:.1f}/255",
               pos=(10, best.shape[0] - 20), scale=0.5, color=(200, 255, 200))
    return best


def make_bowtie_frame(frames: list, paths: list) -> np.ndarray:
    """Return the frame with the most pronounced bow-tie (biggest center-vs-edge brightness drop)."""
    worst_idx = 0
    worst_ratio = 1.0  # center/edge ratio — lower = more bow-tie

    for i, f in enumerate(frames):
        gray = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        h, w = gray.shape

        # Center strip: middle 30% width, middle 40% height
        cy1, cy2 = int(h * 0.3), int(h * 0.7)
        cx1, cx2 = int(w * 0.35), int(w * 0.65)
        center = gray[cy1:cy2, cx1:cx2]

        # Edge strips: left 25% and right 25%
        left = gray[cy1:cy2, :int(w * 0.25)]
        right = gray[cy1:cy2, int(w * 0.75):]
        edges = np.concatenate([left.flatten(), right.flatten()])

        center_avg = np.mean(center)
        edge_avg = np.mean(edges)

        if edge_avg > 10:  # avoid division by near-zero
            ratio = center_avg / edge_avg
            if ratio < worst_ratio:
                worst_ratio = ratio
                worst_idx = i

    frame = frames[worst_idx].copy()
    drop_pct = max(0, int((1 - worst_ratio) * 100))
    _add_label(frame, f"Most Bow-Tie: {os.path.basename(paths[worst_idx])}")
    _add_label(frame, f"Center {drop_pct}% darker than edges",
               pos=(10, frame.shape[0] - 20), scale=0.5, color=(200, 150, 150))
    return frame


def make_composite(images: dict, avg_frame: np.ndarray) -> np.ndarray:
    """Create a 2x3 grid with all visualizations and labels."""
    # Determine uniform cell size
    all_imgs = list(images.values()) + [avg_frame]
    target_h = 400
    target_w = 500

    cells = []
    titles = list(images.keys()) + ["Average Frame"]
    imgs = list(images.values()) + [avg_frame]

    for title, img in zip(titles, imgs):
        cell = cv2.resize(img, (target_w, target_h))
        # Title bar at top
        cv2.rectangle(cell, (0, 0), (target_w, 28), (40, 40, 40), cv2.FILLED)
        font = cv2.FONT_HERSHEY_SIMPLEX
        cv2.putText(cell, title, (8, 20), font, 0.55,
                     (220, 220, 220), 1, cv2.LINE_AA)
        cells.append(cell)

    # Pad to 6 if needed
    while len(cells) < 6:
        blank = np.zeros((target_h, target_w, 3), dtype=np.uint8)
        cells.append(blank)

    # Build 2x3 grid
    row1 = np.hstack(cells[0:3])
    row2 = np.hstack(cells[3:6])
    grid = np.vstack([row1, row2])

    # Overall title bar
    title_bar = np.zeros((40, grid.shape[1], 3), dtype=np.uint8)
    title_bar[:] = (50, 50, 50)
    font = cv2.FONT_HERSHEY_SIMPLEX
    cv2.putText(title_bar, "Diamond Light Performance Report", (15, 28),
                font, 0.8, (255, 255, 255), 2, cv2.LINE_AA)
    grid = np.vstack([title_bar, grid])

    return grid


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def generate_visual_report(source_dir: str, output_dir: str = None) -> dict:
    """
    Generate all visual analysis images from diamond rotation frames.

    Args:
        source_dir: Directory containing the rotation frames.
        output_dir: Where to save output images (defaults to source_dir).

    Returns:
        Dict mapping image name to its file path.
    """
    if output_dir is None:
        output_dir = source_dir
    os.makedirs(output_dir, exist_ok=True)

    paths = discover_frames(source_dir)
    if not paths:
        raise FileNotFoundError(f"No frames found in {source_dir}")

    raw_frames = _load_frames(paths)
    if not raw_frames:
        raise RuntimeError(f"Could not load any images from {source_dir}")

    frames = _resize_uniform(raw_frames)
    print(f"Loaded {len(frames)} frames at {frames[0].shape[1]}x{frames[0].shape[0]}")

    # Average frame (used in composite)
    avg_frame = np.mean(np.stack(frames).astype(np.float32),
                        axis=0).astype(np.uint8)
    _add_label(avg_frame, "Average Frame")

    # Generate each visualization
    print("  -> Brilliance map...")
    brilliance = make_brilliance_map(frames)

    print("  -> Scintillation map...")
    scintillation = make_scintillation_map(frames)

    print("  -> Fire map...")
    fire = make_fire_map(frames)

    print("  -> Bow-tie analysis...")
    bowtie = make_bowtie_map(frames)

    print("  -> Best frame selection...")
    best = make_best_frame(frames, paths)

    print("  -> Most bow-tie frame selection...")
    bowtie_frame = make_bowtie_frame(frames, paths)

    # Save individual images
    outputs = {
        "brilliance_map.jpg": brilliance,
        "scintillation_map.jpg": scintillation,
        "fire_map.jpg": fire,
        "bowtie_map.jpg": bowtie,
        "best_frame.jpg": best,
        "bowtie_frame.jpg": bowtie_frame,
    }

    saved = {}
    for name, img in outputs.items():
        p = os.path.join(output_dir, name)
        cv2.imwrite(p, img)
        saved[name] = p
        print(f"  Saved {p}")

    # Composite grid
    print("  -> Composite light performance grid...")
    images_dict = {
        "Brilliance": brilliance,
        "Scintillation": scintillation,
        "Fire": fire,
        "Bow-Tie": bowtie,
        "Best Frame": best,
    }
    composite = make_composite(images_dict, avg_frame)
    comp_path = os.path.join(output_dir, "light_performance.jpg")
    cv2.imwrite(comp_path, composite)
    saved["light_performance.jpg"] = comp_path
    print(f"  Saved {comp_path}")

    print("Visual report complete.")
    return saved


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Generate visual light-performance analysis from diamond 360 frames."
    )
    parser.add_argument("frames_dir",
                        help="Directory containing rotation frames (f001.jpg … or frame_*.jpg)")
    parser.add_argument("--output", "-o", default=None,
                        help="Output directory (defaults to frames_dir)")
    args = parser.parse_args()

    if not os.path.isdir(args.frames_dir):
        print(f"Error: {args.frames_dir} is not a directory", file=sys.stderr)
        sys.exit(1)

    generate_visual_report(args.frames_dir, args.output)


if __name__ == "__main__":
    main()
