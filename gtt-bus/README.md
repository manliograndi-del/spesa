# Regolarità di tram e bus GTT

Raccoglie in continuazione la posizione di tutti i mezzi GTT di Torino (tram e autobus) e ne ricava,
per ogni linea, fermata e ora, se i mezzi passano **regolari** o **a grappoli**
(due o tre di fila e poi niente per mezz'ora), e se succede **sempre alla stessa ora**.

GTT pubblica solo la "fotografia" in tempo reale dei mezzi, non lo storico:
lo storico se lo costruisce questo programma, giorno dopo giorno. Più a lungo gira,
più i risultati sono affidabili (dopo 2-3 settimane si vede bene cosa si ripete).

## Cosa misura

Per ogni fermata mette in fila i passaggi reali e misura l'intervallo tra un mezzo
e il successivo, confrontandolo con l'intervallo programmato in quel momento:

| Misura | Significato |
|---|---|
| **Ravvicinati** | mezzi arrivati a meno di 1/4 dell'intervallo programmato dal precedente (o entro 1 minuto) |
| **Buchi** | intervalli lunghi almeno il doppio del programmato e almeno 5 minuti in più |
| **Attesa in più** | minuti in più che aspetta in media chi arriva in fermata in un momento qualsiasi, rispetto a un servizio regolare alla frequenza programmata. È zero se i mezzi sono in ritardo ma ben distanziati: misura proprio l'effetto "grappolo" |
| **Puntualità** | passaggi tra 1 minuto di anticipo e 5 minuti di ritardo (la misura giusta per le linee poco frequenti) |
| **Copertura** | quanta parte dei passaggi programmati compare nei dati |

**Deviazioni.** Se un mezzo, a corsa iniziata, resta per almeno 3 letture (40 secondi)
a più di 70 m dal percorso, la corsa è registrata come deviata (lavori, incidenti,
manifestazioni). Le ore in cui la linea è deviata, fino a mezz'ora dopo, sono escluse
dai numeri e segnate nelle griglie; si possono includere con una casella nel sito.
Il programma salva anche gli avvisi di GTT (deviazioni, lavori, fermate spostate) e li
mostra accanto ai giorni interessati. Le deviazioni lunghe che GTT inserisce
nell'orario ufficiale diventano il percorso normale e non vengono escluse.
Per i tram una "deviazione" è in pratica un bus sostitutivo che viaggia col codice
della corsa del tram: anche quelle ore vengono escluse.

**Dati mancanti.** Circa un mezzo su cinque nel feed non dichiara la corsa che sta
facendo: quasi sempre sono mezzi fuori servizio (rientro al deposito), ma se manca un
mezzo in servizio un intervallo sembrerebbe un buco. Per questo un intervallo con in
mezzo una corsa programmata mai vista nei dati è considerato *incerto* e non conta per
buchi e attese.

## Come funziona

| File | Cosa fa |
|---|---|
| `raccolta.py` | ogni 20 secondi scarica le posizioni dei mezzi; ogni minuto le corse soppresse; ogni 10 minuti gli avvisi; una volta al giorno l'orario programmato. Ogni notte alle 4:30 elabora il giorno appena finito |
| `passaggi.py` | proietta ogni posizione GPS sul percorso della linea e ricava l'ora di passaggio a ogni fermata; rileva le deviazioni |
| `analisi.py` | calcola le statistiche per linea, verso, fermata e ora |
| `elabora.py` | lancia passaggi + analisi a mano |
| `attaccati.py` | elenca i mezzi "attaccati" (stessa linea, a 3 minuti o meno per almeno 3 fermate): `python attaccati.py --minuti 3`; scrive anche `dati/attaccati.csv` |
| `sito.py` | sito locale per esplorare i risultati |
| `orario.py` | lettura dell'orario programmato GTT (GTFS) |
| `avvia_raccolta.bat`, `apri_sito.bat` | avvio con doppio clic su Windows |
| `unisci.py` | unisce i dati raccolti su un altro computer: `python unisci.py cartella\\dati` |
| `esporta_turno.py` | usato dalla raccolta su GitHub: impacchetta i dati di un turno |
| `scarica_dati.py`, `scarica_dati.bat` | scarica da GitHub i dati raccolti lì e li unisce a quelli del computer |

Tutto finisce nella cartella `dati/` (database SQLite `gtt.sqlite` e orari scaricati).

## Installazione e uso su Windows

1. Installare Python da <https://www.python.org/downloads/> (nella prima schermata
   dell'installazione spuntare **"Add python.exe to PATH"**).
2. Scaricare questa cartella `gtt-bus` sul computer.
3. **Doppio clic su `avvia_raccolta.bat`**: la prima volta installa da solo quello che
   serve, poi parte la raccolta. Lasciare aperta la finestra nera: ogni 20 secondi
   scrive quanti mezzi ha visto.
4. Quando si vogliono vedere i risultati: **doppio clic su `apri_sito.bat`** (anche
   mentre la raccolta continua nell'altra finestra). Si apre il browser su
   <http://localhost:8000>.

**Portatile:** la raccolta impedisce a Windows di andare in sospensione mentre gira,
ma **non** la chiusura del coperchio. Tenere il portatile attaccato alla corrente e il
coperchio aperto, oppure in Impostazioni → Sistema → Alimentazione → "Azione di chiusura
del coperchio" scegliere "Non fare nulla" quando è collegato alla corrente.
Se il computer si spegne o perde la rete, nei periodi di pausa mancano i dati; basta
rilanciare `avvia_raccolta.bat` e riprende da dove era.

**Avvio automatico (facoltativo):** premere Win+R, scrivere `shell:startup`, e nella
cartella che si apre mettere un collegamento a `avvia_raccolta.bat`: partirà a ogni
accensione.

## Raccolta automatica su GitHub (senza tenere acceso il computer)

Il file `.github/workflows/gtt-raccolta.yml` fa la stessa raccolta sui server di GitHub
(gratis per i repository pubblici): ogni turno dura poco meno di 6 ore, alla fine salva
i dati come file `posizioni_AAAAMMGG_HHMM.zip` nella release **gtt-dati** del repository
e il turno successivo parte da solo. Tra un turno e l'altro possono mancare alcuni minuti.

- **Portare i dati sul computer:** doppio clic su `scarica_dati.bat` (scarica solo i turni
  nuovi, li unisce a `dati/gtt.sqlite` ed elabora i giorni), poi `apri_sito.bat`.
- **Fermare la raccolta:** su GitHub, scheda *Actions* → *Raccolta dati GTT* → menu "…" →
  *Disable workflow*. Per farla ripartire: *Enable workflow* e poi *Run workflow*
  scegliendo il branch dove si trova il file.
- I file della release sono pubblici (i dati GTT sono open data, con l'attribuzione
  indicata sotto).

## Uso da riga di comando (Windows, Mac, Linux)

```
python -m pip install -r requirements.txt
python raccolta.py        # raccolta, da lasciare sempre in funzione
python sito.py            # sito con i risultati su http://localhost:8000
```

Su un Raspberry Pi / Linux si può far partire la raccolta da sola con un servizio
systemd, ad esempio `/etc/systemd/system/gtt-raccolta.service`:
```
[Unit]
Description=Raccolta posizioni GTT
After=network-online.target

[Service]
WorkingDirectory=/home/pi/gtt-bus
ExecStart=/usr/bin/python3 raccolta.py
Restart=always
User=pi

[Install]
WantedBy=multi-user.target
```
poi `sudo systemctl enable --now gtt-raccolta`. Su Mac: `caffeinate -i python3 raccolta.py`.

## Spazio su disco

- Posizioni grezze: circa 150 MB al giorno (stima con tutti i mezzi in servizio). Dopo
  l'elaborazione notturna servono solo per rifare i calcoli: vengono cancellate dopo
  14 giorni (`python raccolta.py --giorni-posizioni 30` per tenerle di più).
- Passaggi in fermata e statistiche: restano per sempre, circa 1 GB al mese (stima).
- Orari GTT: ~13 MB per ogni nuova versione.

## Fonte dei dati e licenza

Dati: **GTT S.p.A. – Gruppo Torinese Trasporti**, <https://www.gtt.to.it>.
La [licenza GTT](https://www.gtt.to.it/gtt_gtfs_license.html) ne consente l'uso
**solo per scopi non commerciali**, citando la fonte. Elaborazione indipendente,
non ufficiale: i dati possono contenere errori o lacune.
