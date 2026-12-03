import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path


# ============================================================
# Configuratie
# ============================================================

DATA_DIR = Path(
    "data"
)

CURRENT_PATH = DATA_DIR / (
    "verslagen_met_zaken.json"
)

CACHE_PATH = DATA_DIR / (
    "verslagen_cache.json"
)

CACHE_VERSIE = 1

# De verslagcache sluit aan op de huidige monitorperiode.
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
# Huidige resolved verslagen laden
# ============================================================

def laad_huidige_verslagen():
    """
    Leest de output van resolve_verslagen.py.

    Verwachte structuur:
        [
            {...},
            {...}
        ]
    """

    data = load_json(
        CURRENT_PATH,
        required=True,
    )

    if not isinstance(
        data,
        list,
    ):
        raise TypeError(
            f"{CURRENT_PATH} moet op hoofdniveau "
            "een JSON-lijst bevatten."
        )

    verslagen = []

    gezien = set()

    for positie, verslag in enumerate(
        data,
        start=1,
    ):
        if not isinstance(
            verslag,
            dict,
        ):
            raise TypeError(
                "Ongeldig verslagrecord in "
                f"{CURRENT_PATH} op positie "
                f"{positie}."
            )

        document_id = get_document_id(
            verslag
        )

        if not document_id:
            raise ValueError(
                "Verslagrecord zonder document-ID "
                f"op positie {positie}."
            )

        if document_id in gezien:
            raise ValueError(
                "Dubbel verslagdocument in "
                f"{CURRENT_PATH}: {document_id}"
            )

        gezien.add(
            document_id
        )

        verslagen.append(
            verslag
        )

    return verslagen


# ============================================================
# Bestaande cache laden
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
            "Nog geen bestaande verslagcache "
            "gevonden."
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

    if not isinstance(
        verslagen,
        list,
    ):
        raise TypeError(
            f"Het veld 'verslagen' in "
            f"{CACHE_PATH} moet een lijst zijn."
        )

    index = {}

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

        document_id = get_document_id(
            verslag
        )

        if not document_id:
            raise ValueError(
                "Cacherecord zonder document-ID "
                f"op positie {positie}."
            )

        if document_id in index:
            raise ValueError(
                "Dubbel document-ID in "
                "verslagen_cache.json: "
                f"{document_id}"
            )

        index[
            document_id
        ] = verslag

    return index


# ============================================================
# Controle of resolved data aanwezig is
# ============================================================

def bepaal_resolutiestatus(
    verslag,
):
    """
    Classificeert het cached eindresultaat.

    Een verslag kan geldig verwerkt zijn zonder dat er
    geagendeerde zaken zijn gevonden. Dat is eerder in de
    pipeline een inhoudelijk relevante uitkomst geweest.

    Daarom maken we onderscheid tussen:
    - resolved_met_zaken;
    - verwerkt_zonder_zaken;
    - onvolledig.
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
    Voegt de huidige resolved verslagrecords samen met de
    bestaande cache.

    Het huidige record wint altijd bij hetzelfde Document.Id.
    Daarmee kan een recent opnieuw verwerkt verslag een oudere
    cacheversie vervangen.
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
    Houdt de verslagcache begrensd.

    We bewaren minimaal de huidige monitorperiode.

    Een verslag zonder geldige datum wordt niet stilzwijgend
    verwijderd; dat record blijft in de cache en wordt in de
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
# Cache-uitvoer maken
# ============================================================

def maak_cache_output(
    cache_index,
):
    """
    Maakt de persistente JSON-structuur.
    """

    verslagen = list(
        cache_index.values()
    )

    # Nieuwste verslag eerst.
    verslagen.sort(
        key=lambda item: (
            item.get(
                "datum"
            )
            or ""
        ),
        reverse=True,
    )

    status_telling = {
        "resolved_met_zaken": 0,
        "verwerkt_zonder_zaken": 0,
        "onvolledig": 0,
    }

    for verslag in verslagen:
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
            verslagen
        ),

        "samenvatting": (
            status_telling
        ),

        "verslagen": verslagen,
    }


# ============================================================
# Harde controles
# ============================================================

def controleer_cache(
    output,
):
    """
    Controleert dat de gemaakte cache intern consistent is.
    """

    verslagen = output.get(
        "verslagen",
        [],
    )

    verwacht_aantal = output.get(
        "aantal_verslagen"
    )

    if (
        verwacht_aantal
        != len(verslagen)
    ):
        raise RuntimeError(
            "Cachecontrole mislukt: "
            "aantal_verslagen komt niet overeen "
            "met de werkelijk opgeslagen lijst."
        )

    ids = []

    for verslag in verslagen:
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
    Toont alleen de productie-relevante cachecijfers.
    """

    print()
    print("=" * 80)
    print(
        "VERSLAGENCACHE BIJWERKEN"
    )
    print("=" * 80)

    print(
        f"Cache voor run             : "
        f"{oude_cache_count}"
    )

    print(
        f"Records huidige run        : "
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
        f"Verslagen in cache         : "
        f"{output['aantal_verslagen']}"
    )

    print()
    print(
        "Status huidige run:"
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
        f"Inlezen resolved verslagen: "
        f"{CURRENT_PATH}"
    )

    print(
        f"Inlezen bestaande cache   : "
        f"{CACHE_PATH}"
    )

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
    ) = (
        verwijder_buiten_bewaarperiode(
            gecombineerde_cache
        )
    )

    output = maak_cache_output(
        begrensde_cache
    )

    controleer_cache(
        output
    )

    write_json(
        CACHE_PATH,
        output,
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
        f"Verslagen in cache    : "
        f"{output['aantal_verslagen']}"
    )

    print(
        "Resolved met zaken   : "
        f"{output['samenvatting'].get('resolved_met_zaken', 0)}"
    )

    print(
        "Verwerkt zonder zaken: "
        f"{output['samenvatting'].get('verwerkt_zonder_zaken', 0)}"
    )

    print(
        "Onvolledig           : "
        f"{output['samenvatting'].get('onvolledig', 0)}"
    )

    print()

    print(
        f"Cache opgeslagen in "
        f"{CACHE_PATH}"
    )


if __name__ == "__main__":
    main()
