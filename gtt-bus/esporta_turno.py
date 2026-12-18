"""Prepara i dati di un turno di raccolta su GitHub per il salvataggio.

Usato dal lavoro automatico .github/workflows/gtt-raccolta.yml: crea
  - posizioni_AAAAMMGG_HHMM.zip con i dati grezzi del turno (posizioni, corse
    soppresse, avvisi, versioni dell'orario usate);
  - orario_<impronta>_<file>.zip per ogni orario non ancora salvato
    (l'elenco di quelli gia' salvati si passa come argomenti).
I file vanno nella cartella indicata con --uscita. scarica_dati.py fa il percorso inverso.
"""

import argparse
import shutil
import sqlite3
import zipfile
from pathlib import Path

from raccolta import CARTELLA_ORARI, DATABASE, adesso

TABELLE = ["posizioni", "corse_soppresse", "avanzamenti", "avvisi", "scaricamenti", "orari"]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--uscita", required=True)
    parser.add_argument("gia_salvati", nargs="*", help="nomi dei file gia' presenti nella release")
    args = parser.parse_args()
    uscita = Path(args.uscita)
    uscita.mkdir(parents=True, exist_ok=True)

    sorgente = sqlite3.connect(DATABASE)
    sorgente.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    turno = uscita / "gtt.sqlite"
    turno.unlink(missing_ok=True)
    sorgente.execute("ATTACH DATABASE ? AS turno", (str(turno),))
    for tabella in TABELLE:
        sql = sorgente.execute("SELECT sql FROM sqlite_master WHERE name = ?", (tabella,)).fetchone()[0]
        sorgente.execute(sql.replace(f"CREATE TABLE {tabella}", f"CREATE TABLE turno.{tabella}", 1))
        sorgente.execute(f"INSERT INTO turno.{tabella} SELECT * FROM main.{tabella}")
    sorgente.commit()
    sorgente.execute("DETACH DATABASE turno")
    n = sorgente.execute("SELECT COUNT(*) FROM posizioni").fetchone()[0]

    nome = f"posizioni_{adesso():%Y%m%d_%H%M}.zip"
    with zipfile.ZipFile(uscita / nome, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.write(turno, "gtt.sqlite")
    turno.unlink()
    print(f"{nome}: {n} posizioni, {(uscita / nome).stat().st_size / 1e6:.1f} MB")

    gia = set(args.gia_salvati)
    for file, impronta, _ in sorgente.execute("SELECT * FROM orari"):
        prefisso = f"orario_{impronta[:12]}_"
        if any(g.startswith(prefisso) for g in gia):
            continue
        shutil.copy2(CARTELLA_ORARI / file, uscita / (prefisso + file))
        print(f"{prefisso + file}: nuova versione dell'orario")


if __name__ == "__main__":
    main()
