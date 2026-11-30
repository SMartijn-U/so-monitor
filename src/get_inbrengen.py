import json
from pathlib import Path

import requests


# ============================================================
# Configuratie
# ============================================================

ODATA_BASE_URL = "https://gegevensmagazijn.tweedekamer.nl/OData/v4/2.0"

DOCUMENTSOORT = "Inbreng verslag schriftelijk overleg"

# Tijdens de diagnostische fase bewust beperken.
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
            "and Verwijderd eq false"import json
from pathlib import Path

import requests


# ============================================================
# Configuratie
# ============================================================

ODATA_BASE_URL = "https://gegevensmagazijn.tweedekamer.nl/OData/v4/2.0"

DOCUMENTSOORT = "Inbreng verslag schriftelijk overleg"

# Tijdens de diagnostische fase bewust beperken.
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

    data = odata_get(
        "Document",
        params=params,
    )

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

    except requests.RequestException as exc:
        print(
            f"WAARSCHUWING: zaken konden niet worden opgehaald "
            f"voor document {document_id}: {exc}"
        )
        return []

    return data.get("value", [])


# ============================================================
# Kamerstukdossiers ophalen
# ============================================================

def get_kamerstukdossiers(zaak_id):
    """
    Haalt alle Kamerstukdossiers op die via de OData-relatie
    aan een zaak zijn gekoppeld.

    We geven altijd een lijst terug, omdat een zaak potentieel
    aan meerdere dossiers gekoppeld kan zijn.
    """

    endpoint = f"Zaak({zaak_id})/Kamerstukdossier"

    try:
        data = odata_get(endpoint)

    except requests.RequestException as exc:
        print(
            f"WAARSCHUWING: Kamerstukdossiers konden niet worden "
            f"opgehaald voor zaak {zaak_id}: {exc}"
        )
        return []

    dossiers = []

    for dossier in data.get("value", []):
        dossiers.append(
            {
                "kamerstukdossier_id": dossier.get("Id"),
                "nummer": dossier.get("Nummer"),
                "toevoeging": dossier.get("Toevoeging"),
                "titel": dossier.get("Titel"),
                "citeertitel": dossier.get("Citeertitel"),
                "afgesloten": dossier.get("Afgesloten"),
            }
        )

    return dossiers


# ============================================================
# Voortouwcommissie ophalen
# ============================================================

def get_voortouwcommissie(zaak_id):
    """
    Zoekt bij een zaak naar ZaakActor-records met de relatie
    'Voortouwcommissie'.
    """

    params = {
        "$filter": (
            f"Zaak_Id eq {zaak_id} "
            "and Relatie eq 'Voortouwcommissie' "
            "and Verwijderd eq false"
        )
    }

    try:
        data = odata_get(
            "ZaakActor",
            params=params,
        )

    except requests.RequestException as exc:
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
# Kamerstuknummer samenstellen
# ============================================================

def maak_kamerstuknummer(dossier, volgnummer):
    """
    Stelt uit Kamerstukdossier en zaakvolgnummer een
    genormaliseerd Kamerstuknummer samen.

    Voorbeelden:

    dossier 29398 + volgnummer 1255
    -> 29398-1255

    dossier 21501 + toevoeging 04 + volgnummer 308
    -> 21501-04-308

    Bij volgnummer -1 maken we bewust geen Kamerstuknummer.
    """

    if not dossier:
        return None

    nummer = dossier.get("nummer")
    toevoeging = dossier.get("toevoeging")

    if nummer is None:
        return None

    if volgnummer is None or volgnummer == -1:
        return None

    delen = [str(nummer)]

    if toevoeging is not None and str(toevoeging).strip():
        delen.append(str(toevoeging).strip())

    delen.append(str(volgnummer))

    return "-".join(delen)


# ============================================================
# Zaak normaliseren
# ============================================================

def normaliseer_zaak(zaak):
    """
    Zet een Zaak uit OData om naar de structuur die de monitor
    verder kan gebruiken.
    """

    zaak_id = zaak.get("Id")
    volgnummer = zaak.get("Volgnummer")

    voortouwcommissies = []
    kamerstukdossiers = []

    if zaak_id:
        voortouwcommissies = get_voortouwcommissie(zaak_id)
        kamerstukdossiers = get_kamerstukdossiers(zaak_id)

    kamerstuknummers = []

    for dossier in kamerstukdossiers:
        kamerstuknummer = maak_kamerstuknummer(
            dossier=dossier,
            volgnummer=volgnummer,
        )

        if kamerstuknummer:
            kamerstuknummers.append(kamerstuknummer)

    # Eventuele dubbelen verwijderen, maar bestaande volgorde bewaren.
    kamerstuknummers = list(
        dict.fromkeys(kamerstuknummers)
    )

    return {
        "zaak_id": zaak_id,
        "zaaknummer": zaak.get("Nummer"),
        "soort": zaak.get("Soort"),
        "titel": zaak.get("Titel"),
        "onderwerp": zaak.get("Onderwerp"),
        "gestart_op": zaak.get("GestartOp"),
        "vergaderjaar": zaak.get("Vergaderjaar"),
        "volgnummer": volgnummer,
        "kamerstukdossiers": kamerstukdossiers,
        "kamerstuknummers": kamerstuknummers,
        "voortouwcommissies": voortouwcommissies,
    }


# ============================================================
# Inbreng verwerken
# ============================================================

def verwerk_inbreng(document):
    """
    Verwerkt één document en haalt de bijbehorende zaken,
    dossiers en voortouwcommissie(s) op.
    """

    document_id = document.get("Id")

    zaken = []

    if document_id:
        ruwe_zaken = get_zaken_van_document(document_id)

        for zaak in ruwe_zaken:
            zaken.append(
                normaliseer_zaak(zaak)
            )

    return {
        "document_id": document_id,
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
    Print de belangrijkste gegevens leesbaar naar de
    GitHub Actions-log.
    """

    print()
    print("=" * 80)

    print(f"Document-ID     : {inbreng.get('document_id')}")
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

        dossiers = zaak.get(
            "kamerstukdossiers",
            [],
        )

        if not dossiers:
            print("  Dossier        : NIET GEVONDEN")

        else:
            for dossier in dossiers:
                dossiernummer = dossier.get("nummer")
                toevoeging = dossier.get("toevoeging")

                dossierweergave = str(dossiernummer)

                if toevoeging is not None and str(toevoeging).strip():
                    dossierweergave += f"-{str(toevoeging).strip()}"

                print(
                    f"  Dossier        : {dossierweergave}"
                )

                if dossier.get("titel"):
                    print(
                        f"  Dossiertitel   : {dossier.get('titel')}"
                    )

        kamerstuknummers = zaak.get(
            "kamerstuknummers",
            [],
        )

        if not kamerstuknummers:
            print(
                "  Kamerstuknr.   : NIET BESCHIKBAAR"
            )

        else:
            for kamerstuknummer in kamerstuknummers:
                print(
                    f"  Kamerstuknr.   : {kamerstuknummer}"
                )

        commissies = zaak.get(
            "voortouwcommissies",
            [],
        )

        if not commissies:
            print(
                "  Voortouw       : NIET GEVONDEN"
            )

        else:
            for commissie in commissies:
                print(
                    "  Voortouw       : "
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

    print(
        f"Gevonden: {len(documenten)} documenten"
    )

    resultaten = []

    for index, document in enumerate(
        documenten,
        start=1,
    ):
        onderwerp = document.get("Onderwerp")

        print()
        print(
            f"[{index}/{len(documenten)}] "
            f"Verwerken: {onderwerp}"
        )

        inbreng = verwerk_inbreng(document)

        resultaten.append(inbreng)

        print_diagnostiek(inbreng)

    # Zorg dat data/ bestaat.
    OUTPUT_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    # JSON schrijven.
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

    # Extra harde controle voor onze diagnostische fase.
    if not OUTPUT_PATH.exists():
        raise RuntimeError(
            f"Outputbestand is niet aangemaakt: {OUTPUT_PATH}"
        )

    print(
        f"Outputbestand gecontroleerd: {OUTPUT_PATH}"
    )


# ============================================================
# Script starten
# ============================================================

if __name__ == "__main__":
    main()
        ),
        "$orderby": "Datum desc",
        "$top": MAX_INBRENGEN,
    }

    data = odata_get(
        "Document",
        params=params,
    )

    return data.get("value", [])


# ============================================================
# Gerelateerde zaken ophalen
# =========================
