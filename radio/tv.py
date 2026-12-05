"""Costruisce radio/tv.json, l'elenco delle televisioni di Etere.

Fonti (archivio aperto iptv-org, scaricate in radio/.cache/iptv/):
  it.m3u        https://raw.githubusercontent.com/iptv-org/iptv/master/streams/it.m3u
  channels.csv  https://raw.githubusercontent.com/iptv-org/database/master/data/channels.csv
  logos.csv     https://raw.githubusercontent.com/iptv-org/database/master/data/logos.csv
  blocklist.csv https://raw.githubusercontent.com/iptv-org/database/master/data/blocklist.csv
File tenuti a mano:
  radio/tv_prove.json    esito delle prove dei flussi fatte in un browser dall'Italia (url -> true/false)
  radio/tv_youtube.json  TV che trasmettono in diretta sul loro canale YouTube ufficiale (id -> canale)

Ogni TV finisce in uno di tre casi:
  "diretta"  flusso https provato che funziona: si guarda dentro Etere
  "youtube"  diretta sul canale YouTube ufficiale: si guarda dentro Etere col player di YouTube
  "sito"     nessuno dei due: pulsante per guardarla sul sito ufficiale
Uso:  python radio/tv.py            (scarica le fonti e scrive tv.json)
      python radio/tv.py --prove    (scrive solo .cache/iptv/candidati.json, gli url da provare)"""
import csv, json, os, re, sys, urllib.request

QUI = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(QUI, ".cache", "iptv")
FONTI = {
    "it.m3u": "https://raw.githubusercontent.com/iptv-org/iptv/master/streams/it.m3u",
    "channels.csv": "https://raw.githubusercontent.com/iptv-org/database/master/data/channels.csv",
    "logos.csv": "https://raw.githubusercontent.com/iptv-org/database/master/data/logos.csv",
    "blocklist.csv": "https://raw.githubusercontent.com/iptv-org/database/master/data/blocklist.csv",
}
PAESE = "IT"

# server che ripetono canali di altri senza esserne i titolari: esclusi
NON_UFFICIALI = re.compile(r"(cdn-redge\.media|d3k8wzt41aflvx\.cloudfront\.net|workers\.dev|pages\.dev|giocabet\.tv|team-tv\.co|dailymotion\.com)$")

CATEGORIE = {
    "general": "Generaliste", "news": "Notizie", "sports": "Sport", "music": "Musica",
    "religious": "Religiose", "kids": "Bambini", "animation": "Bambini", "movies": "Cinema e serie",
    "series": "Cinema e serie", "classic": "Cinema e serie", "comedy": "Intrattenimento",
    "entertainment": "Intrattenimento", "family": "Intrattenimento", "documentary": "Cultura e documentari",
    "culture": "Cultura e documentari", "education": "Cultura e documentari", "science": "Cultura e documentari",
    "lifestyle": "Stile di vita", "cooking": "Stile di vita", "travel": "Stile di vita", "woman": "Stile di vita",
    "outdoor": "Stile di vita", "relax": "Stile di vita", "auto": "Motori", "business": "Economia",
    "shop": "Televendite", "legislative": "Istituzioni", "public": "Istituzioni", "weather": "Notizie",
}
# grandi gruppi nazionali (per il filtro "Reti nazionali")
NAZIONALI = re.compile(r"\b(rai|mediaset|mediasat|mfe|mediaforeurope|la7|cairo|sky|sky italia|discovery|skydance|paramount|viacom|nickelodeon|nbcuniversal|sportitalia|class editori|cei|rtl 102\.500|de agostini|boing|cartoon network|gedi)\b", re.I)


def uguale(titolo, nome):
    """vero se il titolo del flusso è solo un altro modo di scrivere il nome della TV"""
    n = lambda x: re.sub(r"(tv|hd|italia|sicilia|lombardia)+$", "", re.sub(r"[^a-z0-9]", "", x.lower()))
    return n(titolo) == n(nome) or n(titolo).startswith(n(nome)) and len(n(titolo)) - len(n(nome)) <= 2


def scarica():
    os.makedirs(CACHE, exist_ok=True)
    for nome, url in FONTI.items():
        req = urllib.request.Request(url, headers={"User-Agent": "Etere/1.0"})
        with urllib.request.urlopen(req, timeout=120) as r, open(os.path.join(CACHE, nome), "wb") as f:
            f.write(r.read())


def leggi_flussi():
    """canale -> lista di (url, geobloccato, non sempre in onda)"""
    flussi, testa, opzioni = {}, None, False
    for riga in open(os.path.join(CACHE, "it.m3u"), encoding="utf-8"):
        riga = riga.strip()
        if riga.startswith("#EXTINF"):
            testa, opzioni = riga, False
        elif riga.startswith("#EXTVLCOPT") or riga.startswith("#KODIPROP"):
            opzioni = True  # chiede intestazioni speciali: un browser non le può mandare
        elif riga and not riga.startswith("#") and testa:
            m = re.search(r'tvg-id="([^"@]*)', testa)
            canale = m.group(1) if m else ""
            url = riga
            host = re.match(r"https://([^/:]+)", url)
            ok = (canale and host and not opzioni
                  and not re.fullmatch(r"[\d.]+", host.group(1))
                  and not NON_UFFICIALI.search(host.group(1)))
            if ok:
                titolo = re.sub(r"\s*[\[(].*$", "", testa.split(",", 1)[-1]).strip()
                flussi.setdefault(canale, []).append((url, "[Geo-blocked]" in testa, "[Not 24/7]" in testa, titolo))
            testa = None
    return flussi


def main():
    if "--offline" not in sys.argv and "--prove" not in sys.argv:
        scarica()
    canali = [c for c in csv.DictReader(open(os.path.join(CACHE, "channels.csv"), encoding="utf-8"))
              if c["country"] == PAESE and not c["closed"] and c["is_nsfw"] != "TRUE"]
    bloccati = {b["channel"] for b in csv.DictReader(open(os.path.join(CACHE, "blocklist.csv"), encoding="utf-8"))}
    loghi = {}
    for l in csv.DictReader(open(os.path.join(CACHE, "logos.csv"), encoding="utf-8")):
        if l["url"].startswith("https://") and (l["channel"] not in loghi or not l["feed"]):
            loghi[l["channel"]] = l["url"]
    flussi = leggi_flussi()

    if "--prove" in sys.argv:
        cand = {c["id"]: [f[0] for f in flussi.get(c["id"], [])] for c in canali if c["id"] not in bloccati}
        cand = {k: v for k, v in cand.items() if v}
        json.dump(cand, open(os.path.join(CACHE, "candidati.json"), "w"), ensure_ascii=False, indent=0)
        print(len(cand), "canali,", sum(map(len, cand.values())), "flussi da provare")
        return

    def carica(nome):
        p = os.path.join(QUI, nome)
        return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
    prove = carica("tv_prove.json").get("esiti", {})
    youtube = carica("tv_youtube.json").get("canali", {})

    # TV su YouTube che mancano dall'archivio (o vi risultano chiuse per errore)
    presenti = {c["id"] for c in canali}
    for cid, y in youtube.items():
        if cid not in presenti and y.get("nome"):
            canali.append({"id": cid, "name": y["nome"], "website": y.get("sito", ""), "categories": "",
                           "network": y.get("gruppo", ""), "owners": "", "_cat": y.get("cat", [])})

    tv, conta = [], {"diretta": 0, "youtube": 0, "sito": 0}
    for c in canali:
        cid = c["id"]
        buoni = [] if cid in bloccati else [f for f in flussi.get(cid, []) if prove.get(f[0]) is True]
        # prima quelli visibili ovunque e sempre in onda, poi la versione principale (non quelle regionali)
        buoni.sort(key=lambda f: (f[1], f[2], uguale(f[3], c["name"]) is False, "bis" in f[3].lower()))
        yt = youtube.get(cid)
        if yt and yt.get("sito"):
            c["website"] = yt["sito"]
        sito = c["website"] if c["website"].startswith("http") else ""
        if buoni:
            caso, dove = "diretta", buoni[0][0]
        elif yt and yt.get("embed", True):
            caso, dove = "youtube", yt["canale"]
        elif sito:
            caso, dove = "sito", ""
        else:
            continue
        cat = list(c.get("_cat", []))
        for k in c["categories"].split(";"):
            n = CATEGORIE.get(k.strip())
            if n and n not in cat:
                cat.append(n)
        gruppo = c["network"] or c["owners"].split(";")[0]
        conta[caso] += 1
        tv.append({
            "id": cid, "nome": c["name"], "cat": cat, "sito": sito, "logo": loghi.get(cid, ""),
            "caso": caso, "dove": dove,
            "variante": buoni[0][3] if buoni and not uguale(buoni[0][3], c["name"]) else "",
            "geo": bool(buoni and buoni[0][1]), "a_tratti": bool(buoni and buoni[0][2]),
            "gruppo": gruppo, "nazionale": bool(NAZIONALI.search(gruppo + " " + c["owners"])),
            "paese": PAESE,
        })
    tv.sort(key=lambda t: (not t["nazionale"], {"diretta": 0, "youtube": 1, "sito": 2}[t["caso"]], t["nome"].lower()))
    out = {"nota": "Generato da tv.py dall'archivio aperto iptv-org (database e flussi); flussi provati da tv_prove.json, YouTube da tv_youtube.json.",
           "tv": tv}
    with open(os.path.join(QUI, "tv.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(len(tv), "TV:", conta)


if __name__ == "__main__":
    main()
