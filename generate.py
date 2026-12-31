#!/usr/bin/env python3
"""Generate the published VELAZALTV outputs from catalog.json + validation.json:
  docs/channels.m3u + one playlist per category, docs/status.json, and the
  docs/index.html dashboard. Refuses to publish an empty playlist: if no
  channel currently passes, the last known good files are left untouched.
A channel is published when its latest check passed, or it passed before and
has fewer than 3 consecutive failures (temporary failures never erase a
working channel).
"""
import datetime, json, pathlib, sys

ROOT = pathlib.Path(__file__).parent
DOCS = ROOT / "docs"
BASE = "https://velazal1700.github.io/VELAZALTV"
GROUP_ORDER = ["Crime", "News", "Sports", "Movies", "Entertainment", "Kids", "Documentary", "Spanish"]
GROUP_FILE = {"Crime": "crime", "News": "news", "Sports": "sports", "Movies": "movies",
              "Entertainment": "entertainment", "Kids": "kids", "Documentary": "documentary",
              "Spanish": "spanish"}
# A&E-branded FAST channels whose catalog names do not all carry the brand.
AE_BRANDS = {"Crime 360", "Cold Case Files", "The First 48 by A&E", "A&E Live PD: Greatest Shifts",
             "Live PD Presents", "60 Days In by A&E", "A&E's Alaska State Troopers",
             "Alaska State Troopers", "Chaos in the Cam by A&E"}


def safe(s):
    return str(s or "").replace('"', "'").replace("\n", " ").replace("\r", " ")


def load():
    catalog = json.loads((ROOT / "catalog.json").read_text())
    state = json.loads((ROOT / "validation.json").read_text()) if (ROOT / "validation.json").exists() else {}
    return catalog, state


PLUTO_MARKERS = ("service-stitcher.clusters.pluto.tv", "cfd-v4-service-channel-stitcher",
                 "ipv4.pluto.tv", "jmp2.uk/plu")


def is_published(v):
    return bool(v.get("ok")) or (bool(v.get("last_ok_at")) and int(v.get("fail_count", 99)) < 3)


def is_pluto_url(u):
    # Pluto serves takedown slates to third-party players (Dec 31, 2026):
    # a Pluto URL must never reach a published playlist, including via the
    # last-known-good grace path.
    return any(m in (u or "") for m in PLUTO_MARKERS)


def main():
    catalog, state = load()
    published, offline = [], []
    for c in catalog:
        v = state.get(c["id"], {})
        c = dict(c)
        c["_v"] = v
        if v.get("working_url"):
            c["url"] = v["working_url"]
        (published if is_published(v) and not is_pluto_url(c["url"]) else offline).append(c)
    if not published:
        print("REFUSING to publish: zero working channels (last known good files preserved)")
        return 1
    published.sort(key=lambda c: (GROUP_ORDER.index(c["group"]), c["number"]))

    def extinf(c):
        return (f'#EXTINF:-1 tvg-id="{safe(c["id"])}" tvg-name="{safe(c["name"])}" '
                f'tvg-logo="{safe(c.get("logo"))}" tvg-chno="{c["number"]}" '
                f'group-title="{safe(c["group"])}",{safe(c["name"])}')

    header = f'#EXTM3U url-tvg="{BASE}/epg.xml" x-tvg-url="{BASE}/epg.xml"'
    lines = [header]
    for c in published:
        lines += [extinf(c), c["url"]]
    (DOCS / "channels.m3u").write_text("\n".join(lines) + "\n")
    for g in GROUP_ORDER:
        sub = [c for c in published if c["group"] == g]
        glines = [header] + [x for c in sub for x in (extinf(c), c["url"])]
        (DOCS / f"{GROUP_FILE[g]}.m3u").write_text("\n".join(glines) + "\n")

    epg_stats = {}
    if (DOCS / "epg-stats.json").exists():
        epg_stats = json.loads((DOCS / "epg-stats.json").read_text())
    by_group = {g: sum(1 for c in published if c["group"] == g) for g in GROUP_ORDER}
    crime = [c for c in published if c["group"] == "Crime"]
    ae = [c for c in crime if "a&e" in c["name"].lower() or c["name"] in AE_BRANDS]
    checked = [v.get("checked_at", "") for v in state.values() if v.get("checked_at")]
    failures = sorted(
        ({"name": c["name"], "group": c["group"], "reason": state[c["id"]].get("reason", "")}
         for c in catalog if not state.get(c["id"], {}).get("ok")),
        key=lambda f: f["name"])[:12]
    recent_ok = sorted(
        ({"name": c["name"], "group": c["group"]} for c in published if c["_v"].get("last_ok_at")),
        key=lambda f: f["name"])[:12]
    now = datetime.datetime.now(datetime.timezone.utc)
    status = {
        "service": "VELAZALTV",
        "updated": now.isoformat(),
        "discovered": len(catalog),
        "authorized": len(catalog),
        "working": len(published),
        "offline": len(offline),
        "crime": len(crime),
        "ae_branded": len(ae),
        "by_category": by_group,
        "epg_coverage_pct": round(100 * epg_stats.get("epg_channels_covered", 0) / max(1, len(published)), 1),
        "epg_programmes": epg_stats.get("epg_programmes", 0),
        "epg_days_ahead": epg_stats.get("epg_days_ahead", 0),
        "last_validation": max(checked) if checked else None,
        "last_epg_refresh": epg_stats.get("epg_built_at"),
        "recent_failures": failures,
        "recently_verified": recent_ok,
        "urls": {"playlist": f"{BASE}/channels.m3u", "epg": f"{BASE}/epg.xml", "crime": f"{BASE}/crime.m3u"},
    }
    (DOCS / "status.json").write_text(json.dumps(status, indent=2))
    write_dashboard(status)
    print(f"Published {len(published)} channels (Crime {len(crime)}, A&E {len(ae)}), offline {len(offline)}")
    return 0


def write_dashboard(s):
    cats = "".join(
        f'<div class="cat"><span>{g}</span><b>{n}</b></div>' for g, n in s["by_category"].items())
    fails = "".join(
        f'<li><span>{f["name"]}</span><em>{f["group"]} · {f["reason"]}</em></li>' for f in s["recent_failures"]) or "<li>None</li>"
    recent = "".join(
        f'<li><span>{f["name"]}</span><em>{f["group"]}</em></li>' for f in s["recently_verified"]) or "<li>—</li>"
    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>VELAZALTV — Free US Television</title>
<style>
:root{{--bg:#070b16;--panel:#0e1526;--line:#1d2a47;--txt:#eef2fb;--dim:#8fa3c8;--acc:#22d3ee;--acc2:#a855f7}}
*{{box-sizing:border-box}}body{{margin:0;background:radial-gradient(1200px 600px at 50% -10%,#16224a,var(--bg));color:var(--txt);font-family:system-ui,-apple-system,'Segoe UI',Roboto,sans-serif}}
.wrap{{max-width:880px;margin:0 auto;padding:28px 18px 60px}}
header{{text-align:center;padding:18px 0 6px}}header img{{width:150px;height:150px;border-radius:28px;box-shadow:0 12px 44px rgba(34,211,238,.25)}}
h1{{margin:14px 0 2px;font-size:34px;letter-spacing:3px}}h1 b{{background:linear-gradient(90deg,var(--acc),var(--acc2));-webkit-background-clip:text;background-clip:text;color:transparent}}
.sub{{color:var(--dim);font-size:14px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(128px,1fr));gap:10px;margin:24px 0}}
.card{{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:16px 10px;text-align:center}}
.card b{{display:block;font-size:27px}}.card span{{color:var(--dim);font-size:12px;text-transform:uppercase;letter-spacing:1px}}
.card.hot b{{color:var(--acc)}}
.cats{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}}
.cat{{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:12px 14px;display:flex;justify-content:space-between}}
.cat b{{color:var(--acc)}}h2{{font-size:16px;letter-spacing:2px;color:var(--dim);text-transform:uppercase;margin:28px 0 10px}}
.linkbox{{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:14px;margin-bottom:10px}}
.linkbox code{{display:block;word-break:break-all;color:var(--acc);font-size:13px;margin-bottom:10px}}
button{{background:linear-gradient(90deg,var(--acc),var(--acc2));border:0;color:#04121a;font-weight:700;border-radius:10px;padding:10px 16px;font-size:14px;cursor:pointer}}
ul{{list-style:none;margin:0;padding:0}}li{{display:flex;justify-content:space-between;gap:10px;padding:8px 2px;border-bottom:1px solid var(--line);font-size:14px}}
li em{{color:var(--dim);font-style:normal;font-size:12px;text-align:right}}
footer{{color:var(--dim);font-size:12px;text-align:center;margin-top:34px;line-height:1.7}}
</style></head><body><div class="wrap">
<header><img src="logo.png" alt="VELAZALTV logo"><h1>VELAZAL <b>TV</b></h1>
<div class="sub">Free, authorized US television · Live playlist &amp; guide · Guide times display in your local time</div></header>
<div class="grid">
<div class="card hot"><b>{s['working']}</b><span>Working channels</span></div>
<div class="card"><b>{s['discovered']}</b><span>Discovered</span></div>
<div class="card"><b>{s['offline']}</b><span>Offline now</span></div>
<div class="card hot"><b>{s['crime']}</b><span>Crime channels</span></div>
<div class="card"><b>{s['ae_branded']}</b><span>A&amp;E-branded</span></div>
<div class="card"><b>{s['epg_coverage_pct']}%</b><span>Guide coverage</span></div>
</div>
<h2>Channels by category</h2><div class="cats">{cats}</div>
<h2>Add VELAZALTV to your player</h2>
<div class="linkbox"><code>{s['urls']['playlist']}</code><button onclick="cp(this,'{s['urls']['playlist']}')">Copy playlist URL</button></div>
<div class="linkbox"><code>{s['urls']['epg']}</code><button onclick="cp(this,'{s['urls']['epg']}')">Copy guide URL</button></div>
<div class="linkbox"><code>{s['urls']['crime']}</code><button onclick="cp(this,'{s['urls']['crime']}')">Copy crime-only URL</button></div>
<h2>Recently verified working</h2><ul>{recent}</ul>
<h2>Recent failures</h2><ul>{fails}</ul>
<footer>Last stream validation: {s['last_validation'] or '—'} · Last guide refresh: {s['last_epg_refresh'] or '—'}<br>
Streams are checked every hour; the guide refreshes every 6 hours. Only free, authorized streams are listed — nothing paywalled, nothing DRM-locked.<br>VELAZALTV · Updated {s['updated']}</footer>
</div><script>function cp(b,t){{navigator.clipboard.writeText(t).then(()=>{{b.textContent='Copied ✓';setTimeout(()=>b.textContent='Copy',1600)}})}}</script>
</body></html>"""
    (DOCS / "index.html").write_text(html)


if __name__ == "__main__":
    sys.exit(main())
