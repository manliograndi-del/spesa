"""Raccoglie le posizioni dei mezzi GTT in tempo reale e le salva in un database SQLite.

Ogni INTERVALLO secondi scarica il feed GTFS-Realtime delle posizioni dei mezzi.
Con la stessa frequenza scarica il feed delle corse (corse soppresse e, per ogni corsa
in servizio, la prossima fermata con il ritardo previsto), ogni 10 minuti gli
avvisi di GTT (deviazioni, lavori, manifestazioni).
Una volta al giorno (e a ogni avvio) scarica l'orario programmato (GTFS statico) e ne conserva una
copia per ogni versione, perche' l'analisi di un giorno va fatta con l'orario
valido quel giorno.

Uso:
    python raccolta.py                  # gira finche' non lo fermi (Ctrl+C)
    python raccolta.py --minuti 30      # gira per 30 minuti e si ferma

Dati: GTT S.p.A. - Gruppo Torinese Trasporti, https://www.gtt.to.it
(licenza: solo uso non commerciale, con citazione della fonte).
"""

import argparse
import hashlib
import sqlite3
import time
import io
import sys
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from google.transit import gtfs_realtime_pb2

URL_POSIZIONI = "https://percorsieorari.gtt.to.it/das_gtfsrt/vehicle_position.aspx"
URL_CORSE = "https://percorsieorari.gtt.to.it/das_gtfsrt/trip_update.aspx"
URL_AVVISI = "https://percorsieorari.gtt.to.it/das_gtfsrt/alerts.aspx"
URL_ORARIO = "https://www.gtt.to.it/open_data/gtt_gtfs.zip"

FUSO = ZoneInfo("Europe/Rome")
CARTELLA_DATI = Path(__file__).resolve().parent / "dati"
DATABASE = CARTELLA_DATI / "gtt.sqlite"
CARTELLA_ORARI = CARTELLA_DATI / "orari"

SCHEMA = """
CREATE TABLE IF NOT EXISTS posizioni (
    veicolo      TEXT    NOT NULL,  -- numero del mezzo, es. '9718'
    ts           INTEGER NOT NULL,  -- istante del rilevamento (secondi Unix)
    linea        TEXT,              -- route_id GTFS, es. '2U'
    corsa        TEXT,              -- trip_id GTFS (manca per circa 1 mezzo su 5)
    data_corsa   TEXT,              -- AAAAMMGG
    ora_partenza TEXT,              -- HH:MM:SS programmata al capolinea
    lat          REAL    NOT NULL,
    lon          REAL    NOT NULL,
    direzione    INTEGER,           -- gradi, 0 = nord
    PRIMARY KEY (veicolo, ts)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS posizioni_ts ON posizioni (ts);

CREATE TABLE IF NOT EXISTS corse_soppresse (
    corsa       TEXT NOT NULL,
    data_corsa  TEXT NOT NULL,
    rilevata_ts INTEGER NOT NULL,
    PRIMARY KEY (corsa, data_corsa)
);

-- dal feed delle corse: una riga ogni volta che una corsa ha una nuova "prossima fermata";
-- la fermata precedente (seq - 1) e' stata appena raggiunta. Utile anche quando
-- il feed delle posizioni e' vuoto.
CREATE TABLE IF NOT EXISTS avanzamenti (
    corsa       TEXT    NOT NULL,   -- trip_id GTFS
    data_corsa  TEXT    NOT NULL,   -- AAAAMMGG
    seq         INTEGER NOT NULL,   -- stop_sequence della prossima fermata
    ts          INTEGER NOT NULL,   -- istante del dato GTT (secondi Unix)
    letto_ts    INTEGER NOT NULL,   -- istante in cui l'abbiamo letto
    veicolo     TEXT,
    ritardo     INTEGER,            -- secondi di ritardo previsti alla prossima fermata
    PRIMARY KEY (corsa, data_corsa, seq)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS scaricamenti (
    ts        INTEGER NOT NULL,
    feed      TEXT    NOT NULL,
    esito     TEXT    NOT NULL,     -- 'ok' oppure il messaggio di errore
    n_entita  INTEGER
);

CREATE TABLE IF NOT EXISTS avvisi (
    id          TEXT NOT NULL,
    linea       TEXT NOT NULL,      -- route_id GTFS
    effetto     TEXT,               -- DETOUR = deviazione, MODIFIED_SERVICE, ...
    causa       TEXT,
    inizio_ts   INTEGER,            -- periodo di validita' dichiarato (spesso solo il giorno)
    fine_ts     INTEGER,
    titolo      TEXT,
    testo       TEXT,
    visto_dal   INTEGER NOT NULL,
    visto_al    INTEGER NOT NULL,
    PRIMARY KEY (id, linea)
);

CREATE TABLE IF NOT EXISTS orari (
    file         TEXT PRIMARY KEY,  -- nome del file in dati/orari
    sha256       TEXT NOT NULL UNIQUE,
    scaricato_ts INTEGER NOT NULL
);
"""


def tieni_sveglio():
    """Su Windows impedisce che il computer vada in sospensione mentre la raccolta gira
    (non vale per la chiusura del coperchio del portatile: vedi README)."""
    if sys.platform == "win32":
        import ctypes
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)


def adesso():
    return datetime.now(FUSO)


def elaborazione_notturna(db, giorni_posizioni):
    """Alle 4:30 elabora i giorni di servizio conclusi (passaggi e statistiche),
    poi cancella le posizioni grezze piu' vecchie di 'giorni_posizioni' giorni
    (i passaggi in fermata e le statistiche restano per sempre) e le copie di
    lavoro degli orari vecchi (si ricreano da sole se servono)."""
    from elabora import da_elaborare, elabora  # import qui per evitare un ciclo tra moduli
    elabora(da_elaborare(db), db)
    limite = int(time.time()) - giorni_posizioni * 86400
    from orario import data_da_testo, inizio_giorno_servizio
    for (data,) in db.execute("SELECT data FROM elaborazioni").fetchall():
        fine_giorno = inizio_giorno_servizio(data_da_testo(data)) + 30 * 3600
        if fine_giorno < limite:  # solo giorni interi, gia' elaborati
            db.execute("DELETE FROM posizioni WHERE data_corsa = ?", (data,))
    db.execute("DELETE FROM posizioni WHERE corsa IS NULL AND ts < ?", (limite,))
    db.commit()
    copie = sorted(CARTELLA_ORARI.glob("*.sqlite"), key=lambda f: f.stat().st_mtime)
    for vecchia in copie[:-2]:
        vecchia.unlink(missing_ok=True)


def apri_database(percorso=DATABASE):
    percorso.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(percorso)
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMA)
    return db


def scarica(url, timeout=30):
    richiesta = urllib.request.Request(url, headers={"User-Agent": "gtt-bus-raccolta/1.0"})
    with urllib.request.urlopen(richiesta, timeout=timeout) as risposta:
        return risposta.read()


def leggi_feed(dati):
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(dati)
    return feed


def salva_posizioni(db, feed):
    righe = []
    for entita in feed.entity:
        if not entita.HasField("vehicle"):
            continue
        v = entita.vehicle
        if not v.HasField("position"):
            continue
        righe.append((
            v.vehicle.label or v.vehicle.id or entita.id,
            v.timestamp or feed.header.timestamp,
            v.trip.route_id or None,
            v.trip.trip_id or None,
            v.trip.start_date or None,
            v.trip.start_time or None,
            v.position.latitude,
            v.position.longitude,
            round(v.position.bearing) if v.position.HasField("bearing") else None,
        ))
    # Il feed ripete la stessa posizione finche' il mezzo non ne manda una nuova:
    # la chiave (veicolo, ts) scarta i doppioni.
    db.executemany("INSERT OR IGNORE INTO posizioni VALUES (?,?,?,?,?,?,?,?,?)", righe)
    return len(righe)


def salva_soppressioni(db, feed):
    ora = int(time.time())
    righe = []
    avanzamenti = []
    for entita in feed.entity:
        if not entita.HasField("trip_update"):
            continue
        corsa = entita.trip_update.trip
        if corsa.schedule_relationship == gtfs_realtime_pb2.TripDescriptor.CANCELED and corsa.trip_id:
            righe.append((corsa.trip_id, corsa.start_date or "", ora))
        elif corsa.trip_id and entita.trip_update.stop_time_update:
            prossima = entita.trip_update.stop_time_update[0]
            evento = prossima.arrival if prossima.HasField("arrival") else prossima.departure
            avanzamenti.append((corsa.trip_id, corsa.start_date or "", prossima.stop_sequence,
                                entita.trip_update.timestamp or ora, ora,
                                entita.trip_update.vehicle.label or None,
                                evento.delay if evento.HasField("delay") else None))
    db.executemany("INSERT OR IGNORE INTO corse_soppresse VALUES (?,?,?)", righe)
    db.executemany("INSERT OR IGNORE INTO avanzamenti VALUES (?,?,?,?,?,?,?)", avanzamenti)
    return len(feed.entity)


def _testo(tradotto):
    testi = {t.language: t.text for t in tradotto.translation}
    return testi.get("it") or testi.get("") or next(iter(testi.values()), "")


def salva_avvisi(db, feed):
    """Avvisi GTT (deviazioni, lavori...): uno per linea interessata."""
    ora = int(time.time())
    righe = []
    for entita in feed.entity:
        if not entita.HasField("alert"):
            continue
        a = entita.alert
        linee = {e.route_id for e in a.informed_entity if e.route_id}
        periodi = list(a.active_period) or [None]
        inizio = min((p.start for p in periodi if p and p.start), default=None)
        fine = max((p.end for p in periodi if p and p.end), default=None)
        for linea in linee:
            righe.append((entita.id, linea, gtfs_realtime_pb2.Alert.Effect.Name(a.effect),
                          gtfs_realtime_pb2.Alert.Cause.Name(a.cause), inizio, fine,
                          _testo(a.header_text), _testo(a.description_text), ora, ora))
    db.executemany("""INSERT INTO avvisi VALUES (?,?,?,?,?,?,?,?,?,?)
                      ON CONFLICT (id, linea) DO UPDATE SET effetto = excluded.effetto, causa = excluded.causa,
                      inizio_ts = excluded.inizio_ts, fine_ts = excluded.fine_ts, titolo = excluded.titolo,
                      testo = excluded.testo, visto_al = excluded.visto_al""", righe)
    return len(feed.entity)


def aggiorna_orario(db):
    """Scarica il GTFS statico e lo conserva solo se e' cambiato."""
    dati = scarica(URL_ORARIO, timeout=120)
    # L'impronta e' calcolata sul contenuto dei file, non sullo zip: se GTT
    # rigenera lo stesso orario con date diverse nello zip non lo si salva di nuovo.
    impronta = hashlib.sha256()
    with zipfile.ZipFile(io.BytesIO(dati)) as archivio:
        for nome in sorted(archivio.namelist()):
            if nome != "feed_info.txt":
                impronta.update(nome.encode() + archivio.read(nome))
    impronta = impronta.hexdigest()
    if db.execute("SELECT 1 FROM orari WHERE sha256 = ?", (impronta,)).fetchone():
        return None
    CARTELLA_ORARI.mkdir(parents=True, exist_ok=True)
    nome = f"gtt_gtfs_{adesso():%Y%m%d_%H%M}.zip"
    (CARTELLA_ORARI / nome).write_bytes(dati)
    db.execute("INSERT INTO orari VALUES (?,?,?)", (nome, impronta, int(time.time())))
    db.commit()
    return nome


def registra(db, feed, esito, n=None):
    db.execute("INSERT INTO scaricamenti VALUES (?,?,?,?)", (int(time.time()), feed, esito, n))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--intervallo", type=int, default=20, help="secondi tra due letture delle posizioni (default 20)")
    parser.add_argument("--minuti", type=float, default=None, help="fermati dopo tanti minuti (default: mai)")
    parser.add_argument("--giorni-posizioni", type=int, default=14,
                        help="per quanti giorni tenere le posizioni grezze dopo l'elaborazione (default 14)")
    parser.add_argument("--senza-elaborazione", action="store_true",
                        help="non fare l'elaborazione notturna (usato dalla raccolta su GitHub)")
    args = parser.parse_args()

    db = apri_database()
    tieni_sveglio()
    fine = time.time() + args.minuti * 60 if args.minuti else None
    ultimo_orario = 0
    ultime_soppressioni = 0
    ultimi_avvisi = 0
    ultima_elaborazione = adesso().date() if adesso().hour >= 5 else None
    print(f"Raccolta avviata, database: {DATABASE}", flush=True)

    while fine is None or time.time() < fine:
        inizio = time.time()

        if inizio - ultimo_orario > 24 * 3600:
            try:
                nuovo = aggiorna_orario(db)
                print(f"{adesso():%H:%M:%S} orario programmato: {'nuova versione ' + nuovo if nuovo else 'invariato'}", flush=True)
                ultimo_orario = inizio
            except Exception as errore:  # riprova al giro successivo
                print(f"{adesso():%H:%M:%S} orario programmato non scaricato: {errore}", flush=True)
                ultimo_orario = inizio - 24 * 3600 + 600

        try:
            n = salva_posizioni(db, leggi_feed(scarica(URL_POSIZIONI)))
            registra(db, "posizioni", "ok", n)
            print(f"{adesso():%H:%M:%S} {n} mezzi", flush=True)
        except Exception as errore:
            registra(db, "posizioni", str(errore)[:200])
            print(f"{adesso():%H:%M:%S} errore posizioni: {errore}", flush=True)

        if inizio - ultime_soppressioni >= args.intervallo - 1:
            try:
                n = salva_soppressioni(db, leggi_feed(scarica(URL_CORSE)))
                registra(db, "corse", "ok", n)
            except Exception as errore:
                registra(db, "corse", str(errore)[:200])
            ultime_soppressioni = inizio

        if inizio - ultimi_avvisi >= 600:
            try:
                n = salva_avvisi(db, leggi_feed(scarica(URL_AVVISI)))
                registra(db, "avvisi", "ok", n)
            except Exception as errore:
                registra(db, "avvisi", str(errore)[:200])
            ultimi_avvisi = inizio

        db.commit()

        ora = adesso()
        if not args.senza_elaborazione and ora.hour == 4 and ora.minute >= 30 and ultima_elaborazione != ora.date():
            ultima_elaborazione = ora.date()
            try:
                elaborazione_notturna(db, args.giorni_posizioni)
            except Exception as errore:
                print(f"{adesso():%H:%M:%S} errore nell'elaborazione notturna: {errore}", flush=True)

        time.sleep(max(1.0, args.intervallo - (time.time() - inizio)))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nRaccolta fermata.")
