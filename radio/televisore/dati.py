"""Prepara televisore/dati.json: i dati leggeri per la versione TV di Etere.

Per ogni paese: nome in italiano, continente, centro sul globo e le radio
principali (prima le nazionali di RADIO_NAZ in index.html, poi le più ascoltate).
Le TV restano in tv/<CC>.json e si caricano quando si sceglie il paese.

Uso:  python radio/televisore/dati.py [percorso/ne_110m_admin_0_countries.geojson]
"""
import json, os, re, subprocess, sys, unicodedata
from collections import defaultdict
from statistics import median

QUI = os.path.dirname(os.path.abspath(__file__))
RADIO = os.path.dirname(QUI)
GEO = sys.argv[1] if len(sys.argv) > 1 else os.path.join(RADIO, '.cache', 'ne_110m_admin_0_countries.geojson')
CONT = {'Europe': 'europa', 'Africa': 'africa', 'Asia': 'asia', 'North America': 'americhe',
        'South America': 'americhe', 'Oceania': 'oceania'}
MENO99 = {'France': 'FR', 'Norway': 'NO', 'Kosovo': 'XK'}
MAX_RADIO = 40


def carica(nome):
    with open(os.path.join(RADIO, nome), encoding='utf-8') as f:
        return json.load(f)


def righe(d):
    c = d['campi']
    return [dict(zip(c, r)) for r in d['radio']]


def norma(x):
    x = unicodedata.normalize('NFKD', x.lower())
    return ''.join(ch for ch in x if ch.isalnum())


def anello_area_centro(an):
    a = cx = cy = 0.0
    for (x1, y1), (x2, y2) in zip(an, an[1:]):
        k = x1 * y2 - x2 * y1
        a += k; cx += (x1 + x2) * k; cy += (y1 + y2) * k
    if not a:
        return 0, an[0][0], an[0][1]
    return abs(a / 2), cx / (3 * a), cy / (3 * a)


# --- paesi dal geojson: continente e centro del pezzo più grande ---
geo = {}
for f in json.load(open(GEO, encoding='utf-8'))['features']:
    p = f['properties']
    cc = p['ISO_A2'] if p['ISO_A2'] != '-99' else MENO99.get(p['NAME'])
    if not cc or p['CONTINENT'] not in CONT:
        continue
    g = f['geometry']
    poli = g['coordinates'] if g['type'] == 'MultiPolygon' else [g['coordinates']]
    a, x, y = max(anello_area_centro(pp[0]) for pp in poli)
    geo[cc] = {'cont': CONT[p['CONTINENT']], 'lat': round(y, 2), 'lng': round(x, 2)}

# --- radio ---
tutte = righe(carica('stazioni.json'))
viste = {r['uuid'] for r in tutte}
for nome in ('altre.json', 'aggiunte.json'):
    for r in righe(carica(nome)):
        if r['uuid'] not in viste:
            viste.add(r['uuid']); tutte.append(r)
per_paese = defaultdict(list)
for r in tutte:
    if r['paese'] == 'UK':
        r['paese'] = 'GB'
    if r['url'].startswith('https://'):
        per_paese[r['paese']].append(r)

html = open(os.path.join(RADIO, 'index.html'), encoding='utf-8').read()
naz = dict(re.findall(r"^\s+([A-Z]{2}): '([^']*)',?$", html.split('var RADIO_NAZ = {')[1].split('};')[0], re.M))
pos = {}
for u, s in carica('schede.json')['schede'].items():
    if s.get('pos_paese'):
        pos[u] = s['pos_paese']


def radio_paese(cc):
    lista = sorted(per_paese.get(cc, []), key=lambda r: (pos.get(r['uuid'], 10 ** 6), -(r['ascolti'] or 0)))
    out = []
    for v in (naz.get(cc) or '').split('|'):
        n = norma(v)
        if not n:
            continue
        c = [r for r in lista if r not in out and (norma(r['nome']) == n or norma(r['nome']).startswith(n) and len(norma(r['nome'])) <= len(n) + 6)]
        c.sort(key=lambda r: (norma(r['nome']) != n, -(r['ascolti'] or 0)))
        if c:
            out.append(c[0])
    for r in lista:
        if len(out) >= MAX_RADIO:
            break
        if r not in out:
            out.append(r)
    return [[r['nome'], r['url'], 1 if r['hls'] else 0, r['icona'] or '', (r['generi'] or '').split(',')[0]] for r in out]


# --- TV: quante si vedono dentro Etere ---
tvp = carica('tv/paesi.json')['paesi']
if 'UK' in tvp:
    tvp['GB'] = tvp.pop('UK')

paesi = {}
for cc in set(per_paese) | set(tvp):
    ntv = (tvp.get(cc) or [0, 0, 0])
    gioca = ntv[1]   # solo le TV che si vedono direttamente dentro Etere (non YouTube, non sul loro sito)
    rr = radio_paese(cc)
    if gioca == 0 and len(rr) < 3:
        continue
    g = geo.get(cc)
    if not g:
        pts = [r for r in per_paese.get(cc, []) if r['lat'] is not None]
        if not pts:
            continue
        lat, lng = median(r['lat'] for r in pts), median(r['lng'] for r in pts)
        # continente del paese più vicino
        vic = min(geo.values(), key=lambda v: (v['lat'] - lat) ** 2 + (v['lng'] - lng) ** 2)
        g = {'cont': vic['cont'], 'lat': round(lat, 2), 'lng': round(lng, 2)}
    # quanto è ascoltato il paese su radio-browser: serve a mettere prima i paesi più noti
    k = sum(r['ascolti'] or 0 for r in per_paese.get(cc, []))
    paesi[cc] = {'c': g['cont'], 'lat': g['lat'], 'lng': g['lng'], 'tv': gioca, 'k': k, 'r': rr}

# nomi in italiano (Intl di node)
js = "const d=new Intl.DisplayNames(['it'],{type:'region'});const o={};for(const c of process.argv.slice(1)){try{o[c]=d.of(c)}catch(e){o[c]=c}}console.log(JSON.stringify(o))"
try:
    nomi = json.loads(subprocess.check_output(['node', '-e', js] + sorted(paesi)))
except Exception:
    nomi = {}
for cc, p in paesi.items():
    p['n'] = {'HK': 'Hong Kong', 'MO': 'Macao'}.get(cc) or nomi.get(cc, cc)

out = {'nota': 'Generato da televisore/dati.py da stazioni.json, altre.json, aggiunte.json, schede.json e tv/paesi.json. '
               'r = [nome, url, hls, icona, genere]; tv = TV che si vedono dentro Etere.',
       'paesi': paesi}
with open(os.path.join(QUI, 'dati.json'), 'w', encoding='utf-8') as f:
    json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
print(len(paesi), 'paesi;', sum(len(p['r']) for p in paesi.values()), 'radio')
