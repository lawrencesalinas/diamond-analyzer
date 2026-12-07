"""
Rare Carat 360 Frame Decoder

Downloads a Rare Carat 360 JSON (base64-encoded frames), decodes them,
saves key frames as JPGs, and creates a GIF + MP4.

Usage:
    python rc_decode_frames.py <json_url> <output_name> [output_dir]
    python rc_decode_frames.py "https://media.rarecarat.com/video/XXXXX.json" "d1_H_VVS1"
    python rc_decode_frames.py "https://media.rarecarat.com/video/XXXXX.json" "d1_H_VVS1" ~/Desktop
"""
import json
import base64
import os
import sys
import shutil
import subprocess
import urllib.request
from PIL import Image
import io


def download_frames(json_url: str) -> list[bytes]:
    """Download and decode all base64 frames from the JSON URL."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/131.0.0.0 Safari/537.36",
        "Referer": "https://www.rarecarat.com/",
        "Accept": "application/json, */*",
        "Origin": "https://www.rarecarat.com",
    }

    print(f"Downloading frames from {json_url} ...")
    req = urllib.request.Request(json_url, headers=headers)
    with urllib.request.urlopen(req) as r:
        frames_b64 = json.load(r)

    print(f"Got {len(frames_b64)} frames, decoding...")

    decoded = []
    for b64 in frames_b64:
        if isinstance(b64, str):
            if b64.startswith("data:"):
                b64 = b64.split(",", 1)[1]
            decoded.append(base64.b64decode(b64))
        else:
            decoded.append(bytes(b64))

    return decoded


def save_key_frames(frames: list[bytes], out_dir: str, key_indices=None):
    """Save key rotation frames as JPGs for AI analysis."""
    if key_indices is None:
        key_indices = [0, 16, 32, 48, 64, 80, 96, 112, 128]

    os.makedirs(out_dir, exist_ok=True)
    for i in key_indices:
        if i < len(frames):
            img = Image.open(io.BytesIO(frames[i]))
            path = f"{out_dir}/f{i:03d}.jpg"
            img.save(path)
            print(f"  Saved frame {i} -> {path}")


def create_gif(frames: list[bytes], output_path: str, size=(600, 600), duration=40):
    """Create an animated GIF from all frames."""
    pil_frames = []
    for raw in frames:
        img = Image.open(io.BytesIO(raw)).convert("RGB").resize(size)
        pil_frames.append(img)

    pil_frames[0].save(
        output_path,
        save_all=True,
        append_images=pil_frames[1:],
        duration=duration,
        loop=0,
    )
    size_mb = os.path.getsize(output_path) / (1024 * 1024)
    print(f"  GIF: {output_path} ({size_mb:.1f} MB)")


def create_mp4(frames_dir: str, output_path: str, framerate=30):
    """Create an MP4 video from frame JPGs using ffmpeg."""
    result = subprocess.run(
        [
            "ffmpeg", "-y",
            "-framerate", str(framerate),
            "-pattern_type", "glob",
            "-i", f"{frames_dir}/frame_*.jpg",
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            "-crf", "18",
            output_path,
        ],
        capture_output=True, text=True,
    )
    if result.returncode == 0:
        size_mb = os.path.getsize(output_path) / (1024 * 1024)
        print(f"  MP4: {output_path} ({size_mb:.1f} MB)")
    else:
        print(f"  ffmpeg failed: {result.stderr[-300:]}")


def main():
    if len(sys.argv) < 3:
        print("Usage: python rc_decode_frames.py <json_url> <output_name> [output_dir]")
        print("Example: python rc_decode_frames.py 'https://media.rarecarat.com/video/XXX.json' 'd1_H_VVS1'")
        sys.exit(1)

    json_url = sys.argv[1]
    name = sys.argv[2]
    base_dir = os.path.expanduser(sys.argv[3]) if len(sys.argv) > 3 else os.path.expanduser("~/Desktop")
    out_dir = os.path.join(base_dir, name)

    # Download and decode
    raw_frames = download_frames(json_url)

    # Save all frames to tmp for ffmpeg
    tmp_dir = f"/tmp/{name}_all_frames"
    os.makedirs(tmp_dir, exist_ok=True)
    for i, raw in enumerate(raw_frames):
        img = Image.open(io.BytesIO(raw)).convert("RGB")
        img.save(f"{tmp_dir}/frame_{i:04d}.jpg")

    # Save key frames for analysis
    save_key_frames(raw_frames, out_dir)

    # Create GIF
    gif_path = os.path.join(out_dir, f"{name}_360.gif")
    create_gif(raw_frames, gif_path)

    # Create MP4
    mp4_path = os.path.join(out_dir, f"{name}_360.mp4")
    create_mp4(tmp_dir, mp4_path)

    print(f"\nDone! Output in {out_dir}")
    print(f"  Key frames: f000.jpg through f128.jpg")
    print(f"  GIF: {gif_path}")
    print(f"  MP4: {mp4_path}")


if __name__ == "__main__":
    main()
