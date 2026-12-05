"""Scrive radio/televisore/bambini.json: tutti i canali per bambini che si vedono direttamente, di tutto il mondo.
Da rifare quando cambiano i file radio/tv/<PAESE>.json:  python radio/televisore/bambini.py"""
import glob, json, os
QUI = os.path.dirname(os.path.abspath(__file__))
TV = os.path.join(QUI, '..', 'tv')
out = []
for f in sorted(glob.glob(os.path.join(TV, '??.json'))):
    cc = os.path.basename(f)[:2]
    cc = 'GB' if cc == 'UK' else cc
    for t in json.load(open(f, encoding='utf-8')):
        if t.get('caso') == 'diretta' and 'Bambini' in (t.get('cat') or []):
            v = {k: t[k] for k in ('id', 'nome', 'logo', 'cat', 'dove', 'geo', 'a_tratti', 'p', 'referer', 'user_agent') if t.get(k) not in (None, '', False)}
            v['paese'] = cc
            out.append(v)
out.sort(key=lambda t: (bool(t.get('geo')), t['nome'].lower()))
json.dump({'nota': 'Canali per bambini che si vedono direttamente in Etere (da radio/tv/*.json, categoria Bambini).', 'canali': out},
          open(os.path.join(QUI, 'bambini.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
print(len(out))
