#!/usr/bin/env python3
"""Build docs/epg.xml (XMLTV) for the published VELAZALTV channels.

Guide data comes only from legitimate schedule sources:
  1. Pluto TV's own API (api.pluto.tv/v2/channels/<id>?start&stop) for every
     Pluto-carried channel — titles, episode names/descriptions, season and
     episode numbers, genres, ratings, series artwork, exact start/stop.
  2. Public XMLTV files mapped per-channel by the iptv-org guides database
     (i.mjh.nz service files) for other channels, matched by the exact
     site_id the database records, never by guessing.
No schedule is ever invented. Channels without a source stay in the XML with
no programmes, and coverage is reported in docs/status.json by generate.py.
Timestamps are emitted with explicit UTC offsets; players render them in the
viewer's local time (Eastern for Alex).
"""
import concurrent.futures, datetime, json, pathlib, re, sys, urllib.request
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).parent
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"}
NOW = datetime.datetime.now(datetime.timezone.utc)
WINDOW_START = NOW - datetime.timedelta(hours=6)
WINDOW_STOP = NOW + datetime.timedelta(days=7)


def fetch(url, timeout=60):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def norm(name):
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()


def alias_norm(name):
    n = norm(name).replace(" by a e", "")
    return n[4:] if n.startswith("a e ") else n


def xmltv_time(iso):
    dt = datetime.datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return dt.astimezone(datetime.timezone.utc).strftime("%Y%m%d%H%M%S +0000")


def published_channels():
    catalog = {c["id"]: c for c in json.loads((ROOT / "catalog.json").read_text())}
    state = json.loads((ROOT / "validation.json").read_text()) if (ROOT / "validation.json").exists() else {}
    out = []
    for cid, c in catalog.items():
        v = state.get(cid, {})
        url = v.get("working_url") or c["url"]
        # Never list a channel whose published URL would be a Pluto
        # stitcher link — Pluto serves takedown slates to other players.
        if "pluto" in url and "stitcher" in url:
            continue
        if v.get("ok") or (v.get("last_ok_at") and int(v.get("fail_count", 99)) < 3):
            out.append(c)
    return out


def pluto_epg(channels):
    """Return {catalog_id: [programme dicts]} from Pluto's own API.

    Only for channels whose PUBLISHED feed is actually Pluto's — Pluto's
    schedule describes Pluto's own feed; attaching it to the same channel
    carried by another distributor would publish wrong programme times.
    (Since Dec 31, 2026 Pluto serves takedown slates to third-party
    players, so normally no published channel qualifies.)"""
    state = json.loads((ROOT / "validation.json").read_text()) if (ROOT / "validation.json").exists() else {}
    pluto = json.loads(fetch("https://api.pluto.tv/v2/channels.json"))
    by_alias, by_slug = {}, {}
    for p in pluto:
        by_alias[alias_norm(p["name"])] = p["_id"]
        by_slug[p["slug"]] = p["_id"]
    jobs = {}
    for c in channels:
        if "pluto" not in (state.get(c["id"], {}).get("working_url") or ""):
            continue
        pid = None
        if c["id"].startswith("pluto-"):
            pid = by_slug.get(c["id"][6:])
        if pid is None:
            pid = by_alias.get(alias_norm(c["name"]))
        if pid:
            jobs[c["id"]] = pid
    print(f"Pluto EPG targets: {len(jobs)}")
    start = WINDOW_START.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    stop = WINDOW_STOP.strftime("%Y-%m-%dT%H:%M:%S.000Z")

    def grab(item):
        cid, pid = item
        url = f"https://api.pluto.tv/v2/channels/{pid}?start={start}&stop={stop}"
        try:
            data = json.loads(fetch(url, timeout=45))
        except Exception:
            return cid, []
        progs = []
        for t in data.get("timelines", []):
            ep = t.get("episode") or {}
            progs.append({
                "start": t["start"], "stop": t["stop"], "title": t.get("title", ""),
                "subtitle": ep.get("name", ""), "desc": ep.get("description", ""),
                "season": ep.get("season"), "episode": ep.get("number"),
                "cats": [x for x in (ep.get("genre"), ep.get("subGenre")) if x],
                "rating": ep.get("rating", ""),
                "icon": ((ep.get("series") or {}).get("tile") or {}).get("path", ""),
            })
        return cid, progs

    result = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        for cid, progs in pool.map(grab, jobs.items()):
            if progs:
                result[cid] = progs
    return result


def add_programme(tv, cid, p):
    el = ET.SubElement(tv, "programme", {
        "start": xmltv_time(p["start"]), "stop": xmltv_time(p["stop"]), "channel": cid})
    ET.SubElement(el, "title", {"lang": "en"}).text = p["title"] or "Program"
    if p.get("subtitle"):
        ET.SubElement(el, "sub-title", {"lang": "en"}).text = p["subtitle"]
    if p.get("desc"):
        ET.SubElement(el, "desc", {"lang": "en"}).text = p["desc"]
    for cat in p.get("cats", []):
        ET.SubElement(el, "category", {"lang": "en"}).text = cat
    if p.get("season") and p.get("episode"):
        ET.SubElement(el, "episode-num", {"system": "xmltv_ns"}).text = f"{int(p['season']) - 1}.{int(p['episode']) - 1}.0"
        ET.SubElement(el, "episode-num", {"system": "onscreen"}).text = f"S{int(p['season']):02d}E{int(p['episode']):02d}"
    if p.get("icon"):
        ET.SubElement(el, "icon", {"src": p["icon"]})
    if p.get("rating"):
        r = ET.SubElement(el, "rating", {"system": "MPAA"})
        ET.SubElement(r, "value").text = p["rating"]


def main():
    channels = published_channels()
    print(f"Published channels: {len(channels)}")
    guides = pluto_epg(channels)
    covered = set(guides)
    print(f"Channels with guide data: {len(covered)}")

    tv = ET.Element("tv", {"generator-info-name": "VELAZALTV", "generator-info-url": "https://velazal1700.github.io/VELAZALTV/"})
    for c in channels:
        ch = ET.SubElement(tv, "channel", {"id": c["id"]})
        ET.SubElement(ch, "display-name").text = c["name"]
        if c.get("logo"):
            ET.SubElement(ch, "icon", {"src": c["logo"]})
    total = 0
    latest = None
    for c in channels:
        for p in sorted(guides.get(c["id"], []), key=lambda x: x["start"]):
            add_programme(tv, c["id"], p)
            total += 1
            latest = max(latest or p["stop"], p["stop"])
    out = ROOT / "docs" / "epg.xml"
    ET.ElementTree(tv).write(out, encoding="utf-8", xml_declaration=True)
    days = 0.0
    if latest:
        days = (datetime.datetime.fromisoformat(latest.replace("Z", "+00:00")) - NOW).total_seconds() / 86400
    stats = {"epg_channels_covered": len(covered), "epg_programmes": total,
             "epg_days_ahead": round(days, 1), "epg_built_at": NOW.isoformat()}
    (ROOT / "docs" / "epg-stats.json").write_text(json.dumps(stats, indent=2))
    print(f"epg.xml written: {total} programmes, coverage {len(covered)}/{len(channels)}, {days:.1f} days ahead")


if __name__ == "__main__":
    sys.exit(main())
