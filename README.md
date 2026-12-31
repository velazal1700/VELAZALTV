# VELAZALTV

Free, authorized United States television for any standard IPTV player.

![VELAZALTV logo](docs/logo.png)

## Watch

- **Playlist (all channels):** https://velazal1700.github.io/VELAZALTV/channels.m3u
- **TV guide (XMLTV):** https://velazal1700.github.io/VELAZALTV/epg.xml
- **Crime only:** https://velazal1700.github.io/VELAZALTV/crime.m3u
- **Status dashboard:** https://velazal1700.github.io/VELAZALTV/

Category playlists: `news.m3u` · `sports.m3u` · `movies.m3u` · `entertainment.m3u` · `kids.m3u` · `documentary.m3u` · `spanish.m3u` — Crime always leads the main playlist.

## How it works

- `build_catalog.py` builds the catalog from the iptv-org database and Pluto TV's official lineup. Every channel records its source and authorization basis, keeps all candidate stream URLs (primary + backups), and gets a stable tvg-id and channel number (Crime 700s first in the playlist).
- `validate.py` proves playback the hard way: playlist → variant → media playlist → segment → ffprobe stream detection. A channel is dropped only after 3 consecutive failures, so one bad hour never erases a working channel.
- `build_epg.py` builds the guide from legitimate schedule sources only (never invented); coverage is reported in `docs/status.json`. NOTE (Dec 31, 2026): Pluto TV — formerly the guide source — now serves a takedown slate to all third-party players, so Pluto feeds are excluded from the service entirely and guide coverage is being rebuilt from other sources.
- `generate.py` writes the playlists, `status.json`, and this dashboard — and refuses to publish an empty playlist.

Automation (GitHub Actions): stream validation hourly · guide refresh every 6 hours · discovery daily · full audit weekly.

## Rules

Only free, authorized streams. No paid IPTV subscriptions, no DRM circumvention, no geo/auth bypass, no duplicate channels, no invented schedules.
