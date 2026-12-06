import json
from datetime import datetime
from pathlib import Path


# ============================================================
# Configuratie
# ============================================================

INBRENGEN_PATH = Path(
    "data/inbrengen_definitief.json"
)

VERSLAGEN_PATH = Path(
    "data/verslagen_met_zaken.json"
)

MATCHES_PATH = Path(
    "data/matches.json"
)

OPENSTAAND_PATH = Path(
    "data/openstaande_inbrengen.json"
)


# ============================================================
# Datumfuncties
# ============================================================

def parse_datum(waarde):
    """
    Zet een ISO-datum uit het Open Data Portaal om naar een
    timezone-aware datetime.

    Voorbeeld:
        2026-11-25T00:00:00+01:00
    """

    if not waarde:
        return None

    try:
        return datetime.fromisoformat(
            str(waarde).replace(
                "Z",
                "+00:00",
            )
        )

    except ValueError as exc:
        raise ValueError(
            f"Ongeldige datumwaarde: {waarde}"
        ) from exc


def verslag_is_niet_eerder(
    inbreng,
    verslag,
):
    """
    Een verslag kan alleen antwoord zijn als het op of na de
    documentdatum van de inbreng is gedateerd.

    Een verslag op dezelfde kalenderdag wordt toegestaan.
    """

    inbreng_datum = parse_datum(
        inbreng.get("datum")
    )

    verslag_datum = parse_datum(
        verslag.get("datum")
    )

    if (
        inbreng_datum is None
        or verslag_datum is None
    ):
        return False

    return (
        verslag_datum.date()
        >= inbreng_datum.date()
    )


# ============================================================
# Zaken indexeren
# ============================================================

def maak_zaakindex(item):
    """
    Maakt een index van geagendeerde zaken op Zaak.Id.
    """

    index = {}

    for zaak in item.get(
        "geagendeerde_zaken",
        [],
    ):
        zaak_id = zaak.get(
            "zaak_id"
        )

        if zaak_id:
            index[zaak_id] = zaak

    return index


def get_zaak_ids(item):
    """
    Geeft de unieke Zaak.Id's van een inbreng of verslag.
    """

    return set(
        maak_zaakindex(item).keys()
    )


# ============================================================
# Exacte overlap bepalen
# ============================================================

def bepaal_overlap(
    inbreng,
    verslag,
):
    """
    Bepaalt de gemeenschappelijke Zaak.Id's.

    Eén gemeenschappelijke zaak is voldoende voor een exacte
    beantwoording.
    """

    inbreng_index = maak_zaakindex(
        inbreng
    )

    verslag_index = maak_zaakindex(
        verslag
    )

    gemeenschappelijk = sorted(
        set(inbreng_index)
        & set(verslag_index)
    )

    matches = []

    for zaak_id in gemeenschappelijk:
        inbreng_zaak = inbreng_index[
            zaak_id
        ]

        verslag_zaak = verslag_index[
            zaak_id
        ]

        kamerstuknummers = list(
            dict.fromkeys(
                inbreng_zaak.get(
                    "kamerstuknummers",
                    [],
                )
                + verslag_zaak.get(
                    "kamerstuknummers",
                    [],
                )
            )
        )

        matches.append(
            {
                "zaak_id": zaak_id,
                "zaaknummer": (
                    inbreng_zaak.get(
                        "zaaknummer"
                    )
                    or verslag_zaak.get(
                        "zaaknummer"
                    )
                ),
                "soort": (
                    inbreng_zaak.get(
                        "soort"
                    )
                    or verslag_zaak.get(
                        "soort"
                    )
                ),
                "onderwerp": (
                    inbreng_zaak.get(
                        "onderwerp"
                    )
                    or verslag_zaak.get(
                        "onderwerp"
                    )
                ),
                "kamerstuknummers": (
                    kamerstuknummers
                ),
            }
        )

    return matches


# ============================================================
# Exact antwoord opbouwen
# ============================================================

def maak_exact_antwoord(
    verslag,
    matchende_zaken,
):
    """
    Maakt een compacte en controleerbare beschrijving van één
    exact passend antwoordverslag.
    """

    return {
        "verslag_document_id": verslag.get(
            "document_id"
        ),
        "verslag_documentnummer": verslag.get(
            "documentnummer"
        ),
        "verslag_datum": verslag.get(
            "datum"
        ),
        "verslag_titel": verslag.get(
            "titel"
        ),
        "verslag_onderwerp": verslag.get(
            "onderwerp"
        ),
        "matchende_zaken": matchende_zaken,
        "matchende_zaak_ids": [
            zaak["zaak_id"]
            for zaak in matchende_zaken
        ],
        "matchende_zaaknummers": list(
            dict.fromkeys(
                zaak["zaaknummer"]
                for zaak in matchende_zaken
                if zaak.get("zaaknummer")
            )
        ),
        "matchende_kamerstuknummers": list(
            dict.fromkeys(
                kamerstuknummer
                for zaak in matchende_zaken
                for kamerstuknummer in zaak.get(
                    "kamerstuknummers",
                    [],
                )
            )
        ),
    }


# ============================================================
# Status zonder exacte match
# ============================================================

def bepaal_open_status(
    inbreng,
    latere_verslagen,
):
    """
    Bepaalt waarom nog geen exact antwoord is vastgesteld.
    """

    inbreng_zaak_ids = get_zaak_ids(
        inbreng
    )

    if not inbreng_zaak_ids:
        return (
            "geen_inbrengzaken_beschikbaar"
        )

    verslagen_met_zaken = [
        verslag
        for verslag in latere_verslagen
        if get_zaak_ids(verslag)
    ]

    if not verslagen_met_zaken:
        return (
            "geen_latere_verslagzaken_beschikbaar"
        )

    return "nog_geen_exact_antwoord"


# ============================================================
# Eén inbreng matchen
# ============================================================

def match_inbreng(
    inbreng,
    verslagen,
):
    """
    Zoekt alle exacte antwoordverslagen voor één inbreng.

    Alleen verslagen op of na de inbrengdatum worden bekeken.
    """

    latere_verslagen = [
        verslag
        for verslag in verslagen
        if verslag_is_niet_eerder(
            inbreng=inbreng,
            verslag=verslag,
        )
    ]

    exacte_antwoorden = []

    for verslag in latere_verslagen:
        matchende_zaken = bepaal_overlap(
            inbreng=inbreng,
            verslag=verslag,
        )

        if not matchende_zaken:
            continue

        exacte_antwoorden.append(
            maak_exact_antwoord(
                verslag=verslag,
                matchende_zaken=(
                    matchende_zaken
                ),
            )
        )

    # Vroegste antwoord eerst. Documentnummer is een stabiele
    # tweede sorteersleutel bij gelijke documentdatum.
    exacte_antwoorden.sort(
        key=lambda item: (
            parse_datum(
                item.get(
                    "verslag_datum"
                )
            ),
            item.get(
                "verslag_documentnummer"
            )
            or "",
        )
    )

    if exacte_antwoorden:
        status = "beantwoord_exact"

        primair_antwoord = (
            exacte_antwoorden[0]
        )

    else:
        status = bepaal_open_status(
            inbreng=inbreng,
            latere_verslagen=(
                latere_verslagen
            ),
        )

        primair_antwoord = None

    return {
        "inbreng_document_id": inbreng.get(
            "document_id"
        ),
        "inbreng_documentnummer": inbreng.get(
            "documentnummer"
        ),
        "inbreng_datum": inbreng.get(
            "datum"
        ),
        "inbreng_titel": inbreng.get(
            "titel"
        ),
        "inbreng_onderwerp": inbreng.get(
            "onderwerp"
        ),
        "voortouwcommissies": inbreng.get(
            "voortouwcommissies",
            [],
        ),
        "inbreng_zaken": inbreng.get(
            "geagendeerde_zaken",
            [],
        ),
        "status": status,
        "primair_exact_antwoord": (
            primair_antwoord
        ),
        "exacte_antwoorden": (
            exacte_antwoorden
        ),
        "aantal_exacte_antwoorden": len(
            exacte_antwoorden
        ),
    }


# ============================================================
# Openstaande uitvoer maken
# ============================================================

def maak_openstaand_record(match):
    """
    Maakt een compacte uitvoer voor de volgende fase.

    Deze records zijn nog niet allemaal definitief
    onbeantwoord. Een deel kan later via AI worden gekoppeld.
    """

    return {
        "inbreng_document_id": match.get(
            "inbreng_document_id"
        ),
        "inbreng_documentnummer": match.get(
            "inbreng_documentnummer"
        ),
        "inbreng_datum": match.get(
            "inbreng_datum"
        ),
        "inbreng_titel": match.get(
            "inbreng_titel"
        ),
        "inbreng_onderwerp": match.get(
            "inbreng_onderwerp"
        ),
        "voortouwcommissies": match.get(
            "voortouwcommissies",
            [],
        ),
        "inbreng_zaken": match.get(
            "inbreng_zaken",
            [],
        ),
        "status": match.get(
            "status"
        ),
    }


# ============================================================
# Diagnostiek
# ============================================================

def print_diagnostiek(match):
    """
    Toont de deterministische uitkomst per inbreng.
    """

    print()
    print("=" * 80)

    print(
        f"Inbreng-ID : "
        f"{match.get('inbreng_document_id')}"
    )

    print(
        f"Datum      : "
        f"{match.get('inbreng_datum')}"
    )

    print(
        f"Onderwerp  : "
        f"{match.get('inbreng_onderwerp')}"
    )

    commissies = match.get(
        "voortouwcommissies",
        [],
    )

    if commissies:
        print(
            "Voortouw   : "
            + ", ".join(
                (
                    f"{commissie.get('afkorting')} - "
                    f"{commissie.get('naam')}"
                )
                for commissie in commissies
            )
        )

    else:
        print(
            "Voortouw   : NIET GEVONDEN"
        )

    print(
        f"Status     : "
        f"{match.get('status')}"
    )

    antwoorden = match.get(
        "exacte_antwoorden",
        [],
    )

    if antwoorden:
        print()
        print("Exacte antwoordverslagen:")

        for antwoord in antwoorden:
            print()

            print(
                f"  Documentnr. : "
                f"{antwoord.get('verslag_documentnummer')}"
            )

            print(
                f"  Datum       : "
                f"{antwoord.get('verslag_datum')}"
            )

            print(
                f"  Onderwerp   : "
                f"{antwoord.get('verslag_onderwerp')}"
            )

            print(
                "  Zaaknummers : "
                + (
                    ", ".join(
                        antwoord.get(
                            "matchende_zaaknummers",
                            [],
                        )
                    )
                    or "NIETS"
                )
            )

            print(
                "  Kamerstukken: "
                + (
                    ", ".join(
                        antwoord.get(
                            "matchende_kamerstuknummers",
                            [],
                        )
                    )
                    or "NIETS"
                )
            )


# ============================================================
# Samenvatting
# ============================================================

def maak_samenvatting(matches):
    """
    Telt de statussen.
    """

    statussen = {}

    for match in matches:
        status = match.get(
            "status",
            "onbekend",
        )

        statussen[status] = (
            statussen.get(status, 0)
            + 1
        )

    return statussen


# ============================================================
# Main
# ============================================================

def main():
    if not INBRENGEN_PATH.exists():
        raise FileNotFoundError(
            f"Inputbestand ontbreekt: "
            f"{INBRENGEN_PATH}."
        )

    if not VERSLAGEN_PATH.exists():
        raise FileNotFoundError(
            f"Inputbestand ontbreekt: "
            f"{VERSLAGEN_PATH}."
        )

    with INBRENGEN_PATH.open(
        "r",
        encoding="utf-8",
    ) as bestand:
        inbrengen = json.load(
            bestand
        )

    with VERSLAGEN_PATH.open(
        "r",
        encoding="utf-8",
    ) as bestand:
        verslagen = json.load(
            bestand
        )

    print(
        f"Inbrengen: {len(inbrengen)}"
    )

    print(
        f"Verslagen: {len(verslagen)}"
    )

    matches = []

    for index, inbreng in enumerate(
        inbrengen,
        start=1,
    ):
        print()
        print(
            f"[{index}/{len(inbrengen)}] "
            "Inbreng matchen..."
        )

        match = match_inbreng(
            inbreng=inbreng,
            verslagen=verslagen,
        )

        matches.append(match)

        print_diagnostiek(match)

    openstaand = [
        maak_openstaand_record(match)
        for match in matches
        if match.get("status")
        != "beantwoord_exact"
    ]

    MATCHES_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with MATCHES_PATH.open(
        "w",
        encoding="utf-8",
    ) as bestand:
        json.dump(
            matches,
            bestand,
            ensure_ascii=False,
            indent=2,
        )

    with OPENSTAAND_PATH.open(
        "w",
        encoding="utf-8",
    ) as bestand:
        json.dump(
            openstaand,
            bestand,
            ensure_ascii=False,
            indent=2,
        )

    samenvatting = maak_samenvatting(
        matches
    )

    print()
    print("=" * 80)
    print("SAMENVATTING")
    print("=" * 80)

    print(
        f"inbrengen: {len(matches)}"
    )

    for status, aantal in sorted(
        samenvatting.items()
    ):
        print(
            f"{status}: {aantal}"
        )

    print(
        f"open_voor_vervolganalyse: "
        f"{len(openstaand)}"
    )

    print()
    print(
        f"Matches opgeslagen in "
        f"{MATCHES_PATH}"
    )

    print(
        f"Openstaande inbrengen opgeslagen in "
        f"{OPENSTAAND_PATH}"
    )


if __name__ == "__main__":
    main()
