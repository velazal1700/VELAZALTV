import json, pathlib, urllib.request, xml.etree.ElementTree as ET, gzip, datetime, concurrent.futures
root=pathlib.Path(__file__).parent
cfg=json.loads((root/'sources.json').read_text())
out=root/'docs'
out.mkdir(exist_ok=True)
def fetch(url, limit=25000000):
    if not url.startswith('https://'): raise ValueError('HTTPS required')
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'VELAZALTV/1.0'}),timeout=15) as response:
        data=response.read(limit+1)
        if len(data)>limit: raise ValueError('Response too large')
        return data
def check(c):
    try:
        if not c.get('permission_source') or not c.get('id'): return None
        data=fetch(c['url'],2000000)
        if not data.lstrip().startswith(b'#EXTM3U'): return None
        return c
    except Exception: return None
with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
    valid=[c for c in pool.map(check,cfg['channels']) if c]
seen=set()
channels=[]
for c in valid:
    if c['id'] not in seen:
        seen.add(c['id']); channels.append(c)
channels.sort(key=lambda c:(c.get('group')!='Crime',c['name']))
def safe(s): return str(s).replace('"',"'").replace('\n',' ').replace('\r',' ')
lines=['#EXTM3U url-tvg="https://velazal1700.github.io/VELAZALTV/epg.xml"']
for c in channels:
    lines += [f'#EXTINF:-1 tvg-id="{safe(c["id"])}" tvg-logo="{safe(c.get("logo",""))}" group-title="{safe(c.get("group","Other"))}",{safe(c["name"])}',c['url']]
guide=ET.Element('tv',{'generator-info-name':'VELAZALTV'})
for c in channels:
    ET.SubElement(ET.SubElement(guide,'channel',id=c['id']),'display-name').text=c['name']
programmes=set()
for source in cfg['guides']:
    if not source.get('permission_source'): continue
    try:
        raw=fetch(source['url'])
        if raw.startswith(b'\x1f\x8b'): raw=gzip.decompress(raw)
        for p in ET.fromstring(raw).findall('programme'):
            cid=source.get('mapping',{}).get(p.get('channel'),p.get('channel'))
            key=(cid,p.get('start'),p.get('stop'))
            if cid in seen and key not in programmes:
                p.set('channel',cid); guide.append(p); programmes.add(key)
    except Exception as e: print('Guide failed:',type(e).__name__)
(out/'channels.m3u').write_text('\n'.join(lines)+'\n')
ET.ElementTree(guide).write(out/'epg.xml',encoding='utf-8',xml_declaration=True)
(out/'status.json').write_text(json.dumps({'checked':len(cfg['channels']),'manifest_valid':len(channels),'crime':sum(c.get('group')=='Crime' for c in channels),'programmes':len(programmes),'updated':datetime.datetime.now(datetime.timezone.utc).isoformat()},indent=2))
