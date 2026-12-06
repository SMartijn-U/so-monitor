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
    "Inbreng verslag schriftelijk overleg"
)

CACHE_PATH = Path(
    "data/inbrengen_cache.json"
)

HISTORY_PATH = Path(
    "data/match_history.json"
)

OUTPUT_PATH = Path(
    "data/inbrengen.json"
)

TIMEOUT = 30

# Eerste opbouw of handmatige volledige herbouw.
BOOTSTRAP_DAGEN = 730

# Normale incrementele run.
#
# Acht dagen geeft een volledige week overlap plus één dag
# veiligheidsmarge voor vertraagde publicatie of een gemiste
# workflowrun.
RECENTE_DAGEN = 8

CACHE_VERSIE = 1

PERMANENTE_STATUSSEN = {
    "beantwoord_exact",
    "beantwoord_vragenmatch",
}


# ============================================================
# Algemene JSON-helpers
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
# Algemene normalisatie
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
        2026-12-03
        2026-12-03T00:00:00+01:00
        2026-12-03T00:00:00Z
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
    Leest een optionele boolean uit een environment variable.

    Geldige positieve waarden:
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
# Algemene OData-helpers
# ============================================================

def odata_get(
    endpoint,
    params=None,
):
    """
    Voert één GET-request uit op de OData API van de
    Tweede Kamer.
    """

    url = (
        f"{ODATA_BASE_URL}/{endpoint}"
    )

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

        # De nextLink bevat de queryparameters al.
        volgende_params = None

    print(
        f"OData-paginering voltooid: "
        f"{pagina_nummer} pagina('s), "
        f"{len(resultaten)} records."
    )

    return resultaten


# ============================================================
# Permanente matchhistorie
# ============================================================

def laad_historische_inbreng_ids():
    """
    Leest de permanente matchhistorie.

    Reeds definitief gematchte inbrengen worden niet opnieuw
    via de zware Document -> Zaak -> Dossier -> Commissie-route
    verrijkt.
    """

    data = load_json(
        HISTORY_PATH,
        required=False,
    )

    if data is None:
        print(
            "Geen match_history.json gevonden."
        )

        return set()

    if not isinstance(
        data,
        dict,
    ):
        raise TypeError(
            f"{HISTORY_PATH} moet op hoofdniveau "
            "een JSON-object bevatten."
        )

    matches = data.get(
        "matches",
        [],
    )

    if not isinstance(
        matches,
        list,
    ):
        raise TypeError(
            f"Het veld 'matches' in {HISTORY_PATH} "
            "moet een lijst zijn."
        )

    ids = set()

    for match in matches:
        if not isinstance(
            match,
            dict,
        ):
            continue

        status = match.get(
            "status"
        )

        if (
            status
            not in PERMANENTE_STATUSSEN
        ):
            continue

        inbreng_id = normaliseer_id(
            match.get(
                "inbreng_document_id"
            )
        )

        if inbreng_id:
            ids.add(
                inbreng_id
            )

    return ids


# ============================================================
# Bestaande inbrengcache lezen
# ============================================================

def laad_cache_records():
    """
    Leest de persistente cache met actieve, reeds verrijkte
    inbrengen.

    Uitvoer:
        document-ID -> volledig inbrengrecord
    """

    data = load_json(
        CACHE_PATH,
        required=False,
    )

    if data is None:
        return {}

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

    inbrengen = data.get(
        "inbrengen",
        [],
    )

    if not isinstance(
        inbrengen,
        list,
    ):
        raise TypeError(
            f"Het veld 'inbrengen' in {CACHE_PATH} "
            "moet een lijst zijn."
        )

    index = {}

    for positie, inbreng in enumerate(
        inbrengen,
        start=1,
    ):
        if not isinstance(
            inbreng,
            dict,
        ):
            raise TypeError(
                "Ongeldig inbrengrecord in cache "
                f"op positie {positie}."
            )

        document_id = normaliseer_id(
            inbreng.get(
                "document_id"
            )
        )

        if not document_id:
            raise ValueError(
                "Cacherecord zonder document_id "
                f"op positie {positie}."
            )

        if document_id in index:
            raise ValueError(
                "Dubbel document_id in inbrengcache: "
                f"{document_id}"
            )

        index[
            document_id
        ] = inbreng

    return index


# ============================================================
# Ophalen bepalen
# ============================================================

def bepaal_ophaalmodus():
    """
    Bepaalt de datumperiode voor de OData-query.

    Bootstrap:
        - cache ontbreekt;
        - of FORCE_FULL_REFRESH=true.

    Incrementeel:
        - cache bestaat;
        - alleen de laatste acht dagen.
    """

    force_full_refresh = (
        environment_is_true(
            "FORCE_FULL_REFRESH"
        )
    )

    cache_beschikbaar = (
        CACHE_PATH.exists()
    )

    if force_full_refresh:
        return {
            "modus": "bootstrap_afgedwongen",
            "dagen": BOOTSTRAP_DAGEN,
            "cache_gebruiken": True,
        }

    if not cache_beschikbaar:
        return {
            "modus": "bootstrap_eerste_run",
            "dagen": BOOTSTRAP_DAGEN,
            "cache_gebruiken": False,
        }

    return {
        "modus": "incrementeel",
        "dagen": RECENTE_DAGEN,
        "cache_gebruiken": True,
    }


def get_startdatum(
    aantal_dagen,
):
    """
    Berekent de oudste documentdatum van de huidige query.
    """

    return (
        date.today()
        - timedelta(
            days=aantal_dagen
        )
    )


# ============================================================
# Recente inbrengen ophalen
# ============================================================

def get_inbrengen(
    startdatum,
):
    """
    Haalt inbrengdocumenten op vanaf de gekozen startdatum.

    In incrementele modus betreft dit alleen de laatste acht
    dagen. In bootstrapmodus betreft dit de laatste 730 dagen.
    """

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
# Gerelateerde zaken ophalen
# ============================================================

def get_zaken_van_document(
    document_id,
):
    """
    Haalt zaken op die via de OData-relatie aan het document
    zijn gekoppeld.
    """

    endpoint = (
        f"Document({document_id})/Zaak"
    )

    try:
        data = odata_get(
            endpoint
        )

    except requests.RequestException as exc:
        print(
            "WAARSCHUWING: zaken konden niet worden "
            f"opgehaald voor document "
            f"{document_id}: {exc}"
        )

        return []

    return data.get(
        "value",
        [],
    )


# ============================================================
# Kamerstukdossiers ophalen
# ============================================================

def get_kamerstukdossiers(
    zaak_id,
):
    """
    Haalt alle Kamerstukdossiers op die via de OData-relatie
    aan een zaak zijn gekoppeld.
    """

    endpoint = (
        f"Zaak({zaak_id})/Kamerstukdossier"
    )

    try:
        data = odata_get(
            endpoint
        )

    except requests.RequestException as exc:
        print(
            "WAARSCHUWING: Kamerstukdossiers konden niet "
            f"worden opgehaald voor zaak "
            f"{zaak_id}: {exc}"
        )

        return []

    dossiers = []

    for dossier in data.get(
        "value",
        [],
    ):
        dossiers.append(
            {
                "kamerstukdossier_id": (
                    dossier.get("Id")
                ),
                "nummer": (
                    dossier.get("Nummer")
                ),
                "toevoeging": (
                    dossier.get("Toevoeging")
                ),
                "titel": (
                    dossier.get("Titel")
                ),
                "citeertitel": (
                    dossier.get("Citeertitel")
                ),
                "afgesloten": (
                    dossier.get("Afgesloten")
                ),
            }
        )

    return dossiers


# ============================================================
# Voortouwcommissie ophalen
# ============================================================

def get_voortouwcommissie(
    zaak_id,
):
    """
    Zoekt ZaakActor-records met de relatie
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
            "WAARSCHUWING: voortouwcommissie kon niet "
            f"worden opgehaald voor zaak "
            f"{zaak_id}: {exc}"
        )

        return []

    commissies = []

    for actor in data.get(
        "value",
        [],
    ):
        commissies.append(
            {
                "commissie_id": (
                    actor.get("Commissie_Id")
                ),
                "naam": (
                    actor.get("ActorNaam")
                ),
                "afkorting": (
                    actor.get("ActorAfkorting")
                ),
                "relatie": (
                    actor.get("Relatie")
                ),
            }
        )

    return commissies


# ============================================================
# Kamerstuknummer samenstellen
# ============================================================

def maak_kamerstuknummer(
    dossier,
    volgnummer,
):
    """
    Stelt uit Kamerstukdossier en zaakvolgnummer een
    genormaliseerd Kamerstuknummer samen.
    """

    if not dossier:
        return None

    nummer = dossier.get(
        "nummer"
    )

    toevoeging = dossier.get(
        "toevoeging"
    )

    if nummer is None:
        return None

    if (
        volgnummer is None
        or volgnummer == -1
    ):
        return None

    delen = [
        str(nummer)
    ]

    if (
        toevoeging is not None
        and str(
            toevoeging
        ).strip()
    ):
        delen.append(
            str(
                toevoeging
            ).strip()
        )

    delen.append(
        str(
            volgnummer
        )
    )

    return "-".join(
        delen
    )


# ============================================================
# Zaak normaliseren
# ============================================================

def normaliseer_zaak(
    zaak,
):
    """
    Zet een Zaak uit OData om naar de monitorstructuur.
    """

    zaak_id = zaak.get(
        "Id"
    )

    volgnummer = zaak.get(
        "Volgnummer"
    )

    voortouwcommissies = []
    kamerstukdossiers = []

    if zaak_id:
        voortouwcommissies = (
            get_voortouwcommissie(
                zaak_id
            )
        )

        kamerstukdossiers = (
            get_kamerstukdossiers(
                zaak_id
            )
        )

    kamerstuknummers = []

    for dossier in kamerstukdossiers:
        kamerstuknummer = (
            maak_kamerstuknummer(
                dossier=dossier,
                volgnummer=volgnummer,
            )
        )

        if kamerstuknummer:
            kamerstuknummers.append(
                kamerstuknummer
            )

    kamerstuknummers = list(
        dict.fromkeys(
            kamerstuknummers
        )
    )

    return {
        "zaak_id": zaak_id,
        "zaaknummer": zaak.get(
            "Nummer"
        ),
        "soort": zaak.get(
            "Soort"
        ),
        "titel": zaak.get(
            "Titel"
        ),
        "onderwerp": zaak.get(
            "Onderwerp"
        ),
        "gestart_op": zaak.get(
            "GestartOp"
        ),
        "vergaderjaar": zaak.get(
            "Vergaderjaar"
        ),
        "volgnummer": volgnummer,
        "kamerstukdossiers": (
            kamerstukdossiers
        ),
        "kamerstuknummers": (
            kamerstuknummers
        ),
        "voortouwcommissies": (
            voortouwcommissies
        ),
    }


# ============================================================
# Inbreng verrijken
# ============================================================

def verwerk_inbreng(
    document,
):
    """
    Verwerkt één recent OData-document en haalt de bijbehorende
    zaken, dossiers en voortouwcommissies op.
    """

    document_id = document.get(
        "Id"
    )

    zaken = []

    if document_id:
        ruwe_zaken = (
            get_zaken_van_document(
                document_id
            )
        )

        for zaak in ruwe_zaken:
            zaken.append(
                normaliseer_zaak(
                    zaak
                )
            )

    return {
        "document_id": (
            document_id
        ),
        "documentnummer": (
            document.get(
                "DocumentNummer"
            )
        ),
        "datum": document.get(
            "Datum"
        ),
        "soort": document.get(
            "Soort"
        ),
        "titel": document.get(
            "Titel"
        ),
        "onderwerp": document.get(
            "Onderwerp"
        ),
        "zaken": zaken,
    }


# ============================================================
# Recente en gecachete records samenvoegen
# ============================================================

def merge_inbrengen(
    cache_index,
    recente_records,
    historische_ids,
):
    """
    Combineert de bestaande actieve cache met recent opgehaalde
    en verrijkte records.

    Een recent record vervangt een gecachete versie met
    hetzelfde Document.Id.

    Permanent gematchte inbrengen worden uitgesloten.
    """

    gecombineerd = dict(
        cache_index
    )

    nieuwe_records = 0
    bijgewerkte_records = 0
    historisch_overgeslagen = 0

    for record in recente_records:
        document_id = normaliseer_id(
            record.get(
                "document_id"
            )
        )

        if not document_id:
            print(
                "WAARSCHUWING: recent inbrengrecord "
                "zonder document_id overgeslagen."
            )

            continue

        if document_id in historische_ids:
            historisch_overgeslagen += 1

            # Als een inmiddels beantwoorde inbreng nog in de
            # cache stond, verwijderen we die ook.
            gecombineerd.pop(
                document_id,
                None,
            )

            continue

        if document_id in gecombineerd:
            bijgewerkte_records += 1

        else:
            nieuwe_records += 1

        gecombineerd[
            document_id
        ] = record

    # Historische IDs ook verwijderen wanneer ze niet in de
    # recente query voorkwamen maar wel nog in de cache stonden.
    for document_id in historische_ids:
        gecombineerd.pop(
            document_id,
            None,
        )

    # Alleen het voortschrijdende jaar bewaren.
    ondergrens = (
        date.today()
        - timedelta(
            days=BOOTSTRAP_DAGEN
        )
    )

    buiten_periode = 0

    actieve_records = []

    for document_id, record in (
        gecombineerd.items()
    ):
        documentdatum = parse_datum(
            record.get(
                "datum"
            )
        )

        if (
            documentdatum is not None
            and documentdatum < ondergrens
        ):
            buiten_periode += 1
            continue

        actieve_records.append(
            record
        )

    actieve_records.sort(
        key=lambda item: (
            item.get(
                "datum"
            )
            or ""
        ),
        reverse=True,
    )

    statistieken = {
        "nieuwe_records": (
            nieuwe_records
        ),
        "bijgewerkte_records": (
            bijgewerkte_records
        ),
        "historisch_overgeslagen": (
            historisch_overgeslagen
        ),
        "buiten_periode": (
            buiten_periode
        ),
    }

    return (
        actieve_records,
        statistieken,
    )


# ============================================================
# Diagnostiek
# ============================================================

def print_inbreng_diagnostiek(
    inbreng,
):
    """
    Korte diagnostiek voor nieuw of opnieuw opgehaald record.
    """

    print()
    print("=" * 80)

    print(
        f"Document-ID : "
        f"{inbreng.get('document_id')}"
    )

    print(
        f"Datum       : "
        f"{inbreng.get('datum')}"
    )

    print(
        f"Onderwerp   : "
        f"{inbreng.get('onderwerp')}"
    )

    print(
        f"Aantal zaken: "
        f"{len(inbreng.get('zaken', []))}"
    )


# ============================================================
# Main
# ============================================================

def main():
    modus = bepaal_ophaalmodus()

    startdatum = get_startdatum(
        modus[
            "dagen"
        ]
    )

    historische_ids = (
        laad_historische_inbreng_ids()
    )

    if modus[
        "cache_gebruiken"
    ]:
        cache_index = (
            laad_cache_records()
        )

    else:
        cache_index = {}

    print("=" * 80)
    print("INBRENGEN OPHALEN")
    print("=" * 80)

    print(
        f"Modus                  : "
        f"{modus['modus']}"
    )

    print(
        f"Ophaalperiode          : "
        f"{modus['dagen']} dagen"
    )

    print(
        f"Startdatum             : "
        f"{startdatum.isoformat()}"
    )

    print(
        f"Cache beschikbaar      : "
        f"{CACHE_PATH.exists()}"
    )

    print(
        f"Records in cache       : "
        f"{len(cache_index)}"
    )

    print(
        f"Historische match-IDs  : "
        f"{len(historische_ids)}"
    )

    print()

    ruwe_documenten = get_inbrengen(
        startdatum
    )

    print()
    print(
        f"Recente OData-documenten: "
        f"{len(ruwe_documenten)}"
    )

    te_verrijken = []

    recent_historisch = 0

    for document in ruwe_documenten:
        document_id = normaliseer_id(
            document.get(
                "Id"
            )
        )

        if not document_id:
            print(
                "WAARSCHUWING: OData-document zonder Id "
                "overgeslagen."
            )

            continue

        if document_id in historische_ids:
            recent_historisch += 1
            continue

        te_verrijken.append(
            document
        )

    print(
        f"Recent al historisch    : "
        f"{recent_historisch}"
    )

    print(
        f"Recent te verrijken     : "
        f"{len(te_verrijken)}"
    )

    verrijkte_records = []

    for index, document in enumerate(
        te_verrijken,
        start=1,
    ):
        print()
        print(
            f"[{index}/{len(te_verrijken)}] "
            "Recent document verrijken: "
            f"{document.get('Onderwerp')}"
        )

        record = verwerk_inbreng(
            document
        )

        verrijkte_records.append(
            record
        )

        print_inbreng_diagnostiek(
            record
        )

    (
        gecombineerde_records,
        statistieken,
    ) = merge_inbrengen(
        cache_index=cache_index,
        recente_records=verrijkte_records,
        historische_ids=historische_ids,
    )

    write_json(
        OUTPUT_PATH,
        gecombineerde_records,
    )

    print()
    print("=" * 80)
    print("SAMENVATTING")
    print("=" * 80)

    print(
        f"Modus                   : "
        f"{modus['modus']}"
    )

    print(
        f"Records uit cache       : "
        f"{len(cache_index)}"
    )

    print(
        f"Recente OData-records   : "
        f"{len(ruwe_documenten)}"
    )

    print(
        f"Recent verrijkt         : "
        f"{len(verrijkte_records)}"
    )

    print(
        f"Nieuwe actieve records  : "
        f"{statistieken['nieuwe_records']}"
    )

    print(
        f"Bijgewerkte records     : "
        f"{statistieken['bijgewerkte_records']}"
    )

    print(
        f"Historisch overgeslagen : "
        f"{recent_historisch}"
    )

    print(
        f"Buiten jaar verwijderd  : "
        f"{statistieken['buiten_periode']}"
    )

    print(
        f"Actieve uitvoerrecords  : "
        f"{len(gecombineerde_records)}"
    )

    print()
    print(
        f"Resultaat opgeslagen in "
        f"{OUTPUT_PATH}"
    )

    if not OUTPUT_PATH.exists():
        raise RuntimeError(
            "Outputbestand is niet aangemaakt: "
            f"{OUTPUT_PATH}"
        )


if __name__ == "__main__":
    main()
