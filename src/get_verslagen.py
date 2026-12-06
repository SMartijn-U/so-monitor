import json
import os
from datetime import date, datetime, timedelta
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

# De actieve inbrengen van deze workflowrun.
INBRENGEN_PATH = Path(
    "data/inbrengen.json"
)

# Persistente cache met volledig verwerkte en geresolvede
# verslagen uit eerdere runs.
CACHE_PATH = Path(
    "data/verslagen_cache.json"
)

# Dit bestand bevat voortaan alleen de recente werkset die
# opnieuw door process_verslagen.py en resolve_verslagen.py
# moet worden verwerkt.
OUTPUT_PATH = Path(
    "data/verslagen.json"
)

TIMEOUT = 30

# Normale dagelijkse/incrementele run.
RECENTE_DAGEN = 8

# Veiligheidsperiode voor een bootstrap wanneer geen cache
# bestaat en geen bruikbare inbrengdatum beschikbaar is.
BOOTSTRAP_DAGEN = 730

CACHE_VERSIE = 1


# ============================================================
# JSON-helpers
# ============================================================

def load_json(
    path,
    required=True,
):
    """
    Leest een JSON-bestand.

    Wanneer required=False en het bestand ontbreekt,
    wordt None teruggegeven.
    """

    if not path.exists():
        if required:
            raise FileNotFoundError(
                f"Vereist bestand ontbreekt: {path}"
            )

        return None

    try:
        return json.loads(
            path.read_text(
                encoding="utf-8"
            )
        )

    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Ongeldige JSON in {path}: "
            f"regel {exc.lineno}, "
            f"kolom {exc.colno}: "
            f"{exc.msg}"
        ) from exc


def write_json(
    path,
    data,
):
    """
    Schrijft JSON als UTF-8.
    """

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    path.write_text(
        json.dumps(
            data,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


# ============================================================
# Normalisatie
# ============================================================

def normaliseer_id(
    waarde,
):
    """
    Normaliseert een Document.Id voor vergelijking.
    """

    if waarde is None:
        return None

    resultaat = str(
        waarde
    ).strip().lower()

    return resultaat or None


def parse_datum(
    waarde,
):
    """
    Zet een OData-datum om naar datetime.date.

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

    for formaat in (
        "%Y-%m-%d",
        "%d-%m-%Y",
    ):
        try:
            return datetime.strptime(
                tekst,
                formaat,
            ).date()

        except ValueError:
            continue

    return None


def environment_is_true(
    naam,
):
    """
    Leest een boolean uit een environment variable.

    Positieve waarden:
        true
        1
        yes
        ja
    """

    waarde = os.environ.get(
        naam,
        "",
    )

    return (
        waarde.strip().lower()
        in {
            "true",
            "1",
            "yes",
            "ja",
        }
    )


# ============================================================
# OData-helpers
# ============================================================

def odata_get_all(
    endpoint,
    params=None,
):
    """
    Haalt alle pagina's van een OData-collectie op.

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

        if not isinstance(
            pagina_resultaten,
            list,
        ):
            raise TypeError(
                "Het OData-veld 'value' moet een lijst zijn."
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

        # De nextLink bevat zelf alle queryparameters.
        volgende_params = None

    print(
        f"OData-paginering voltooid: "
        f"{pagina_nummer} pagina('s), "
        f"{len(resultaten)} records."
    )

    return resultaten


# ============================================================
# Verslagcache inspecteren
# ============================================================

def laad_cache_ids():
    """
    Leest alleen de document-ID's uit verslagen_cache.json.

    De cached records worden in dit script nog niet
    samengevoegd. data/verslagen.json is uitsluitend de
    recente werkset.
    """

    data = load_json(
        CACHE_PATH,
        required=False,
    )

    if data is None:
        return set()

    if not isinstance(
        data,
        dict,
    ):
        raise TypeError(
            f"{CACHE_PATH} moet op hoofdniveau "
            "een JSON-object bevatten."
        )

    versie = data.get(
        "versie"
    )

    if versie != CACHE_VERSIE:
        raise ValueError(
            f"Onverwachte cacheversie in {CACHE_PATH}. "
            f"Verwacht: {CACHE_VERSIE}; "
            f"gevonden: {versie}."
        )

    verslagen = data.get(
        "verslagen",
        [],
    )

    if not isinstance(
        verslagen,
        list,
    ):
        raise TypeError(
            f"Het veld 'verslagen' in {CACHE_PATH} "
            "moet een lijst zijn."
        )

    ids = set()

    for positie, verslag in enumerate(
        verslagen,
        start=1,
    ):
        if not isinstance(
            verslag,
            dict,
        ):
            raise TypeError(
                "Ongeldig verslagrecord in cache "
                f"op positie {positie}."
            )

        document_id = normaliseer_id(
            verslag.get(
                "document_id"
            )
            or verslag.get(
                "verslag_document_id"
            )
        )

        if not document_id:
            raise ValueError(
                "Verslagcache bevat een record zonder "
                f"document-ID op positie {positie}."
            )

        if document_id in ids:
            raise ValueError(
                "Dubbel document-ID in verslagcache: "
                f"{document_id}"
            )

        ids.add(
            document_id
        )

    return ids


# ============================================================
# Bootstrapdatum uit inbrengen bepalen
# ============================================================

def get_oudste_inbrengdatum():
    """
    Bepaalt de oudste inbrengdatum uit data/inbrengen.json.

    Deze functie wordt alleen gebruikt bij:
    - de eerste bootstrap zonder verslagcache;
    - een afgedwongen volledige herbouw.
    """

    data = load_json(
        INBRENGEN_PATH,
        required=False,
    )

    if data is None:
        return None

    if not isinstance(
        data,
        list,
    ):
        raise TypeError(
            f"{INBRENGEN_PATH} moet op hoofdniveau "
            "een JSON-lijst bevatten."
        )

    datums = []

    for inbreng in data:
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

        if datum is not None:
            datums.append(
                datum
            )

    if not datums:
        return None

    return min(
        datums
    )


# ============================================================
# Ophaalmodus bepalen
# ============================================================

def bepaal_ophaalmodus():
    """
    Bepaalt of een bootstrap of incrementele run nodig is.

    Normaal:
        cache bestaat -> laatste 8 dagen.

    Bootstrap:
        cache ontbreekt -> vanaf oudste inbrengdatum.

    Handmatig:
        FORCE_FULL_REFRESH=true -> volledige periode.
    """

    force_full_refresh = (
        environment_is_true(
            "FORCE_FULL_REFRESH"
        )
    )

    cache_beschikbaar = (
        CACHE_PATH.exists()
    )

    oudste_inbrengdatum = (
        get_oudste_inbrengdatum()
    )

    fallback_startdatum = (
        date.today()
        - timedelta(
            days=BOOTSTRAP_DAGEN
        )
    )

    if force_full_refresh:
        startdatum = fallback_startdatum

        if (
            oudste_inbrengdatum is not None
            and oudste_inbrengdatum < startdatum
        ):
            startdatum = oudste_inbrengdatum

        return {
            "modus": "bootstrap_afgedwongen",
            "startdatum": startdatum,
        }

    if not cache_beschikbaar:
        return {
            "modus": "bootstrap_eerste_run",
            "startdatum": (
                oudste_inbrengdatum
                or fallback_startdatum
            ),
        }

    return {
        "modus": "incrementeel",
        "startdatum": (
            date.today()
            - timedelta(
                days=RECENTE_DAGEN
            )
        ),
    }


# ============================================================
# Verslagen ophalen
# ============================================================

def get_verslagen(
    startdatum,
):
    """
    Haalt alle verslagdocumenten op vanaf de gekozen
    startdatum.

    In incrementele modus betreft dit alleen de laatste acht
    dagen.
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
    process_verslagen.py nodig heeft.

    Recente documenten worden bewust opnieuw verwerkt, ook
    wanneer hetzelfde Document.Id al in de cache staat. Dit
    vangt correcties binnen het veiligheidsvenster op.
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
# Validatie
# ============================================================

def controleer_resultaten(
    resultaten,
    startdatum,
):
    """
    Controleert:
    - ieder verslag heeft een document-ID;
    - document-ID's zijn uniek;
    - verslagdatum valt binnen het gevraagde bereik.
    """

    ids = set()

    datums = []

    zonder_datum = 0

    for positie, verslag in enumerate(
        resultaten,
        start=1,
    ):
        document_id = normaliseer_id(
            verslag.get(
                "document_id"
            )
        )

        if not document_id:
            raise ValueError(
                "Verslag zonder document-ID op "
                f"positie {positie}."
            )

        if document_id in ids:
            raise ValueError(
                "Dubbel document-ID in recente verslagset: "
                f"{document_id}"
            )

        ids.add(
            document_id
        )

        datum = parse_datum(
            verslag.get(
                "datum"
            )
        )

        if datum is None:
            zonder_datum += 1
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

    if zonder_datum:
        print(
            "WAARSCHUWING: "
            f"{zonder_datum} verslag(en) hebben "
            "geen geldige datum."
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
# Diagnostiek
# ============================================================

def print_diagnostiek(
    verslag,
    al_in_cache,
):
    """
    Toont de metadata van een recent verslag.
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
        f"Onderwerp       : "
        f"{verslag.get('onderwerp')}"
    )

    print(
        f"Al in cache     : "
        f"{al_in_cache}"
    )


# ============================================================
# Main
# ============================================================

def main():
    modus = bepaal_ophaalmodus()

    startdatum = modus[
        "startdatum"
    ]

    cache_ids = laad_cache_ids()

    print("=" * 80)
    print("VERSLAGEN OPHALEN")
    print("=" * 80)

    print(
        f"Modus                 : "
        f"{modus['modus']}"
    )

    print(
        f"Startdatum            : "
        f"{startdatum.isoformat()}"
    )

    print(
        f"Veiligheidsvenster    : "
        f"{RECENTE_DAGEN} dagen"
    )

    print(
        f"Cache beschikbaar     : "
        f"{CACHE_PATH.exists()}"
    )

    print(
        f"Verslagen in cache    : "
        f"{len(cache_ids)}"
    )

    print()

    documenten = get_verslagen(
        startdatum
    )

    resultaten = []

    reeds_in_cache = 0

    nieuw_ten_opzichte_cache = 0

    for index, document in enumerate(
        documenten,
        start=1,
    ):
        verslag = normaliseer_verslag(
            document
        )

        document_id = normaliseer_id(
            verslag.get(
                "document_id"
            )
        )

        al_in_cache = (
            document_id in cache_ids
        )

        if al_in_cache:
            reeds_in_cache += 1

        else:
            nieuw_ten_opzichte_cache += 1

        resultaten.append(
            verslag
        )

        print()
        print(
            f"[{index}/{len(documenten)}] "
            "Recente verslagmetadata verwerken..."
        )

        print_diagnostiek(
            verslag=verslag,
            al_in_cache=al_in_cache,
        )

    controleer_resultaten(
        resultaten=resultaten,
        startdatum=startdatum,
    )

    write_json(
        OUTPUT_PATH,
        resultaten,
    )

    print()
    print("=" * 80)
    print("SAMENVATTING")
    print("=" * 80)

    print(
        f"Modus                    : "
        f"{modus['modus']}"
    )

    print(
        f"Startdatum               : "
        f"{startdatum.isoformat()}"
    )

    print(
        f"Records in cache         : "
        f"{len(cache_ids)}"
    )

    print(
        f"Recente verslagrecords   : "
        f"{len(resultaten)}"
    )

    print(
        f"Daarvan reeds in cache   : "
        f"{reeds_in_cache}"
    )

    print(
        f"Nieuw t.o.v. cache       : "
        f"{nieuw_ten_opzichte_cache}"
    )

    print()

    print(
        f"Recente werkset opgeslagen in "
        f"{OUTPUT_PATH}"
    )

    if not OUTPUT_PATH.exists():
        raise RuntimeError(
            "Outputbestand is niet aangemaakt: "
            f"{OUTPUT_PATH}"
        )


if __name__ == "__main__":
    main()
