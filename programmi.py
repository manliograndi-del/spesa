"""guide.xml (XMLTV) -> programmi.json compatto: {canale: [[inizio, fine, titolo], ...]}, orari in secondi UTC.
Tiene solo da 3 ore fa a 30 ore avanti, per restare piccolo."""
import json, sys, time, xml.etree.ElementTree as ET
from datetime import datetime


def t(s):
    return int(datetime.strptime(s[:20].strip(), "%Y%m%d%H%M%S %z").timestamp())


ora = time.time()
out = {}
for _, el in ET.iterparse(sys.argv[1]):
    if el.tag == "programme":
        try:
            a, b = t(el.get("start")), t(el.get("stop"))
        except Exception:
            el.clear()
            continue
        if b > ora - 3 * 3600 and a < ora + 30 * 3600:
            tit = (el.findtext("title") or "").strip()
            cid = el.get("channel", "").split("@")[0]
            if tit and cid:
                out.setdefault(cid, []).append([a, b, tit])
        el.clear()
for v in out.values():
    v.sort()
json.dump({"aggiornato": int(ora), "canali": out}, open(sys.argv[2], "w"), ensure_ascii=False, separators=(",", ":"))
print(len(out), "canali")
