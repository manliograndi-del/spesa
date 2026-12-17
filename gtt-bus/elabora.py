"""Elabora i dati raccolti: passaggi in fermata e statistiche di regolarita'.

Uso:
    python elabora.py                  # tutti i giorni non ancora elaborati (e quello in corso)
    python elabora.py --tutti          # rielabora tutti i giorni
    python elabora.py --data 20261217  # un solo giorno di servizio

La raccolta lo fa da sola ogni notte alle 4:30 per il giorno appena concluso.
"""

import argparse
import time
from datetime import datetime, timedelta

from analisi import analizza_giorno
from orario import FUSO
from passaggi import SCHEMA, elabora_giorno
from raccolta import apri_database


def giorno_di_servizio_corrente():
    """Prima delle 4 di notte si e' ancora nel giorno di servizio precedente."""
    adesso = datetime.now(FUSO) - timedelta(hours=4)
    return adesso.strftime("%Y%m%d")


def da_elaborare(db, tutti=False):
    giorni = [r[0] for r in db.execute(
        "SELECT DISTINCT data_corsa FROM posizioni WHERE data_corsa IS NOT NULL ORDER BY 1")]
    if tutti:
        return giorni
    fatti = {r[0]: r[1] for r in db.execute("SELECT data, eseguita_ts FROM elaborazioni")}
    oggi = giorno_di_servizio_corrente()
    # Un giorno e' chiuso se e' stato elaborato dopo le 4 del giorno successivo
    def chiuso(g):
        fine = datetime.strptime(g, "%Y%m%d").replace(tzinfo=FUSO) + timedelta(days=1, hours=4)
        return g in fatti and fatti[g] >= fine.timestamp()
    return [g for g in giorni if g >= oggi or not chiuso(g)]


def elabora(giorni, db=None):
    db = db or apri_database()
    db.executescript(SCHEMA)
    for g in giorni:
        inizio = time.time()
        corse, ignote, n = elabora_giorno(db, g)
        celle = analizza_giorno(db, g)
        print(f"{g}: {corse} corse osservate ({ignote} assenti dall'orario), {n} passaggi in fermata, "
              f"{celle} celle di statistiche, {time.time() - inizio:.0f} s", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", help="giorno di servizio AAAAMMGG")
    parser.add_argument("--tutti", action="store_true", help="rielabora tutti i giorni")
    args = parser.parse_args()
    db = apri_database()
    db.executescript(SCHEMA)
    elabora([args.data] if args.data else da_elaborare(db, args.tutti), db)


if __name__ == "__main__":
    main()
