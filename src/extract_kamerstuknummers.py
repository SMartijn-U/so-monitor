import json
import re
from pathlib import Path


# ============================================================
# Configuratie
# ============================================================

INPUT_PATH = Path("data/inbrengen.json")
OUTPUT_PATH = Path("data/inbrengen_met_tekstnummers.json")


# ============================================================
# Reguliere expressies
# ============================================================

# Variant 1:
#
# Kamerstuk 32011-140
# Kamerstuk 25424-820
# Kamerstuk 21501-04-308
# Kamerstuk 37020-VII-7
#
# Opbouw:
#   dossiernummer
#   optionele toevoeging
#   volgnummer
#
PATROON_MET_STREEPJES = re.compile(
    r"""
    \bKamerstuk
    \s+
    (?P<dossier>\d{4,6})
    -
    (?:
        (?P<toevoeging>[A-Za-z0-9]+)
        -
    )?
    (?P<volgnummer>\d+)
    \b
    """,
    re.IGNORECASE | re.VERBOSE,
)


# Variant 2:
#
# Kamerstuk 29398, nr. 1255
# Kamerstuk 29398 nr. 1255
# Kamerstuk 29398, nummer 1255
#
PATROON_MET_NR = re.compile(
    r"""
    \bKamerstuk
    \s+
    (?P<dossier>\d{4,6})
    \s*,?\s*
    (?:
        nr\.?
        |
        nummer
    )
    \s*
    (?P<volgnummer>\d+)
    \b
    """,
    re.IGNORECASE | re.VERBOSE,
)


# ============================================================
# Normalisatie
# ============================================================

def normaliseer_deel(waarde):
    """
    Normaliseert één onderdeel van een Kamerstuknummer.

    Numerieke delen worden zonder voorloopnullen opgeslagen,
    behalve toevoegingen zoals '04': die moeten juist behouden
    blijven omdat 21501-04 een bestaand samengesteld dossier is.
    """

    if waarde is None:
        return None

    return str(waarde).strip()


def maak_kamerstuknummer(
    dossier,
    volgnummer,
    toevoeging=None,
):
    """
    Bouwt een gestandaardiseerd Kamerstuknummer op.

    Voorbeelden:
        32011 + 140
        -> 32011-140

        21501 + 04 + 308
        -> 21501-04-308

        37020 + VII + 7
        -> 37020-VII-7
    """

    dossier = normaliseer_deel(dossier)
    toevoeging = normaliseer_deel(toevoeging)
    volgnummer = normaliseer_deel(volgnummer)

    if not dossier or not volgnummer:
        return None

    delen = [dossier]

    if toevoeging:
        # Romeinse/alfabetische toevoegingen consequent
        # in hoofdletters opslaan.
        if not toevoeging.isdigit():
            toevoeging = toevoeging.upper()

        delen.append(toevoeging)

    delen.append(volgnummer)

    return "-".join(delen)


# ============================================================
# Kamerstuknummers uit tekst halen
# ============================================================

def extract_kamerstuknummers(tekst):
    """
    Zoekt expliciete Kamerstukverwijzingen in tekst.

    Alleen nummers die daadwerkelijk in een constructie met
    het woord 'Kamerstuk' staan, worden in deze fase meegenomen.

    Dit voorkomt dat willekeurige nummers, jaartallen of andere
    parlementaire nummers automatisch als Kamerstuk worden gezien.
    """

    if not tekst:
        return []

    resultaten = []

    # --------------------------------------------------------
    # Vorm: Kamerstuk 32011-140
    #       Kamerstuk 21501-04-308
    #       Kamerstuk 37020-VII-7
    # --------------------------------------------------------

    for match in PATROON_MET_STREEPJES.finditer(tekst):
        nummer = maak_kamerstuknummer(
            dossier=match.group("dossier"),
            toevoeging=match.group("toevoeging"),
            volgnummer=match.group("volgnummer"),
        )

        if nummer:
            resultaten.append(
                {
                    "kamerstuknummer": nummer,
                    "originele_tekst": match.group(0),
                }
            )

    # --------------------------------------------------------
    # Vorm: Kamerstuk 29398, nr. 1255
    # --------------------------------------------------------

    for match in PATROON_MET_NR.finditer(tekst):
        nummer = maak_kamerstuknummer(
            dossier=match.group("dossier"),
            volgnummer=match.group("volgnummer"),
        )

        if nummer:
            resultaten.append(
                {
                    "kamerstuknummer": nummer,
                    "originele_tekst": match.group(0),
                }
            )

    # --------------------------------------------------------
    # Dubbele hits verwijderen
    # --------------------------------------------------------

    uniek = []
    gezien = set()

    for resultaat in resultaten:
        nummer = resultaat["kamerstuknummer"]

        if nummer in gezien:
            continue

        gezien.add(nummer)
        uniek.append(resultaat)

    return uniek


# ============================================================
# Eén inbreng verwerken
# ============================================================

def verwerk_inbreng(inbreng):
    """
    Zoekt onafhankelijk in Onderwerp en Titel naar expliciete
    Kamerstukverwijzingen.

    De tekstvelden van de bovenliggende zaak worden hier bewust
    NIET onderzocht.
    """

    nummers_via_onderwerp = extract_kamerstuknummers(
        inbreng.get("onderwerp")
    )

    nummers_via_titel = extract_kamerstuknummers(
        inbreng.get("titel")
    )

    # Gecombineerde lijst met behoud van herkomst.
    gecombineerd = {}

    for resultaat in nummers_via_onderwerp:
        nummer = resultaat["kamerstuknummer"]

        if nummer not in gecombineerd:
            gecombineerd[nummer] = {
                "kamerstuknummer": nummer,
                "gevonden_via": [],
                "originele_teksten": [],
            }

        gecombineerd[nummer]["gevonden_via"].append(
            "onderwerp"
        )

        gecombineerd[nummer]["originele_teksten"].append(
            resultaat["originele_tekst"]
        )

    for resultaat in nummers_via_titel:
        nummer = resultaat["kamerstuknummer"]

        if nummer not in gecombineerd:
            gecombineerd[nummer] = {
                "kamerstuknummer": nummer,
                "gevonden_via": [],
                "originele_teksten": [],
            }

        gecombineerd[nummer]["gevonden_via"].append(
            "titel"
        )

        gecombineerd[nummer]["originele_teksten"].append(
            resultaat["originele_tekst"]
        )

    # Eventuele dubbele bronvermeldingen verwijderen.
    for resultaat in gecombineerd.values():
        resultaat["gevonden_via"] = list(
            dict.fromkeys(
                resultaat["gevonden_via"]
            )
        )

        resultaat["originele_teksten"] = list(
            dict.fromkeys(
                resultaat["originele_teksten"]
            )
        )

    inbreng["kamerstuknummers_tekst"] = list(
        gecombineerd.values()
    )

    return inbreng


# ============================================================
# Vergelijking met gestructureerde zaakroute
# ============================================================

def get_zaak_kamerstuknummers(inbreng):
    """
    Verzamelt de Kamerstuknummers die in stap 1b via de
    gestructureerde Zaak -> Kamerstukdossier-route zijn gevonden.
    """

    nummers = []

    for zaak in inbreng.get("zaken", []):
        for nummer in zaak.get(
            "kamerstuknummers",
            [],
        ):
            if nummer:
                nummers.append(nummer)

    return list(dict.fromkeys(nummers))


def get_tekst_kamerstuknummers(inbreng):
    """
    Geeft alleen de genormaliseerde nummers uit de tekstextractie.
    """

    return [
        item["kamerstuknummer"]
        for item in inbreng.get(
            "kamerstuknummers_tekst",
            [],
        )
    ]


# ============================================================
# Diagnostische uitvoer
# ============================================================

def print_diagnostiek(inbreng):
    """
    Laat per inbreng zien wat via de gestructureerde zaakroute
    en wat via de tekst is gevonden.
    """

    print()
    print("=" * 80)

    print(
        f"Document-ID : {inbreng.get('document_id')}"
    )

    print(
        f"Datum       : {inbreng.get('datum')}"
    )

    print(
        f"Onderwerp   : {inbreng.get('onderwerp')}"
    )

    print(
        f"Titel       : {inbreng.get('titel')}"
    )

    zaaknummers = get_zaak_kamerstuknummers(
        inbreng
    )

    tekstnummers = get_tekst_kamerstuknummers(
        inbreng
    )

    print()
    print(
        "Via zaak    : "
        + (
            ", ".join(zaaknummers)
            if zaaknummers
            else "NIETS"
        )
    )

    print(
        "Via tekst   : "
        + (
            ", ".join(tekstnummers)
            if tekstnummers
            else "NIETS"
        )
    )

    overlap = sorted(
        set(zaaknummers)
        & set(tekstnummers)
    )

    alleen_zaak = sorted(
        set(zaaknummers)
        - set(tekstnummers)
    )

    alleen_tekst = sorted(
        set(tekstnummers)
        - set(zaaknummers)
    )

    print(
        "Overlap     : "
        + (
            ", ".join(overlap)
            if overlap
            else "GEEN"
        )
    )

    if alleen_zaak:
        print(
            "Alleen zaak : "
            + ", ".join(alleen_zaak)
        )

    if alleen_tekst:
        print(
            "Alleen tekst: "
            + ", ".join(alleen_tekst)
        )

    details = inbreng.get(
        "kamerstuknummers_tekst",
        [],
    )

    if details:
        print()
        print("Tekstdetails:")

        for detail in details:
            print(
                f"  {detail['kamerstuknummer']}"
            )

            print(
                "    gevonden via : "
                + ", ".join(
                    detail["gevonden_via"]
                )
            )

            print(
                "    origineel     : "
                + " | ".join(
                    detail["originele_teksten"]
                )
            )


# ============================================================
# Main
# ============================================================

def main():
    print(
        f"Inlezen van {INPUT_PATH}..."
    )

    if not INPUT_PATH.exists():
        raise FileNotFoundError(
            f"Inputbestand ontbreekt: {INPUT_PATH}. "
            "Voer eerst src/get_inbrengen.py uit."
        )

    with INPUT_PATH.open(
        "r",
        encoding="utf-8",
    ) as bestand:
        inbrengen = json.load(bestand)

    print(
        f"Gevonden: {len(inbrengen)} inbrengen"
    )

    resultaten = []

    for index, inbreng in enumerate(
        inbrengen,
        start=1,
    ):
        print()
        print(
            f"[{index}/{len(inbrengen)}] "
            "Kamerstuknummers analyseren..."
        )

        verwerkt = verwerk_inbreng(
            inbreng
        )

        resultaten.append(verwerkt)

        print_diagnostiek(verwerkt)

    OUTPUT_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with OUTPUT_PATH.open(
        "w",
        encoding="utf-8",
    ) as bestand:
        json.dump(
            resultaten,
            bestand,
            ensure_ascii=False,
            indent=2,
        )

    print()
    print("=" * 80)

    print(
        f"Klaar. Resultaat opgeslagen in "
        f"{OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
