import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path


# ============================================================
# Configuratie
# ============================================================

DATA_DIR = Path(
    "data"
)

# Bij aanvang bevat dit bestand uitsluitend de recente
# verslagrecords die in deze workflowrun zijn geresolved.
#
# Aan het einde overschrijft dit script hetzelfde bestand met
# de volledige combinatie van cache + recente resultaten.
CURRENT_PATH = DATA_DIR / (
    "verslagen_met_zaken.json"
)

# Persistente cache die tussen workflowruns in de repository
# wordt bewaard.
CACHE_PATH = DATA_DIR / (
    "verslagen_cache.json"
)

CACHE_VERSIE = 1

# De verslagcache sluit aan op de monitorperiode.
BEWAARDAGEN = 365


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
    Normaliseert een document-ID voor vergelijking.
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
    Zet een ISO-datum om naar datetime.date.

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


def get_document_id(
    verslag,
):
    """
    Haalt het Document.Id van een verslag op.
    """

    return normaliseer_id(
        verslag.get(
            "document_id"
        )
        or verslag.get(
            "verslag_document_id"
        )
    )


# ============================================================
# Lijst met verslagen valideren
# ============================================================

def valideer_verslagenlijst(
    data,
    bronnaam,
):
    """
    Controleert dat een gegevensbron een lijst met unieke
    verslagrecords bevat.

    Retourneert de gevalideerde lijst.
    """

    if not isinstance(
        data,
        list,
    ):
        raise TypeError(
            f"{bronnaam} moet op hoofdniveau "
            "een JSON-lijst bevatten."
        )

    gezien = set()

    verslagen = []

    for positie, verslag in enumerate(
        data,
        start=1,
    ):
        if not isinstance(
            verslag,
            dict,
        ):
            raise TypeError(
                f"Ongeldig verslagrecord in {bronnaam} "
                f"op positie {positie}."
            )

        document_id = get_document_id(
            verslag
        )

        if not document_id:
            raise ValueError(
                f"Verslagrecord zonder document-ID in "
                f"{bronnaam} op positie {positie}."
            )

        if document_id in gezien:
            raise ValueError(
                f"Dubbel verslagdocument in {bronnaam}: "
                f"{document_id}"
            )

        gezien.add(
            document_id
        )

        verslagen.append(
            verslag
        )

    return verslagen


# ============================================================
# Huidige recente resolved verslagen laden
# ============================================================

def laad_huidige_verslagen():
    """
    Leest de recente output van resolve_verslagen.py.

    Het bestand kan ook een lege lijst bevatten wanneer er
    binnen het veiligheidsvenster geen verslagen zijn.
    """

    data = load_json(
        CURRENT_PATH,
        required=True,
    )

    return valideer_verslagenlijst(
        data=data,
        bronnaam=str(
            CURRENT_PATH
        ),
    )


# ============================================================
# Bestaande persistente cache laden
# ============================================================

def laad_cache():
    """
    Leest een bestaande verslagcache.

    Uitvoer:

        document-ID -> volledig resolved verslagrecord
    """

    data = load_json(
        CACHE_PATH,
        required=False,
    )

    if data is None:
        print(
            "Nog geen bestaande verslagcache gevonden."
        )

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
            "Onverwachte versie van "
            "verslagen_cache.json. "
            f"Verwacht: {CACHE_VERSIE}; "
            f"gevonden: {versie}."
        )

    verslagen = data.get(
        "verslagen",
        [],
    )

    verslagen = valideer_verslagenlijst(
        data=verslagen,
        bronnaam=(
            f"veld 'verslagen' in {CACHE_PATH}"
        ),
    )

    index = {}

    for verslag in verslagen:
        document_id = get_document_id(
            verslag
        )

        index[
            document_id
        ] = verslag

    return index


# ============================================================
# Controle of resolved gegevens aanwezig zijn
# ============================================================

def bepaal_resolutiestatus(
    verslag,
):
    """
    Classificeert het eindresultaat van een verslag.

    Mogelijke statussen:

    - resolved_met_zaken
    - verwerkt_zonder_zaken
    - onvolledig

    Een verslag zonder gevonden zaken kan toch volledig zijn
    verwerkt. Dat resultaat moet worden gecachet, zodat het
    document niet iedere run opnieuw door LibreOffice en de
    OData-resolver gaat.
    """

    geagendeerde_zaken = verslag.get(
        "geagendeerde_zaken"
    )

    resoluties = verslag.get(
        "kamerstuk_resoluties"
    )

    kandidaten = verslag.get(
        "kamerstukkandidaten"
    )

    eerste_pagina = verslag.get(
        "eerste_pagina"
    )

    if (
        isinstance(
            geagendeerde_zaken,
            list,
        )
        and geagendeerde_zaken
    ):
        return "resolved_met_zaken"

    if (
        isinstance(
            resoluties,
            list,
        )
        or isinstance(
            kandidaten,
            list,
        )
        or isinstance(
            eerste_pagina,
            dict,
        )
    ):
        return "verwerkt_zonder_zaken"

    return "onvolledig"


# ============================================================
# Cache samenvoegen
# ============================================================

def merge_cache(
    cache_index,
    huidige_verslagen,
):
    """
    Voegt de recente resolved verslagrecords samen met de
    bestaande persistente cache.

    Het recente record wint bij hetzelfde Document.Id. Zo kan
    een gecorrigeerd of opnieuw gepubliceerd verslag binnen
    het veiligheidsvenster de oudere cacheversie vervangen.
    """

    gecombineerd = dict(
        cache_index
    )

    nieuwe_records = 0

    bijgewerkte_records = 0

    status_telling_huidig = {
        "resolved_met_zaken": 0,
        "verwerkt_zonder_zaken": 0,
        "onvolledig": 0,
    }

    for verslag in huidige_verslagen:
        document_id = get_document_id(
            verslag
        )

        status = bepaal_resolutiestatus(
            verslag
        )

        status_telling_huidig[
            status
        ] += 1

        if document_id in gecombineerd:
            bijgewerkte_records += 1

        else:
            nieuwe_records += 1

        gecombineerd[
            document_id
        ] = verslag

    return (
        gecombineerd,
        {
            "nieuwe_records": (
                nieuwe_records
            ),
            "bijgewerkte_records": (
                bijgewerkte_records
            ),
            "status_telling_huidig": (
                status_telling_huidig
            ),
        },
    )


# ============================================================
# Oude records verwijderen
# ============================================================

def verwijder_buiten_bewaarperiode(
    cache_index,
):
    """
    Houdt de verslagcache begrensd tot de monitorperiode.

    Een verslag zonder geldige datum wordt niet stilzwijgend
    verwijderd. Dat record blijft in de cache en wordt in de
    diagnostiek geteld.
    """

    ondergrens = (
        date.today()
        - timedelta(
            days=BEWAARDAGEN
        )
    )

    behouden = {}

    verwijderd = 0

    zonder_datum = 0

    for document_id, verslag in (
        cache_index.items()
    ):
        verslagdatum = parse_datum(
            verslag.get(
                "datum"
            )
        )

        if verslagdatum is None:
            zonder_datum += 1

            behouden[
                document_id
            ] = verslag

            continue

        if verslagdatum < ondergrens:
            verwijderd += 1

            continue

        behouden[
            document_id
        ] = verslag

    return (
        behouden,
        {
            "verwijderd_buiten_periode": (
                verwijderd
            ),
            "zonder_geldige_datum": (
                zonder_datum
            ),
            "ondergrens": (
                ondergrens
            ),
        },
    )


# ============================================================
# Volledige verslaglijst maken
# ============================================================

def maak_volledige_verslaglijst(
    cache_index,
):
    """
    Zet de gecombineerde cache-index om naar de volledige
    verslaglijst voor match_overleggen.py.

    Nieuwste verslag komt eerst.
    """

    verslagen = list(
        cache_index.values()
    )

    verslagen.sort(
        key=lambda item: (
            item.get(
                "datum"
            )
            or ""
        ),
        reverse=True,
    )

    return verslagen


# ============================================================
# Cache-uitvoer maken
# ============================================================

def maak_cache_output(
    volledige_verslagen,
):
    """
    Maakt de persistente cache-JSON.
    """

    status_telling = {
        "resolved_met_zaken": 0,
        "verwerkt_zonder_zaken": 0,
        "onvolledig": 0,
    }

    for verslag in volledige_verslagen:
        status = bepaal_resolutiestatus(
            verslag
        )

        status_telling[
            status
        ] += 1

    nu = datetime.now(
        timezone.utc
    ).isoformat()

    return {
        "versie": CACHE_VERSIE,

        "bijgewerkt_op": nu,

        "bewaarperiode_dagen": (
            BEWAARDAGEN
        ),

        "aantal_verslagen": len(
            volledige_verslagen
        ),

        "samenvatting": (
            status_telling
        ),

        "verslagen": (
            volledige_verslagen
        ),
    }


# ============================================================
# Harde controles
# ============================================================

def controleer_volledige_set(
    volledige_verslagen,
    output,
):
    """
    Controleert dat cache en volledige werkset intern
    consistent zijn.
    """

    verwacht_aantal = output.get(
        "aantal_verslagen"
    )

    if (
        verwacht_aantal
        != len(
            volledige_verslagen
        )
    ):
        raise RuntimeError(
            "Cachecontrole mislukt: "
            "aantal_verslagen komt niet overeen met "
            "de volledige werkset."
        )

    ids = []

    for verslag in volledige_verslagen:
        document_id = get_document_id(
            verslag
        )

        if not document_id:
            raise RuntimeError(
                "Cachecontrole mislukt: "
                "verslag zonder document-ID."
            )

        ids.append(
            document_id
        )

    if len(ids) != len(set(ids)):
        raise RuntimeError(
            "Cachecontrole mislukt: "
            "dubbele document-ID's gevonden."
        )

    cache_verslagen = output.get(
        "verslagen",
        [],
    )

    if len(cache_verslagen) != len(
        volledige_verslagen
    ):
        raise RuntimeError(
            "Cachecontrole mislukt: cachelijst en "
            "volledige werkset verschillen in lengte."
        )

    cache_ids = {
        get_document_id(
            verslag
        )
        for verslag in cache_verslagen
    }

    volledige_ids = set(
        ids
    )

    if cache_ids != volledige_ids:
        raise RuntimeError(
            "Cachecontrole mislukt: cache en volledige "
            "werkset bevatten niet dezelfde document-ID's."
        )


# ============================================================
# Diagnostiek
# ============================================================

def print_diagnostiek(
    oude_cache_count,
    huidige_verslagen,
    merge_stats,
    periode_stats,
    output,
):
    """
    Toont de productie-relevante cachecijfers.
    """

    print()
    print("=" * 80)
    print(
        "VERSLAGENCACHE BIJWERKEN EN VOLLEDIGE SET MAKEN"
    )
    print("=" * 80)

    print(
        f"Cache voor run             : "
        f"{oude_cache_count}"
    )

    print(
        f"Recente resolved records   : "
        f"{len(huidige_verslagen)}"
    )

    print(
        f"Nieuwe records             : "
        f"{merge_stats['nieuwe_records']}"
    )

    print(
        f"Bijgewerkte records        : "
        f"{merge_stats['bijgewerkte_records']}"
    )

    print(
        f"Buiten periode verwijderd  : "
        f"{periode_stats['verwijderd_buiten_periode']}"
    )

    print(
        f"Zonder geldige datum       : "
        f"{periode_stats['zonder_geldige_datum']}"
    )

    print(
        f"Ondergrens cache           : "
        f"{periode_stats['ondergrens'].isoformat()}"
    )

    print(
        f"Volledige verslagset       : "
        f"{output['aantal_verslagen']}"
    )

    print()
    print(
        "Status recente werkset:"
    )

    huidige_statussen = (
        merge_stats[
            "status_telling_huidig"
        ]
    )

    for status in (
        "resolved_met_zaken",
        "verwerkt_zonder_zaken",
        "onvolledig",
    ):
        print(
            f"  {status}: "
            f"{huidige_statussen.get(status, 0)}"
        )

    print()
    print(
        "Status volledige cache:"
    )

    cache_statussen = output.get(
        "samenvatting",
        {},
    )

    for status in (
        "resolved_met_zaken",
        "verwerkt_zonder_zaken",
        "onvolledig",
    ):
        print(
            f"  {status}: "
            f"{cache_statussen.get(status, 0)}"
        )


# ============================================================
# Main
# ============================================================

def main():
    print(
        f"Inlezen recente resolved verslagen: "
        f"{CURRENT_PATH}"
    )

    print(
        f"Inlezen bestaande cache          : "
        f"{CACHE_PATH}"
    )

    # Op dit moment bevat CURRENT_PATH alleen de recente
    # resolved werkset.
    huidige_verslagen = (
        laad_huidige_verslagen()
    )

    bestaande_cache = (
        laad_cache()
    )

    oude_cache_count = len(
        bestaande_cache
    )

    (
        gecombineerde_cache,
        merge_stats,
    ) = merge_cache(
        cache_index=bestaande_cache,
        huidige_verslagen=(
            huidige_verslagen
        ),
    )

    (
        begrensde_cache,
        periode_stats,
    ) = verwijder_buiten_bewaarperiode(
        gecombineerde_cache
    )

    volledige_verslagen = (
        maak_volledige_verslaglijst(
            begrensde_cache
        )
    )

    output = maak_cache_output(
        volledige_verslagen
    )

    controleer_volledige_set(
        volledige_verslagen=(
            volledige_verslagen
        ),
        output=output,
    )

    # Eerst de persistente cache schrijven.
    write_json(
        CACHE_PATH,
        output,
    )

    # Daarna CURRENT_PATH overschrijven met de VOLLEDIGE
    # samengevoegde set voor match_overleggen.py en alle
    # vervolgstappen.
    write_json(
        CURRENT_PATH,
        volledige_verslagen,
    )

    print_diagnostiek(
        oude_cache_count=(
            oude_cache_count
        ),
        huidige_verslagen=(
            huidige_verslagen
        ),
        merge_stats=(
            merge_stats
        ),
        periode_stats=(
            periode_stats
        ),
        output=output,
    )

    print()
    print("=" * 80)
    print("SAMENVATTING")
    print("=" * 80)

    print(
        f"Verslagen in cache       : "
        f"{output['aantal_verslagen']}"
    )

    print(
        f"Volledige matching-set   : "
        f"{len(volledige_verslagen)}"
    )

    print(
        "Resolved met zaken      : "
        f"{output['samenvatting'].get('resolved_met_zaken', 0)}"
    )

    print(
        "Verwerkt zonder zaken   : "
        f"{output['samenvatting'].get('verwerkt_zonder_zaken', 0)}"
    )

    print(
        "Onvolledig              : "
        f"{output['samenvatting'].get('onvolledig', 0)}"
    )

    print()
    print(
        f"Cache opgeslagen in "
        f"{CACHE_PATH}"
    )

    print(
        f"Volledige set opgeslagen in "
        f"{CURRENT_PATH}"
    )

    if not CACHE_PATH.exists():
        raise RuntimeError(
            f"Cachebestand ontbreekt na schrijven: "
            f"{CACHE_PATH}"
        )

    if not CURRENT_PATH.exists():
        raise RuntimeError(
            f"Volledige verslagset ontbreekt na schrijven: "
            f"{CURRENT_PATH}"
        )


if __name__ == "__main__":
    main()
