"""Statistiche di regolarita' per linea, verso, fermata e ora, giorno per giorno.

Per ogni fermata si mettono in fila i passaggi reali (di qualsiasi corsa della
stessa linea e verso) e si misura l'intervallo tra un mezzo e il successivo,
confrontandolo con l'intervallo programmato in quel momento:

- RAVVICINATO: il mezzo arriva meno di 1/4 dell'intervallo programmato dopo il
  precedente (o entro 1 minuto): sono i mezzi "a grappolo".
- BUCO: l'intervallo e' almeno il doppio di quello programmato e almeno 5 minuti
  piu' lungo.
- ATTESA IN PIU': per chi arriva in fermata in un momento a caso, l'attesa media
  e' somma(h^2) / (2 * somma(h)) dove h sono gli intervalli; si confronta con
  l'attesa che darebbe un servizio perfettamente regolare alla frequenza
  programmata. E' zero se i mezzi sono in ritardo ma ben distanziati.
- PUNTUALITA': passaggi tra 1 minuto di anticipo e 5 minuti di ritardo.

Un intervallo e' INCERTO se nel mezzo c'era una corsa programmata, non soppressa,
che non abbiamo mai visto passare da quella fermata (mezzo senza GPS o senza
codice corsa): potrebbe essere un buco vero o un buco nei dati. Gli intervalli
incerti non contano per buchi e attese.

Le ore in cui una linea (in un verso) e' uscita dal suo percorso sono marcate
come "deviate": il sito le esclude, salvo richiesta.

L'ora e' contata dall'inizio del giorno di servizio: le ore 24-27 sono la notte
dopo la mezzanotte. Il capolinea di arrivo e' escluso (li' non sale nessuno).
"""

from collections import defaultdict

import numpy as np

from orario import data_da_testo, inizio_giorno_servizio, versione_per_giorno
from raccolta import CARTELLA_ORARI

RAVVICINATO_QUOTA = 0.25
RAVVICINATO_MIN = 60
BUCO_FATTORE = 2.0
BUCO_MIN_IN_PIU = 300
INTERVALLO_MAX = 90 * 60      # oltre: interruzione del servizio, non un intervallo
FINESTRA_PROGRAMMA = 30 * 60  # intervallo programmato: mediana entro +/- 30 minuti
ANTICIPO_TOLLERATO = 60
RITARDO_TOLLERATO = 300
DOPO_DEVIAZIONE = 30 * 60     # le ore con deviazioni si escludono fino a 30 minuti dopo

SCHEMA = """
CREATE TABLE IF NOT EXISTS statistiche (
    data TEXT, linea TEXT, verso INTEGER, fermata TEXT, ora INTEGER,
    intervalli INTEGER,     -- intervalli tra passaggi reali consecutivi
    certi INTEGER,          -- di cui senza corse mancanti nei dati
    ravvicinati INTEGER,
    buchi INTEGER,
    somma_h REAL,           -- somme sugli intervalli certi (secondi)
    somma_h2 REAL,
    somma_hp REAL,          -- somma di h * intervallo programmato
    passaggi_prog INTEGER,  -- passaggi programmati (corse non soppresse)
    passaggi_oss INTEGER,   -- di cui osservati
    soppressi INTEGER,      -- passaggi di corse soppresse
    misurati INTEGER,       -- passaggi osservati direttamente (non stimati) per la puntualita'
    puntuali INTEGER,
    in_anticipo INTEGER,
    in_ritardo INTEGER,
    deviata INTEGER,        -- 1 se in quell'ora la linea (in quel verso) e' uscita dal percorso
    PRIMARY KEY (data, linea, verso, fermata, ora)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS fermate_linea (
    linea TEXT, verso INTEGER, fermata TEXT, ordine REAL, nome TEXT, codice TEXT,
    arrivi INTEGER,         -- corse programmate che terminano qui
    PRIMARY KEY (linea, verso, fermata)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS linee (
    linea TEXT PRIMARY KEY, nome TEXT, descrizione TEXT, ordine INTEGER,
    tipo INTEGER            -- GTFS route_type: 0 tram, 1 metropolitana, 3 autobus
);
"""


def analizza_giorno(db, testo_data):
    db.executescript(SCHEMA)
    if "tipo" not in {r[1] for r in db.execute("PRAGMA table_info(linee)")}:  # database delle prime versioni
        db.execute("ALTER TABLE linee ADD COLUMN tipo INTEGER")
    giorno = data_da_testo(testo_data)
    orario = versione_per_giorno(db, CARTELLA_ORARI, giorno)
    base = inizio_giorno_servizio(giorno)

    # Passaggi reali: uno per corsa e fermata (se due mezzi dichiarano la stessa corsa, il primo)
    reali = {}
    for linea, verso, corsa, seq, fermata, ts, ts_prog, stimato in db.execute(
            "SELECT linea, verso, corsa, seq, fermata, ts, ts_prog, stimato FROM passaggi WHERE data = ?", (testo_data,)):
        chiave = (corsa, seq)
        if chiave not in reali or ts < reali[chiave][5]:
            reali[chiave] = (linea, verso, corsa, seq, fermata, ts, ts_prog, stimato)
    if not reali:
        return 0
    linee_osservate = {r[0] for r in reali.values()}

    programmati = [p for p in orario.passaggi_programmati(giorno) if p[0] in linee_osservate]
    ultima_fermata = defaultdict(int)
    for linea, verso, corsa, seq, fermata, ts in programmati:
        ultima_fermata[corsa] = max(ultima_fermata[corsa], seq)
    soppresse = {r[0] for r in db.execute("SELECT corsa FROM corse_soppresse WHERE data_corsa = ?", (testo_data,))}

    # Raggruppo per (linea, verso, fermata)
    per_fermata = defaultdict(lambda: {"reali": [], "prog": [], "mancanti": [], "pun": []})
    celle = defaultdict(lambda: np.zeros(15))
    # indici in celle: 0 intervalli 1 certi 2 ravv 3 buchi 4 sh 5 sh2 6 shp 7 prog 8 oss 9 soppr 10 misurati 11 puntuali 12 anticipo 13 ritardo
    for linea, verso, corsa, seq, fermata, ts in programmati:
        if seq == ultima_fermata[corsa]:
            continue
        g = per_fermata[(linea, verso, fermata)]
        g["prog"].append(ts)
        ora = (ts - base) // 3600
        cella = celle[(linea, verso, fermata, ora)]
        if corsa in soppresse:
            cella[9] += 1
            continue
        cella[7] += 1
        if (corsa, seq) in reali:
            cella[8] += 1
        else:
            g["mancanti"].append(ts)

    for (corsa, seq), (linea, verso, _, _, fermata, ts, ts_prog, stimato) in reali.items():
        if seq == ultima_fermata.get(corsa):
            continue
        per_fermata[(linea, verso, fermata)]["reali"].append((ts, ts_prog))
        if not stimato:
            ritardo = ts - ts_prog
            cella = celle[(linea, verso, fermata, (ts_prog - base) // 3600)]
            cella[10] += 1
            if ritardo < -ANTICIPO_TOLLERATO:
                cella[12] += 1
            elif ritardo > RITARDO_TOLLERATO:
                cella[13] += 1
            else:
                cella[11] += 1

    for (linea, verso, fermata), g in per_fermata.items():
        prog = np.sort(np.array(g["prog"], float))
        mancanti = np.sort(np.array(g["mancanti"], float))
        reali_f = sorted(g["reali"])
        if len(reali_f) < 2 or len(prog) < 2:
            continue
        inizio_prog = prog[:-1]
        intervallo_prog = np.diff(prog)
        for (a_ts, a_prog), (b_ts, b_prog) in zip(reali_f, reali_f[1:]):
            h = b_ts - a_ts
            lo = np.searchsorted(inizio_prog, a_ts - FINESTRA_PROGRAMMA)
            hi = np.searchsorted(inizio_prog, a_ts + FINESTRA_PROGRAMMA, side="right")
            vicini = intervallo_prog[lo:hi]
            vicini = vicini[vicini > 0]
            if len(vicini):
                hp = float(np.median(vicini))
            else:
                k = int(np.clip(np.searchsorted(prog, a_ts) - 1, 0, len(intervallo_prog) - 1))
                hp = float(intervallo_prog[k])
            if h > INTERVALLO_MAX or hp > INTERVALLO_MAX or hp <= 0:
                continue
            da, a = min(a_ts, a_prog), max(b_ts, b_prog)
            certo = np.searchsorted(mancanti, da, side="right") == np.searchsorted(mancanti, a)
            cella = celle[(linea, verso, fermata, (a_ts - base) // 3600)]
            cella[0] += 1
            if h <= max(RAVVICINATO_MIN, RAVVICINATO_QUOTA * hp):
                cella[2] += 1
            if certo:
                cella[1] += 1
                cella[4] += h
                cella[5] += h * h
                cella[6] += h * hp
                if h >= max(BUCO_FATTORE * hp, hp + BUCO_MIN_IN_PIU):
                    cella[3] += 1

    # Ore con deviazioni dal percorso: dall'ora della prima lettura fuori percorso
    # fino a mezz'ora dopo l'ultima (gli intervalli a valle ne risentono ancora)
    deviate = set()
    for linea, verso, inizio, fine in db.execute(
            "SELECT linea, verso, inizio_ts, fine_ts FROM deviazioni WHERE data = ?", (testo_data,)):
        for ora in range((inizio - base) // 3600, (fine + DOPO_DEVIAZIONE - base) // 3600 + 1):
            deviate.add((linea, verso, ora))

    db.execute("DELETE FROM statistiche WHERE data = ?", (testo_data,))
    db.executemany(
        "INSERT INTO statistiche VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [(testo_data, linea, verso, fermata, int(ora), int(c[0]), int(c[1]), int(c[2]), int(c[3]),
          float(c[4]), float(c[5]), float(c[6]), int(c[7]), int(c[8]), int(c[9]),
          int(c[10]), int(c[11]), int(c[12]), int(c[13]), int((linea, verso, ora) in deviate))
         for (linea, verso, fermata, ora), c in celle.items()])
    _aggiorna_anagrafica(db, orario, programmati, ultima_fermata)
    db.commit()
    return len(celle)


def _aggiorna_anagrafica(db, orario, programmati, ultima_fermata):
    """Nomi delle linee, ordine delle fermate lungo ogni linea e verso, capolinea.

    L'ossatura di ogni linea e verso e' il percorso con piu' fermate: le sue
    fermate hanno ordine da 0 (partenza) a 1 (arrivo). Le fermate delle varianti
    che non ci sono vengono messe tra le fermate dell'ossatura che le precedono
    e le seguono nella loro corsa. Per ogni fermata si conta anche quante corse
    vi terminano: il capolinea mostrato e' quello dove ne terminano di piu'.
    """
    percorsi = defaultdict(lambda: defaultdict(int))   # (linea, verso) -> percorso -> numero di corse
    corse = defaultdict(list)
    for linea, verso, corsa, seq, fermata, ts in programmati:
        corse[(linea, verso, corsa)].append((seq, fermata))
    for (linea, verso, corsa), fermate in corse.items():
        percorsi[(linea, verso)][tuple(f for _, f in sorted(fermate))] += 1

    righe = []
    for (linea, verso), tipi in percorsi.items():
        ossatura = max(tipi, key=lambda p: (len(p), tipi[p]))
        ordine = {f: i / max(len(ossatura) - 1, 1) for i, f in enumerate(ossatura)}
        stime, arrivi = defaultdict(list), defaultdict(int)
        for percorso, n in tipi.items():
            arrivi[percorso[-1]] += n
            for i, f in enumerate(percorso):
                if f in ordine:
                    continue
                prima = next((ordine[g] for g in reversed(percorso[:i]) if g in ordine), 0.0)
                dopo = next((ordine[g] for g in percorso[i + 1:] if g in ordine), 1.0)
                stime[f].append((prima + dopo) / 2)
        for f, v in stime.items():
            ordine[f] = float(np.mean(v))
        for f, o in ordine.items():
            codice, nome, _, _ = orario.fermata(f)
            righe.append((linea, verso, f, o, nome, codice, arrivi.get(f, 0)))
    for linea, verso in percorsi:
        db.execute("DELETE FROM fermate_linea WHERE linea = ? AND verso = ?", (linea, verso))
    db.executemany("INSERT OR REPLACE INTO fermate_linea VALUES (?,?,?,?,?,?,?)", righe)
    db.executemany("INSERT OR REPLACE INTO linee VALUES (?,?,?,?,?)",
                   [(linea, nome, descr, ordine, tipo) for linea, (nome, descr, tipo, _, ordine) in orario.linee().items()])
