---
name: instagram-download
description: >-
  Download Instagram Reels and video posts to ~/Downloads as one MP4 without
  logging in, by loading the post in a browser tool and capturing the CDN
  video and audio stream URLs. Use when the user shares an instagram.com/reel/,
  /p/, or /tv/ link and asks to download, save, or grab it, or when yt-dlp
  fails on Instagram with login-required or rate-limit errors.
---

# Instagram download

Instagram blocks `yt-dlp` and plain `curl` on post pages, but a real browser session loads the video. The page fetches separate video and audio streams from the CDN; capture those URLs, then download and merge them with the bundled script.

Requires a browser tool that can run JavaScript in the page, plus `ffmpeg` and `ffprobe` (macOS: `brew install ffmpeg`). Do not ask the user for Instagram cookies or credentials.

## 1. Load the post

Open the post URL in the browser tool. Any of these work:

- Cursor: `cursor-ide-browser` → `browser_navigate` with `newTab: true`
- Claude in Chrome: `navigate`
- Playwright or another browser MCP: its navigate tool

A sign-up popup appears without login. Leave it; the video still loads behind it. If the page shows "Sorry, this page isn't available", the post is private or deleted. Stop and tell the user.

## 2. Capture the stream URLs

Run this in the page (Cursor: `browser_cdp` with `Runtime.evaluate`, `returnByValue: true`; Claude in Chrome: `javascript_tool`):

```js
(() => {
  const seen = new Map();
  for (const r of performance.getEntriesByType('resource')) {
    if (!r.name.includes('.mp4')) continue;
    const u = new URL(r.name);
    u.searchParams.delete('bytestart');
    u.searchParams.delete('byteend');
    let tag = '', bitrate = 0;
    try {
      const efg = JSON.parse(atob(decodeURIComponent(u.searchParams.get('efg'))));
      tag = efg.vencode_tag; bitrate = efg.bitrate;
    } catch {}
    seen.set(u.toString(), { tag, bitrate });
  }
  return [...seen].map(([url, m]) => ({ ...m, url }));
})()
```

Expect two or three entries: one or two video streams (`dash_baseline_*`) and an audio stream (`*_audio`). If the result is empty, wait two seconds and run it again; the video may still be starting. If it stays empty, the post is a photo or carousel without video. Tell the user and stop.

Write the returned array, unchanged, to a temp JSON file (for example `/tmp/ig-<shortcode>.json`) with the file-writing tool. Copy the URLs exactly; they are signed and any edit breaks them.

## 3. Download and merge

Run `scripts/ig_download.py` from this skill's directory (for example `~/.agents/skills/instagram-download/`):

```bash
python3 <skill-dir>/scripts/ig_download.py \
  --urls-file /tmp/ig-<shortcode>.json \
  --output ~/Downloads/instagram-<shortcode>.mp4
```

`<shortcode>` is the ID in the post URL (`instagram.com/p/<shortcode>/`). The script downloads the full streams, uses `ffprobe` to pick the best video and the audio track, merges them without re-encoding, deletes its temp files, and never overwrites (it appends ` (2)`, ` (3)`).

If it reports a 403 or that no video could be downloaded, the signed URLs expired. Reload the page and repeat step 2.

## 4. Report

Delete the temp JSON file. Tell the user the saved path, resolution, duration, and size, quoting what the script printed.
