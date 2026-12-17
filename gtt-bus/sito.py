"""Sito locale per esplorare la regolarita' delle linee GTT.

Uso:
    python sito.py            # poi apri http://localhost:8000 nel browser
    python sito.py --porta 8080

Il sito legge il database prodotto da raccolta.py ed elabora.py; prima di
avviarsi elabora i giorni non ancora elaborati (compreso quello in corso).
"""

import argparse
import json
import sqlite3
from datetime import date, timedelta
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from orario import data_da_testo, inizio_giorno_servizio, versione_per_giorno
from raccolta import CARTELLA_ORARI, DATABASE

PAGINA = Path(__file__).resolve().parent / "web" / "index.html"

SOMME = """SUM(intervalli), SUM(certi), SUM(ravvicinati), SUM(buchi), SUM(somma_h), SUM(somma_h2),
           SUM(somma_hp), SUM(passaggi_prog), SUM(passaggi_oss), SUM(soppressi), SUM(misurati),
           SUM(puntuali), SUM(in_anticipo), SUM(in_ritardo)"""
CAMPI = ["intervalli", "certi", "ravvicinati", "buchi", "somma_h", "somma_h2", "somma_hp",
         "prog", "oss", "soppressi", "misurati", "puntuali", "anticipo", "ritardo"]


def pasqua(anno):
    a, b, c = anno % 19, anno // 100, anno % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mese = (h + l - 7 * m + 114) // 31
    giorno = (h + l - 7 * m + 114) % 31 + 1
    return date(anno, mese, giorno)


def tipo_giorno(testo):
    g = data_da_testo(testo)
    festivi = {(1, 1), (1, 6), (4, 25), (5, 1), (6, 2), (6, 24), (8, 15), (11, 1), (12, 8), (12, 25), (12, 26)}
    # 24 giugno: San Giovanni, patrono di Torino
    if g.weekday() == 6 or (g.month, g.day) in festivi or g == pasqua(g.year) + timedelta(days=1):
        return "festivi"
    return "sabato" if g.weekday() == 5 else "feriali"


class Sito(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def invia(self, corpo, tipo="application/json; charset=utf-8", stato=200):
        dati = corpo.encode() if isinstance(corpo, str) else corpo
        self.send_response(stato)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dati)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(dati)

    def do_GET(self):
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if url.path == "/":
                return self.invia(PAGINA.read_bytes(), "text/html; charset=utf-8")
            funzioni = {"/api/info": api_info, "/api/classifica": api_classifica,
                        "/api/linea": api_linea, "/api/spaziotempo": api_spaziotempo}
            if url.path in funzioni:
                db = sqlite3.connect(f"file:{DATABASE}?mode=ro", uri=True)
                try:
                    return self.invia(json.dumps(funzioni[url.path](db, q), separators=(",", ":")))
                finally:
                    db.close()
            self.invia('{"errore":"pagina inesistente"}', stato=404)
        except Exception as errore:
            self.invia(json.dumps({"errore": str(errore)}), stato=500)


def giorni_scelti(db, q):
    """Giorni elaborati nel periodo e del tipo richiesti."""
    giorni = [r[0] for r in db.execute("SELECT data FROM elaborazioni WHERE passaggi > 0 ORDER BY data")]
    dal, al, tipo = q.get("dal", ""), q.get("al", "99999999"), q.get("tipo", "tutti")
    return [g for g in giorni if dal <= g <= al and (tipo == "tutti" or tipo_giorno(g) == tipo)]


def filtro(giorni, q, deviate=None):
    """Condizione SQL su giorni e ore; le ore con deviazioni sono escluse salvo deviate=1."""
    segnaposto = ",".join("?" * len(giorni)) or "NULL"
    ora_da, ora_a = int(q.get("ora_da", 0)), int(q.get("ora_a", 30))
    includi = q.get("deviate") == "1" if deviate is None else deviate
    return (f"data IN ({segnaposto}) AND ora >= ? AND ora < ?" + ("" if includi else " AND deviata = 0"),
            [*giorni, ora_da, ora_a])


def righe(cursore, chiavi):
    return [dict(zip(chiavi + CAMPI, r)) for r in cursore]


def api_info(db, q):
    giorni = [{"data": d, "tipo": tipo_giorno(d), "passaggi": n, "corse": c}
              for d, n, c in db.execute("SELECT data, passaggi, corse_osservate FROM elaborazioni ORDER BY data")]
    linee = [dict(zip(["linea", "nome", "descrizione", "ordine", "tipo"], r)) for r in db.execute(
        "SELECT linea, nome, descrizione, ordine, tipo FROM linee")]
    capolinea = {}
    for linea, verso, nome in db.execute(
            """SELECT linea, verso, nome FROM fermate_linea f WHERE ordine =
               (SELECT MAX(ordine) FROM fermate_linea g WHERE g.linea = f.linea AND g.verso = f.verso)"""):
        capolinea[f"{linea}|{verso}"] = nome
    return {"giorni": giorni, "linee": linee, "capolinea": capolinea}


def api_classifica(db, q):
    giorni = giorni_scelti(db, q)
    dove, parametri = filtro(giorni, q)
    risultato = righe(db.execute(
        f"SELECT linea, verso, COUNT(DISTINCT data), {SOMME} FROM statistiche WHERE {dove} GROUP BY linea, verso",
        parametri), ["linea", "verso", "giorni"])
    return {"giorni": giorni, "righe": risultato}


def api_linea(db, q):
    giorni = giorni_scelti(db, q)
    linea, verso = q["linea"], int(q["verso"])
    tutte = {**q, "ora_da": 0, "ora_a": 30}
    dove, parametri = filtro(giorni, tutte, deviate=True)
    per_giorno = righe(db.execute(
        f"SELECT data, ora, MAX(deviata), {SOMME} FROM statistiche WHERE linea = ? AND verso = ? AND {dove} GROUP BY data, ora",
        [linea, verso, *parametri]), ["data", "ora", "deviata"])
    dove, parametri = filtro(giorni, tutte)
    per_fermata = righe(db.execute(
        f"SELECT fermata, ora, {SOMME} FROM statistiche WHERE linea = ? AND verso = ? AND {dove} GROUP BY fermata, ora",
        [linea, verso, *parametri]), ["fermata", "ora"])
    fermate = [dict(zip(["fermata", "ordine", "nome", "codice"], r)) for r in db.execute(
        "SELECT fermata, ordine, nome, codice FROM fermate_linea WHERE linea = ? AND verso = ? ORDER BY ordine",
        (linea, verso))]
    segnaposto = ",".join("?" * len(giorni)) or "NULL"
    deviazioni = [dict(zip(["data", "corsa", "veicolo", "inizio", "fine", "distanza"], r)) for r in db.execute(
        f"""SELECT data, corsa, veicolo, inizio_ts, fine_ts, distanza FROM deviazioni
            WHERE linea = ? AND verso = ? AND data IN ({segnaposto}) ORDER BY inizio_ts""", [linea, verso, *giorni])]
    avvisi = []
    if giorni:
        dal = inizio_giorno_servizio(data_da_testo(giorni[0]))
        al = inizio_giorno_servizio(data_da_testo(giorni[-1])) + 28 * 3600
        avvisi = [dict(zip(["titolo", "testo", "effetto", "inizio", "fine", "visto_dal", "visto_al"], r)) for r in db.execute(
            """SELECT titolo, testo, effetto, inizio_ts, fine_ts, visto_dal, visto_al FROM avvisi
               WHERE linea = ? AND COALESCE(inizio_ts, visto_dal) <= ? AND COALESCE(fine_ts, visto_al) >= ?""",
            (linea, al, dal))]
    return {"giorni": giorni, "per_giorno": per_giorno, "per_fermata": per_fermata, "fermate": fermate,
            "deviazioni": deviazioni, "avvisi": avvisi}


def api_spaziotempo(db, q):
    linea, verso, giorno = q["linea"], int(q["verso"]), q["data"]
    reali = [dict(zip(["corsa", "veicolo", "fermata", "ts", "ts_prog", "stimato"], r)) for r in db.execute(
        """SELECT corsa, veicolo, fermata, ts, ts_prog, stimato FROM passaggi
           WHERE data = ? AND linea = ? AND verso = ? ORDER BY corsa, seq""", (giorno, linea, verso))]
    g = data_da_testo(giorno)
    orario = versione_per_giorno(db, CARTELLA_ORARI, g)
    base = inizio_giorno_servizio(g)
    soppresse = {r[0] for r in db.execute("SELECT corsa FROM corse_soppresse WHERE data_corsa = ?", (giorno,))}
    programmati = []
    for corsa, v, _ in orario.corse_linea(linea, g):
        if v != verso:
            continue
        for _, fermata, sec in orario.fermate_corsa(corsa):
            programmati.append({"corsa": corsa, "fermata": fermata, "ts": base + sec, "soppressa": corsa in soppresse})
    deviazioni = [dict(zip(["corsa", "veicolo", "inizio", "fine", "distanza"], r)) for r in db.execute(
        "SELECT corsa, veicolo, inizio_ts, fine_ts, distanza FROM deviazioni WHERE data = ? AND linea = ? AND verso = ?",
        (giorno, linea, verso))]
    return {"base": base, "reali": reali, "programmati": programmati, "deviazioni": deviazioni}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--porta", type=int, default=8000)
    parser.add_argument("--senza-elaborare", action="store_true", help="non elaborare i dati nuovi all'avvio")
    parser.add_argument("--senza-browser", action="store_true", help="non aprire il browser")
    args = parser.parse_args()
    if not args.senza_elaborare:
        from elabora import da_elaborare, elabora
        from raccolta import apri_database
        db = apri_database()
        from passaggi import SCHEMA
        db.executescript(SCHEMA)
        elabora(da_elaborare(db), db)
        db.close()
    server = ThreadingHTTPServer(("127.0.0.1", args.porta), Sito)
    print(f"Sito pronto: apri http://localhost:{args.porta} nel browser (Ctrl+C per fermarlo)")
    if not args.senza_browser:
        import webbrowser
        webbrowser.open(f"http://localhost:{args.porta}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nSito fermato.")


if __name__ == "__main__":
    main()
