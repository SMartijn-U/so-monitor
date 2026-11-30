import json
from pathlib import Path

import requests


# ============================================================
# Configuratie
# ============================================================

ODATA_BASE_URL = "https://gegevensmagazijn.tweedekamer.nl/OData/v4/2.0"

DOCUMENTSOORT = "Inbreng verslag schriftelijk overleg"

# Voor de eerste diagnostische test bewust klein houden.
MAX_INBRENGEN = 20

OUTPUT_PATH = Path("data/inbrengen.json")

TIMEOUT = 30


# ============================================================
# Algemene OData-helper
# ============================================================

def odata_get(endpoint, params=None):
    """
    Voert een GET-request uit op de OData API van de Tweede Kamer
    en geeft de JSON-response terug.
    """
    url = f"{ODATA_BASE_URL}/{endpoint}"

    response = requests.get(
        url,
        params=params,
        timeout=TIMEOUT,
    )

    response.raise_for_status()

    return response.json()


# ============================================================
# Inbrengen ophalen
# ============================================================

def get_inbrengen():
    """
    Haalt de meest recente documenten op van het type
    'Inbreng verslag schriftelijk overleg'.
    """

    params = {
        "$filter": (
            f"Soort eq '{DOCUMENTSOORT}' "
            "and Verwijderd eq false"
        ),
        "$orderby": "Datum desc",
        "$top": MAX_INBRENGEN,
    }

    data = odata_get("Document", params=params)

    return data.get("value", [])


# ============================================================
# Gerelateerde zaken ophalen
# ============================================================

def get_zaken_van_document(document_id):
    """
    Haalt de zaken op die via de OData-relatie aan het document
    zijn gekoppeld.
    """

    endpoint = f"Document({document_id})/Zaak"

    try:
        data = odata_get(endpoint)
    except requests.HTTPError as exc:
        print(
            f"WAARSCHUWING: zaken konden niet worden opgehaald "
            f"voor document {document_id}: {exc}"
        )
        return []

    return data.get("value", [])


# ============================================================
# Voortouwcommissie ophalen
# ============================================================

def get_voortouwcommissie(zaak_id):
    """
    Zoekt bij een zaak naar ZaakActor-records waarvan de relatie
    'Voortouwcommissie' is.

    Geeft een lijst terug, zodat we geen informatie verliezen als
    de brondata onverwacht meerdere records bevatten.
    """

    params = {
        "$filter": (
            f"Zaak_Id eq {zaak_id} "
            "and Relatie eq 'Voortouwcommissie' "
            "and Verwijderd eq false"
        )
    }

    try:
        data = odata_get("ZaakActor", params=params)
    except requests.HTTPError as exc:
        print(
            f"WAARSCHUWING: voortouwcommissie kon niet worden "
            f"opgehaald voor zaak {zaak_id}: {exc}"
        )
        return []

    commissies = []

    for actor in data.get("value", []):
        commissies.append(
            {
                "commissie_id": actor.get("Commissie_Id"),
                "naam": actor.get("ActorNaam"),
                "afkorting": actor.get("ActorAfkorting"),
                "relatie": actor.get("Relatie"),
            }
        )

    return commissies


# ============================================================
# Zaak normaliseren
# ============================================================

def normaliseer_zaak(zaak):
    """
    Maakt van een ruwe Zaak-response een compacte structuur
    die we later ook voor de matching kunnen gebruiken.
    """

    zaak_id = zaak.get("Id")

    voortouwcommissies = []

    if zaak_id:
        voortouwcommissies = get_voortouwcommissie(zaak_id)

    return {
        "zaak_id": zaak_id,
        "zaaknummer": zaak.get("Nummer"),
        "soort": zaak.get("Soort"),
        "titel": zaak.get("Titel"),
        "onderwerp": zaak.get("Onderwerp"),
        "gestart_op": zaak.get("GestartOp"),
        "vergaderjaar": zaak.get("Vergaderjaar"),
        "volgnummer": zaak.get("Volgnummer"),
        "voortouwcommissies": voortouwcommissies,
    }


# ============================================================
# Inbreng verwerken
# ============================================================

def verwerk_inbreng(document):
    """
    Zet één document om naar onze eigen diagnostische structuur.
    """

    document_id = document.get("Id")

    zaken = []

    if document_id:
        ruwe_zaken = get_zaken_van_document(document_id)

        for zaak in ruwe_zaken:
            zaken.append(normaliseer_zaak(zaak))

    return {
        "document_id": document_id,
        "documentnummer": document.get("Nummer"),
        "datum": document.get("Datum"),
        "soort": document.get("Soort"),
        "titel": document.get("Titel"),
        "onderwerp": document.get("Onderwerp"),
        "zaken": zaken,
    }


# ============================================================
# Diagnostische uitvoer
# ============================================================

def print_diagnostiek(inbreng):
    """
    Print een leesbare samenvatting in GitHub Actions of lokaal.
    """

    print()
    print("=" * 80)

    print(f"Documentnummer : {inbreng.get('documentnummer')}")
    print(f"Datum           : {inbreng.get('datum')}")
    print(f"Titel           : {inbreng.get('titel')}")
    print(f"Onderwerp       : {inbreng.get('onderwerp')}")

    zaken = inbreng.get("zaken", [])

    print(f"Aantal zaken    : {len(zaken)}")

    if not zaken:
        print()
        print("GEEN GERELATEERDE ZAKEN GEVONDEN")
        return

    for nummer, zaak in enumerate(zaken, start=1):
        print()
        print(f"Zaak {nummer}")
        print(f"  Zaak-ID       : {zaak.get('zaak_id')}")
        print(f"  Zaaknummer    : {zaak.get('zaaknummer')}")
        print(f"  Soort         : {zaak.get('soort')}")
        print(f"  Titel         : {zaak.get('titel')}")
        print(f"  Onderwerp     : {zaak.get('onderwerp')}")
        print(f"  Vergaderjaar  : {zaak.get('vergaderjaar')}")
        print(f"  Volgnummer    : {zaak.get('volgnummer')}")

        commissies = zaak.get("voortouwcommissies", [])

        if not commissies:
            print("  Voortouw      : NIET GEVONDEN")
        else:
            for commissie in commissies:
                print(
                    "  Voortouw      : "
                    f"{commissie.get('afkorting')} - "
                    f"{commissie.get('naam')}"
                )


# ============================================================
# Main
# ============================================================

def main():
    print(
        f"Ophalen van maximaal {MAX_INBRENGEN} recente documenten "
        f"van type '{DOCUMENTSOORT}'..."
    )

    documenten = get_inbrengen()

    print(f"Gevonden: {len(documenten)} documenten")

    resultaten = []

    for index, document in enumerate(documenten, start=1):
        print()
        print(
            f"[{index}/{len(documenten)}] "
            f"Verwerken: {document.get('Nummer')}"
        )

        inbreng = verwerk_inbreng(document)

        resultaten.append(inbreng)

        print_diagnostiek(inbreng)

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
        f"Klaar. {len(resultaten)} inbrengen opgeslagen in "
        f"{OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
