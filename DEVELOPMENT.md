# VELAZALTV Development Checklist

Status key: Pending · In progress · Implemented · Tested · Verified · Blocked
Completion is calculated from **Verified** tasks only.

| # | Task | Status |
|---|------|--------|
| 1 | Repository public, GitHub Pages live from main /docs | Verified |
| 2 | Audit of Blueprint foundation (README, sources.json, refresh.py, discover.py, workflows) | Verified |
| 3 | Catalog builder (iptv-org US playlist + database + Pluto TV API) | Implemented |
| 4 | Crime category with A&E priority, 35+ channels | In progress |
| 5 | 500+ verified working channels | In progress |
| 6 | Full playback validation engine (HLS chain + segments + ffprobe) | Implemented |
| 7 | Failure thresholds (never drop a channel on one failure) | Implemented |
| 8 | Authorized backup streams per channel | Implemented |
| 9 | M3U generation (tvg-id, tvg-logo, tvg-chno, group-title, EPG header) | Implemented |
| 10 | Category playlists (crime, news, sports, movies, entertainment, kids, documentary, spanish) | Implemented |
| 11 | XMLTV EPG from Pluto TV's own API + iptv-org guide sources | In progress |
| 12 | EPG coverage reporting (never invent a schedule) | Implemented |
| 13 | Hourly validation workflow | Implemented |
| 14 | 6-hourly EPG workflow | Implemented |
| 15 | Daily discovery workflow | Implemented |
| 16 | Weekly full audit workflow with syntax checks | Implemented |
| 17 | Empty-playlist overwrite protection | Implemented |
| 18 | Status dashboard (real generated statistics, copy buttons) | Implemented |
| 19 | VELAZALTV logo on dashboard and playlist branding | Implemented |
| 20 | Every workflow executed and logs inspected | Pending |
| 21 | Playlist + guide verified live at their permanent URLs | Pending |
| 22 | Representative playback test in a standard IPTV player | Pending |
| 23 | Every published crime channel individually playback-tested | Pending |
| 24 | Final delivery report with verified counts | Pending |

## Rules that never bend
- Only free, authorized streams. No paid IPTV, no DRM circumvention, no bypassing geo/auth controls.
- A channel counts as working only after the full playback chain verifies (playlist → variant → segment → ffprobe stream detection). HTTP 200 alone proves nothing.
- No invented schedules. Missing guide coverage is reported, not filled in.
- No duplicate channels to inflate counts.
- The main A&E cable network is included only if an authorized free live feed exists (none found as of Dec 31, 2026).
