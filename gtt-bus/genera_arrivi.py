"""Prepara i file web/bus/<gruppo>.json per la pagina dei prossimi arrivi (web/bus/index.html):
gli orari programmati GTT delle linee e fermate scelte, cosi' la pagina puo' dire
se un mezzo e' in ritardo o in anticipo, e la posizione delle fermate per la piantina.

Uso:
    python genera_arrivi.py              # 60 giorni a partire da oggi
    python genera_arrivi.py --giorni 90
Va rilanciato quando GTT pubblica un orario nuovo (ad esempio a inizio stagione).
"""

import argparse
import json
from datetime import timedelta
from pathlib import Path

from orario import Orario
from raccolta import CARTELLA_ORARI, adesso

# Gruppi di fermate della pagina web/bus/index.html: ognuno diventa web/bus/<id>.json.
# Un gruppo e' una lista scritta a mano oppure un punto: in quel caso per ogni linea e
# direzione si prende la fermata piu' vicina entro il raggio.
GRUPPI = {
    "pitagora": {"titolo": "Fermate Pitagora", "righe": [
        {"linea": "2", "fermata": "137", "verso": "piazza Sofia", "breve": "Sofia"},
        {"linea": "2", "fermata": "136", "verso": "via Corradino", "breve": "Corradino"},
        {"linea": "5", "fermata": "311", "verso": "piazza Arbarello (centro)", "breve": "centro"},
        {"linea": "5", "fermata": "312", "verso": "Orbassano", "breve": "Orbassano"},
        {"linea": "5/", "fermata": "311", "verso": "piazza Arbarello (centro)", "breve": "centro"},
        {"linea": "5/", "fermata": "312", "verso": "cimitero Parco", "breve": "cimitero Parco"},
        {"linea": "12", "fermata": "3433", "verso": "Porta Nuova", "breve": "Porta Nuova"},
        {"linea": "12", "fermata": "3434", "verso": "via Allason", "breve": "Allason"},
        {"linea": "58", "fermata": "1658", "verso": "via Bertola (centro)", "breve": "centro"},
        {"linea": "58", "fermata": "1657", "verso": "via Allason", "breve": "Allason"},
        {"linea": "58/", "fermata": "3439", "verso": "via Bertola (centro)", "breve": "centro"},
        {"linea": "58/", "fermata": "3440", "verso": "via Grosso", "breve": "via Grosso"},
    ]},
}
CARTELLA = Path(__file__).resolve().parent / "web" / "bus"
PICCOLE = {"di", "del", "della", "dei", "delle", "da", "e", "la", "le", "il", "lo", "a", "al", "in"}


def bella(testo):
    """'CENTRO, VIA BERTOLA' -> 'Centro, via Bertola'."""
    parole = testo.lower().split()
    fuori = []
    for i, p in enumerate(parole):
        if p.strip("().,") and set(p.strip("().,")) <= set("ivx") and i:
            fuori.append(p.upper())
        elif i and (p in PICCOLE or p in {"via", "corso", "piazza", "c.", "p.za", "strada", "largo"}):
            fuori.append(p)
        else:
            fuori.append(p[:1].upper() + p[1:])
    return " ".join(fuori)


def urbana(linea):
    """Linee urbane e suburbane GTT; fuori le extraurbane (numeri a 4 cifre) e i servizi speciali (S05...)."""
    return not (linea.isdigit() and len(linea) >= 4) and not (linea[:1] == "S" and linea[1:].isdigit())


def vicine(db, lat, lon, raggio):
    """Per ogni linea e direzione, la fermata piu' vicina al punto entro il raggio
    (tra quelle servite da almeno meta' delle corse, per non scegliere fermate di poche corse)."""
    import math
    kx, ky = 111320 * math.cos(math.radians(lat)), 110540
    candidati = {}  # (linea, verso) -> [(metri, codice, corse, {destinazione: corse})]
    for fermata, codice, f_lat, f_lon in db.execute("SELECT fermata, codice, lat, lon FROM fermate"):
        metri = math.hypot((f_lon - lon) * kx, (f_lat - lat) * ky)
        if metri > raggio:
            continue
        per_verso = {}
        for linea, verso, dest, n in db.execute(
                """SELECT l.nome, c.verso, c.destinazione, COUNT(*) FROM orari o JOIN corse c ON c.corsa = o.corsa
                   JOIN linee l ON l.linea = c.linea WHERE o.fermata = ? GROUP BY l.nome, c.verso, c.destinazione""",
                (fermata,)):
            if urbana(linea):
                per_verso.setdefault((linea, verso), {})[dest or ""] = n
        for chiave, dest in per_verso.items():
            candidati.setdefault(chiave, []).append((metri, codice, sum(dest.values()), dest))
    righe = []
    for (linea, verso), lista in candidati.items():
        massimo = max(c[2] for c in lista)
        metri, codice, _, dest = min(c for c in lista if c[2] >= massimo / 2)
        destinazione = max(dest.items(), key=lambda x: x[1])[0]
        righe.append({"linea": linea, "fermata": codice, "metri": round(metri),
                      "verso": bella(destinazione), "breve": bella(destinazione.split(",")[0])})

    def ordine(r):
        numero = "".join(ch for ch in r["linea"] if ch.isdigit())
        return (int(numero) if numero else 999, r["linea"], r["verso"])
    return sorted(righe, key=ordine)


def prepara(orario, giorni_avanti, id_gruppo, gruppo):
    db = orario.db
    righe = gruppo.get("righe") or vicine(db, gruppo["lat"], gruppo["lon"], gruppo["raggio"])
    fermate, orari, usati = {}, {}, {}
    for r in righe:
        riga = db.execute("SELECT fermata, nome, lat, lon FROM fermate WHERE codice = ?", (r["fermata"],)).fetchone()
        if riga is None:
            raise SystemExit(f"Fermata {r['fermata']} non trovata nell'orario {orario.nome}")
        fermata, nome, lat, lon = riga
        r["nome"] = nome.split(" - ", 1)[-1].title()
        fermate[r["fermata"]] = {"lat": round(lat, 6), "lon": round(lon, 6)}
        per_servizio = {}
        for servizio, sec in db.execute(
                """SELECT c.servizio, o.sec FROM orari o JOIN corse c ON c.corsa = o.corsa
                   JOIN linee l ON l.linea = c.linea WHERE l.nome = ? AND o.fermata = ?""", (r["linea"], fermata)):
            indice = usati.setdefault(servizio, len(usati))
            per_servizio.setdefault(indice, []).append(sec)
        orari[f"{r['linea']}|{r['fermata']}"] = {str(i): sorted(v) for i, v in per_servizio.items()}

    oggi = adesso().date()
    giorni = {}
    for n in range(-1, giorni_avanti):
        giorno = oggi + timedelta(days=n)
        giorni[giorno.strftime("%Y%m%d")] = sorted(usati[s] for s in orario.servizi_attivi(giorno) if s in usati)

    dati = {"titolo": gruppo["titolo"], "orario": orario.nome, "generato": adesso().strftime("%Y-%m-%d %H:%M"),
            "righe": righe, "fermate": fermate, "giorni": giorni, "orari": orari}
    uscita = CARTELLA / f"{id_gruppo}.json"
    uscita.write_text(json.dumps(dati, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    passaggi = sum(len(v) for o in orari.values() for v in o.values())
    print(f"{uscita.name}: {len(righe)} linee-direzioni, {passaggi} orari, {len(giorni)} giorni, "
          f"{uscita.stat().st_size // 1024} KB")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--giorni", type=int, default=60)
    args = parser.parse_args()
    zip_recente = sorted(CARTELLA_ORARI.glob("gtt_gtfs_*.zip"))[-1]
    orario = Orario(zip_recente)
    print(f"Orario {zip_recente.name}")
    for id_gruppo, gruppo in GRUPPI.items():
        prepara(orario, args.giorni, id_gruppo, gruppo)


if __name__ == "__main__":
    main()
