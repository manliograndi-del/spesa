"""Cerca i mezzi "attaccati": due mezzi della stessa linea e dello stesso verso che
passano alla stessa fermata a pochi minuti uno dall'altro.

Usa solo i passaggi ricavati dalle posizioni GPS (non quelli stimati). Ogni episodio
e' una coppia di mezzi che resta attaccata per una serie di fermate consecutive.

Uso:
    python attaccati.py                    # soglia 3 minuti, tutti i giorni elaborati
    python attaccati.py --minuti 2 --fermate 3
Scrive anche dati/attaccati.csv (si apre con Excel).
"""

import argparse
import csv
import sqlite3
from collections import defaultdict
from datetime import datetime

from raccolta import CARTELLA_DATI, DATABASE, FUSO


def ora(ts):
    return datetime.fromtimestamp(ts, FUSO).strftime("%H:%M")


def episodi(db, soglia, min_fermate):
    nomi_fermate = {(l, v, f): (n, o) for l, v, f, n, o in
                    db.execute("SELECT linea, verso, fermata, nome, ordine FROM fermate_linea")}
    righe = db.execute("""SELECT data, linea, verso, fermata, seq, veicolo, corsa, ts, ts_prog
                          FROM passaggi WHERE stimato = 0 AND veicolo IS NOT NULL
                          ORDER BY data, linea, verso, fermata, ts""").fetchall()
    # coppie consecutive (stessa fermata) entro la soglia
    coppie = defaultdict(list)  # (data, linea, verso, veicolo davanti, veicolo dietro) -> passaggi
    for a, b in zip(righe, righe[1:]):
        if a[:4] != b[:4] or a[5] == b[5]:
            continue
        distacco = b[7] - a[7]
        if distacco <= soglia:
            previsto = b[8] - a[8] if a[8] and b[8] else None
            coppie[(a[0], a[1], a[2], a[5], b[5])].append((a[7], b[7], a[3], a[4], distacco, previsto))

    risultato = []
    for (data, linea, verso, davanti, dietro), passaggi in coppie.items():
        passaggi.sort()
        gruppo = [passaggi[0]]
        for p in passaggi[1:] + [None]:
            # stesso episodio se la fermata successiva arriva entro 10 minuti
            if p is not None and p[0] - gruppo[-1][0] <= 600:
                gruppo.append(p)
                continue
            if len(gruppo) >= min_fermate:
                distacchi = sorted(g[4] for g in gruppo)
                previsti = [g[5] for g in gruppo if g[5] is not None]
                previsto = sorted(previsti)[len(previsti) // 2] if previsti else None
                capolinea = max((v for k, v in nomi_fermate.items() if k[:2] == (linea, verso)),
                                key=lambda v: v[1], default=("?", 0))[0]
                risultato.append({
                    "data": f"{data[6:]}/{data[4:6]}/{data[:4]}",
                    "linea": linea.rstrip("U"),
                    "verso": capolinea,
                    "dalle": ora(gruppo[0][0]),
                    "alle": ora(gruppo[-1][1]),
                    "fermate": len(gruppo),
                    "da_fermata": nomi_fermate.get((linea, verso, gruppo[0][2]), ("?",))[0],
                    "a_fermata": nomi_fermate.get((linea, verso, gruppo[-1][2]), ("?",))[0],
                    "distacco_min": round(distacchi[0] / 60, 1),
                    "distacco_medio": round(distacchi[len(distacchi) // 2] / 60, 1),
                    "previsto_min": round(previsto / 60, 1) if previsto is not None else "",
                    "mezzi": f"{davanti}, {dietro}",
                    "_ts": gruppo[0][0],
                })
            if p is not None:
                gruppo = [p]
    risultato.sort(key=lambda e: (e["_ts"]))
    return risultato


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--minuti", type=float, default=3, help="distacco massimo (default 3)")
    parser.add_argument("--fermate", type=int, default=3,
                        help="quante fermate di fila devono passare attaccati (default 3)")
    args = parser.parse_args()
    db = sqlite3.connect(DATABASE)
    trovati = episodi(db, args.minuti * 60, args.fermate)

    uscita = CARTELLA_DATI / "attaccati.csv"
    campi = [k for k in (trovati[0] if trovati else {}) if not k.startswith("_")]
    with open(uscita, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, campi, delimiter=";", extrasaction="ignore")
        w.writeheader()
        w.writerows(trovati)

    per_linea = defaultdict(list)
    for e in trovati:
        per_linea[(e["linea"], e["verso"])].append(e)
    print(f"{len(trovati)} episodi di mezzi a {args.minuti:g} minuti o meno per almeno {args.fermate} fermate.\n")
    for (linea, verso), lista in sorted(per_linea.items(), key=lambda x: -len(x[1])):
        print(f"Linea {linea} verso {verso}: {len(lista)}")
        for e in lista:
            print(f"   {e['data']} {e['dalle']}-{e['alle']}  {e['fermate']} fermate ({e['da_fermata']} -> {e['a_fermata']}),"
                  f" distacco {e['distacco_medio']} min, previsto {e['previsto_min']} min")
    print(f"\nTabella completa: {uscita}")


if __name__ == "__main__":
    main()
