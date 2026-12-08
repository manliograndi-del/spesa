import json, urllib.request, urllib.parse, re, http.cookiejar, html
UA_DEF = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
def prendi(op, url, t={}, n=600000):
    h = {'User-Agent': t.get('user_agent') or UA_DEF, 'Accept-Language': 'it,en;q=0.8'}
    if t.get('referer'): h['Referer'] = t['referer']; h['Origin'] = t['referer'].rstrip('/')
    r = op.open(urllib.request.Request(url, headers=h), timeout=15)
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
PAT = re.compile(r'''https?:(?:\\?/){2}[^"'\s<>()]*?(?:\.m3u8|\.mpd|youtube\.com/(?:embed/|watch\?v=|channel/[^"'\s<>/]+/live)|mdstrm\.com/[^"'\s<>]*|youtu\.be/|player\.[^"'\s<>]+|/live[^"'\s<>]*\.json|stream[^"'\s<>]*)[^"'\s<>]*''', re.I)
def pagina(url):
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    try:
        u, b = prendi(op, url); s = html.unescape(b.decode('utf-8', 'replace')).replace('\\u002F', '/').replace('\\/', '/')
        trovati = sorted(set(PAT.findall(s)))[:40]
        ifr = sorted(set(re.findall(r'<iframe[^>]+src=["\']([^"\']+)', s, re.I)))[:8]
        return {'finale': u, 'n': len(s), 'link': trovati, 'iframe': ifr, 'testo': s[:1500] if len(s) < 5000 else ''}
    except Exception as e:
        return {'errore': str(e)[:120]}
esito = {}
try:
    d = json.load(open('candidati.json'))
    esito['flussi'] = {t['id']: prova(t) for t in d.get('lista', [])}
except Exception as e:
    esito['flussi'] = str(e)
try:
    esito['pagine'] = {nome: {u: pagina(u) for u in urls} for nome, urls in json.load(open('pagine.json')).items()}
except Exception as e:
    esito['pagine'] = str(e)
import subprocess; subprocess.run(['python3', 'yt.py'])
try:
    esito['yt'] = json.load(open('esito_yt.json'))
except Exception as e:
    esito['yt'] = str(e)
json.dump(esito, open('esito.json', 'w'), indent=1, ensure_ascii=False)
