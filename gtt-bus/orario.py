"""Orario programmato GTT (GTFS statico).

Al primo uso di una versione dell'orario il file zip viene convertito in un
database SQLite accanto allo zip (stesso nome, estensione .sqlite), molto piu'
veloce da interrogare. Qui ci sono anche le funzioni per sapere quali corse
erano in servizio in un certo giorno e per misurare le distanze lungo il
percorso (tracciato) di una linea.
"""

import csv
import io
import sqlite3
import zipfile
from datetime import date, datetime, time as dtime, timedelta
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

FUSO = ZoneInfo("Europe/Rome")
# Conversione gradi -> metri valida per Torino (latitudine 45 gradi circa)
METRI_LAT = 111_130.0
METRI_LON = 111_320.0 * np.cos(np.radians(45.07))


def a_metri(lat, lon):
    return np.asarray(lon, float) * METRI_LON, np.asarray(lat, float) * METRI_LAT


def ora_in_secondi(testo):
    """'25:10:30' -> 90630 (gli orari GTFS possono superare le 24)."""
    h, m, s = testo.split(":")
    return int(h) * 3600 + int(m) * 60 + int(s)


def inizio_giorno_servizio(giorno):
    """Istante Unix da cui si contano gli orari GTFS del giorno (mezzogiorno meno 12 ore)."""
    mezzogiorno = datetime.combine(giorno, dtime(12), tzinfo=FUSO)
    return int(mezzogiorno.timestamp()) - 12 * 3600


def _righe(archivio, nome):
    with archivio.open(nome) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig"))


def converti(zip_path, db_path):
    temp = db_path.with_suffix(".tmp")
    temp.unlink(missing_ok=True)
    db = sqlite3.connect(temp)
    db.executescript("""
        CREATE TABLE linee (linea TEXT PRIMARY KEY, nome TEXT, descrizione TEXT, tipo INTEGER, colore TEXT, ordine INTEGER);
        CREATE TABLE corse (corsa TEXT PRIMARY KEY, linea TEXT, servizio TEXT, verso INTEGER, destinazione TEXT, tracciato TEXT);
        CREATE TABLE orari (corsa TEXT, seq INTEGER, fermata TEXT, sec INTEGER, PRIMARY KEY (corsa, seq)) WITHOUT ROWID;
        CREATE TABLE fermate (fermata TEXT PRIMARY KEY, codice TEXT, nome TEXT, lat REAL, lon REAL);
        CREATE TABLE tracciati (tracciato TEXT, seq INTEGER, lat REAL, lon REAL, PRIMARY KEY (tracciato, seq)) WITHOUT ROWID;
        CREATE TABLE calendario (servizio TEXT, giorni TEXT, dal TEXT, al TEXT);
        CREATE TABLE eccezioni (servizio TEXT, data TEXT, tipo INTEGER);
    """)
    with zipfile.ZipFile(zip_path) as z:
        db.executemany("INSERT INTO linee VALUES (?,?,?,?,?,?)", (
            (r["route_id"], r["route_short_name"], r["route_long_name"], int(r["route_type"] or 3),
             r["route_color"], int(r["route_sort_order"] or 0)) for r in _righe(z, "routes.txt")))
        db.executemany("INSERT INTO corse VALUES (?,?,?,?,?,?)", (
            (r["trip_id"], r["route_id"], r["service_id"], int(r["direction_id"] or 0),
             r["trip_headsign"], r["shape_id"]) for r in _righe(z, "trips.txt")))
        db.executemany("INSERT INTO orari VALUES (?,?,?,?)", (
            (r["trip_id"], int(r["stop_sequence"]), r["stop_id"],
             ora_in_secondi(r["arrival_time"] or r["departure_time"])) for r in _righe(z, "stop_times.txt")))
        db.executemany("INSERT INTO fermate VALUES (?,?,?,?,?)", (
            (r["stop_id"], r["stop_code"], r["stop_name"], float(r["stop_lat"]), float(r["stop_lon"]))
            for r in _righe(z, "stops.txt")))
        db.executemany("INSERT INTO tracciati VALUES (?,?,?,?)", (
            (r["shape_id"], int(r["shape_pt_sequence"]), float(r["shape_pt_lat"]), float(r["shape_pt_lon"]))
            for r in _righe(z, "shapes.txt")))
        giorni = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
        db.executemany("INSERT INTO calendario VALUES (?,?,?,?)", (
            (r["service_id"], "".join(r[g] for g in giorni), r["start_date"], r["end_date"])
            for r in _righe(z, "calendar.txt")))
        db.executemany("INSERT INTO eccezioni VALUES (?,?,?)", (
            (r["service_id"], r["date"], int(r["exception_type"])) for r in _righe(z, "calendar_dates.txt")))
    db.execute("CREATE INDEX corse_linea ON corse (linea)")
    db.execute("CREATE INDEX orari_fermata ON orari (fermata)")
    db.commit()
    db.close()
    temp.rename(db_path)


class Orario:
    def __init__(self, zip_path):
        zip_path = Path(zip_path)
        db_path = zip_path.with_suffix(".sqlite")
        if not db_path.exists():
            print(f"Preparo l'orario {zip_path.name} (solo la prima volta, circa un minuto)...", flush=True)
            converti(zip_path, db_path)
        self.nome = zip_path.name
        self.db = sqlite3.connect(db_path)

    # --- calendario -------------------------------------------------------

    @lru_cache(maxsize=64)
    def servizi_attivi(self, giorno):
        """Insieme dei service_id validi in una data (oggetto date)."""
        testo = giorno.strftime("%Y%m%d")
        attivi = {s for s, giorni, dal, al in self.db.execute("SELECT * FROM calendario")
                  if dal <= testo <= al and giorni[giorno.weekday()] == "1"}
        for servizio, tipo in self.db.execute("SELECT servizio, tipo FROM eccezioni WHERE data = ?", (testo,)):
            if tipo == 1:
                attivi.add(servizio)
            else:
                attivi.discard(servizio)
        return frozenset(attivi)

    def copre(self, giorno):
        """True se l'orario contiene corse per quel giorno."""
        return bool(self.servizi_attivi(giorno))

    def passaggi_programmati(self, giorno):
        """Tutti i passaggi programmati del giorno: una riga per corsa e fermata."""
        servizi = self.servizi_attivi(giorno)
        base = inizio_giorno_servizio(giorno)
        sql = """SELECT c.linea, c.verso, c.corsa, c.servizio, o.seq, o.fermata, o.sec
                 FROM corse c JOIN orari o USING (corsa)"""
        return [(linea, verso, corsa, seq, fermata, base + sec)
                for linea, verso, corsa, servizio, seq, fermata, sec in self.db.execute(sql)
                if servizio in servizi]

    # --- corse e linee ----------------------------------------------------

    @lru_cache(maxsize=None)
    def corsa(self, corsa):
        riga = self.db.execute("SELECT linea, verso, tracciato, servizio FROM corse WHERE corsa = ?", (corsa,)).fetchone()
        return riga  # None se la corsa non e' in questo orario

    @lru_cache(maxsize=None)
    def fermate_corsa(self, corsa):
        """Lista di (seq, fermata, secondi dall'inizio del giorno di servizio)."""
        return self.db.execute("SELECT seq, fermata, sec FROM orari WHERE corsa = ? ORDER BY seq", (corsa,)).fetchall()

    @lru_cache(maxsize=None)
    def fermata(self, fermata):
        return self.db.execute("SELECT codice, nome, lat, lon FROM fermate WHERE fermata = ?", (fermata,)).fetchone()

    def linee(self):
        return {r[0]: r[1:] for r in self.db.execute("SELECT * FROM linee")}

    def corse_linea(self, linea, giorno):
        servizi = self.servizi_attivi(giorno)
        return [(c, v, t) for c, v, t, s in self.db.execute(
            "SELECT corsa, verso, tracciato, servizio FROM corse WHERE linea = ?", (linea,)) if s in servizi]

    # --- tracciati ----------------------------------------------------------

    @lru_cache(maxsize=None)
    def tracciato(self, tracciato):
        punti = self.db.execute("SELECT lat, lon FROM tracciati WHERE tracciato = ? ORDER BY seq", (tracciato,)).fetchall()
        if len(punti) < 2:
            return None
        return Tracciato(np.array(punti))

    def distanze_fermate(self, corsa):
        """Distanza lungo il tracciato (metri) di ogni fermata della corsa."""
        _, _, tracciato, _ = self.corsa(corsa)
        fermate = tuple((f, sec) for _, f, sec in self.fermate_corsa(corsa))
        return self._distanze(tracciato, fermate)

    @lru_cache(maxsize=None)
    def _distanze(self, tracciato, fermate):
        """Colloca le fermate sul tracciato scegliendo la sequenza piu' coerente.

        Se una fermata e' vicina a piu' tratti del tracciato (strada percorsa
        all'andata e al ritorno) si preferisce: l'ordine giusto lungo il percorso,
        il tratto che ha la fermata alla propria destra (in Italia si guida a destra),
        il tratto piu' vicino e, solo come spareggio, la posizione proporzionale
        all'orario programmato.
        """
        t = self.tracciato(tracciato)
        if t is None:
            return None
        inizio, fine = fermate[0][1], fermate[-1][1]
        IMPOSSIBILE = 1000.0
        candidati, costi = [], []
        for fermata, sec in fermate:
            _, _, lat, lon = self.fermata(fermata)
            lungo, scarto, lato = t.blocchi(lat, lon, 80)
            if len(lungo) == 0:
                lungo, scarto, lato = t.blocchi(lat, lon, 1e9)
                lungo, scarto, lato = lungo[[np.argmin(scarto)]], scarto[[np.argmin(scarto)]], lato[[np.argmin(scarto)]]
            atteso = t.lunghezza * (sec - inizio) / max(fine - inizio, 1)
            sinistra = (lato > 0) & (scarto > 3)
            candidati.append(lungo)
            costi.append(scarto / 10 + 1.5 * sinistra + np.abs(lungo - atteso) / 2000)

        costo, provenienza = costi[0], []
        for k in range(1, len(fermate)):
            dt = max(fermate[k][1] - fermate[k - 1][1], 30)
            salto = candidati[k][None, :] - candidati[k - 1][:, None]
            transizione = np.where((salto < -30) | (salto > 30 * dt + 300), IMPOSSIBILE, 0.0)
            totale = costo[:, None] + transizione
            provenienza.append(np.argmin(totale, axis=0))
            costo = totale.min(axis=0) + costi[k]
        scelta = int(np.argmin(costo))
        indici = [scelta]
        for p in reversed(provenienza):
            scelta = int(p[scelta])
            indici.append(scelta)
        indici.reverse()
        return np.array([candidati[k][j] for k, j in enumerate(indici)])


class Tracciato:
    """Una polilinea con la distanza progressiva dall'inizio di ogni vertice."""

    def __init__(self, latlon):
        x, y = a_metri(latlon[:, 0], latlon[:, 1])
        self.x0, self.y0 = x[:-1], y[:-1]
        self.dx, self.dy = np.diff(x), np.diff(y)
        lung = np.hypot(self.dx, self.dy)
        self.lunghezza_segmenti = np.where(lung == 0, 1e-9, lung)
        self.inizio = np.concatenate([[0.0], np.cumsum(lung)[:-1]])
        self.lunghezza = float(np.sum(lung))

    def candidati(self, lat, lon, raggio):
        """Tutte le proiezioni del punto sui segmenti entro 'raggio' metri: (distanza lungo, scarto)."""
        px, py = a_metri(lat, lon)
        t = ((px - self.x0) * self.dx + (py - self.y0) * self.dy) / self.lunghezza_segmenti ** 2
        t = np.clip(t, 0, 1)
        scarto = np.hypot(self.x0 + t * self.dx - px, self.y0 + t * self.dy - py)
        lungo = self.inizio + t * self.lunghezza_segmenti
        vicini = scarto <= raggio
        return lungo[vicini], scarto[vicini]

    def blocchi(self, lat, lon, raggio):
        """Come 'candidati', ma un solo punto (il piu' vicino) per ogni tratto del tracciato
        che passa entro 'raggio' metri. Restituisce anche il lato: >0 se il punto sta a
        sinistra del senso di marcia, <0 se sta a destra."""
        px, py = a_metri(lat, lon)
        t = ((px - self.x0) * self.dx + (py - self.y0) * self.dy) / self.lunghezza_segmenti ** 2
        t = np.clip(t, 0, 1)
        scarto = np.hypot(self.x0 + t * self.dx - px, self.y0 + t * self.dy - py)
        vicini = np.nonzero(scarto <= raggio)[0]
        if len(vicini) == 0:
            return np.empty(0), np.empty(0), np.empty(0)
        gruppi = np.split(vicini, np.nonzero(np.diff(vicini) > 1)[0] + 1)
        migliori = np.array([g[np.argmin(scarto[g])] for g in gruppi])
        lato = self.dx[migliori] * (py - self.y0[migliori]) - self.dy[migliori] * (px - self.x0[migliori])
        lungo = self.inizio[migliori] + t[migliori] * self.lunghezza_segmenti[migliori]
        return lungo, scarto[migliori], lato


def versione_per_giorno(db_raccolta, cartella_orari, giorno):
    """Il file d'orario da usare per un giorno: l'ultimo scaricato entro le 4 del giorno dopo
    che contenga corse per quel giorno; altrimenti il primo che le contenga."""
    limite = inizio_giorno_servizio(giorno + timedelta(days=1)) + 4 * 3600
    versioni = db_raccolta.execute("SELECT file, scaricato_ts FROM orari ORDER BY scaricato_ts").fetchall()
    prima = [f for f, ts in versioni if ts <= limite]
    dopo = [f for f, ts in versioni if ts > limite]
    for nome in list(reversed(prima)) + dopo:
        orario = Orario(Path(cartella_orari) / nome)
        if orario.copre(giorno):
            return orario
    raise RuntimeError(f"Nessun orario scaricato contiene corse per il {giorno}")


def data_da_testo(testo):
    return date(int(testo[:4]), int(testo[4:6]), int(testo[6:8]))
