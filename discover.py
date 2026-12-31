import json, urllib.request, re, pathlib
root=pathlib.Path(__file__).parent
url='https://iptv-org.github.io/iptv/countries/us.m3u'
with urllib.request.urlopen(url,timeout=60) as response:
    lines=response.read().decode('utf-8-sig').splitlines()
priority=['a&e','first 48','cold case','court tv','law & crime','forensic','dateline','48 hours','cops','jail','trublu','crime','investigation','unsolved','oxygen','detective','patrol','reelz','criminal','killer','fbi files']
entries=[]
meta=None
for line in lines:
    if line.startswith('#EXTINF:'):
        meta=line
    elif meta and line.startswith('https://'):
        attrs=dict(re.findall(r'([\\w-]+)="([^"]*)"',meta))
        name=meta.rsplit(',',1)[-1].strip()
        crime=any(p in name.lower() for p in priority)
        entries.append(dict(name=name,id=attrs.get('tvg-id',''),logo=attrs.get('tvg-logo',''),group='Crime' if crime else attrs.get('group-title','Other'),url=line,discovery_source=url,review_status='pending',permission_source=''))
        meta=None
entries.sort(key=lambda c:(c['group']!='Crime',c['name'].lower()))
(root/'candidates.json').write_text(json.dumps(entries,indent=2))
print('Candidates:',len(entries),'Crime:',sum(c['group']=='Crime' for c in entries))
