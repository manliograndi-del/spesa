"""Dalle posizioni raccolte ricava l'ora reale di passaggio di ogni mezzo a ogni fermata.

Per ogni corsa osservata:
  1. ogni posizione GPS viene proiettata sul tracciato della linea, ottenendo
     "quanti metri di percorso ha fatto il mezzo";
  2. quando questa distanza supera quella di una fermata, l'ora di passaggio
     viene stimata interpolando tra le due letture a cavallo della fermata
     (solo se tra le due letture ci sono al massimo MAX_BUCO secondi);
  3. al capolinea di partenza si prende invece l'ora in cui il mezzo parte;
  4. se il mezzo, a corsa iniziata, resta per piu' di un minuto lontano dal
     percorso, la corsa viene registrata come deviata (lavori, incidenti, ...).

Si usa tramite elabora.py.
"""

import sqlite3
import time
from collections import defaultdict

import numpy as np

from orario import a_metri, data_da_testo, inizio_giorno_servizio, versione_per_giorno
from raccolta import CARTELLA_ORARI, apri_database

MAX_BUCO = 180          # secondi massimi tra due letture per stimare un passaggio
RAGGIO = 100            # metri massimi tra posizione GPS e tracciato
ANTICIPO_FERMATA = 10   # il passaggio si conta quando il mezzo arriva a 10 m dalla fermata
PARTENZA_CAPOLINEA = 40 # al capolinea: partito quando si e' allontanato di 40 m
DEVIAZIONE_LETTURE = 3  # deviazione: almeno 3 letture consecutive fuori percorso...
DEVIAZIONE_SECONDI = 40 # ...per almeno 40 secondi
DEVIAZIONE_METRI = 70   # ...a piu' di 70 m dal percorso (a Torino una via parallela e' a ~100 m)
MAX_STIMA = 600         # fermate non osservate: stimate solo tra due fermate a meno di 10 minuti

SCHEMA = """
CREATE TABLE IF NOT EXISTS passaggi (
    data     TEXT    NOT NULL,   -- giorno di servizio AAAAMMGG
    linea    TEXT    NOT NULL,
    verso    INTEGER NOT NULL,   -- direction_id GTFS (0/1)
    corsa    TEXT    NOT NULL,
    veicolo  TEXT    NOT NULL,
    seq      INTEGER NOT NULL,   -- posizione della fermata nella corsa
    fermata  TEXT    NOT NULL,
    ts       INTEGER NOT NULL,   -- passaggio reale (secondi Unix)
    ts_prog  INTEGER NOT NULL,   -- passaggio programmato
    stimato  INTEGER NOT NULL,   -- 1 se l'ora e' stimata tra due fermate osservate
    PRIMARY KEY (data, corsa, seq, veicolo)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS passaggi_fermata ON passaggi (data, linea, verso, fermata);

CREATE TABLE IF NOT EXISTS deviazioni (
    data      TEXT    NOT NULL,
    linea     TEXT    NOT NULL,
    verso     INTEGER NOT NULL,
    corsa     TEXT    NOT NULL,
    veicolo   TEXT    NOT NULL,
    inizio_ts INTEGER NOT NULL,  -- prima e ultima lettura fuori percorso
    fine_ts   INTEGER NOT NULL,
    letture   INTEGER NOT NULL,
    distanza  INTEGER NOT NULL,  -- massima distanza dal percorso (metri)
    PRIMARY KEY (data, corsa, veicolo, inizio_ts)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS elaborazioni (
    data            TEXT PRIMARY KEY,
    orario          TEXT,
    corse_osservate INTEGER,
    corse_ignote    INTEGER,
    passaggi        INTEGER,
    eseguita_ts     INTEGER
);
"""


VELOCITA_MAX = 25      # m/s (90 km/h): spostamenti piu' rapidi tra due letture sono impossibili
INDIETRO_MAX = 50      # metri di arretramento tollerati (errore del GPS)


def _proiezioni(tracciato, lat, lon):
    """Matrici (posizioni x segmenti): metri dall'inizio del tracciato e distanza dal segmento."""
    px, py = a_metri(lat, lon)
    px, py = px[:, None], py[:, None]
    t = ((px - tracciato.x0) * tracciato.dx + (py - tracciato.y0) * tracciato.dy) / tracciato.lunghezza_segmenti ** 2
    t = np.clip(t, 0, 1)
    scarto = np.hypot(tracciato.x0 + t * tracciato.dx - px, tracciato.y0 + t * tracciato.dy - py)
    lungo = tracciato.inizio + t * tracciato.lunghezza_segmenti
    return lungo, scarto


def _candidati(tracciato, lat, lon, proiezioni=None):
    """Per ogni posizione, i punti del tracciato entro RAGGIO: (metri dall'inizio, scarto in metri)."""
    lungo, scarto = proiezioni or _proiezioni(tracciato, lat, lon)
    risultato = []
    for i in range(len(lat)):
        vicini = np.nonzero(scarto[i] <= RAGGIO)[0]
        if len(vicini) == 0:
            risultato.append((np.empty(0), np.empty(0)))
            continue
        # Segmenti contigui danno quasi lo stesso punto: per ogni passaggio del tracciato
        # vicino alla posizione (blocco di segmenti consecutivi) tengo solo il piu' vicino.
        blocchi = np.split(vicini, np.nonzero(np.diff(vicini) > 1)[0] + 1)
        migliori = [b[np.argmin(scarto[i][b])] for b in blocchi]
        risultato.append((lungo[i][migliori], scarto[i][migliori]))
    return risultato


def progresso(tracciato, ts, lat, lon, atteso, proiezioni=None):
    """Metri percorsi lungo il tracciato per ogni posizione (NaN se fuori percorso o incoerente).

    Una posizione GPS puo' corrispondere a piu' punti del tracciato (linee circolari,
    tratti percorsi all'andata e al ritorno). Tra tutte le combinazioni si sceglie il
    percorso piu' coerente sull'intera corsa (algoritmo di Viterbi): mai indietro,
    mai a velocita' impossibili, il piu' possibile vicino al tracciato. La posizione
    prevista dall'orario ('atteso') serve solo a scegliere tra percorsi equivalenti.
    """
    candidati = _candidati(tracciato, lat, lon, proiezioni)
    indici = [i for i, (c, _) in enumerate(candidati) if len(c)]
    risultato = np.full(len(lat), np.nan)
    if not indici:
        return risultato

    def costo_punto(i):
        lungo, scarto = candidati[i]
        return scarto / 20 + np.abs(lungo - atteso[i]) / 5000

    IMPOSSIBILE = 1000.0
    costo = costo_punto(indici[0])
    provenienza = []
    for prima, dopo in zip(indici, indici[1:]):
        da, a = candidati[prima][0], candidati[dopo][0]
        salto = a[None, :] - da[:, None]
        limite = VELOCITA_MAX * (ts[dopo] - ts[prima]) + 100
        transizione = np.where((salto < -INDIETRO_MAX) | (salto > limite), IMPOSSIBILE, 0.0)
        totale = costo[:, None] + transizione
        provenienza.append(np.argmin(totale, axis=0))
        costo = totale.min(axis=0) + costo_punto(dopo)

    scelta = int(np.argmin(costo))
    percorso = [scelta]
    for p in reversed(provenienza):
        scelta = int(p[scelta])
        percorso.append(scelta)
    percorso.reverse()
    for i, j in zip(indici, percorso):
        risultato[i] = candidati[i][0][j]

    # Se nemmeno il percorso migliore e' coerente in qualche punto (GPS impazzito),
    # quella lettura viene scartata.
    ultima = None
    for i in np.nonzero(~np.isnan(risultato))[0]:
        if ultima is not None:
            salto = risultato[i] - risultato[ultima]
            if salto < -INDIETRO_MAX or salto > VELOCITA_MAX * (ts[i] - ts[ultima]) + 100:
                risultato[i] = np.nan
                continue
        ultima = i
    return risultato


def deviazioni(tracciato, ts, distanza, d):
    """Tratti in cui il mezzo, a corsa iniziata e non finita, e' rimasto lontano dal percorso.

    Una deviazione sono almeno DEVIAZIONE_LETTURE letture consecutive a piu' di
    DEVIAZIONE_METRI dal tracciato, per almeno DEVIAZIONE_SECONDI secondi, con una lettura sul
    percorso prima (non gia' al capolinea d'arrivo) e una dopo. Cosi' non si
    confondono con l'uscita dal deposito o il rientro a fine corsa.
    """
    fuori = distanza > DEVIAZIONE_METRI
    trovate = []
    i = 0
    while i < len(ts):
        if not fuori[i]:
            i += 1
            continue
        j = i
        while j < len(ts) and fuori[j]:
            j += 1
        prima = [k for k in range(i) if not np.isnan(d[k])]
        dopo = [k for k in range(j, len(ts)) if not np.isnan(d[k])]
        if (j - i >= DEVIAZIONE_LETTURE and ts[j - 1] - ts[i] >= DEVIAZIONE_SECONDI and prima and dopo
                and d[prima[-1]] < tracciato.lunghezza - 200):
            trovate.append((int(ts[i]), int(ts[j - 1]), j - i, int(distanza[i:j].max())))
        i = j
    return trovate


def passaggi_corsa(orario, corsa, base, ts, lat, lon):
    """Per una corsa osservata: lista di (seq, fermata, ts_reale, ts_programmato, stimato)
    e lista delle deviazioni dal percorso; None se la corsa non e' nell'orario."""
    info = orario.corsa(corsa)
    if info is None:
        return None
    tracciato = orario.tracciato(info[2])
    distanze = orario.distanze_fermate(corsa)
    fermate = orario.fermate_corsa(corsa)
    if tracciato is None or distanze is None:
        return None
    programmati = np.array([base + sec for _, _, sec in fermate], float)

    # Dove dovrebbe essere il mezzo secondo l'orario, a ogni lettura
    atteso = np.interp(ts, programmati, distanze)
    proiezioni = _proiezioni(tracciato, lat, lon)
    d = progresso(tracciato, ts, lat, lon, atteso, proiezioni)
    deviate = deviazioni(tracciato, ts, proiezioni[1].min(axis=1), d)
    validi = ~np.isnan(d)
    ts, d = ts[validi], d[validi]
    if len(ts) < 2:
        return [], deviate
    d = np.maximum.accumulate(d)  # piccoli arretramenti del GPS non contano

    risultato = []
    osservati = {}
    for k, ((seq, fermata, _), d_fermata) in enumerate(zip(fermate, distanze)):
        if k == 0:
            # Capolinea: ultima lettura ancora al capolinea seguita da una gia' partita
            soglia = d_fermata + PARTENZA_CAPOLINEA
            partiti = np.nonzero(d > soglia)[0]
            if len(partiti) == 0 or partiti[0] == 0:
                continue
            i = partiti[0]
            if ts[i] - ts[i - 1] > MAX_BUCO:
                continue
            reale = ts[i - 1] + (soglia - d[i - 1]) / max(d[i] - d[i - 1], 1e-6) * (ts[i] - ts[i - 1])
        else:
            soglia = d_fermata - ANTICIPO_FERMATA
            arrivati = np.nonzero(d >= soglia)[0]
            if len(arrivati) == 0 or arrivati[0] == 0:
                continue
            i = arrivati[0]
            if ts[i] - ts[i - 1] > MAX_BUCO:
                continue
            reale = ts[i - 1] + (soglia - d[i - 1]) / max(d[i] - d[i - 1], 1e-6) * (ts[i] - ts[i - 1])
        osservati[k] = reale

    # Fermate saltate per un buco nelle letture, tra due fermate osservate a meno di
    # MAX_STIMA secondi l'una dall'altra: ora stimata in proporzione all'orario.
    chiavi = sorted(osservati)
    for k in range(len(fermate)):
        if k in osservati:
            seq, fermata, _ = fermate[k]
            risultato.append((seq, fermata, int(round(osservati[k])), int(programmati[k]), 0))
            continue
        prima = [j for j in chiavi if j < k]
        dopo = [j for j in chiavi if j > k]
        if not prima or not dopo:
            continue
        a, b = prima[-1], dopo[0]
        if osservati[b] - osservati[a] > MAX_STIMA or programmati[b] <= programmati[a]:
            continue
        quota = (programmati[k] - programmati[a]) / (programmati[b] - programmati[a])
        seq, fermata, _ = fermate[k]
        risultato.append((seq, fermata, int(round(osservati[a] + quota * (osservati[b] - osservati[a]))),
                          int(programmati[k]), 1))
    return risultato, deviate


def letture_del_giorno(db, testo_data, base):
    """Letture dei mezzi in servizio nel giorno, raggruppate per (corsa, veicolo).

    Alle letture senza codice corsa, comprese tra due letture dello stesso mezzo
    con la stessa corsa a non piu' di 10 minuti di distanza, viene assegnata quella corsa.
    Le coordinate fuori dall'area di Torino (es. 0,0) vengono scartate.
    """
    gruppi = defaultdict(list)
    righe = db.execute(
        """SELECT veicolo, ts, corsa, data_corsa, lat, lon FROM posizioni
           WHERE ts BETWEEN ? AND ? AND lat BETWEEN 44.5 AND 45.6 AND lon BETWEEN 7.0 AND 8.3
           ORDER BY veicolo, ts""", (base, base + 30 * 3600)).fetchall()
    for i, (veicolo, ts, corsa, data, lat, lon) in enumerate(righe):
        if corsa is None:
            j = i - 1
            while j >= 0 and righe[j][0] == veicolo and righe[j][2] is None:
                j -= 1
            k = i + 1
            while k < len(righe) and righe[k][0] == veicolo and righe[k][2] is None:
                k += 1
            if (j >= 0 and k < len(righe) and righe[j][0] == veicolo == righe[k][0]
                    and righe[j][2:4] == righe[k][2:4] and righe[k][1] - righe[j][1] <= 600):
                corsa, data = righe[j][2], righe[j][3]
        if corsa is not None and data == testo_data:
            gruppi[(corsa, veicolo)].append((ts, lat, lon))
    return gruppi


def elabora_giorno(db, testo_data):
    giorno = data_da_testo(testo_data)
    orario = versione_per_giorno(db, CARTELLA_ORARI, giorno)
    base = inizio_giorno_servizio(giorno)

    gruppi = letture_del_giorno(db, testo_data, base)
    if not gruppi and db.execute("SELECT 1 FROM passaggi WHERE data = ? LIMIT 1", (testo_data,)).fetchone():
        # Le posizioni grezze di questo giorno sono gia' state cancellate: si tengono i passaggi gia' calcolati
        n = db.execute("SELECT COUNT(*) FROM passaggi WHERE data = ?", (testo_data,)).fetchone()[0]
        return 0, 0, n
    righe, deviate, ignote = [], [], 0
    for (corsa, veicolo), punti in gruppi.items():
        a = np.array(punti, float)
        esito = passaggi_corsa(orario, corsa, base, a[:, 0], a[:, 1], a[:, 2])
        if esito is None:
            ignote += 1
            continue
        risultato, fuori = esito
        linea, verso, _, _ = orario.corsa(corsa)
        deviate += [(testo_data, linea, verso, corsa, veicolo, *x) for x in fuori]
        righe += [(testo_data, linea, verso, corsa, veicolo, seq, fermata, reale, prog, stimato)
                  for seq, fermata, reale, prog, stimato in risultato]

    db.execute("DELETE FROM deviazioni WHERE data = ?", (testo_data,))
    db.executemany("INSERT OR REPLACE INTO deviazioni VALUES (?,?,?,?,?,?,?,?,?)", deviate)
    db.execute("DELETE FROM passaggi WHERE data = ?", (testo_data,))
    db.executemany("INSERT OR REPLACE INTO passaggi VALUES (?,?,?,?,?,?,?,?,?,?)", righe)
    db.execute("INSERT OR REPLACE INTO elaborazioni VALUES (?,?,?,?,?,?)",
               (testo_data, orario.nome, len(gruppi), ignote, len(righe), int(time.time())))
    db.commit()
    return len(gruppi), ignote, len(righe)
