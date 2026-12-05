"""Scrive radio/televisore/bambini.json: i canali per bambini che si vedono direttamente, di tutto il mondo.
Stessa scelta della pagina principale: righe di radio/tv/globo.json con categoria "Bambini", che si vedono
dentro Etere (caso "diretta"), non "solo nel loro paese" e con p >= 0 (tv.py ha già tolto copie a pagamento e doppioni).
Da rifare quando cambia globo.json:  python radio/televisore/bambini.py"""
import json, os
QUI = os.path.dirname(os.path.abspath(__file__))
g = json.load(open(os.path.join(QUI, '..', 'tv', 'globo.json'), encoding='utf-8'))
nomi = {c: p['n'] for c, p in json.load(open(os.path.join(QUI, 'dati.json'), encoding='utf-8'))['paesi'].items()}
campi = g['campi']
out = []
for r in g['tv']:
    t = dict(zip(campi, r))
    if 'Bambini' in (t.get('cat') or '') and t.get('caso') in ('diretta', 'youtube') and not t.get('geo') and (t.get('p') if t.get('p') is not None else 0) >= 0:
        v = {k: t[k] for k in ('id', 'nome', 'logo', 'dove', 'caso', 'a_tratti', 'p', 'paese') if t.get(k) not in (None, '', False)}
        if v.get('paese') == 'UK': v['paese'] = 'GB'  # dati.json usa GB
        v['cat'] = ['Bambini']
        out.append(v)
out.sort(key=lambda t: (nomi.get(t['paese'], t['paese']), t.get('p', 99), t['nome'].lower()))
json.dump({'nota': 'Canali per bambini che si vedono direttamente in Etere (da radio/tv/globo.json, come la pagina principale).', 'canali': out},
          open(os.path.join(QUI, 'bambini.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
print(len(out))
