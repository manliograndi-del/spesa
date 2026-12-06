"""Guarda quali canali YouTube delle TV di Etere sono DAVVERO in diretta adesso.
Scrive dirette.json: {"aggiornato": ..., "canali": {"<id canale YouTube>": "<id del video in diretta>"}}.
I canali che non sono in onda non compaiono: le pagine di Etere li nascondono."""
import json, re, time, urllib.request, datetime
RAW = 'https://raw.githubusercontent.com/manliograndi-del/spesa/gh-pages/radio/'
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'

def prendi(url):
    r = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'en-US,en;q=0.8',
                                             'Cookie': 'CONSENT=YES+cb; SOCS=CAI'})
    return urllib.request.urlopen(r, timeout=30).read().decode('utf-8', 'replace')

g = json.loads(prendi(RAW + 'tv/globo.json'))
campi = g['campi']
canali = sorted({dict(zip(campi, r))['dove'] for r in g['tv'] if r[campi.index('caso')] == 'youtube'})
print(len(canali), 'canali YouTube da controllare')
vivi, diario = {}, []
for c in canali:
    try:
        p = prendi('https://www.youtube.com/channel/%s/live' % c)
        m = re.search(r'<link rel="canonical" href="https://www\.youtube\.com/watch\?v=([\w-]{11})"', p)
        dal_vivo = '"isLiveNow":true' in p and '"isUpcoming":true' not in p
        robot = 'not a bot' in p
        incorporabile = '"playableInEmbed":false' not in p
        if m:
            i = p.find('liveBroadcastDetails'); print(c, 'DETTAGLI', p[i:i+220] if i >= 0 else 'nessun liveBroadcastDetails', '| upcoming' if '"isUpcoming":true' in p else '', '| status', re.findall(r'"playabilityStatus":\{"status":"(\w+)"', p)[:1])
        if m and dal_vivo and incorporabile:
            vivi[c] = m.group(1)
        diario.append('%s %s %s %d' % (c, m.group(1) if m else '-', 'IN DIRETTA' if c in vivi else ('BLOCCATO' if robot else 'spento'), len(p)))
    except Exception as e:
        diario.append('%s errore %s' % (c, e))
    time.sleep(0.7)
print('\n'.join(diario))
print(len(vivi), 'in diretta')
json.dump({'aggiornato': datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%MZ'), 'canali': vivi},
          open('dirette.json', 'w'), separators=(',', ':'))
