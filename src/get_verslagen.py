import json
from pathlib import Path

import requests


# ============================================================
# Configuratie
# ============================================================

ODATA_BASE_URL = (
    "https://gegevensmagazijn.tweedekamer.nl/OData/v4/2.0"
)

DOCUMENTSOORT = "Verslag van een schriftelijk overleg"

# Eerste diagnostische run bewust klein houden.
MAX_VERSLAGEN = 30

OUTPUT_PATH = Path(
    "data/verslagen.json"
)

TIMEOUT = 30


# ============================================================
# Algemene OData-helper
# ============================================================

def odata_get(endpoint, params=None):
    """
    Voert een GET-request uit op de OData API.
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


# ============================================================
# Verslagen ophalen
# ============================================================

def get_verslagen():
    """
    Haalt de meest recente documenten op van het type
    'Verslag van een schriftelijk overleg'.
    """

    params = {
        "$filter": (
            f"Soort eq '{DOCUMENTSOORT}' "
            "and Verwijderd eq false"
        ),
        "$orderby": "Datum desc",
        "$top": MAX_VERSLAGEN,
    }

    data = odata_get(
        "Document",
        params=params,
    )

    return data.get(
        "value",
        [],
    )


# ============================================================
# Document normaliseren
# ============================================================

def normaliseer_verslag(document):
    """
    Zet één OData-document om naar de compacte structuur die
    we in de volgende extractiestappen nodig hebben.

    Anders dan bij een Inbreng verslag schriftelijk overleg
    gebruiken we hier bewust NIET de Document -> Zaakrelatie
    als matchroute.
    """

    return {
        "document_id": document.get("Id"),
        "documentnummer": document.get(
            "DocumentNummer"
        ),
        "datum": document.get("Datum"),
        "soort": document.get("Soort"),
        "titel": document.get("Titel"),
        "onderwerp": document.get(
            "Onderwerp"
        ),
        "vergaderjaar": document.get(
            "Vergaderjaar"
        ),
    }


# ============================================================
# Diagnostiek
# ============================================================

def print_diagnostiek(verslag):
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
# Main
# ============================================================

def main():
    print(
        f"Ophalen van maximaal {MAX_VERSLAGEN} recente "
        f"documenten van type '{DOCUMENTSOORT}'..."
    )

    documenten = get_verslagen()

    print(
        f"Gevonden: {len(documenten)} documenten"
    )

    resultaten = []

    for index, document in enumerate(
        documenten,
        start=1,
    ):
        print()
        print(
            f"[{index}/{len(documenten)}] "
            f"Verwerken: "
            f"{document.get('Onderwerp')}"
        )

        verslag = normaliseer_verslag(
            document
        )

        resultaten.append(
            verslag
        )

        print_diagnostiek(
            verslag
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

    print()
    print("=" * 80)

    print(
        f"Klaar. {len(resultaten)} verslagen "
        f"opgeslagen in {OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
