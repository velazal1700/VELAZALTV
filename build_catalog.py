#!/usr/bin/env python3
"""Build the VELAZALTV approved-catalog candidate list from the iptv-org database.

Sources (all public, no auth):
  - https://iptv-org.github.io/iptv/countries/us.m3u   (curated US playlist: stream URL, tvg-id, logo, group)
  - https://iptv-org.github.io/api/channels.json        (metadata: categories, network, website, closed/nsfw flags)

Authorization basis: channels are drawn only from the iptv-org public catalog of
freely accessible streams (no DRM, no token/auth URLs). Each entry records its
discovery source and the broadcaster website from the database as evidence.
Output: catalog.json (pre-validation). Validation is a separate step (validate.py).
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
SPANISH_HINTS = ["telemundo", "univision", "unimás", "unimas", "estrella", "azteca", "latino",
                 "español", "espanol", "spanish", "cine latino", "novelas", "galavisión", "galavision"]

CAT_MAP = {
    "news": "News", "sports": "Sports", "movies": "Movies", "kids": "Kids",
    "family": "Kids", "animation": "Kids", "documentary": "Documentary",
    "science": "Documentary", "nature": "Documentary", "history": "Documentary",
    "education": "Documentary", "travel": "Documentary",
}
GROUP_ORDER = ["Crime", "News", "Sports", "Movies", "Entertainment", "Kids", "Documentary", "Spanish"]
NUMBER_BASE = {"News": 100, "Sports": 200, "Movies": 300, "Entertainment": 400,
               "Kids": 500, "Documentary": 600, "Crime": 700, "Spanish": 800}


def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
        return r.read()


def norm(name):
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()


CRIME_FRANCHISES = ["csi", "ncis", "60 days in", "law & order", "criminal minds"]

def is_crime(name, cats):
    if "crime" in cats:
        return True
    n = norm(name)
    if any(norm(t) in n or (len(n) >= 4 and n in norm(t)) for t in CRIME_TARGETS if len(norm(t)) > 3):
        return True
    if any(f" {f} " in f" {n} " or n.startswith(f + " ") or n == f for f in CRIME_FRANCHISES):
        return True
    if "animation" in cats or "kids" in cats:
        return False  # cartoons are not crime channels even with 'detective' in the name
    return any(w in n for w in CRIME_WORDS)


def is_spanish(name):
    n = name.lower()
    return any(h in n for h in SPANISH_HINTS)


def main():
    print("Fetching iptv-org data...")
    us = fetch("https://iptv-org.github.io/iptv/countries/us.m3u").decode("utf-8-sig")
    channels = {c["id"]: c for c in json.loads(fetch("https://iptv-org.github.io/api/channels.json"))}
    streams = json.loads(fetch("https://iptv-org.github.io/api/streams.json"))

    entries, meta = [], None
    for line in us.splitlines():
        if line.startswith("#EXTINF:"):
            meta = line
        elif meta and line.startswith(("http://", "https://")):
            attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', meta))
            name = meta.rsplit(",", 1)[-1].strip()
            # iptv-org playlist ids carry a feed suffix (e.g. "Foo.us@SD");
            # the database id is the part before "@". Use the base id everywhere
            # so M3U tvg-id and XMLTV channel id always match.
            cid = attrs.get("tvg-id", "").split("@")[0]
            entries.append({"id": cid, "name": name, "logo": attrs.get("tvg-logo", ""),
                            "group_hint": attrs.get("group-title", ""), "url": line.strip()})
            meta = None
    print(f"US playlist entries: {len(entries)}")

    by_id = {}
    for e in entries:
        if not e["id"]:
            continue
        ch = channels.get(e["id"])
        if ch is None or ch.get("closed") or ch.get("is_nsfw"):
            continue
        if "drm" in e["url"].lower() or "token" in e["url"].lower():
            continue
        prev = by_id.get(e["id"])
        # Prefer https, then a URL without obvious session parameters
        score = (e["url"].startswith("https://"), "?" not in e["url"])
        if prev is None or score > prev[0]:
            by_id[e["id"]] = (score, e, ch)
    # Second pool: US channels whose streams are in the database but which the
    # curated country playlist does not carry (many Pluto FAST channels, incl.
    # most of the A&E crime family, live only here).
    extra = 0
    for s in streams:
        cid = s.get("channel")
        if not cid or cid in by_id:
            continue
        ch = channels.get(cid)
        if ch is None or ch.get("country") != "US" or ch.get("closed") or ch.get("is_nsfw"):
            continue
        url = s.get("url", "")
        if not url.startswith(("http://", "https://")) or "drm" in url.lower() or "token" in url.lower():
            continue
        by_id[cid] = ((url.startswith("https://"), "?" not in url),
                      {"id": cid, "name": ch["name"], "logo": "", "group_hint": "", "url": url}, ch)
        extra += 1
    print(f"Unique usable channels: {len(by_id)} (incl. {extra} from streams database)")

    # Drop the misspelled "Puto TV" entries: a typo'd clone brand of Pluto TV
    # channels in the database. Duplicates must never inflate the catalog.
    by_id = {cid: v for cid, v in by_id.items()
             if not norm(v[1]["name"]).startswith("puto tv")}

    catalog = []
    for cid, (_, e, ch) in by_id.items():
        cats = ch.get("categories", [])
        e["name"] = ch["name"]  # canonical database name (no quality/label tags)
        if is_spanish(e["name"]):
            group = "Spanish"
        elif is_crime(e["name"], cats):
            group = "Crime"
        else:
            group = next((CAT_MAP[c] for c in cats if c in CAT_MAP), "Entertainment")
        catalog.append({
            "id": cid, "name": e["name"], "logo": e["logo"] or "",
            "group": group, "url": e["url"],
            "network": ch.get("network") or "",
            "website": ch.get("website") or "",
            "categories": cats,
            "source": "iptv-org",
            "permission_source": "iptv-org public catalog (freely accessible stream, no DRM/auth)"
                                 + (f"; broadcaster: {ch['website']}" if ch.get("website") else ""),
            "review_status": "approved-catalog",
        })

    counters = {g: 0 for g in GROUP_ORDER}
    for c in sorted(catalog, key=lambda c: (GROUP_ORDER.index(c["group"]), c["name"].lower())):
        counters[c["group"]] += 1
        c["number"] = NUMBER_BASE[c["group"]] + counters[c["group"]]
    catalog.sort(key=lambda c: (GROUP_ORDER.index(c["group"]), c["number"]))
    (ROOT / "catalog.json").write_text(json.dumps(catalog, indent=2))
    print(f"Catalog written: {len(catalog)} channels")
    for g in GROUP_ORDER:
        print(f"  {g}: {counters[g]}")


if __name__ == "__main__":
    sys.exit(main())
