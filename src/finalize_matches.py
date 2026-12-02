import json
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


# ============================================================================
# Configuratie
# ============================================================================

DATA_DIR = Path("data")

INBRENGEN_CANDIDATES = [
    DATA_DIR / "inbrengen_final.json",
    DATA_DIR / "inbrengen.json",
]

EXACT_MATCH_CANDIDATES = [
    DATA_DIR / "matches.json",
    DATA_DIR / "overleggen_matches.json",
    DATA_DIR / "matched_overleggen.json",
]

AI_ASSESSMENT_CANDIDATES = [
    DATA_DIR / "ai_assessments.json",
    DATA_DIR / "ai_matches.json",
    DATA_DIR / "ai_results.json",
]

OUTPUT_PATH = DATA_DIR / "final_matches.json"
OPENSTAAND_PATH = DATA_DIR / "openstaande_overleggen.json"

# Alleen een expliciet positieve AI-beoordeling met voldoende zekerheid
# mag een inbreng als beantwoord markeren.
ACCEPTED_AI_CONFIDENCE = {
    "hoog",
    "high",
}

POSITIVE_AI_STATUSES = {
    "beantwoord_ai",
    "ai_match",
    "match",
    "matched",
    "zelfde_overleg",
    "same_consultation",
    "beantwoord",
    "answered",
    "true",
    "ja",
    "yes",
}

EXACT_MATCH_STATUSES = {
    "beantwoord_exact",
    "exact_match",
    "matched",
    "beantwoord",
    "answered",
}


# ============================================================================
# JSON-helpers
# ============================================================================

def load_json(path: Path) -> Any:
    """
    Leest een JSON-bestand.
    """

    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise FileNotFoundError(
            f"Vereist bestand niet gevonden: {path}"
        ) from exc

    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Ongeldige JSON in {path}: "
            f"regel {exc.lineno}, kolom {exc.colno}: {exc.msg}"
        ) from exc


def find_existing_path(
    candidates: list[Path],
    required: bool = True,
) -> Path | None:
    """
    Geeft het eerste bestaande bestand uit een lijst terug.
    """

    for path in candidates:
        if path.exists():
            return path

    if required:
        options = "\n".join(f"  - {path}" for path in candidates)

        raise FileNotFoundError(
            "Geen geschikt invoerbestand gevonden. "
            "Gecontroleerde paden:\n"
            f"{options}"
        )

    return None


def extract_list(
    data: Any,
    possible_keys: tuple[str, ...],
    source_name: str,
) -> list[dict]:
    """
    Normaliseert verschillende mogelijke JSON-topstructuren naar een lijst.

    Ondersteund:
    - een JSON-lijst;
    - een object met bijvoorbeeld 'inbrengen';
    - een object met bijvoorbeeld 'matches' of 'results'.
    """

    if isinstance(data, list):
        return [
            item
            for item in data
            if isinstance(item, dict)
        ]

    if isinstance(data, dict):
        for key in possible_keys:
            value = data.get(key)

            if isinstance(value, list):
                return [
                    item
                    for item in value
                    if isinstance(item, dict)
                ]

    raise ValueError(
        f"Onverwachte JSON-structuur in {source_name}. "
        "Verwacht een lijst of een object met een van deze velden: "
        f"{', '.join(possible_keys)}"
    )


def first_present(
    item: dict,
    paths: tuple[tuple[str, ...], ...],
    default: Any = None,
) -> Any:
    """
    Zoekt achtereenvolgens in mogelijke geneste veldpaden.

    Voorbeeld:
        first_present(
            item,
            (
                ("inbreng_document_id",),
                ("inbreng", "document_id"),
            )
        )
    """

    for path in paths:
        current: Any = item
        found = True

        for key in path:
            if not isinstance(current, dict) or key not in current:
                found = False
                break

            current = current[key]

        if found and current not in (None, ""):
            return current

    return default


def normalize_text(value: Any) -> str:
    """
    Zet waarden om naar een gestandaardiseerde kleine tekstwaarde.
    """

    if value is None:
        return ""

    if isinstance(value, bool):
        return "true" if value else "false"

    return str(value).strip().lower()


def normalize_id(value: Any) -> str | None:
    """
    Normaliseert een document-ID naar een vergelijkbare string.
    """

    if value is None:
        return None

    normalized = str(value).strip().lower()

    return normalized or None


# ============================================================================
# Identifiers ophalen
# ============================================================================

INBRENG_ID_PATHS = (
    ("inbreng_document_id",),
    ("inbreng_id",),
    ("document_id",),
    ("inbreng", "document_id"),
    ("inbreng", "id"),
    ("inbreng", "Id"),
)

VERSLAG_ID_PATHS = (
    ("verslag_document_id",),
    ("verslag_id",),
    ("antwoord_document_id",),
    ("verslag", "document_id"),
    ("verslag", "id"),
    ("verslag", "Id"),
)


def get_inbreng_id(item: dict) -> str | None:
    return normalize_id(
        first_present(item, INBRENG_ID_PATHS)
    )


def get_verslag_id(item: dict) -> str | None:
    return normalize_id(
        first_present(item, VERSLAG_ID_PATHS)
    )


# ============================================================================
# Datums
# ============================================================================

def parse_date(value: Any) -> date | None:
    """
    Ondersteunt onder meer:
    - 2026-11-24
    - 2026-11-24T00:00:00
    - 2026-11-24T00:00:00Z
    - 24-11-2026
    """

    if not value:
        return None

    text = str(value).strip()

    formats = (
        "%Y-%m-%d",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M:%S.%f",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S.%fZ",
        "%d-%m-%Y",
    )

    for fmt in formats:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass

    # Ondersteun ook ISO-waarden met tijdzone.
    try:
        return datetime.fromisoformat(
            text.replace("Z", "+00:00")
        ).date()
    except ValueError:
        return None


def get_inbreng_date(inbreng: dict) -> date | None:
    value = first_present(
        inbreng,
        (
            ("datum",),
            ("documentdatum",),
            ("inbrengdatum",),
            ("Date",),
            ("Datum",),
        ),
    )

    return parse_date(value)


def calculate_days_open(inbreng: dict) -> int | None:
    inbreng_date = get_inbreng_date(inbreng)

    if inbreng_date is None:
        return None

    return max(0, (date.today() - inbreng_date).days)


# ============================================================================
# Exacte matches normaliseren
# ============================================================================

def exact_match_is_positive(match: dict) -> bool:
    """
    Bepaalt of een record een positieve deterministische match beschrijft.

    Een expliciet false-resultaat wint altijd.
    Als geen status aanwezig is, geldt de aanwezigheid van een verslag-ID
    als positieve match. Daarmee ondersteunen we ook bestanden die alleen
    gevonden matches bevatten.
    """

    explicit_boolean = first_present(
        match,
        (
            ("is_match",),
            ("matched",),
            ("beantwoord",),
            ("exact_match",),
        ),
    )

    if explicit_boolean is not None:
        if isinstance(explicit_boolean, bool):
            return explicit_boolean

        normalized = normalize_text(explicit_boolean)

        if normalized in {"false", "nee", "no", "0"}:
            return False

        if normalized in {"true", "ja", "yes", "1"}:
            return True

    status = normalize_text(
        first_present(
            match,
            (
                ("status",),
                ("match_status",),
                ("resultaat",),
            ),
        )
    )

    if status:
        return status in EXACT_MATCH_STATUSES

    return get_verslag_id(match) is not None


def build_exact_match_index(
    matches: list[dict],
) -> dict[str, list[dict]]:
    """
    Groepeert positieve exacte matches per inbreng-ID.
    """

    index: dict[str, list[dict]] = {}

    for position, match in enumerate(matches, start=1):
        inbreng_id = get_inbreng_id(match)

        if inbreng_id is None:
            print(
                "WAARSCHUWING: exacte match overgeslagen, "
                f"geen inbreng-ID gevonden op positie {position}."
            )
            continue

        if not exact_match_is_positive(match):
            continue

        index.setdefault(inbreng_id, []).append(match)

    return index


# ============================================================================
# AI-beoordelingen normaliseren
# ============================================================================

def get_ai_decision(assessment: dict) -> bool:
    """
    Leest een positieve/negatieve AI-beslissing uit verschillende mogelijke
    veldnamen.
    """

    value = first_present(
        assessment,
        (
            ("zelfde_overleg",),
            ("same_consultation",),
            ("is_match",),
            ("match",),
            ("beantwoord",),
            ("resultaat",),
            ("decision",),
            ("status",),
            ("beoordeling",),
        ),
    )

    if isinstance(value, bool):
        return value

    normalized = normalize_text(value)

    return normalized in POSITIVE_AI_STATUSES


def get_ai_confidence(assessment: dict) -> str:
    return normalize_text(
        first_present(
            assessment,
            (
                ("zekerheid",),
                ("confidence",),
                ("confidence_level",),
            ),
            default="",
        )
    )


def ai_assessment_is_accepted(assessment: dict) -> bool:
    """
    Een AI-beoordeling wordt alleen geaccepteerd als:
    1. het model expliciet een match vaststelt; en
    2. de zekerheid 'hoog' of 'high' is.

    Ontbrekende zekerheid wordt dus niet stilzwijgend geaccepteerd.
    """

    if not get_ai_decision(assessment):
        return False

    confidence = get_ai_confidence(assessment)

    return confidence in ACCEPTED_AI_CONFIDENCE


def build_ai_match_index(
    assessments: list[dict],
) -> dict[str, list[dict]]:
    """
    Groepeert geaccepteerde AI-matches per inbreng-ID.
    """

    index: dict[str, list[dict]] = {}

    for position, assessment in enumerate(assessments, start=1):
        inbreng_id = get_inbreng_id(assessment)

        if inbreng_id is None:
            print(
                "WAARSCHUWING: AI-beoordeling overgeslagen, "
                f"geen inbreng-ID gevonden op positie {position}."
            )
            continue

        if not ai_assessment_is_accepted(assessment):
            continue

        index.setdefault(inbreng_id, []).append(assessment)

    return index


# ============================================================================
# Matchinformatie bouwen
# ============================================================================

def get_match_reason(item: dict) -> Any:
    return first_present(
        item,
        (
            ("matchreden",),
            ("match_reason",),
            ("reden",),
            ("motivering",),
            ("reasoning",),
            ("toelichting",),
        ),
    )


def get_evidence(item: t:
    """
    Neemt beschikbaar bewijs over zonder nieuwe conclusies te construeren.
    """

    return {
        "overlap_zaak_ids": first_present(
            item,
            (
                ("overlap_zaak_ids",),
                ("gemeenschappelijke_zaak_ids",),
                ("matching_zaak_ids",),
            ),
            default=[],
        ),
        "overlap_kamerstuknummers": first_present(
            item,
            (
                ("overlap_kamerstuknummers",),
                ("matching_kamerstuknummers",),
            ),
            default=[],
        ),
        "bewijs_inbreng": first_present(
            item,
            (
                ("bewijs_inbreng",),
                ("evidence_inbreng",),
            ),
            default=[],
        ),
        "bewijs_verslag": first_present(
            item,
            (
                ("bewijs_verslag",),
                ("evidence_verslag",),
            ),
            default=[],
        ),
    }


def compact_match_record(
    item: dict,
    method: str,
) -> dict:
    """
    Bouwt één compacte matchverwijzing.
    """

    return {
        "verslag_document_id": first_present(
            item,
            VERSLAG_ID_PATHS,
        ),
        "verslag_documentnummer": first_present(
            item,
            (
                ("verslag_documentnummer",),
                ("verslag", "documentnummer"),
                ("verslag", "nummer"),
                ("verslag", "Nummer"),
            ),
        ),
        "verslag_titel": first_present(
            item,
            (
                ("verslag_titel",),
                ("verslag", "titel"),
                ("verslag", "onderwerp"),
                ("verslag", "Titel"),
            ),
        ),
        "verslag_datum": first_present(
            item,
            (
                ("verslag_datum",),
                ("verslag", "datum"),
                ("verslag", "documentdatum"),
                ("verslag", "Datum"),
            ),
        ),
        "methode": method,
        "zekerheid": (
            get_ai_confidence(item)
            if method == "ai"
            else "exact"
        ),
        "motivering": get_match_reason(item),
        "bewijs": get_evidence(item),
    }


# ============================================================================
# Definitieve records
# ============================================================================

def build_final_record(
    inbreng: dict,
    exact_matches: list[dict],
    ai_matches: list[dict],
) -> dict:
    """
    Prioriteit:
    1. exacte match;
    2. geaccepteerde AI-match;
    3. geen antwoord gevonden.

    AI overschrijft dus nooit een al gevonden exacte match.
    """

    result = dict(inbreng)

    if exact_matches:
        status = "beantwoord_exact"
        selected_matches = [
            compact_match_record(match, "exact")
            for match in exact_matches
        ]
        match_method = "exact"

    elif ai_matches:
        status = "beantwoord_ai"
        selected_matches = [
            compact_match_record(match, "ai")
            for match in ai_matches
        ]
        match_method = "ai"

    else:
        status = "geen_antwoord_gevonden"
        selected_matches = []
        match_method = None

    result["definitieve_status"] = status
    result["matchmethode"] = match_method
    result["matches"] = selected_matches
    result["aantal_matches"] = len(selected_matches)
    result["dagen_open"] = (
        calculate_days_open(inbreng)
        if status == "geen_antwoord_gevonden"
        else None
    )

    return result


# ============================================================================
# Validatie
# ============================================================================

def validate_unique_inbrengen(inbrengen: list[dict]) -> None:
    ids: list[str] = []
    missing_positions: list[int] = []

    for position, inbreng in enumerate(inbrengen, start=1):
        inbreng_id = get_inbreng_id(inbreng)

        if inbreng_id is None:
            missing_positions.append(position)
        else:
            ids.append(inbreng_id)

    if missing_positions:
        positions = ", ".join(
            str(position)
            for position in missing_positions[:20]
        )

        raise ValueError(
            "Niet alle inbrengen hebben een document-ID. "
            f"Ontbrekend op positie(s): {positions}"
        )

    counts = Counter(ids)
    duplicates = sorted(
        inbreng_id
        for inbreng_id, count in counts.items()
        if count > 1
    )

    if duplicates:
        preview = ", ".join(duplicates[:10])

        raise ValueError(
            "Dubbele inbreng-ID's aangetroffen: "
            f"{preview}"
        )


# ============================================================================
# Main
# ============================================================================

def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    inbrengen_path = find_existing_path(
        INBRENGEN_CANDIDATES,
        required=True,
    )
    exact_matches_path = find_existing_path(
        EXACT_MATCH_CANDIDATES,
        required=True,
    )
    ai_assessments_path = find_existing_path(
        AI_ASSESSMENT_CANDIDATES,
        required=False,
    )

    print("=" * 80)
    print("DEFINITIEVE MATCHES SAMENSTELLEN")
    print("=" * 80)
    print(f"Inbrengenbestand      : {inbrengen_path}")
    print(f"Exacte matches        : {exact_matches_path}")
    print(
        "AI-beoordelingen      : "
        f"{ai_assessments_path or 'niet gevonden; lege AI-set gebruikt'}"
    )
    print()

    inbrengen = extract_list(
        load_json(inbrengen_path),
        (
            "inbrengen",
            "results",
            "items",
            "data",
        ),
        str(inbrengen_path),
    )

    exact_matches = extract_list(
        load_json(exact_matches_path),
        (
            "matches",
            "results",
            "overleggen",
            "items",
            "data",
        ),
        str(exact_matches_path),
    )

    if ai_assessments_path:
        ai_assessments = extract_list(
            load_json(ai_assessments_path),
            (
                "assessments",
                "matches",
                "results",
                "beoordelingen",
                "items",
                "data",
            ),
            str(ai_assessments_path),
        )
    else:
        ai_assessments = []

    validate_unique_inbrengen(inbrengen)

    exact_index = build_exact_match_index(exact_matches)
    ai_index = build_ai_match_index(ai_assessments)

    final_records: list[dict] = []

    for inbreng in inbrengen:
        inbreng_id = get_inbreng_id(inbreng)

        final_record = build_final_record(
            inbreng=inbreng,
            exact_matches=exact_index.get(inbreng_id, []),
            ai_matches=ai_index.get(inbreng_id, []),
        )

        final_records.append(final_record)

    # Openstaande inbrengen: oudste eerst.
    openstaande_records = [
        record
        for record in final_records
        if record["definitieve_status"] == "geen_antwoord_gevonden"
    ]

    openstaande_records.sort(
        key=lambda item: (
            item.get("dagen_open") is None,
            -(item.get("dagen_open") or 0),
            str(item.get("documentnummer") or ""),
        )
    )

    generated_at = datetime.now(timezone.utc).isoformat()

    status_counts = Counter(
        record["definitieve_status"]
        for record in final_records
    )

    final_output = {
        "gegenereerd_op": generated_at,
        "aantal_inbrengen": len(final_records),
        "samenvatting": {
            "beantwoord_exact": status_counts.get(
                "beantwoord_exact",
                0,
            ),
            "beantwoord_ai": status_counts.get(
                "beantwoord_ai",
                0,
            ),
            "geen_antwoord_gevonden": status_counts.get(
                "geen_antwoord_gevonden",
                0,
            ),
        },
        "inbrengen": final_records,
    }

    openstaand_output = {
        "gegenereerd_op": generated_at,
        "aantal_openstaand": len(openstaande_records),
        "inbrengen": openstaande_records,
    }

    OUTPUT_PATH.write_text(
        json.dumps(
            final_output,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    OPENSTAAND_PATH.write_text(
        json.dumps(
            openstaand_output,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print("RESULTAAT")
    print("-" * 80)
    print(f"Inbrengen totaal      : {len(final_records)}")
    print(
        "Beantwoord exact      : "
        f"{status_counts.get('beantwoord_exact', 0)}"
    )
    print(
        "Beantwoord via AI     : "
        f"{status_counts.get('beantwoord_ai', 0)}"
    )
    print(
        "Geen antwoord gevonden: "
        f"{status_counts.get('geen_antwoord_gevonden', 0)}"
    )
    print()
    print(f"Volledig resultaat    : {OUTPUT_PATH}")
    print(f"Openstaand overzicht  : {OPENSTAAND_PATH}")


if __name__ == "__main__":
    main()
