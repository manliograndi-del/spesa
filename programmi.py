"""File XMLTV -> programmi.json (da 3 ore fa a 30 ore avanti, per "in onda ora") e la guida della settimana:
guida/<PAESE>/<AAAA-MM-GG>.json = {canale: [[inizio, fine, titolo, descrizione], ...]} per i programmi che iniziano in quel giorno (UTC).
Uso: python3 programmi.py programmi.json cartella_guida guide.xml [samsung-it.xml ...]
I canali Samsung TV Plus hanno i loro codici: samsung.json dice a quale canale di Etere corrisponde ognuno."""
import json, os, sys, time, xml.etree.ElementTree as ET
from datetime import datetime, timezone

PAESE = {"uk": "UK"}


def t(s):
    return int(datetime.strptime(s[:20].strip(), "%Y%m%d%H%M%S %z").timestamp())


samsung = {}
for reg, m in json.load(open("samsung.json")).items():
    for etere, stvp in m.items():
        samsung[stvp] = etere
ora = time.time()
breve, guida = {}, {}
for f in sys.argv[3:]:
    if not os.path.exists(f):
        continue
    try:
        for _, el in ET.iterparse(f):
            if el.tag != "programme":
                continue
            try:
                a, b = t(el.get("start")), t(el.get("stop"))
            except Exception:
                el.clear()
                continue
            tit = (el.findtext("title") or "").strip()
            cid = el.get("channel", "")
            cid = samsung.get(cid, cid.split("@")[0])
            if tit and "." in cid and b > ora - 6 * 3600 and a < ora + 8 * 86400:
                if b > ora - 3 * 3600 and a < ora + 30 * 3600 and not os.path.basename(f).startswith("altri"):  # "adesso" solo per i canali della lista principale
                    breve.setdefault(cid, []).append([a, b, tit])
                sub = (el.findtext("sub-title") or "").strip()
                desc = (el.findtext("desc") or "").strip().replace("\n", " ")
                if sub and sub != tit:
                    desc = (sub + ". " + desc).strip()
                if len(desc) > 160:
                    desc = desc[:157].rsplit(" ", 1)[0] + "…"
                paese = cid.rsplit(".", 1)[1].lower()
                giorno = datetime.fromtimestamp(a, timezone.utc).strftime("%Y-%m-%d")
                guida.setdefault((PAESE.get(paese, paese.upper()), giorno), {}).setdefault(cid, []).append([a, b, tit, desc])
            el.clear()
    except ET.ParseError as e:
        print("guida rovinata:", f, e)
for v in breve.values():
    v.sort()
json.dump({"aggiornato": int(ora), "canali": breve}, open(sys.argv[1], "w"), ensure_ascii=False, separators=(",", ":"))
indice = {}
for (paese, giorno), canali in guida.items():
    os.makedirs(os.path.join(sys.argv[2], paese), exist_ok=True)
    for v in canali.values():
        v.sort()
        # niente doppioni (due guide per lo stesso canale)
        v[:] = [p for i, p in enumerate(v) if i == 0 or p[0] >= v[i - 1][1] or p[0] != v[i - 1][0]]
    json.dump(canali, open(os.path.join(sys.argv[2], paese, giorno + ".json"), "w"), ensure_ascii=False, separators=(",", ":"))
    indice.setdefault(paese, {})[giorno] = len(canali)
json.dump({"aggiornato": int(ora), "paesi": indice}, open(os.path.join(sys.argv[2], "indice.json"), "w"), separators=(",", ":"))
print(len(breve), "canali adesso;", sum(len(v) for v in indice.values()), "giorni-paese nella guida")
