"""Unisce al proprio database i dati raccolti altrove (un'altra cartella "dati").

Serve se per un periodo la raccolta e' girata su un altro computer: si copia
quella cartella "dati" (o lo zip che la contiene, estratto) e si lancia

    python unisci.py percorso\\della\\altra\\cartella\\dati

Le posizioni, le corse soppresse e gli avvisi gia' presenti non vengono
duplicati; gli orari mancanti vengono copiati. Poi lancia l'elaborazione dei
giorni interessati.
"""

import argparse
import shutil
import sqlite3
import sys
from pathlib import Path

from raccolta import CARTELLA_ORARI, DATABASE, apri_database


def unisci(altra_cartella, elabora_dopo=True):
    altra_cartella = Path(altra_cartella)
    altro_db = altra_cartella / "gtt.sqlite"
    if not altro_db.exists():
        sys.exit(f"Non trovo {altro_db}")
    if altro_db.resolve() == DATABASE.resolve():
        sys.exit("Quella e' gia' la cartella dati di questo computer.")

    db = apri_database()
    db.execute("ATTACH DATABASE ? AS altro", (str(altro_db),))
    prima = db.execute("SELECT COUNT(*) FROM posizioni").fetchone()[0]
    db.execute("INSERT OR IGNORE INTO posizioni SELECT * FROM altro.posizioni")
    db.execute("INSERT OR IGNORE INTO corse_soppresse SELECT * FROM altro.corse_soppresse")
    tabelle = {r[0] for r in db.execute("SELECT name FROM altro.sqlite_master WHERE type = 'table'")}
    if "avanzamenti" in tabelle:
        db.execute("INSERT OR IGNORE INTO avanzamenti SELECT * FROM altro.avanzamenti")
    if "avvisi" in tabelle:
        db.execute("""INSERT INTO avvisi SELECT * FROM altro.avvisi WHERE true
                      ON CONFLICT (id, linea) DO UPDATE SET
                        visto_dal = MIN(visto_dal, excluded.visto_dal),
                        visto_al = MAX(visto_al, excluded.visto_al)""")
    copiati = 0
    CARTELLA_ORARI.mkdir(parents=True, exist_ok=True)
    for nome, impronta, ts in db.execute("SELECT * FROM altro.orari").fetchall():
        if db.execute("SELECT 1 FROM orari WHERE sha256 = ? OR file = ?", (impronta, nome)).fetchone():
            continue
        origine = altra_cartella / "orari" / nome
        if origine.exists():
            shutil.copy2(origine, CARTELLA_ORARI / nome)
            db.execute("INSERT INTO orari VALUES (?,?,?)", (nome, impronta, ts))
            copiati += 1
    giorni = [r[0] for r in db.execute(
        "SELECT DISTINCT data_corsa FROM altro.posizioni WHERE data_corsa IS NOT NULL ORDER BY 1")]
    db.commit()
    nuove = db.execute("SELECT COUNT(*) FROM posizioni").fetchone()[0] - prima
    db.execute("DETACH DATABASE altro")
    print(f"Aggiunte {nuove} posizioni e {copiati} versioni dell'orario. Giorni interessati: {', '.join(giorni) or 'nessuno'}")
    if giorni and elabora_dopo:
        from elabora import elabora
        elabora(giorni, db)
    return giorni


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cartella", help="la cartella 'dati' da unire (contiene gtt.sqlite)")
    unisci(parser.parse_args().cartella)


if __name__ == "__main__":
    main()
