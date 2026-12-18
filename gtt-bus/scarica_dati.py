"""Scarica i dati raccolti in automatico su GitHub e li unisce al database di questo computer.

La raccolta automatica (.github/workflows/gtt-raccolta.yml) salva ogni turno di
circa 6 ore come allegato della release "gtt-dati" del repository. Questo
programma scarica i turni non ancora importati, li unisce (senza doppioni) e
calcola passaggi e statistiche. Si puo' lanciare quando si vuole.

Uso:
    python scarica_dati.py
"""

import argparse
import json
import sqlite3
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from raccolta import apri_database
from unisci import unisci

REPOSITORY = "manliograndi-del/spesa"
RELEASE = "gtt-dati"


def leggi(url):
    richiesta = urllib.request.Request(url, headers={"User-Agent": "gtt-bus-scarica/1.0",
                                                     "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(richiesta, timeout=300) as risposta:
        return risposta.read()


def allegati(repository):
    """Nome -> indirizzo di download di ogni file della release."""
    dati = json.loads(leggi(f"https://api.github.com/repos/{repository}/releases/tags/{RELEASE}"))
    return {a["name"]: a["browser_download_url"] for a in dati.get("assets", [])}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repository", default=REPOSITORY)
    args = parser.parse_args()

    db = apri_database()
    db.execute("CREATE TABLE IF NOT EXISTS importati (nome TEXT PRIMARY KEY, ts INTEGER DEFAULT (strftime('%s','now')))")
    fatti = {r[0] for r in db.execute("SELECT nome FROM importati")}
    tutti = allegati(args.repository)
    turni = sorted(n for n in tutti if n.startswith("posizioni_") and n not in fatti)
    if not turni:
        print("Nessun dato nuovo su GitHub.")
        return
    print(f"{len(turni)} turni da scaricare.")
    giorni = set()
    for nome in turni:
        with tempfile.TemporaryDirectory() as cartella:
            cartella = Path(cartella)
            archivio = cartella / nome
            archivio.write_bytes(leggi(tutti[nome]))
            with zipfile.ZipFile(archivio) as z:
                z.extract("gtt.sqlite", cartella / "dati")
            # versioni dell'orario usate in quel turno
            turno = sqlite3.connect(cartella / "dati" / "gtt.sqlite")
            (cartella / "dati" / "orari").mkdir()
            for file, impronta, _ in turno.execute("SELECT * FROM orari"):
                gia = db.execute("SELECT 1 FROM orari WHERE sha256 = ?", (impronta,)).fetchone()
                allegato = next((n for n in tutti if n.startswith(f"orario_{impronta[:12]}_")), None)
                if not gia and allegato:
                    (cartella / "dati" / "orari" / file).write_bytes(leggi(tutti[allegato]))
            turno.close()
            print(f"{nome}: ", end="", flush=True)
            giorni.update(unisci(cartella / "dati", elabora_dopo=False))
        db.execute("INSERT OR IGNORE INTO importati (nome) VALUES (?)", (nome,))
        db.commit()
    from elabora import elabora
    elabora(sorted(giorni), db)


if __name__ == "__main__":
    main()
