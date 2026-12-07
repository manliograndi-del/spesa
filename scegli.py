"""Sceglie, per ogni canale principale di Etere, una guida dei programmi (iptv-org/epg) e scrive canali.xml.
Uso: python3 scegli.py guides.json cartella_tv canali.xml [altri.xml]
canali.xml = i canali principali (si raccolgono 7 giorni); altri.xml = tutti gli altri che si guardano in Etere (3 giorni)."""
import glob, json, os, sys
from xml.sax.saxutils import escape, quoteattr

guide = json.load(open(sys.argv[1], encoding="utf-8"))
voluti, altri = {}, {}
for f in glob.glob(os.path.join(sys.argv[2], "*.json")):
    cc = os.path.basename(f)[:-5]
    if cc in ("paesi", "globo"):
        continue
    for t in json.load(open(f, encoding="utf-8")):
        # i canali principali che si guardano in Etere (in Italia anche quelli dell'app, come la Rai)
        if t.get("p") and (t["caso"] != "sito" or cc == "IT"):
            voluti[t["id"]] = t["nome"]
        elif t["caso"] != "sito" or cc == "IT":
            altri[t["id"]] = t["nome"]
def scrivi(voluti, uscita):
    per = {}
    for g in guide:
        if g.get("channel") in voluti:
            per.setdefault(g["channel"], []).append(g)
    copre = {}
    for l in per.values():
        for s in {g["site"] for g in l}:
            copre[s] = copre.get(s, 0) + 1
    righe = []
    for cid, l in sorted(per.items()):
        # prima la guida del canale principale (senza variante), poi il sito che copre più canali
        l.sort(key=lambda g: (bool(g.get("feed")), -copre[g["site"]]))
        g = l[0]
        xid = cid + ("@" + g["feed"] if g.get("feed") else "")
        righe.append('  <channel site=%s site_id=%s lang=%s xmltv_id=%s>%s</channel>' % (
            quoteattr(g["site"]), quoteattr(g["site_id"]), quoteattr(g.get("lang") or "en"), quoteattr(xid),
            escape(g.get("site_name") or voluti[cid])))
    open(uscita, "w", encoding="utf-8").write('<?xml version="1.0" encoding="UTF-8"?>\n<channels>\n' + "\n".join(righe) + "\n</channels>\n")
    print(len(righe), "canali con guida su", len(voluti), "voluti;", len(copre), "siti")


scrivi(voluti, sys.argv[3])
if len(sys.argv) > 4:
    scrivi(altri, sys.argv[4])
