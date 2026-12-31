#!/usr/bin/env python3
"""VELAZALTV stream validation engine.

For every channel in catalog.json:
  1. GET the stream URL (follow redirects, timeout). Must return an HLS playlist.
  2. If it is a master playlist, follow the first variant to a media playlist.
  3. The media playlist must reference at least one segment; fetch the first
     segment (or a byte range of it) and require real data back.
  4. ffprobe the media playlist: at least one video or audio stream must be
     detected. A bare HTTP 200 is never enough.
Results persist in validation.json with per-channel failure counts. A channel
is only dropped from the published playlist after FAIL_THRESHOLD consecutive
failures; a single temporary failure never removes a working channel.
Usage: python3 validate.py [--limit N] [--workers N] [--ids id1,id2]
"""
import argparse, concurrent.futures, json, pathlib, subprocess, sys, time, urllib.request, urllib.error

ROOT = pathlib.Path(__file__).parent
BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
UA = {"User-Agent": BROWSER_UA}
FAIL_THRESHOLD = 3
TIMEOUT = 15


def fetch(url, limit=3_000_000, rng=None):
    headers = dict(UA)
    if rng:
        headers["Range"] = rng
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        data = r.read(limit + 1)
        return r.status, r.geturl(), data


def resolve(base, ref):
    return urllib.request.urljoin(base, ref)


# Pluto TV now serves a "takedown slate" loop (segments named
# ptv_takedownslates) to every third-party HLS player — verified on the
# owner's own TV and from this machine with fake and real Pluto sessions,
# on the old and new stitcher hosts alike (Dec 31, 2026). A slate is a
# valid stream to ffprobe, so Pluto stitcher URLs are excluded outright
# and any provider's slate segments fail validation by name.
PLUTO_MARKERS = ("service-stitcher.clusters.pluto.tv", "cfd-v4-service-channel-stitcher",
                 "ipv4.pluto.tv", "jmp2.uk/plu")
SLATE_MARKERS = ("takedownslate", "take_down_slate", "takedown-slate", "/slate/", "_slate")


def is_pluto_url(u):
    return any(m in (u or "") for m in PLUTO_MARKERS)


def is_slate_url(u):
    low = (u or "").lower()
    return any(m in low for m in SLATE_MARKERS)


def check(url):
    """Return (ok, reason, detail)."""
    try:
        status, final_url, data = fetch(url)
    except urllib.error.HTTPError as e:
        return False, f"http-{e.code}", ""
    except Exception as e:
        return False, f"fetch-{type(e).__name__}", str(e)[:80]
    if status not in (200, 206):
        return False, f"http-{status}", ""
    text = data.decode("utf-8", "replace")
    if "#EXTM3U" not in text[:200]:
        return False, "not-hls", ""
    if "#EXT-X-I-FRAME" in text and "drm" in text.lower():
        return False, "drm-suspected", ""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    media_url = final_url
    if "#EXT-X-STREAM-INF" in text:  # master playlist -> first variant
        variant = next((l for l in lines if not l.startswith("#")), None)
        if not variant:
            return False, "master-no-variant", ""
        media_url = resolve(final_url, variant)
        try:
            _, media_url, data = fetch(media_url)
        except Exception as e:
            return False, f"variant-{type(e).__name__}", str(e)[:80]
        text = data.decode("utf-8", "replace")
        if "#EXTM3U" not in text[:200]:
            return False, "variant-not-hls", ""
        lines = [l.strip() for l in text.splitlines() if l.strip()]
    # Real DRM (Widevine/FairPlay/PlayReady license systems, SAMPLE-AES, skd://
    # key URIs) is never touched. Plain AES-128 with the key file served in the
    # clear from the playlist itself is standard HLS that every player (and
    # ffprobe) handles natively — that is how Pluto TV's own free player works.
    for line in text.splitlines():
        if line.startswith("#EXT-X-KEY") or line.startswith("#EXT-X-SESSION-KEY"):
            if "SAMPLE-AES" in line or "skd://" in line or "WIDEVINE" in line or "PLAYREADY" in line:
                return False, "drm-protected", ""
    # Slate guard: a channel whose media segments are a provider takedown /
    # offline slate is not working, even though it streams fine technically.
    seg_lines = [l for l in lines if not l.startswith("#")]
    if any(is_slate_url(l) for l in seg_lines):
        return False, "slate-served", seg_lines[0][:80] if seg_lines else ""
    segment = next((l for l in lines if not l.startswith("#") and (".ts" in l or ".m4s" in l or ".aac" in l or ".mp4" in l)), None)
    if segment is None:
        segment = next((l for l in lines if not l.startswith("#")), None)
    if segment is None:
        return False, "no-segment", ""
    try:
        s_status, _, s_data = fetch(resolve(media_url, segment), limit=400_000, rng="bytes=0-65535")
        if s_status not in (200, 206) or len(s_data) < 1024:
            return False, "segment-empty", f"status={s_status} bytes={len(s_data)}"
    except Exception as e:
        return False, f"segment-{type(e).__name__}", str(e)[:80]
    # ffprobe: real stream detection, not just HTTP success
    try:
        p = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name",
             "-of", "json", "-timeout", "20000000", "-user_agent", BROWSER_UA, media_url],
            capture_output=True, text=True, timeout=50)
        info = json.loads(p.stdout or "{}")
        streams = info.get("streams", [])
        if not streams:
            return False, "ffprobe-no-streams", (p.stderr or "")[:80]
        kinds = sorted({s.get("codec_type", "?") for s in streams})
        codecs = sorted({s.get("codec_name", "?") for s in streams})
        return True, "ok", f"{','.join(kinds)}:{','.join(codecs)}"
    except subprocess.TimeoutExpired:
        return False, "ffprobe-timeout", ""
    except Exception as e:
        return False, f"ffprobe-{type(e).__name__}", str(e)[:80]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=20)
    ap.add_argument("--ids", default="")
    ap.add_argument("--skip-ok", action="store_true", help="only re-check channels not currently passing")
    args = ap.parse_args()

    catalog = json.loads((ROOT / "catalog.json").read_text())
    state_path = ROOT / "validation.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    if args.skip_ok:
        catalog = [c for c in catalog if not state.get(c["id"], {}).get("ok")]
    if args.ids:
        wanted = set(args.ids.split(","))
        catalog = [c for c in catalog if c["id"] in wanted]
    if args.limit:
        catalog = catalog[: args.limit]

    def run(c):
        # Try the primary URL, then each authorized backup, until one passes.
        # Pluto stitcher URLs are skipped outright: they serve a takedown
        # slate to third-party players (see PLUTO_MARKERS note above).
        reasons = []
        urls = [u for u in (c.get("streams") or [c["url"]]) if not is_pluto_url(u)]
        if not urls:
            return c["id"], False, "pluto-takedown-slate", "", None
        for u in urls:
            ok, reason, detail = check(u)
            if ok:
                return c["id"], True, "ok", detail, u
            reasons.append(f"{reason}")
            if reason == "drm-protected":
                break  # protected content: never work around it
        return c["id"], False, "+".join(sorted(set(reasons))), "", None

    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        for cid, ok, reason, detail, working_url in pool.map(run, catalog):
            prev = state.get(cid, {})
            # Slate results are known-bad, not temporary failures: clear
            # last_ok_at so the channel leaves the published playlist now,
            # not after FAIL_THRESHOLD cycles.
            hard_bad = reason in ("pluto-takedown-slate", "slate-served")
            state[cid] = {
                "ok": ok, "reason": reason, "detail": detail,
                "working_url": working_url,
                "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "fail_count": 0 if ok else int(prev.get("fail_count", 0)) + 1,
                "last_ok_at": None if hard_bad else (prev.get("last_ok_at") if not ok else time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())),
            }
            done += 1
            if done % 100 == 0:
                print(f"  ...{done}/{len(catalog)}", flush=True)
    state_path.write_text(json.dumps(state, indent=1))
    ok_n = sum(1 for c in catalog if state[c["id"]]["ok"])
    print(f"Validated {len(catalog)}: {ok_n} working, {len(catalog) - ok_n} failing")
    return 0


if __name__ == "__main__":
    sys.exit(main())
