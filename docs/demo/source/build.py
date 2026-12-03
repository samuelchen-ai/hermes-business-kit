#!/usr/bin/env python3
"""Rebuild the silent demo: draw the frames with Swift, join them with ffmpeg.

Needs macOS (Swift with AppKit) and ffmpeg with libx264. Run from this folder:
    python3 build.py
"""
import glob
import os
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "hermes-business-kit-demo.mp4")
SECONDS = [7, 11, 11, 8, 10, 10, 7, 8, 9, 8, 6.5]  # one per frame, in order
FADE = 0.5

with tempfile.TemporaryDirectory() as tmp:
    subprocess.run(["swift", os.path.join(HERE, "frames.swift"),
                    os.path.join(HERE, "shots"), tmp], check=True)
    frames = sorted(glob.glob(os.path.join(tmp, "*.png")))
    assert len(frames) == len(SECONDS), "one duration per frame"

    cmd = ["ffmpeg", "-v", "error", "-y"]
    for frame, seconds in zip(frames, SECONDS):
        cmd += ["-loop", "1", "-framerate", "30", "-t", str(seconds), "-i", frame]

    chain, prev, offset = [], "0:v", 0.0
    for i in range(1, len(frames)):
        offset += SECONDS[i - 1] - FADE
        chain.append(f"[{prev}][{i}:v]xfade=transition=fade:duration={FADE}:offset={offset}[v{i}]")
        prev = f"v{i}"
    chain.append(f"[{prev}]format=yuv420p[out]")

    cmd += ["-filter_complex", ";".join(chain), "-map", "[out]", "-r", "30",
            "-c:v", "libx264", "-preset", "slow", "-crf", "20", "-tune", "stillimage",
            "-movflags", "+faststart", OUT]
    subprocess.run(cmd, check=True)
print("wrote", os.path.normpath(OUT))
