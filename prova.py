import json, urllib.request, urllib.parse, re, http.cookiejar
d = json.load(open('candidati.json'))
lista = d['A_https_con_permesso'] + d['B_http_ufficiali']
UA_DEF = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
def prendi(op, url, t, n=200000):
    h = {'User-Agent': t.get('user_agent') or UA_DEF}
    if t.get('referer'): h['Referer'] = t['referer']; h['Origin'] = t['referer'].rstrip('/')
    r = op.open(urllib.request.Request(url, headers=h), timeout=12)
    return r.geturl(), r.read(n)
def prova(t):
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    try:
        u, b = prendi(op, t['dove'], t); s = b.decode('utf-8', 'replace')
        if '#EXTM3U' not in s: return 'non m3u'
        righe = [x.strip() for x in s.splitlines() if x.strip() and not x.startswith('#')]
        if not righe: return 'vuota'
        v = urllib.parse.urljoin(u, righe[0])
        if '#EXT-X-STREAM-INF' in s:
            u, b = prendi(op, v, t); s = b.decode('utf-8', 'replace')
            righe = [x.strip() for x in s.splitlines() if x.strip() and not x.startswith('#')]
            if not righe: return 'variante vuota'
            v = urllib.parse.urljoin(u, righe[0])
        prendi(op, v, t, 2000)
        return 'ok'
    except Exception as e:
        return 'errore ' + str(e)[:80]
esito = {t['id']: prova(t) for t in lista}
json.dump(esito, open('esito.json', 'w'), indent=1, ensure_ascii=False)
print(json.dumps(esito, indent=1, ensure_ascii=False))
