import json
from collections import Counter
from pathlib import Path


# ============================================================
# Configuratie
# ============================================================

INBRENGEN_PATH = Path(
    "data/inbrengen.json"
)

HISTORY_PATH = Path(
    "data/match_history.json"
)

OUTPUT_PATH = Path(
    "data/inbrengen_actief.json"
)

# Alleen deze historische statussen betekenen dat een inbreng
# permanent uit de actieve verwerkingsstroom mag verdwijnen.
PERMANENTE_STATUSSEN = {
    "beantwoord_exact",
    "beantwoord_vragenmatch",
}


# ============================================================
# JSON helpers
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
# ID-normalisatie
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


def get_inbreng_id(
    inbreng,
):
    """
    Haalt het Document.Id uit een record uit inbrengen.json.
    """

    return normaliseer_id(
        inbreng.get(
            "document_id"
        )
        or inbreng.get(
            "inbreng_document_id"
        )
    )


def get_history_inbreng_id(
    match,
):
    """
    Haalt het inbreng-ID uit een historisch matchrecord.
    """

    return normaliseer_id(
        match.get(
            "inbreng_document_id"
        )
    )


# ============================================================
# Inbrengen laden en valideren
# ============================================================

def laad_inbrengen():
    """
    Leest de volledige relevante inbrengpopulatie.

    Verwachte structuur:
        [
            {...},
            {...}
        ]
    """

    data = load_json(
        INBRENGEN_PATH,
        required=True,
    )

    if not isinstance(
        data,
        list,
    ):
        raise TypeError(
            f"{INBRENGEN_PATH} moet op hoofdniveau "
            "een JSON-lijst bevatten."
        )

    inbrengen = [
        item
        for item in data
        if isinstance(
            item,
            dict,
        )
    ]

    if len(inbrengen) != len(data):
        raise ValueError(
            f"{INBRENGEN_PATH} bevat items die geen "
            "JSON-object zijn."
        )

    return inbrengen


def valideer_unieke_inbrengen(
    inbrengen,
):
    """
    Controleert:
    - iedere inbreng heeft een document-ID;
    - ieder document-ID komt één keer voor.
    """

    telling = Counter()

    ontbrekend = []

    for positie, inbreng in enumerate(
        inbrengen,
        start=1,
    ):
        inbreng_id = get_inbreng_id(
            inbreng
        )

        if inbreng_id is None:
            ontbrekend.append(
                positie
            )

            continue

        telling[
            inbreng_id
        ] += 1

    if ontbrekend:
        raise ValueError(
            "Niet alle inbrengen hebben een document-ID. "
            "Ontbrekend op positie(s): "
            + ", ".join(
                str(positie)
                for positie in ontbrekend[
                    :20
                ]
            )
        )

    dubbele_ids = [
        inbreng_id
        for inbreng_id, aantal
        in telling.items()
        if aantal > 1
    ]

    if dubbele_ids:
        raise ValueError(
            "Dubbele inbreng-ID's aangetroffen in "
            f"{INBRENGEN_PATH}: "
            + ", ".join(
                dubbele_ids[
                    :10
                ]
            )
        )


# ============================================================
# Historie laden en valideren
# ============================================================

def lege_historische_index():
    """
    Bij een ontbrekende historie behandelen we alle inbrengen
    als actief.

    Dit maakt ook de allereerste workflowrun mogelijk.
    """

    return {}


def laad_historische_index():
    """
    Leest match_history.json en maakt een index:

        inbreng_document_id -> historisch matchrecord

    Alleen permanente beantwoorde statussen worden opgenomen.
    """

    data = load_json(
        HISTORY_PATH,
        required=False,
    )

    if data is None:
        print(
            "Geen match_history.json gevonden. "
            "Alle inbrengen blijven actief."
        )

        return lege_historische_index()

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

    index = {}

    overgeslagen_statussen = Counter()

    for positie, match in enumerate(
        matches,
        start=1,
    ):
        if not isinstance(
            match,
            dict,
        ):
            raise TypeError(
                "Ongeldig historisch matchrecord "
                f"op positie {positie}."
            )

        inbreng_id = get_history_inbreng_id(
            match
        )

        if inbreng_id is None:
            raise ValueError(
                "Historisch matchrecord zonder "
                "inbreng_document_id op positie "
                f"{positie}."
            )

        status = match.get(
            "status"
        )

        if (
            status
            not in PERMANENTE_STATUSSEN
        ):
            overgeslagen_statussen[
                str(status)
            ] += 1

            continue

        if inbreng_id in index:
            raise ValueError(
                "Dubbele permanente historische match "
                f"voor inbreng {inbreng_id}."
            )

        index[
            inbreng_id
        ] = match

    if overgeslagen_statussen:
        print(
            "Niet-permanente historische statussen "
            "overgeslagen:"
        )

        for status, aantal in sorted(
            overgeslagen_statussen.items()
        ):
            print(
                f"  {status}: {aantal}"
            )

    return index


# ============================================================
# Actieve inbrengen bepalen
# ============================================================

def filter_actieve_inbrengen(
    inbrengen,
    historie_index,
):
    """
    Verwijdert uitsluitend inbrengen die in de persistente
    historie al definitief zijn gematcht.

    Een inbreng zonder historische koppeling blijft actief,
    ongeacht eerdere tijdelijke of diagnostische resultaten.
    """

    actief = []

    historisch_beantwoord = []

    for inbreng in inbrengen:
        inbreng_id = get_inbreng_id(
            inbreng
        )

        historische_match = (
            historie_index.get(
                inbreng_id
            )
        )

        if historische_match is None:
            actief.append(
                inbreng
            )

            continue

        historisch_beantwoord.append(
            {
                "inbreng_document_id": (
                    inbreng_id
                ),
                "inbreng_datum": (
                    inbreng.get(
                        "datum"
                    )
                ),
                "inbreng_onderwerp": (
                    inbreng.get(
                        "onderwerp"
                    )
                ),
                "historische_status": (
                    historische_match.get(
                        "status"
                    )
                ),
                "verslag_document_id": (
                    historische_match.get(
                        "verslag_document_id"
                    )
                ),
            }
        )

    return (
        actief,
        historisch_beantwoord,
    )


# ============================================================
# Controle
# ============================================================

def controleer_resultaat(
    alle_inbrengen,
    actieve_inbrengen,
    historisch_beantwoord,
):
    """
    Harde controle dat geen inbreng verloren is gegaan.

    totaal moet exact gelijk zijn aan:
        actief + historisch beantwoord
    """

    totaal = len(
        alle_inbrengen
    )

    actief = len(
        actieve_inbrengen
    )

    historisch = len(
        historisch_beantwoord
    )

    if (
        actief
        + historisch
        != totaal
    ):
        raise RuntimeError(
            "Filtercontrole mislukt. "
            f"Totaal={totaal}, "
            f"actief={actief}, "
            f"historisch={historisch}."
        )

    actieve_ids = {
        get_inbreng_id(
            item
        )
        for item in actieve_inbrengen
    }

    historische_ids = {
        item.get(
            "inbreng_document_id"
        )
        for item in historisch_beantwoord
    }

    overlap = (
        actieve_ids
        & historische_ids
    )

    if overlap:
        raise RuntimeError(
            "Een of meer inbrengen komen zowel actief als "
            "historisch beantwoord voor: "
            + ", ".join(
                sorted(
                    overlap
                )[
                    :10
                ]
            )
        )


# ============================================================
# Diagnostiek
# ============================================================

def print_diagnostiek(
    alle_inbrengen,
    actieve_inbrengen,
    historisch_beantwoord,
    historie_index,
):
    """
    Toont de kerncijfers van de filtering.
    """

    print()
    print("=" * 80)
    print(
        "ACTIEVE INBRENGEN FILTEREN"
    )
    print("=" * 80)

    print(
        f"Inbrengen totaal          : "
        f"{len(alle_inbrengen)}"
    )

    print(
        f"Historische matches totaal: "
        f"{len(historie_index)}"
    )

    print(
        f"Historisch beantwoord "
        f"in huidige jaarset: "
        f"{len(historisch_beantwoord)}"
    )

    print(
        f"Actieve inbrengen         : "
        f"{len(actieve_inbrengen)}"
    )

    if alle_inbrengen:
        reductie = (
            len(
                historisch_beantwoord
            )
            / len(
                alle_inbrengen
            )
            * 100
        )

    else:
        reductie = 0.0

    print(
        f"Reductie zware verwerking : "
        f"{reductie:.1f}%"
    )

    statussen = Counter(
        item.get(
            "historische_status"
        )
        for item in historisch_beantwoord
    )

    if statussen:
        print()
        print(
            "Historisch beantwoorde huidige inbrengen:"
        )

        for status, aantal in sorted(
            statussen.items()
        ):
            print(
                f"  {status}: {aantal}"
            )

    print()
    print(
        "Eerste actieve inbrengen:"
    )

    if not actieve_inbrengen:
        print(
            "  GEEN"
        )

    for inbreng in actieve_inbrengen[
        :10
    ]:
        print(
            f"  {inbreng.get('datum')} | "
            f"{inbreng.get('document_id')} | "
            f"{inbreng.get('onderwerp')}"
        )


# ============================================================
# Main
# ============================================================

def main():
    print(
        f"Inlezen volledige inbrengset: "
        f"{INBRENGEN_PATH}"
    )

    print(
        f"Inlezen permanente historie: "
        f"{HISTORY_PATH}"
    )

    alle_inbrengen = (
        laad_inbrengen()
    )

    valideer_unieke_inbrengen(
        alle_inbrengen
    )

    historie_index = (
        laad_historische_index()
    )

    (
        actieve_inbrengen,
        historisch_beantwoord,
    ) = filter_actieve_inbrengen(
        inbrengen=alle_inbrengen,
        historie_index=historie_index,
    )

    controleer_resultaat(
        alle_inbrengen=(
            alle_inbrengen
        ),
        actieve_inbrengen=(
            actieve_inbrengen
        ),
        historisch_beantwoord=(
            historisch_beantwoord
        ),
    )

    write_json(
        OUTPUT_PATH,
        actieve_inbrengen,
    )

    print_diagnostiek(
        alle_inbrengen=(
            alle_inbrengen
        ),
        actieve_inbrengen=(
            actieve_inbrengen
        ),
        historisch_beantwoord=(
            historisch_beantwoord
        ),
        historie_index=(
            historie_index
        ),
    )

    print()
    print(
        f"Actieve inbrengen opgeslagen in "
        f"{OUTPUT_PATH}"
    )

    if not OUTPUT_PATH.exists():
        raise RuntimeError(
            "Outputbestand is niet aangemaakt: "
            f"{OUTPUT_PATH}"
        )


if __name__ == "__main__":
    main()
