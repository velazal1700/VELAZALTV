#!/usr/bin/env python3
"""Build the VELAZALTV channel catalog from legitimate public sources.

Sources (all public, no auth, no DRM):
  - https://iptv-org.github.io/iptv/countries/us.m3u  (curated US playlist)
  - https://iptv-org.github.io/api/channels.json       (channel metadata)
  - https://iptv-org.github.io/api/streams.json        (all known stream URLs)
  - https://api.pluto.tv/v2/channels.json              (Pluto TV official lineup;
    playback via Pluto's own public stitcher, the same endpoint their free
    web player uses — this is also what iptv-org's Pluto links resolve to)

Every channel keeps ALL candidate stream URLs (primary + authorized backups).
Validation (validate.py) decides which URL is published. Authorization basis
is recorded per channel. Output: catalog.json (pre-validation).
"""
import json, re, sys, urllib.request, pathlib

ROOT = pathlib.Path(__file__).parent
UA = {"User-Agent": "VELAZALTV/1.0 (catalog builder)"}

CRIME_TARGETS = [
    "A&E Crime 360", "The First 48", "Cold Case Files", "Live PD", "Alaska State Troopers",
    "Chaos in the Cam", "Chaos on Cam", "COPS", "Jail", "On Patrol", "Dog the Bounty Hunter",
    "Law & Crime", "Court TV", "TruBlu", "Forensic Files", "Dateline", "48 Hours",
    "Oxygen True Crime", "FBI Files", "The New Detectives", "Unsolved Mysteries",
    "FilmRise True Crime", "Pluto TV True Crime", "True Crime", "Chasing Criminals",
    "Crime Scenes", "American Crimes", "Living With Evil", "Most Evil Killers",
    "Crime Cults", "Real Crime", "Got Away With It", "Love Kills", "Famous & Infamous",
    "See It Now",
]
CRIME_WORDS = ["crime", "forensic", "detective", "homicide", "murder", "killer", "investigation discovery"]
CRIME_FRANCHISES = ["csi", "ncis", "60 days in", "law & order", "criminal minds"]
SPANISH_HINTS = ["telemundo", "univision", "unimás", "unimas", "estrella", "azteca", "latino",
                 "español", "espanol", "spanish", "cine latino", "novelas", "galavisión", "galavision"]
CAT_MAP = {
    "news": "News", "sports": "Sports", "movies": "Movies", "kids": "Kids",
    "family": "Kids", "animation": "Kids", "documentary": "Documentary",
    "science": "Documentary", "nature": "Documentary", "history": "Documentary",
    "education": "Documentary", "travel": "Documentary",
}
PLUTO_CATS = {"True Crime": "Crime", "News + Opinion": "News", "Sports": "Sports",
              "Movies": "Movies", "Kids": "Kids", "History + Science": "Documentary",
              "En Español": "Spanish"}
GROUP_ORDER = ["Crime", "News", "Sports", "Movies", "Entertainment", "Kids", "Documentary", "Spanish"]
NUMBER_BASE = {"News": 100, "Sports": 200, "Movies": 300, "Entertainment": 400,
               "Kids": 500, "Documentary": 600, "Crime": 700, "Spanish": 800}
STITCHER = ("https://service-stitcher.clusters.pluto.tv/stitch/hls/channel/{cid}/master.m3u8"
            "?appName=web&appVersion=8.0.0&deviceType=web&deviceMake=Chrome&deviceModel=Chrome"
            "&deviceVersion=131.0&sid=12345678-1234-1234-1234-123456789012"
            "&deviceId=12345678-1234-1234-1234-123456789012&serverSideAds=true&deviceDNT=false")


def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
        return r.read()


def norm(name):
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()


def alias_norm(name):
    n = norm(name).replace(" by a e", "")
    if n.startswith("a e "):
        n = n[4:]
    return n.strip()


def is_crime(name, cats):
    if "crime" in cats:
        return True
    n = norm(name)
    if any(norm(t) in n or (len(n) >= 4 and n in norm(t)) for t in CRIME_TARGETS if len(norm(t)) > 3):
        return True
    if any(f" {f} " in f" {n} " or n.startswith(f + " ") or n == f for f in CRIME_FRANCHISES):
        return True
    if "animation" in cats or "kids" in cats:
        return False
    return any(w in n for w in CRIME_WORDS)


def is_spanish(name):
    n = name.lower()
    return any(h in n for h in SPANISH_HINTS)


def url_score(u):
    return (u.startswith("https://"), "jmp2.uk" not in u, "?" not in u)


# Alex's rule (Dec 31, 2026): US channels only — no foreign channels.
# Drops foreign feeds and foreign-language channels carried in US listings.
# US Spanish-language networks (Telemundo, Univision, 3ABN Latino...) stay:
# Spanish is one of the service's own categories.
FOREIGN_RE = re.compile(
    r"latin america|latinoamerica|latino américa|nouveaux|"
    r"\bindia\b|\bcanada\b|\baustralia\b|\bfrance\b|\bfrench\b|\barabic\b|"
    r"\bkorean\b|\bbrasil\b|\bbrazil\b|bbc news|sky news|bbc earth|bbc food|"
    r"bbc home|bbc travel|british comedy", re.I)


def is_foreign(name):
    return bool(FOREIGN_RE.search(name))


def is_bare_ip(url):
    host = re.sub(r"^https?://", "", url).split("/")[0].split(":")[0]
    return bool(re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", host))


def main():
    print("Fetching sources...")
    us = fetch("https://iptv-org.github.io/iptv/countries/us.m3u").decode("utf-8-sig")
    channels = {c["id"]: c for c in json.loads(fetch("https://iptv-org.github.io/api/channels.json"))}
    streams = json.loads(fetch("https://iptv-org.github.io/api/streams.json"))
    pluto = json.loads(fetch("https://api.pluto.tv/v2/channels.json"))

    # Collect every usable stream URL per channel id.
    urls = {}

    def add(cid, url):
        if not url.startswith(("http://", "https://")):
            return
        low = url.lower()
        if "drm" in low or "token=" in low or "sessionid" in low:
            return
        if is_bare_ip(url):
            return  # bare-IP streams cannot be verified as authorized broadcaster feeds
        urls.setdefault(cid, [])
        if url not in urls[cid]:
            urls[cid].append(url)

    meta = None
    for line in us.splitlines():
        if line.startswith("#EXTINF:"):
            meta = line
        elif meta and line.startswith(("http://", "https://")):
            m = re.search(r'tvg-id="([^"]*)"', meta)
            if m:
                add(m.group(1).split("@")[0], line.strip())
            meta = None
    for s in streams:
        if s.get("channel"):
            add(s["channel"], s.get("url", ""))
    # Unlinked streams (no channel id in the database) matched by exact
    # normalized channel name. These carry real alternate feeds for
    # channels whose linked feeds are Pluto-only — e.g. Live PD Presents
    # via Samsung/Wurl (found Dec 31, 2026, Pluto slate fix).
    by_name = {}
    for ch in channels.values():
        if ch.get("country") == "US":
            by_name.setdefault(norm(ch["name"]), ch["id"])
    merged = 0
    for s in streams:
        if not s.get("channel"):
            cid = by_name.get(norm(s.get("title") or s.get("name") or ""))
            if cid:
                before = len(urls.get(cid, []))
                add(cid, s.get("url", ""))
                merged += len(urls.get(cid, [])) - before
    print(f"Channels with streams: {len(urls)} (incl. {merged} unlinked name-matched)")

    catalog = {}
    for cid, ulist in urls.items():
        ch = channels.get(cid)
        if ch is None or ch.get("country") != "US" or ch.get("closed") or ch.get("is_nsfw"):
            continue
        name = ch["name"]
        if norm(name).startswith("puto tv"):
            continue  # misspelled clone brand in the database
        if is_foreign(name):
            continue  # Alex's rule: US channels only, no foreign channels
        cats = ch.get("categories", [])
        if is_spanish(name):
            group = "Spanish"
        elif is_crime(name, cats):
            group = "Crime"
        else:
            group = next((CAT_MAP[c] for c in cats if c in CAT_MAP), "Entertainment")
        ulist.sort(key=url_score, reverse=True)
        catalog[cid] = {
            "id": cid, "name": name, "logo": "", "group": group,
            "url": ulist[0], "streams": ulist,
            "network": ch.get("network") or "", "website": ch.get("website") or "",
            "categories": cats, "source": "iptv-org",
            "permission_source": "iptv-org public catalog (freely accessible stream, no DRM/auth)"
                                 + (f"; broadcaster: {ch['website']}" if ch.get("website") else ""),
            "review_status": "approved-catalog",
        }
    # Logos from the curated playlist
    meta = None
    for line in us.splitlines():
        if line.startswith("#EXTINF:"):
            meta = line
        elif meta and line.startswith(("http://", "https://")):
            attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', meta))
            cid = attrs.get("tvg-id", "").split("@")[0]
            if cid in catalog and attrs.get("tvg-logo"):
                catalog[cid]["logo"] = attrs["tvg-logo"]
            meta = None

    # Pluto TV: match by loose name; stitcher URL becomes primary (it is the
    # endpoint Pluto's own free web player uses, and the one iptv-org's Pluto
    # shortlinks resolve to). Unmatched Pluto channels join the catalog too.
    by_alias = {alias_norm(c["name"]): c for c in catalog.values()}
    added = matched = 0
    for p in pluto:
        if p.get("visibility") != "everyone" or p.get("plutoOfficeOnly"):
            continue
        if is_foreign(p["name"]):
            continue
        stitch = STITCHER.format(cid=p["_id"])
        hit = by_alias.get(alias_norm(p["name"]))
        if hit is not None:
            if stitch not in hit["streams"]:
                hit["streams"].insert(0, stitch)
            hit["url"] = stitch
            if not hit["logo"]:
                hit["logo"] = (p.get("tile") or {}).get("path", "")
            matched += 1
            continue
        group = PLUTO_CATS.get(p.get("category", ""), "Entertainment")
        if is_spanish(p["name"]):
            group = "Spanish"
        elif is_crime(p["name"], []):
            group = "Crime"
        cid = "pluto-" + p["slug"]
        catalog[cid] = {
            "id": cid, "name": p["name"], "logo": (p.get("tile") or {}).get("path", ""),
            "group": group, "url": stitch, "streams": [stitch],
            "network": "Pluto TV", "website": "https://pluto.tv",
            "categories": [], "source": "pluto-tv",
            "permission_source": "Pluto TV official free service; playback via Pluto's public stitcher (no account, no DRM)",
            "review_status": "approved-catalog",
        }
        added += 1
    print(f"Pluto: {matched} matched to catalog channels, {added} added new")

    out = list(catalog.values())
    counters = {g: 0 for g in GROUP_ORDER}
    for c in sorted(out, key=lambda c: (GROUP_ORDER.index(c["group"]), c["name"].lower())):
        counters[c["group"]] += 1
        c["number"] = NUMBER_BASE[c["group"]] + counters[c["group"]]
    out.sort(key=lambda c: (GROUP_ORDER.index(c["group"]), c["number"]))
    (ROOT / "catalog.json").write_text(json.dumps(out, indent=2))
    print(f"Catalog written: {len(out)} channels")
    for g in GROUP_ORDER:
        print(f"  {g}: {counters[g]}")


if __name__ == "__main__":
    sys.exit(main())
