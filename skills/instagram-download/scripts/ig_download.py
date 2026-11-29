#!/usr/bin/env python3
"""Download an Instagram Reel/video from CDN URLs captured in a browser session.

Input: a JSON file with a list of .mp4 resource URLs (the output of the
browser snippet in SKILL.md). Picks the highest-bitrate video stream and the
audio stream, downloads the full files, and muxes them into one MP4.
"""

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def strip_byte_range(url):
    parts = urllib.parse.urlsplit(url)
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
             if k not in ("bytestart", "byteend")]
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query)))


def efg_meta(url):
    query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
    raw = query.get("efg")
    if not raw:
        return {}
    try:
        return json.loads(base64.b64decode(raw + "=" * (-len(raw) % 4)))
    except ValueError:
        return {}


def download(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as resp, open(dest, "wb") as out:
        shutil.copyfileobj(resp, out)


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_streams", "-show_format", path],
        capture_output=True, text=True, check=True,
    ).stdout
    return json.loads(out)


def stream_of(info, kind):
    return next((s for s in info.get("streams", []) if s.get("codec_type") == kind), None)


def unique_path(path):
    base, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(path):
        path = f"{base} ({n}){ext}"
        n += 1
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--urls-file", required=True, help="JSON list of captured .mp4 URLs")
    ap.add_argument("--output", required=True, help="Destination .mp4 path")
    args = ap.parse_args()

    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            sys.exit(f"error: {tool} not found on PATH (macOS: brew install ffmpeg)")

    with open(args.urls_file) as f:
        urls = json.load(f)
    if isinstance(urls, dict):
        urls = [u["url"] for u in urls.get("streams", [])]
    urls = [u["url"] if isinstance(u, dict) else u for u in urls]

    candidates = {}
    for u in urls:
        if ".mp4" not in u:
            continue
        full = strip_byte_range(u)
        candidates.setdefault(full, efg_meta(full))
    if not candidates:
        sys.exit("error: no .mp4 URLs found; the post may be a photo/carousel or the video never loaded")

    tmp = tempfile.mkdtemp(prefix="igdl-")
    try:
        best_video = best_audio = None
        for i, (url, meta) in enumerate(candidates.items()):
            path = os.path.join(tmp, f"stream{i}.mp4")
            try:
                download(url, path)
            except Exception as e:  # noqa: BLE001
                print(f"warning: download failed ({e}) for stream tagged {meta.get('vencode_tag')}", file=sys.stderr)
                continue
            info = probe(path)
            v, a = stream_of(info, "video"), stream_of(info, "audio")
            if v:
                rate = int(v.get("bit_rate") or meta.get("bitrate") or 0)
                if not best_video or rate > best_video[0]:
                    best_video = (rate, path, v, info)
            elif a:
                rate = int(a.get("bit_rate") or meta.get("bitrate") or 0)
                if not best_audio or rate > best_audio[0]:
                    best_audio = (rate, path, a, info)

        if not best_video:
            sys.exit("error: no video stream could be downloaded; the URLs may have expired, re-capture them")

        output = unique_path(os.path.expanduser(args.output))
        os.makedirs(os.path.dirname(output) or ".", exist_ok=True)
        cmd = ["ffmpeg", "-v", "error", "-i", best_video[1]]
        if best_audio:
            cmd += ["-i", best_audio[1], "-map", "0:v:0", "-map", "1:a:0", "-shortest"]
        cmd += ["-c", "copy", "-movflags", "+faststart", output]
        subprocess.run(cmd, check=True)

        v = best_video[2]
        duration = float(probe(output)["format"]["duration"])
        print(f"saved: {output}")
        print(f"video: {v.get('codec_name')} {v.get('width')}x{v.get('height')}")
        print(f"audio: {best_audio[2].get('codec_name') if best_audio else 'none (video had no separate audio track)'}")
        print(f"duration: {duration:.1f}s")
        print(f"size: {os.path.getsize(output) / 1_000_000:.1f} MB")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
