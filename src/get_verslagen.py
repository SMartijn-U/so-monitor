import json
from datetime import date, datetime
from pathlib import Path

import requests


# ============================================================
# Configuratie
# ============================================================

ODATA_BASE_URL = (
    "https://gegevensmagazijn.tweedekamer.nl/OData/v4/2.0"
)

DOCUMENTSOORT = (
    "Verslag van een schriftelijk overleg"
)

INBRENGEN_PATH = Path(
    "data/inbrengen.json"
)

OUTPUT_PATH = Path(
    "data/verslagen.json"
)

TIMEOUT = 30


# ============================================================
# Algemene OData-helper
# ============================================================

def odata_get(
    endpoint,
    params=None,
):
    """
    Voert één GET-request uit op de OData API.
    """

    url = f"{ODATA_BASE_URL}/{endpoint}"

    response = requests.get(
        url,
        params=params,
        timeout=TIMEOUT,
    )

    try:
        response.raise_for_status()

    except requests.HTTPError as exc:
        raise requests.HTTPError(
            "OData-request mislukt. "
            f"URL: {response.url}. "
            f"Status: {response.status_code}. "
            f"Response: {response.text[:2000]}"
        ) from exc

    return response.json()


def odata_get_all(
    endpoint,
    params=None,
):
    """
    Haalt ALLE pagina's van een OData-collectie op.

    @odata.nextLink wordt gevolgd totdat geen volgende
    pagina meer bestaat.
    """

    volgende_url = (
        f"{ODATA_BASE_URL}/{endpoint}"
    )

    volgende_params = params

    resultaten = []

    pagina_nummer = 0

    while volgende_url:
        pagina_nummer += 1

        print(
            f"OData-pagina {pagina_nummer} ophalen..."
        )

        response = requests.get(
            volgende_url,
            params=volgende_params,
            timeout=TIMEOUT,
        )

        try:
            response.raise_for_status()

        except requests.HTTPError as exc:
            raise requests.HTTPError(
                "OData-request mislukt. "
                f"URL: {response.url}. "
                f"Status: {response.status_code}. "
                f"Response: {response.text[:2000]}"
            ) from exc

        data = response.json()

        pagina_resultaten = data.get(
            "value",
            [],
        )

        resultaten.extend(
            pagina_resultaten
        )

        print(
            f"  Deze pagina: "
            f"{len(pagina_resultaten)} records"
        )

        print(
            f"  Totaal tot nu toe: "
            f"{len(resultaten)} records"
        )

        volgende_url = data.get(
            "@odata.nextLink"
        )

        # Een nextLink bevat zelf de queryparameters.
        volgende_params = None

    print(
        f"OData-paginering voltooid: "
        f"{pagina_nummer} pagina('s), "
        f"{len(resultaten)} records."
    )

    return resultaten


# ============================================================
# Datums
# ============================================================

def parse_datum(
    waarde,
):
    """
    Zet een OData-datum om naar een Python date.

    Ondersteunt onder meer:
        2026-11-30
        2026-11-30T00:00:00+01:00
        2026-11-30T00:00:00Z
    """

    if not waarde:
        return None

    tekst = str(
        waarde
    ).strip()

    try:
        return datetime.fromisoformat(
            tekst.replace(
                "Z",
                "+00:00",
            )
        ).date()

    except ValueError:
        pass

    try:
        return datetime.strptime(
            tekst,
            "%Y-%m-%d",
        ).date()

    except ValueError:
        return None


# ============================================================
# Oudste relevante inbreng bepalen
# ============================================================

def get_oudste_inbrengdatum():
    """
    Leest data/inbrengen.json en bepaalt de oudste geldige
    documentdatum.

    Hierdoor hoeft get_verslagen.py geen eigen 365-dagenregel
    te dupliceren. De verslagperiode sluit automatisch aan op
    de inbrengen die in deze workflowrun zijn opgehaald.
    """

    if not INBRENGEN_PATH.exists():
        raise FileNotFoundError(
            f"Inputbestand ontbreekt: "
            f"{INBRENGEN_PATH}. "
            "Voer eerst src/get_inbrengen.py uit."
        )

    with INBRENGEN_PATH.open(
        "r",
        encoding="utf-8",
    ) as bestand:
        inbrengen = json.load(
            bestand
        )

    if not isinstance(
        inbrengen,
        list,
    ):
        raise TypeError(
            f"{INBRENGEN_PATH} moet op hoofdniveau "
            "een JSON-lijst bevatten."
        )

    if not inbrengen:
        raise ValueError(
            f"{INBRENGEN_PATH} bevat geen inbrengen."
        )

    datums = []

    ontbrekende_datums = 0

    for inbreng in inbrengen:
        if not isinstance(
            inbreng,
            dict,
        ):
            continue

        datum = parse_datum(
            inbreng.get(
                "datum"
            )
        )

        if datum is None:
            ontbrekende_datums += 1
            continue

        datums.append(
            datum
        )

    if not datums:
        raise ValueError(
            "Geen geldige documentdatums gevonden in "
            f"{INBRENGEN_PATH}."
        )

    oudste_datum = min(
        datums
    )

    nieuwste_datum = max(
        datums
    )

    print(
        f"Inbrengen ingelezen: "
        f"{len(inbrengen)}"
    )

    print(
        f"Oudste inbrengdatum: "
        f"{oudste_datum.isoformat()}"
    )

    print(
        f"Nieuwste inbrengdatum: "
        f"{nieuwste_datum.isoformat()}"
    )

    if ontbrekende_datums:
        print(
            "WAARSCHUWING: "
            f"{ontbrekende_datums} inbreng(en) "
            "hebben geen geldige datum."
        )

    return oudste_datum


# ============================================================
# Verslagen ophalen
# ============================================================

def get_verslagen(
    startdatum,
):
    """
    Haalt alle documenten van het type
    'Verslag van een schriftelijk overleg' op vanaf de oudste
    relevante inbrengdatum.

    Er geldt geen vaste MAX_VERSLAGEN-limiet meer.
    """

    if not isinstance(
        startdatum,
        date,
    ):
        raise TypeError(
            "startdatum moet een datetime.date zijn."
        )

    params = {
        "$filter": (
            f"Soort eq '{DOCUMENTSOORT}' "
            f"and Datum ge {startdatum.isoformat()} "
            "and Verwijderd eq false"
        ),
        "$orderby": (
            "Datum desc"
        ),
    }

    return odata_get_all(
        "Document",
        params=params,
    )


# ============================================================
# Document normaliseren
# ============================================================

def normaliseer_verslag(
    document,
):
    """
    Zet één OData-document om naar de compacte structuur die
    we in de volgende extractiestappen nodig hebben.

    Anders dan bij een Inbreng verslag schriftelijk overleg
    gebruiken we hier bewust NIET de Document -> Zaakrelatie
    als zelfstandige matchroute.
    """

    return {
        "document_id": (
            document.get(
                "Id"
            )
        ),
        "documentnummer": (
            document.get(
                "DocumentNummer"
            )
        ),
        "datum": (
            document.get(
                "Datum"
            )
        ),
        "soort": (
            document.get(
                "Soort"
            )
        ),
        "titel": (
            document.get(
                "Titel"
            )
        ),
        "onderwerp": (
            document.get(
                "Onderwerp"
            )
        ),
        "vergaderjaar": (
            document.get(
                "Vergaderjaar"
            )
        ),
    }


# ============================================================
# Diagnostiek
# ============================================================

def print_diagnostiek(
    verslag,
):
    """
    Laat de voor onze matching relevante metadata zien.
    """

    print()
    print("=" * 80)

    print(
        f"Document-ID     : "
        f"{verslag.get('document_id')}"
    )

    print(
        f"Documentnummer  : "
        f"{verslag.get('documentnummer')}"
    )

    print(
        f"Datum           : "
        f"{verslag.get('datum')}"
    )

    print(
        f"Soort           : "
        f"{verslag.get('soort')}"
    )

    print(
        f"Titel           : "
        f"{verslag.get('titel')}"
    )

    print(
        f"Onderwerp       : "
        f"{verslag.get('onderwerp')}"
    )

    print(
        f"Vergaderjaar    : "
        f"{verslag.get('vergaderjaar')}"
    )


# ============================================================
# Controle van resultaat
# ============================================================

def controleer_resultaten(
    resultaten,
    startdatum,
):
    """
    Controleert dat alle geselecteerde verslagen binnen het
    gevraagde datumbereik vallen.
    """

    datums = []

    documenten_zonder_datum = 0

    for verslag in resultaten:
        datum = parse_datum(
            verslag.get(
                "datum"
            )
        )

        if datum is None:
            documenten_zonder_datum += 1
            continue

        if datum < startdatum:
            raise RuntimeError(
                "Verslag buiten gevraagde periode "
                "aangetroffen: "
                f"{verslag.get('documentnummer')} "
                f"met datum {datum.isoformat()}, "
                f"startdatum is "
                f"{startdatum.isoformat()}."
            )

        datums.append(
            datum
        )

    if documenten_zonder_datum:
        print(
            "WAARSCHUWING: "
            f"{documenten_zonder_datum} verslag(en) "
            "hebben geen geldige datum."
        )

    if datums:
        print(
            f"Oudste gevonden verslag: "
            f"{min(datums).isoformat()}"
        )

        print(
            f"Nieuwste gevonden verslag: "
            f"{max(datums).isoformat()}"
        )


# ============================================================
# Main
# ============================================================

def main():
    print(
        f"Inlezen van {INBRENGEN_PATH} om "
        "de verslagperiode te bepalen..."
    )

    startdatum = (
        get_oudste_inbrengdatum()
    )

    print()
    print(
        "Ophalen van alle documenten van type "
        f"'{DOCUMENTSOORT}' vanaf "
        f"{startdatum.isoformat()}..."
    )

    documenten = get_verslagen(
        startdatum
    )

    print()
    print(
        f"Gevonden vanaf "
        f"{startdatum.isoformat()}: "
        f"{len(documenten)} documenten"
    )

    resultaten = []

    for index, document in enumerate(
        documenten,
        start=1,
    ):
        print()
        print(
            f"[{index}/{len(documenten)}] "
            "Verwerken: "
            f"{document.get('Onderwerp')}"
        )

        verslag = (
            normaliseer_verslag(
                document
            )
        )

        resultaten.append(
            verslag
        )

        print_diagnostiek(
            verslag
        )

    controleer_resultaten(
        resultaten=resultaten,
        startdatum=startdatum,
    )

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

    if not OUTPUT_PATH.exists():
        raise RuntimeError(
            "Outputbestand is niet aangemaakt: "
            f"{OUTPUT_PATH}"
        )

    print()
    print("=" * 80)

    print(
        f"Klaar. {len(resultaten)} verslagen "
        f"opgeslagen in {OUTPUT_PATH}"
    )

    print(
        f"Outputbestand gecontroleerd: "
        f"{OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
