import json, gzip, urllib.request, os, re, concurrent.futures as cf
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
os.makedirs('fast', exist_ok=True)
FONTI = {
 'samsung': 'https://i.mjh.nz/SamsungTVPlus/.channels.json.gz',
 'plex': 'https://i.mjh.nz/Plex/.channels.json.gz',
 'pluto': 'https://i.mjh.nz/PlutoTV/.channels.json.gz',
 'roku': 'https://i.mjh.nz/Roku/.channels.json.gz',
}
def get(u, n=None):
    r = urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': UA}), timeout=30)
    return r.geturl(), r.read() if n is None else r.read(n)
dati = {}
for k, u in FONTI.items():
    try:
        _, b = get(u)
        if b[:2] == b'\x1f\x8b': b = gzip.decompress(b)
        dati[k] = json.loads(b)
        json.dump(dati[k], open(f'fast/{k}.json', 'w'), ensure_ascii=False)
    except Exception as e:
        open(f'fast/{k}.errore', 'w').write(str(e))
# risolvi i rinvii jmp2.uk dei canali Samsung (tutte le regioni)
ris = {}
def risolvi(cid):
    try:
        u, b = get(f'https://jmp2.uk/sam-{cid}.m3u8', 3000)
        return cid, u, b.decode('utf-8', 'replace')[:200]
    except Exception as e:
        return cid, None, str(e)[:100]
try:
    ids = set()
    for reg, r in dati['samsung'].get('regions', {}).items():
        ids.update(r.get('channels', {}).keys())
    with cf.ThreadPoolExecutor(24) as ex:
        for cid, u, t in ex.map(risolvi, sorted(ids)):
            ris[cid] = {'url': u, 'testa': t}
except Exception as e:
    ris['_errore'] = str(e)
json.dump(ris, open('fast/samsung_url.json', 'w'), ensure_ascii=False, indent=0)
