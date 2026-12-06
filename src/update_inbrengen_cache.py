import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path


DATA_DIR = Path("data")

CURRENT_PATH = DATA_DIR / "inbrengen.json"
CACHE_PATH = DATA_DIR / "inbrengen_cache.json"
HISTORY_PATH = DATA_DIR / "match_history.json"

CACHE_VERSIE = 1
BEWAARDAGEN = 730


def load_json(path, required=True):
    if not path.exists():
        if required:
            raise FileNotFoundError(
                f"Vereist bestand ontbreekt: {path}"
            )
        return None

    return json.loads(
        path.read_text(
            encoding="utf-8"
        )
    )


def write_json(path, data):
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


def normaliseer_id(waarde):
    if waarde is None:
        return None

    waarde = str(
        waarde
    ).strip().lower()

    return waarde or None


def parse_datum(waarde):
    if not waarde:
        return None

    try:
        return datetime.fromisoformat(
            str(waarde).replace(
                "Z",
                "+00:00",
            )
        ).date()

    except ValueError:
        return None


def historie_ids():
    data = load_json(
        HISTORY_PATH,
        required=False,
    )

    if data is None:
        return set()

    matches = data.get(
        "matches",
        [],
    )

    return {
        normaliseer_id(
            match.get(
                "inbreng_document_id"
            )
        )
        for match in matches
        if normaliseer_id(
            match.get(
                "inbreng_document_id"
            )
        )
    }


def laad_cache():
    data = load_json(
        CACHE_PATH,
        required=False,
    )

    if data is None:
        return {}

    if not isinstance(data, dict):
        raise TypeError(
            f"{CACHE_PATH} moet een object bevatten."
        )

    if data.get("versie") != CACHE_VERSIE:
        raise ValueError(
            "Onverwachte versie van inbrengen_cache.json."
        )

    records = data.get(
        "inbrengen",
        [],
    )

    return {
        normaliseer_id(
            record.get(
                "document_id"
            )
        ): record
        for record in records
        if normaliseer_id(
            record.get(
                "document_id"
            )
        )
    }


def main():
    huidige_records = load_json(
        CURRENT_PATH
    )

    if not isinstance(
        huidige_records,
        list,
    ):
        raise TypeError(
            f"{CURRENT_PATH} moet een lijst bevatten."
        )

    cache_index = laad_cache()
    historische_ids = historie_ids()

    oude_cache_count = len(
        cache_index
    )

    # Huidige records vervangen eerdere cacheversies van
    # hetzelfde Document.Id.
    for record in huidige_records:
        document_id = normaliseer_id(
            record.get(
                "document_id"
            )
        )

        if not document_id:
            continue

        cache_index[
            document_id
        ] = record

    ondergrens = (
        date.today()
        - timedelta(
            days=BEWAARDAGEN
        )
    )

    actieve_records = []

    verwijderd_historisch = 0
    verwijderd_oud = 0

    for document_id, record in (
        cache_index.items()
    ):
        if document_id in historische_ids:
            verwijderd_historisch += 1
            continue

        documentdatum = parse_datum(
            record.get(
                "datum"
            )
        )

        if (
            documentdatum is not None
            and documentdatum < ondergrens
        ):
            verwijderd_oud += 1
            continue

        actieve_records.append(
            record
        )

    actieve_records.sort(
        key=lambda item: (
            item.get("datum") or ""
        ),
        reverse=True,
    )

    nu = datetime.now(
        timezone.utc
    ).isoformat()

    output = {
        "versie": CACHE_VERSIE,
        "bijgewerkt_op": nu,
        "bewaarperiode_dagen": BEWAARDAGEN,
        "aantal_inbrengen": len(
            actieve_records
        ),
        "inbrengen": actieve_records,
    }

    write_json(
        CACHE_PATH,
        output,
    )

    print("=" * 80)
    print("INBRENGENCACHE BIJWERKEN")
    print("=" * 80)

    print(
        f"Cache voor run          : {oude_cache_count}"
    )

    print(
        f"Records huidige run     : {len(huidige_records)}"
    )

    print(
        f"Historisch verwijderd   : {verwijderd_historisch}"
    )

    print(
        f"Buiten periode verwijderd: {verwijderd_oud}"
    )

    print(
        f"Actief in cache         : {len(actieve_records)}"
    )

    print()
    print(
        f"Cache opgeslagen in {CACHE_PATH}"
    )


if __name__ == "__main__":
    main()
