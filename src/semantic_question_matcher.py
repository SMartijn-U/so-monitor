import json
from pathlib import Path


# ============================================================
# Configuratie
# ============================================================

INPUT_PATH = Path(
    "data/question_sets.json"
)

OUTPUT_PATH = Path(
    "data/semantic_candidates.json"
)

SEMANTISCHE_STATUS = (
    "klaar_voor_semantische_matching"
)

DEFAULT_MATCHDREMPEL = 5


# ============================================================
# JSON-helpers
# ============================================================

def load_json(
    path,
):
    """
    Leest een vereist JSON-bestand.
    """

    if not path.exists():
        raise FileNotFoundError(
            f"Vereist bestand ontbreekt: {path}"
        )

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
# Vraag-ID's
# ============================================================

def get_vraag_id(
    vraag,
):
    """
    Leest het vraag-ID uit een vraagrecord.
    """

    if not isinstance(
        vraag,
        dict,
    ):
        return None

    waarde = vraag.get(
        "vraag_id"
    )

    if not waarde:
        return None

    return str(
        waarde
    ).strip()


def indexeer_vragen(
    vragen,
    soort,
):
    """
    Maakt een index:

        vraag_id -> vraagrecord

    en controleert dat IDs uniek zijn.
    """

    if not isinstance(
        vragen,
        list,
    ):
        raise TypeError(
            f"{soort} moet een lijst zijn."
        )

    index = {}

    for positie, vraag in enumerate(
        vragen,
        start=1,
    ):
        vraag_id = get_vraag_id(
            vraag
        )

        if not vraag_id:
            raise ValueError(
                f"{soort} bevat een vraag zonder "
                f"vraag_id op positie {positie}."
            )

        if vraag_id in index:
            raise ValueError(
                f"Dubbel vraag-ID in {soort}: "
                f"{vraag_id}"
            )

        index[
            vraag_id
        ] = vraag

    return index


# ============================================================
# Bestaande deterministische matches valideren
# ============================================================

def valideer_letterlijke_matches(
    paar,
    inbreng_index,
    verslag_index,
):
    """
    Valideert de bestaande letterlijke/deterministische
    vraagmatches.

    Iedere inbrengvraag en verslagvraag mag maximaal één
    keer meetellen.
    """

    ruwe_matches = paar.get(
        "letterlijke_matches",
        [],
    )

    if not isinstance(
        ruwe_matches,
        list,
    ):
        raise TypeError(
            "letterlijke_matches moet een lijst zijn."
        )

    geldige_matches = []

    gebruikte_inbreng_ids = set()
    gebruikte_verslag_ids = set()

    for match in ruwe_matches:
        if not isinstance(
            match,
            dict,
        ):
            continue

        inbreng_id = match.get(
            "inbreng_vraag_id"
        )

        verslag_id = match.get(
            "verslag_vraag_id"
        )

        if not inbreng_id:
            continue

        if not verslag_id:
            continue

        if inbreng_id not in inbreng_index:
            continue

        if verslag_id not in verslag_index:
            continue

        if inbreng_id in gebruikte_inbreng_ids:
            continue

        if verslag_id in gebruikte_verslag_ids:
            continue

        gebruikte_inbreng_ids.add(
            inbreng_id
        )

        gebruikte_verslag_ids.add(
            verslag_id
        )

        geldige_matches.append(
            {
                "inbreng_vraag_id": (
                    inbreng_id
                ),
                "verslag_vraag_id": (
                    verslag_id
                ),
                "score": match.get(
                    "score"
                ),
            }
        )

    return geldige_matches


# ============================================================
# Reeds gebruikte vragen uitsluiten
# ============================================================

def resterende_vragen(
    vragen,
    gebruikte_ids,
):
    """
    Geeft alleen vragen terug die nog niet deterministisch
    zijn gekoppeld.
    """

    return [
        vraag
        for vraag in vragen
        if get_vraag_id(
            vraag
        )
        not in gebruikte_ids
    ]


# ============================================================
# Compacte modeltekst
# ============================================================

def vraag_naar_modeltekst(
    vraag,
):
    """
    Zet één vraag om naar compacte modeltekst.
    """

    vraag_id = get_vraag_id(
        vraag
    )

    tekst = str(
        vraag.get(
            "tekst",
            ""
        )
    ).strip()

    return (
        f"[{vraag_id}] {tekst}"
    )


def vragen_naar_modeltekst(
    vragen,
):
    """
    Zet een lijst vragen om naar een compact tekstblok.
    """

    return "\n\n".join(
        vraag_naar_modeltekst(
            vraag
        )
        for vraag in vragen
    )


# ============================================================
# Eén kandidaat voorbereiden
# ============================================================

def prepare_semantic_candidate(
    paar,
    matchdrempel,
):
    """
    Bereidt één kandidaatpaar voor op semantische matching.
    """

    inbrengvragen = paar.get(
        "inbrengvragen",
        [],
    )

    verslagvragen = paar.get(
        "verslagvragen",
        [],
    )

    inbreng_index = indexeer_vragen(
        inbrengvragen,
        "inbrengvragen",
    )

    verslag_index = indexeer_vragen(
        verslagvragen,
        "verslagvragen",
    )

    deterministische_matches = (
        valideer_letterlijke_matches(
            paar=paar,
            inbreng_index=inbreng_index,
            verslag_index=verslag_index,
        )
    )

    gebruikte_inbreng_ids = {
        match[
            "inbreng_vraag_id"
        ]
        for match in deterministische_matches
    }

    gebruikte_verslag_ids = {
        match[
            "verslag_vraag_id"
        ]
        for match in deterministische_matches
    }

    resterende_inbrengvragen = (
        resterende_vragen(
            inbrengvragen,
            gebruikte_inbreng_ids,
        )
    )

    resterende_verslagvragen = (
        resterende_vragen(
            verslagvragen,
            gebruikte_verslag_ids,
        )
    )

    aantal_deterministisch = len(
        deterministische_matches
    )

    nog_nodig = max(
        0,
        matchdrempel
        - aantal_deterministisch,
    )

    return {
        "inbreng_document_id": (
            paar.get(
                "inbreng_document_id"
            )
        ),

        "verslag_document_id": (
            paar.get(
                "verslag_document_id"
            )
        ),

        "verslag_documentnummer": (
            paar.get(
                "verslag_documentnummer"
            )
        ),

        "inbreng_onderwerp": (
            paar.get(
                "inbreng_onderwerp"
            )
        ),

        "verslag_onderwerp": (
            paar.get(
                "verslag_onderwerp"
            )
        ),

        "kandidaatscore": (
            paar.get(
                "kandidaatscore"
            )
        ),

        "matchdrempel": (
            matchdrempel
        ),

        "aantal_deterministische_matches": (
            aantal_deterministisch
        ),

        "nog_nodig": (
            nog_nodig
        ),

        "deterministische_matches": (
            deterministische_matches
        ),

        "aantal_resterende_inbrengvragen": (
            len(
                resterende_inbrengvragen
            )
        ),

        "aantal_resterende_verslagvragen": (
            len(
                resterende_verslagvragen
            )
        ),

        "resterende_inbrengvragen": (
            resterende_inbrengvragen
        ),

        "resterende_verslagvragen": (
            resterende_verslagvragen
        ),

        "inbreng_modeltekst": (
            vragen_naar_modeltekst(
                resterende_inbrengvragen
            )
        ),

        "verslag_modeltekst": (
            vragen_naar_modeltekst(
                resterende_verslagvragen
            )
        ),
    }


# ============================================================
# Diagnostiek
# ============================================================

def print_candidate(
    kandidaat,
):
    """
    Print de informatie die we nodig hebben om vóór de
    eerste AI-call te controleren of de input logisch is.
    """

    print()
    print("=" * 80)

    print(
        f"Inbreng : "
        f"{kandidaat.get('inbreng_onderwerp')}"
    )

    print(
        f"Verslag : "
        f"{kandidaat.get('verslag_onderwerp')}"
    )

    print(
        f"Verslagnummer       : "
        f"{kandidaat.get('verslag_documentnummer')}"
    )

    print(
        f"Kandidaatscore      : "
        f"{kandidaat.get('kandidaatscore')}"
    )

    print(
        f"Matchdrempel        : "
        f"{kandidaat.get('matchdrempel')}"
    )

    print(
        f"Deterministisch     : "
        f"{kandidaat.get('aantal_deterministische_matches')}"
    )

    print(
        f"Nog nodig           : "
        f"{kandidaat.get('nog_nodig')}"
    )

    print(
        f"Resterende inbreng  : "
        f"{kandidaat.get('aantal_resterende_inbrengvragen')}"
    )

    print(
        f"Resterende verslag  : "
        f"{kandidaat.get('aantal_resterende_verslagvragen')}"
    )

    print()
    print(
        "Eerste resterende inbrengvragen:"
    )

    for vraag in kandidaat.get(
        "resterende_inbrengvragen",
        [],
    )[:3]:
        print(
            f"  [{get_vraag_id(vraag)}] "
            f"{str(vraag.get('tekst', ''))[:300]}"
        )

    print()
    print(
        "Eerste resterende verslagvragen:"
    )

    for vraag in kandidaat.get(
        "resterende_verslagvragen",
        [],
    )[:3]:
        print(
            f"  [{get_vraag_id(vraag)}] "
            f"{str(vraag.get('tekst', ''))[:300]}"
        )


# ============================================================
# Main
# ============================================================

def main():
    print(
        f"Inlezen van {INPUT_PATH}..."
    )

    data = load_json(
        INPUT_PATH
    )

    if not isinstance(
        data,
        dict,
    ):
        raise TypeError(
            f"{INPUT_PATH} moet op hoofdniveau "
            "een JSON-object bevatten."
        )

    paren = data.get(
        "paren",
        [],
    )

    if not isinstance(
        paren,
        list,
    ):
        raise TypeError(
            "Het veld 'paren' moet een lijst zijn."
        )

    matchdrempel = data.get(
        "matchdrempel",
        DEFAULT_MATCHDREMPEL,
    )

    if not isinstance(
        matchdrempel,
        int,
    ):
        raise TypeError(
            "matchdrempel moet een geheel getal zijn."
        )

    if matchdrempel < 1:
        raise ValueError(
            "matchdrempel moet minimaal 1 zijn."
        )

    semantische_paren = [
        paar
        for paar in paren
        if (
            isinstance(
                paar,
                dict,
            )
            and paar.get(
                "status"
            )
            == SEMANTISCHE_STATUS
        )
    ]

    print(
        f"Vraagparen totaal          : "
        f"{len(paren)}"
    )

    print(
        f"Voor semantische matching  : "
        f"{len(semantische_paren)}"
    )

    print(
        f"Matchdrempel               : "
        f"{matchdrempel}"
    )

    kandidaten = []

    for index, paar in enumerate(
        semantische_paren,
        start=1,
    ):
        print()
        print(
            f"[{index}/{len(semantische_paren)}] "
            "Semantische kandidaat voorbereiden..."
        )

        kandidaat = (
            prepare_semantic_candidate(
                paar=paar,
                matchdrempel=matchdrempel,
            )
        )

        kandidaten.append(
            kandidaat
        )

        print_candidate(
            kandidaat
        )

    output = {
        "matchdrempel": (
            matchdrempel
        ),
        "aantal_kandidaten": len(
            kandidaten
        ),
        "kandidaten": kandidaten,
    }

    write_json(
        OUTPUT_PATH,
        output,
    )

    print()
    print("=" * 80)
    print("SAMENVATTING")
    print("=" * 80)

    print(
        f"Semantische kandidaten : "
        f"{len(kandidaten)}"
    )

    totaal_deterministisch = sum(
        kandidaat[
            "aantal_deterministische_matches"
        ]
        for kandidaat in kandidaten
    )

    print(
        f"Deterministische matches: "
        f"{totaal_deterministisch}"
    )

    print()

    print(
        f"Kandidaten opgeslagen in "
        f"{OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
