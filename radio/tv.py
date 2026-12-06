"""Costruisce le televisioni di Etere: radio/tv/<PAESE>.json e radio/tv/paesi.json.

Fonti (archivio aperto iptv-org, in radio/.cache/iptv/):
  repo/streams/*.m3u   i flussi di tutto il mondo   (git clone github.com/iptv-org/iptv, solo la cartella streams)
  channels.csv, logos.csv, blocklist.csv            (raw.githubusercontent.com/iptv-org/database/master/data/)
  freetv.m3u8          l'elenco curato Free-TV/IPTV (solo canali gratuiti e ufficiali): flussi in più e segno "verificata"
File tenuti a mano:
  radio/tv_prove.json    flussi provati in un browser dall'Italia: "ok" = elenco di quelli che funzionano
  radio/tv_youtube.json  TV che trasmettono la diretta sul loro canale YouTube ufficiale

Ogni TV finisce in uno di tre casi:
  "diretta"  flusso https provato che funziona: si guarda dentro Etere
  "youtube"  diretta sul canale YouTube ufficiale, che permette il player esterno
  "sito"     nessuno dei due: pulsante per guardarla sul sito ufficiale
Uso:  python radio/tv.py              scarica le fonti e scrive i file
      python radio/tv.py --offline    usa le fonti già scaricate
      python radio/tv.py --prove      scrive solo .cache/iptv/candidati.json (gli url da provare)"""
import csv, json, os, re, subprocess, sys, unicodedata, urllib.request

QUI = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(QUI, ".cache", "iptv")
USCITA = os.path.join(QUI, "tv")
DB = "https://raw.githubusercontent.com/iptv-org/database/master/data/"

# server che ripetono canali altrui senza esserne i titolari (rivenditori, raccolte, ritrasmissioni): esclusi
NON_UFFICIALI = re.compile(r"(^|\.)(cdn-redge\.media|bozztv\.com|jmp2\.uk|freem3u\.xyz|githubusercontent\.com|github\.io|github\.com|"
                           r"workers\.dev|pages\.dev|onrender\.com|smartplaytv\.in|tangotv\.in|pishow\.tv|cinerama\.uz|antik\.sk|"
                           r"aynaott\.com|giatvcdn\.com|playtv4k\.live|tv360\.bitel\.com\.pe|dethich\.pw|thaimomo\.com|livekadeh\.com|"
                           r"giocabet\.tv|team-tv\.co|dailymotion\.com|rumble\.com|d3k8wzt41aflvx\.cloudfront\.net)$")

CATEGORIE = {
    "general": "Generaliste", "news": "Notizie", "sports": "Sport", "music": "Musica",
    "religious": "Religiose", "kids": "Bambini", "animation": "Bambini", "movies": "Cinema e serie",
    "series": "Cinema e serie", "classic": "Cinema e serie", "comedy": "Intrattenimento",
    "entertainment": "Intrattenimento", "family": "Intrattenimento", "interactive": "Intrattenimento",
    "documentary": "Cultura e documentari", "culture": "Cultura e documentari", "education": "Cultura e documentari",
    "science": "Cultura e documentari", "lifestyle": "Stile di vita", "cooking": "Stile di vita", "travel": "Stile di vita",
    "woman": "Stile di vita", "outdoor": "Stile di vita", "relax": "Stile di vita", "auto": "Motori",
    "business": "Economia", "shop": "Televendite", "legislative": "Istituzioni", "public": "Istituzioni", "weather": "Notizie",
}
# in Italia: i grandi gruppi nazionali (per il filtro "Solo i grandi gruppi")
NAZIONALI_IT = re.compile(r"\b(rai|mediaset|mediasat|mfe|mediaforeurope|la7|cairo|sky|sky italia|discovery|skydance|paramount|viacom|"
                          r"nickelodeon|nbcuniversal|sportitalia|class editori|cei|rtl 102\.500|de agostini|boing|cartoon network|gedi)\b", re.I)


FREETV = "https://raw.githubusercontent.com/Free-TV/IPTV/master/playlist.m3u8"


def scarica():
    os.makedirs(CACHE, exist_ok=True)
    with urllib.request.urlopen(urllib.request.Request(FREETV, headers={"User-Agent": "Etere/1.0"}), timeout=120) as r, \
            open(os.path.join(CACHE, "freetv.m3u8"), "wb") as f:
        f.write(r.read())
    for nome in ("channels.csv", "logos.csv", "blocklist.csv"):
        req = urllib.request.Request(DB + nome, headers={"User-Agent": "Etere/1.0"})
        with urllib.request.urlopen(req, timeout=120) as r, open(os.path.join(CACHE, nome), "wb") as f:
            f.write(r.read())
    repo = os.path.join(CACHE, "repo")
    if os.path.isdir(os.path.join(repo, ".git")):
        subprocess.run(["git", "-C", repo, "pull", "-q", "--depth", "1"], check=True)
    else:
        subprocess.run(["git", "clone", "-q", "--depth", "1", "--filter=blob:none", "--sparse",
                        "https://github.com/iptv-org/iptv", repo], check=True)
        subprocess.run(["git", "-C", repo, "sparse-checkout", "set", "streams"], check=True)


def adatto(url):
    """un flusso che un browser può aprire dentro Etere e che parte da un server dell'emittente"""
    host = re.match(r"https://([^/:]+)", url)
    return bool(host) and not re.fullmatch(r"[\d.]+", host.group(1)) and not NON_UFFICIALI.search(host.group(1))


def leggi_flussi():
    """canale -> lista di (url, geobloccato, non sempre in onda, titolo)"""
    flussi = {}
    cartella = os.path.join(CACHE, "repo", "streams")
    for nome in sorted(os.listdir(cartella)):
        testa, opzioni = None, False
        for riga in open(os.path.join(cartella, nome), encoding="utf-8"):
            riga = riga.strip()
            if riga.startswith("#EXTINF"):
                testa, opzioni = riga, False
            elif riga.startswith("#EXTVLCOPT") or riga.startswith("#KODIPROP"):
                opzioni = True  # chiede intestazioni speciali: un browser non le può mandare
            elif riga and not riga.startswith("#") and testa:
                m = re.search(r'tvg-id="([^"@]*)', testa)
                canale = m.group(1) if m else ""
                if canale and not opzioni and adatto(riga):
                    titolo = re.sub(r"\s*[\[(].*$", "", testa.split(",", 1)[-1]).strip()
                    voce = (riga, "[Geo-blocked]" in testa, "[Not 24/7]" in testa, titolo)
                    if voce[0] not in [f[0] for f in flussi.get(canale, [])]:
                        flussi.setdefault(canale, []).append(voce)
                testa = None
    return flussi


def leggi_freetv():
    """Free-TV/IPTV: canale -> lista di url (flussi diretti e pagine YouTube /live)"""
    p, out, testa = os.path.join(CACHE, "freetv.m3u8"), {}, None
    if not os.path.exists(p):
        return out
    for riga in open(p, encoding="utf-8"):
        riga = riga.strip()
        if riga.startswith("#EXTINF"):
            testa = riga
        elif riga.startswith("http") and testa:
            m = re.search(r'tvg-id="([^"]+)"', testa)
            if m and "VOD" not in testa:
                out.setdefault(m.group(1).split("@")[0], []).append(riga)
            testa = None
    return out


# Famelack (la lista di TV Garden): flussi in più; esclusi anche i server di canali "FAST" e ripetitori
FAMELACK_NO = re.compile(r"(amagi|rakuten|samsung|stingray|hopslan|tivio|isp\.bg|catcast|wurl|plex|pluto|xumo|tubi|runtime|ektv\.in|klowdtv|botflix|vju\.tv|iptv2022|persiana\.live|dai\.google\.com|transmit\.live|_GB\.m3u8|scheduleMaster)", re.I)


def leggi_famelack(canali):
    """famelack-channels (MIT): per paese nome + flussi. Si aggancia ai canali dell'archivio per nome;
    quelli che mancano diventano canali nuovi (id FL.<nanoid>)."""
    cartella = os.path.join(QUI, ".cache", "famelack")
    indice = {}
    for c in canali:
        for n in [c["name"]] + [a for a in c.get("alt_names", "").split(";") if a]:
            indice.setdefault((c["country"], norma(n)), c["id"])
    flussi, nuovi = {}, []
    if not os.path.isdir(cartella):
        return flussi, nuovi
    for f in sorted(os.listdir(cartella)):
        if not f.endswith(".json") or len(f) != 7:
            continue
        try:
            voci = json.load(open(os.path.join(cartella, f), encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(voci, list):
            continue
        for v in voci:
            if v.get("isGeoBlocked"):
                continue
            urls = [u for u in (v.get("sources") or {}).get("streams") or [] if adatto(u) and not FAMELACK_NO.search(u)]
            if not urls:
                continue
            paese = (v.get("country") or f[:2]).upper()
            cid = indice.get((paese, norma(v.get("name", ""))))
            if not cid:
                cid = "FL." + v.get("nanoid", norma(v.get("name", "")))
                nuovi.append({"id": cid, "name": v.get("name", ""), "website": "", "categories": "", "country": paese,
                              "network": "", "owners": "", "closed": "", "_cat": []})
            flussi.setdefault(cid, []).extend(urls)
    return flussi, nuovi


def uguale(titolo, nome):
    """vero se il titolo del flusso è solo un altro modo di scrivere il nome della TV"""
    n = lambda x: re.sub(r"(tv|hd|italia|sicilia|lombardia)+$", "", re.sub(r"[^a-z0-9]", "", x.lower()))
    return n(titolo) == n(nome) or n(titolo).startswith(n(nome)) and len(n(titolo)) - len(n(nome)) <= 2


def carica(nome):
    p = os.path.join(QUI, nome)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}


def main():
    if "--offline" not in sys.argv and "--prove" not in sys.argv:
        scarica()
    leggi = lambda n: csv.DictReader(open(os.path.join(CACHE, n), encoding="utf-8"))
    bloccati = {b["channel"] for b in leggi("blocklist.csv")}
    canali = [c for c in leggi("channels.csv") if not c["closed"] and c["is_nsfw"] != "TRUE" and c["id"] not in bloccati]
    flussi = leggi_flussi()
    freetv = leggi_freetv()
    for cid, urls in freetv.items():
        for u in urls:
            if "youtube.com" not in u and adatto(u) and u not in [f[0] for f in flussi.get(cid, [])]:
                flussi.setdefault(cid, []).append((u, False, False, ""))

    famelack, nuovi = leggi_famelack(canali)
    presenti = {c["id"] for c in canali}
    canali += [c for c in nuovi if c["id"] not in presenti]
    for cid, urls in famelack.items():
        for u in urls:
            if u not in [f[0] for f in flussi.get(cid, [])]:
                flussi.setdefault(cid, []).append((u, False, False, ""))

    # flussi ufficiali trovati a mano (tv_mano.json), prima di quelli degli elenchi
    for cid, urls in carica("tv_mano.json").get("flussi", {}).items():
        flussi[cid] = [(u, False, False, "") for u in urls] + [f for f in flussi.get(cid, []) if f[0] not in urls]
    # flussi ufficiali che si vedono solo nel paese del canale (da qui non si possono provare)
    solo_paese = carica("tv_mano.json").get("solo_nel_paese", {})
    for cid, urls in solo_paese.items():
        flussi[cid] = [(u, True, False, "") for u in urls] + [f for f in flussi.get(cid, []) if f[0] not in urls]

    if "--prove" in sys.argv:
        cand = sorted({f[0] for c in canali for f in flussi.get(c["id"], [])})
        json.dump(cand, open(os.path.join(CACHE, "candidati.json"), "w"))
        print(len(cand), "flussi da provare")
        return

    loghi = {}
    for l in leggi("logos.csv"):
        if l["url"].startswith("https://") and (l["channel"] not in loghi or not l["feed"]):
            loghi[l["channel"]] = l["url"]
    ok = set(carica("tv_prove.json").get("ok", []))
    ok |= {u for urls in carica("tv_mano.json").get("solo_nel_paese", {}).values() for u in urls}
    youtube = carica("tv_youtube.json").get("canali", {})

    # canali ufficiali che l'archivio non conosce (canali gratuiti delle smart TV, versioni in altre lingue), provati a mano
    for cid, v in carica("tv_mano.json").get("nuovi", {}).items():
        canali = [c for c in canali if c["id"] != cid]
        canali.append({"id": cid, "name": v["nome"], "website": v.get("sito", ""), "categories": "", "country": v["paese"],
                       "network": "", "owners": "", "_cat": v.get("cat", ["Bambini"]), "_smart": bool(v.get("smart"))})
        flussi[cid] = [(v["dove"], False, False, "")]
        ok.add(v["dove"])
        if v.get("logo"):
            loghi[cid] = v["logo"]

    # TV su YouTube che mancano dall'archivio (o vi risultano chiuse per errore)
    presenti = {c["id"] for c in canali}
    for cid, y in youtube.items():
        if cid not in presenti and y.get("nome"):
            canali.append({"id": cid, "name": y["nome"], "website": y.get("sito", ""), "categories": "",
                           "country": y.get("paese", "IT"), "network": y.get("gruppo", ""), "owners": "", "_cat": y.get("cat", [])})

    per_paese, conta = {}, {"diretta": 0, "youtube": 0, "sito": 0}
    principali = leggi_principali()
    for c in canali:
        cid, paese = c["id"], c["country"]
        buoni = [f for f in flussi.get(cid, []) if f[0] in ok]
        # prima quelli visibili ovunque e sempre in onda, poi la versione principale (non quelle regionali)
        buoni.sort(key=lambda f: (f[1], f[2], not uguale(f[3] or c["name"], c["name"]), "bis" in f[3].lower()))
        yt = youtube.get(cid)
        if yt and yt.get("sito"):
            c["website"] = yt["sito"]
        sito = c["website"] if c["website"].startswith("http") else SITI_MANCANTI.get(cid, "")
        if buoni and not (buoni[0][1] and yt and yt.get("embed", True)):  # YouTube vale più di una diretta bloccata fuori dal paese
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
        per_paese.setdefault(paese, []).append({
            "id": cid, "nome": c["name"], "cat": cat, "sito": sito, "logo": loghi.get(cid, ""),
            "caso": caso, "dove": dove,
            "variante": buoni[0][3] if buoni and buoni[0][3] and not uguale(buoni[0][3], c["name"]) else "",
            "geo": caso == "diretta" and bool(buoni[0][1]), "a_tratti": caso == "diretta" and bool(buoni[0][2]),
            "verificata": cid in freetv,
            "gruppo": gruppo, "nazionale": paese == "IT" and bool(NAZIONALI_IT.search(gruppo + " " + c["owners"])),
        })
        if c.get("_smart"):
            per_paese[paese][-1]["smart"] = True
    segna_principali(per_paese, principali)
    segna_bambini(per_paese)

    os.makedirs(USCITA, exist_ok=True)
    for vecchio in os.listdir(USCITA):
        os.remove(os.path.join(USCITA, vecchio))
    indice = {}
    ordine = {"diretta": 0, "youtube": 1, "sito": 2}
    for paese, tv in per_paese.items():
        tv.sort(key=lambda t: (t.get("p", 999), not t["nazionale"], ordine[t["caso"]], t["nome"].lower()))
        with open(os.path.join(USCITA, paese + ".json"), "w", encoding="utf-8") as f:
            json.dump(tv, f, ensure_ascii=False, separators=(",", ":"))
        indice[paese] = [len(tv)] + [sum(1 for t in tv if t["caso"] == k) for k in ("diretta", "youtube")]
    scrivi_globo(per_paese)
    with open(os.path.join(USCITA, "paesi.json"), "w", encoding="utf-8") as f:
        json.dump({"nota": "Generato da tv.py dall'archivio aperto iptv-org. paese: [TV, in diretta qui, su YouTube]",
                   "paesi": indice}, f, ensure_ascii=False, separators=(",", ":"))
    print(sum(map(len, per_paese.values())), "TV in", len(per_paese), "paesi:", conta)


def norma(s):
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(ch for ch in s if ch.isalnum())
    return s[:-2] if s.endswith("hd") and len(s) > 4 else s


def leggi_principali():
    """tv_principali.txt: per ogni paese i canali nazionali che la gente guarda davvero, in ordine."""
    out = {}
    for riga in open(os.path.join(QUI, "tv_principali.txt"), encoding="utf-8"):
        if ":" not in riga or riga.startswith("#"):
            continue
        paese, resto = riga.split(":", 1)
        out[paese.strip()] = [[norma(a) for a in voce.split("|") if a.strip()] for voce in resto.split(";") if voce.strip()]
    return out


def segna_principali(per_paese, principali):
    """Dà a ogni canale principale il suo posto (p = 1, 2, 3...). Se più TV hanno lo stesso nome vince quella che si guarda qui."""
    ordine = {"diretta": 0, "youtube": 1, "sito": 2}
    mancano = {}
    for paese, voci in principali.items():
        tv = sorted(per_paese.get("UK" if paese == "GB" and "UK" in per_paese else paese, []), key=lambda t: ordine[t["caso"]])
        nomi = {}
        for t in tv:
            for n in {norma(t["nome"]), norma(t["id"].split(".")[0])}:
                nomi.setdefault(n, t)
        presi = set()
        for i, alias in enumerate(voci, 1):
            t = next((nomi[a] for a in alias if a in nomi and nomi[a]["id"] not in presi), None)
            if t:
                t["p"] = i
                presi.add(t["id"])
            else:
                mancano.setdefault(paese, []).append(alias[0])
    with open(os.path.join(CACHE, "principali_mancanti.json"), "w", encoding="utf-8") as f:
        json.dump(mancano, f, ensure_ascii=False, indent=0)
    print("canali principali trovati:", sum(1 for tv in per_paese.values() for t in tv if t.get("p")),
          "- non trovati:", sum(map(len, mancano.values())))


# canali importanti che nell'archivio non hanno il sito
SITI_MANCANTI = {"Pogo.in": "https://www.pogo.tv/", "ChuttiTV.in": "https://www.sunnxt.com/", "KochuTV.in": "https://www.sunnxt.com/",
                 "KushiTV.in": "https://www.sunnxt.com/", "ETVBalBharat.in": "https://www.etvbalbharat.com/",
                 "TVRaTimBum.br": "https://tvratimbum.com.br/", "Hop.il": "https://www.hop.co.il/"}


def segna_bambini(per_paese):
    """tv_bambini.txt: i canali per bambini più importanti di ogni paese -> kb = 1, 2, 3... (anche quelli solo sul loro sito).
    Le copie di canali a pagamento che girano in rete (BAMBINI_NO) non valgono: si prende la versione sul loro sito."""
    ordine = {"diretta": 0, "youtube": 1, "sito": 2}
    trovati, mancano = 0, {}
    for riga in open(os.path.join(QUI, "tv_bambini.txt"), encoding="utf-8"):
        if ":" not in riga or riga.startswith("#"):
            continue
        paese, resto = riga.split(":", 1)
        paese = "UK" if paese.strip() == "GB" else paese.strip()
        tv = sorted(per_paese.get(paese, []), key=lambda t: ordine[t["caso"]])
        nomi = {}
        for t in tv:
            if t["caso"] != "sito" and BAMBINI_NO.search(t["nome"]):
                continue
            for n in {norma(t["nome"]), norma(t["id"].split(".")[0])}:
                nomi.setdefault(n, t)
        presi = set()
        voci = [[norma(a) for a in v.split("|") if a.strip()] for v in resto.split(";") if v.strip()]
        for i, alias in enumerate(voci, 1):
            t = next((nomi[a] for a in alias if a in nomi and nomi[a]["id"] not in presi), None)
            if t:
                t["kb"] = i
                if "Bambini" not in t["cat"]:
                    t["cat"].append("Bambini")
                presi.add(t["id"])
                trovati += 1
            else:
                mancano.setdefault(paese, []).append(alias[0])
    with open(os.path.join(CACHE, "bambini_mancanti.json"), "w", encoding="utf-8") as f:
        json.dump(mancano, f, ensure_ascii=False, indent=0)
    print("canali per bambini principali trovati:", trovati, "- non trovati:", sum(map(len, mancano.values())))


def cat_globo(t):
    return ", ".join(c for c in t["cat"] if c != "Bambini" or t.get("kb") or not BAMBINI_NO.search(t["nome"]))


REGIONI_IT = {"lombardia": "Milano", "piemonte": "Torino", "liguria": "Genova", "veneto": "Venezia", "friuli": "Udine",
    "trentino": "Trento", "sudtirol": "Bolzano", "altoadige": "Bolzano", "emilia": "Bologna", "romagna": "Rimini",
    "toscana": "Firenze", "umbria": "Perugia", "marche": "Ancona", "lazio": "Roma", "abruzzo": "Pescara",
    "molise": "Campobasso", "campania": "Napoli", "puglia": "Bari", "basilicata": "Potenza", "calabria": "Catanzaro",
    "sicilia": "Palermo", "sardegna": "Cagliari", "valdaosta": "Aosta", "salento": "Lecce", "ciociaria": "Frosinone"}


def citta_note():
    """Città del mondo con coordinate (GeoNames, via github.com/lutangar/cities.json) per paese."""
    p = os.path.join(QUI, ".cache", "geo", "cities.json")
    if not os.path.exists(p):
        return {}
    out = {}
    for c in json.load(open(p, encoding="utf-8")):
        n = norma(c["name"])
        if len(n) >= 4:
            out.setdefault(c["country"], {}).setdefault(n, []).append((float(c["lat"]), float(c["lng"])))
    # tra le città con lo stesso nome vale quella con più radio attorno (Prato in Toscana, non Prato Carnico);
    # una città senza nessuna radio vicina non conta (spesso è una parola comune: Vita, Aurora...)
    griglia = {}
    for rr in json.load(open(os.path.join(QUI, "stazioni.json"), encoding="utf-8"))["radio"]:
        if rr[1] is not None:
            k = (round(rr[1] * 4), round(rr[2] * 4))
            griglia[k] = griglia.get(k, 0) + 1
    def radio_vicine(lat, lng):
        a, b = round(lat * 4), round(lng * 4)
        return sum(griglia.get((a + i, b + j), 0) for i in (-1, 0, 1) for j in (-1, 0, 1))
    for paese, nomi in out.items():
        for n, posti in list(nomi.items()):
            voti = [(radio_vicine(*p), p) for p in posti]
            v, p = max(voti)
            if v:
                nomi[n] = p
            else:
                del nomi[n]
    return out


def trova_citta(t, paese, citta):
    """Una TV locale che nel nome porta la sua città (Telenorba no, Canale 21 Napoli sì)."""
    cc = citta.get("GB" if paese == "UK" else paese, {})
    parole = [norma(w) for w in re.split(r"[\s\-_/().,]+", t["nome"]) if w]
    nomi = parole + [a + b for a, b in zip(parole, parole[1:])]
    if paese == "IT":
        for w in nomi:
            for reg, capo in REGIONI_IT.items():
                if w.startswith(reg) or w.endswith(reg):
                    return cc.get(norma(capo))
    for w in sorted(nomi, key=len, reverse=True):
        if len(w) >= 4 and w in cc and w not in GENERICHE:
            return cc[w]
    return None


CITTA_FISSE = {"IT": {"prato": (43.88, 11.10)}}  # nomi del TV -> città giusta quando il nome è ambiguo

# canali tematici o di televendita che non sono TV di una città, anche se il nome sembra dirlo
# canali per bambini da non mettere nella lista "Bambini": copie di canali a pagamento (Disney, Nickelodeon...) o canali poco seri
BAMBINI_NO = re.compile(r"(Disney|Nickelodeon|Nick Jr|PBS Kids (Alaska|Hawaii|Mountain|Pacific|Central|West)|RetroCrush|Placid|NickOnline|Cartoon Network|Cartoon Cartoons|Minimax|Discovery Kids|Cartoonito CEE|BabyTV|BabyFirst|ducktv|Persiana|LAMIL35|Xtrema|Extrema|JapanimTV|Super Toons|Tiguerito|Logos TV|Dios Te Ve|Bravo! Kids|^Kids TV$|Epic Kids|Jungle Book|WOW Kidz|Reino Infantil|Dreiko|Kuriakos|TL\+|TVCARiB|Botflix|FilmRise|eSports|MAX Anime|ADN TV|Sat 7|Pixel TV|Baby Time|Radost|Solnce|Tamyr|Tooku|TraLaLa)", re.I)
NON_LOCALI = re.compile(r"(QVC|HSN|Got Talent|Shortcake|WWE|Jim Rome|Tyler Perry|TNT Latin|ABN Freedom|Gene Scott|EWTN|NTD TV|\+1$|BEK TV Sports|WeatherNation)", re.I)
GENERICHE = {"news", "sport", "music", "radio", "canal", "canale", "channel", "nova", "nuova", "nueva", "rete", "star",
             "plus", "live", "life", "family", "cinema", "kids", "gold", "vision", "film", "italia", "trece", "uno",
             "tele", "classic", "world", "global", "center", "centro", "sud", "nord", "este", "oeste", "norte",
             "mundo", "latina", "america", "victoria", "esperanza", "paz", "luz", "fe", "salvador", "santa", "san", "vita",
             "arte", "aurora", "warrior", "montecarlo", "monte", "carlo", "hope", "harvest", "beach", "economy", "media",
             "esperia", "italia", "cusano", "parole", "sicilia", "calabria", "ninja", "lacrosse", "documentary"}


def scrivi_globo(per_paese):
    """tv/globo.json: le TV che si guardano dentro Etere, come luci sul globo.
    Le TV non hanno una posizione: stanno raccolte a spirale attorno al centro delle radio del loro paese
    (le principali al centro), larghe quanto è sparso il paese."""
    import math, statistics
    pos = {}
    for r in json.load(open(os.path.join(QUI, "stazioni.json"), encoding="utf-8"))["radio"]:
        if r[1] is not None:
            pos.setdefault(r[4], []).append((r[1], r[2]))
    out, senza = [], 0
    citta = citta_note()
    locali = 0
    for paese, tv in per_paese.items():
        # le TV locali stanno sulla loro città, quando il nome la dice
        for i, t in enumerate(tv):
            if t.get("p") or t.get("kb") or t["caso"] == "sito" or NON_LOCALI.search(t["nome"]):
                continue
            c = (CITTA_FISSE.get(paese, {}).get(norma(t["nome"]).replace("tv", "")) or trova_citta(t, paese, citta))
            if c:
                a = i * 2.399963
                out.append([t["id"], t["nome"], paese, t["caso"], t["dove"], t["logo"], t["sito"], cat_globo(t),
                            int(t["geo"]), int(t["a_tratti"]), t["variante"], round(c[0] + 0.05 * math.sin(a), 3),
                            round(c[1] + 0.05 * math.cos(a), 3), -1, 0])
                t["locale"] = True
                locali += 1
        # dove c'è l'elenco dei canali principali, sul globo vanno solo quelli (anche se si guardano solo sul sito)
        qui = [t for t in tv if t.get("p")] or [t for t in tv if t["caso"] != "sito" and not t.get("locale")]
        # i canali per bambini che si guardano in Etere ci vanno sempre (in cima all'elenco c'è la voce "Bambini")
        # prima i principali di tv_bambini.txt (anche quelli solo sul loro sito: vanno in fondo alla lista), poi altri che si guardano qui
        qui += [t for t in tv if t.get("kb") and t not in qui]
        qui += [t for t in tv if "Bambini" in t["cat"] and t["caso"] != "sito" and not t.get("locale") and t not in qui
                and not BAMBINI_NO.search(t["nome"])][:10]
        # i canali gratuiti delle smart TV (Samsung TV Plus, Rakuten TV): nella lista stanno in una voce a parte (p = -2),
        # quelli per bambini vanno nella voce dei bambini (p = 0)
        qui += [t for t in tv if t.get("smart") and t not in qui]
        if not qui:
            continue
        p = pos.get("GB" if paese == "UK" else paese)
        if not p:
            senza += len(qui)
            continue
        lat0, lng0 = statistics.median(a for a, _ in p), statistics.median(b for _, b in p)
        if len(p) > 3:
            sd = (statistics.pstdev(a for a, _ in p) + statistics.pstdev(b for _, b in p)) / 2
        else:
            sd = 1
        R = max(0.4, min(5.0, sd * 0.8)) * min(1.0, 0.35 + math.sqrt(len(qui)) / 12)
        for i, t in enumerate(qui):
            r, a = R * math.sqrt((i + 0.5) / len(qui)), i * 2.399963
            lat = lat0 + r * math.sin(a)
            lng = lng0 + r * math.cos(a) / max(0.25, math.cos(math.radians(lat0)))
            out.append([t["id"], t["nome"], paese, t["caso"], t["dove"], t["logo"], t["sito"], cat_globo(t),
                        int(t["geo"]), int(t["a_tratti"]), t["variante"], round(lat, 3), round(lng, 3),
                        -2 if t.get("smart") and "Bambini" not in t["cat"] and not t.get("p") else t.get("p", 0), t.get("kb", 0)])
    with open(os.path.join(USCITA, "globo.json"), "w", encoding="utf-8") as f:
        json.dump({"campi": ["id", "nome", "paese", "caso", "dove", "logo", "sito", "cat", "geo", "a_tratti", "variante", "lat", "lng", "p", "kb"],
                   "tv": out}, f, ensure_ascii=False, separators=(",", ":"))
    print(len(out), "TV sul globo,", locali, "locali sulla loro città,", senza, "senza un paese sul globo")


if __name__ == "__main__":
    main()
