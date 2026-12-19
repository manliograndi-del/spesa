"""Controllo di sicurezza per l'aggiornamento automatico dell'elenco delle radio.

Lo usa l'automatismo .github/workflows/radio-elenco.yml, intorno a radio/aggiorna.py:

  python radio/controlla_elenco.py prima FILE   segna quante radio ci sono adesso
  python radio/controlla_elenco.py dopo  FILE   controlla l'elenco appena scaricato

Se l'elenco nuovo non è sano (file rotto, righe malformate, troppe radio sparite)
esce con errore: l'automatismo si ferma lì e sul sito resta l'elenco di prima.
Non modifica mai i file dell'elenco: li legge soltanto.
"""
import json, os, sys

QUI = os.path.dirname(os.path.abspath(__file__))
FILE = ("stazioni.json", "altre.json")
CAMPI = ["nome", "lat", "lng", "url", "paese", "generi", "hls", "uuid", "sito", "icona", "ascolti"]
MINIMO = 3000          # sotto questo numero di radio un file è di sicuro sbagliato
CALO_MASSIMO = 0.20    # se spariscono più del 20% delle radio in una volta, meglio non fidarsi
RIGHE_STORTE = 0.01    # tolleranza per righe strane arrivate dall'archivio (1%)


def leggi(nome):
    with open(os.path.join(QUI, nome), encoding="utf-8") as f:
        return json.load(f)


def conta():
    return {nome: len(leggi(nome)["radio"]) for nome in FILE}


def uuid_di(nome):
    return {r[7] for r in leggi(nome)["radio"] if len(r) > 7 and r[7]}


def riga_sana(r, con_posizione):
    if not isinstance(r, list) or len(r) != len(CAMPI):
        return False
    nome, lat, lng, url, uuid = r[0], r[1], r[2], r[3], r[7]
    if not isinstance(nome, str) or not nome.strip():
        return False
    if not isinstance(url, str) or not url.startswith("https://"):
        return False
    if not isinstance(uuid, str) or not uuid:
        return False
    if con_posizione:
        if not isinstance(lat, (int, float)) or not isinstance(lng, (int, float)):
            return False
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            return False
    return True


def prima(segno):
    stato = {"conta": conta(), "uuid": sorted(uuid_di(FILE[0]) | uuid_di(FILE[1]))}
    with open(segno, "w", encoding="utf-8") as f:
        json.dump(stato, f)
    print("Prima dell'aggiornamento:", stato["conta"])


def dopo(segno):
    with open(segno, encoding="utf-8") as f:
        vecchio = json.load(f)
    errori = []
    nuovi_uuid = set()
    for nome in FILE:
        try:
            d = leggi(nome)
        except Exception as e:
            errori.append(f"{nome}: non si legge ({e})")
            continue
        if not isinstance(d, dict) or d.get("campi") != CAMPI or not isinstance(d.get("radio"), list):
            errori.append(f"{nome}: la forma del file è cambiata")
            continue
        righe = d["radio"]
        n, n_prima = len(righe), vecchio["conta"].get(nome, 0)
        storte = sum(1 for r in righe if not riga_sana(r, nome == "stazioni.json"))
        print(f"{nome}: {n_prima} radio prima, {n} adesso, {storte} righe strane")
        if n < MINIMO:
            errori.append(f"{nome}: solo {n} radio, troppo poche")
        if n_prima and n < n_prima * (1 - CALO_MASSIMO):
            errori.append(f"{nome}: da {n_prima} a {n} radio, calo troppo forte")
        if n and storte > n * RIGHE_STORTE:
            errori.append(f"{nome}: {storte} righe strane su {n}")
        nuovi_uuid |= {r[7] for r in righe if isinstance(r, list) and len(r) > 7 and r[7]}
    vecchi_uuid = set(vecchio.get("uuid", []))
    print(f"Radio entrate: {len(nuovi_uuid - vecchi_uuid)}, radio uscite: {len(vecchi_uuid - nuovi_uuid)}")
    if errori:
        print("ELENCO NON SANO, non lo salvo:")
        for e in errori:
            print("  -", e)
        sys.exit(1)
    print("Elenco sano.")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("prima", "dopo"):
        sys.exit(__doc__)
    (prima if sys.argv[1] == "prima" else dopo)(sys.argv[2])
