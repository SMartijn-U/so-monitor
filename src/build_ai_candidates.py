import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from difflib import SequenceMatcher


# ============================================================
# Configuratie
# ============================================================

MATCHES_PATH = Path(
    "data/matches.json"
)

VERSLAGEN_PATH = Path(
    "data/verslagen_met_zaken.json"
)

OUTPUT_PATH = Path(
    "data/ai_candidates.json"
)

# Alleen verslagen binnen deze periode na de inbreng.
MAX_DAGEN_NA_INBRENG = 60

# Hoogstens dit aantal kandidaat-verslagen per inbreng.
TOP_N = 3

# Zeer lage ondergrens. De score wordt alleen gebruikt voor
# kandidaatselectie, niet om te beslissen dat iets beantwoord is.
MIN_SCORE = 0.10


# ============================================================
# Datums
# ============================================================

def parse_datum(waarde):
    if not waarde:
        return None

    return datetime.fromisoformat(
        str(waarde).replace(
            "Z",
            "+00:00",
        )
    )


# ============================================================
# Tekst normaliseren
# ============================================================

STOPWOORDEN = {
    "de",
    "het",
    "een",
    "van",
    "voor",
    "over",
    "op",
    "in",
    "en",
    "of",
    "aan",
    "met",
    "inzake",
    "betreffende",
    "verslag",
    "schriftelijk",
    "overleg",
    "inbreng",
    "kamerstuk",

    # generieke parlementaire formuleringen
    "geannoteerde",
    "agenda",
    "raad",
    "formele",
    "informele",
    "o.a.",
    "d.d.",
}


def normaliseer_tekst(tekst):
    """
    Maakt Onderwerp/Titel geschikt voor een eenvoudige
    tekstuele voorselectie.
    """

    if not tekst:
        return ""

    tekst = tekst.lower()

    # Datums zijn nuttig als tijdsfilter, maar slecht als
    # inhoudelijke overeenkomstscore. Veel verschillende
    # overleggen vinden immers rond dezelfde data plaats.
    tekst = re.sub(
        r"\b20\d{2}\b",
        " ",
        tekst,
    )

    tekst = re.sub(
        r"\b\d{1,2}\b",
        " ",
        tekst,
    )
    
    tekst = re.sub(
        r"\bkamerstuk\b",
        " ",
        tekst,
    )

    tekst = re.sub(
        r"\b\d{4,6}(?:-[a-z0-9]+){0,2}\b",
        " ",
        tekst,
    )

    tekst = re.sub(
        r"[^a-zà-ÿ0-9]+",
        " ",
        tekst,
    )

    woorden = [
        woord
        for woord in tekst.split()
        if (
            woord not in STOPWOORDEN
            and len(woord) > 2
        )
    ]

    return " ".join(woorden)


def maak_vergelijkingstekst(item):
    """
    Combineert Onderwerp en Titel zonder dezelfde tekst
    onnodig dubbel op te nemen.
    """

    teksten = []

    for veld in (
        "onderwerp",
        "titel",
    ):
        tekst = item.get(veld)

        genormaliseerd = normaliseer_tekst(
            tekst
        )

        if (
            genormaliseerd
            and genormaliseerd not in teksten
        ):
            teksten.append(
                genormaliseerd
            )

    return " ".join(teksten)


# ============================================================
# Woordoverlap
# ============================================================

def token_set(tekst):
    return set(
        tekst.split()
    )


def jaccard_score(
    tekst_a,
    tekst_b,
):
    """
    Jaccard-overlap van unieke woorden.
    """

    a = token_set(
        tekst_a
    )

    b = token_set(
        tekst_b
    )

    if not a or not b:
        return 0.0

    doorsnede = a & b
    unie = a | b

    return len(doorsnede) / len(unie)


def containment_score(
    tekst_a,
    tekst_b,
):
    """
    Meet welk deel van de kortste tekst terugkomt in de andere.

    Dit helpt wanneer een verslagonderwerp vrijwel dezelfde
    kerntekst bevat, maar langer of korter is.
    """

    a = token_set(
        tekst_a
    )

    b = token_set(
        tekst_b
    )

    if not a or not b:
        return 0.0

    kleinste = min(
        len(a),
        len(b),
    )

    return len(a & b) / kleinste


def sequence_score(
    tekst_a,
    tekst_b,
):
    """
    Globale tekenreeks-overeenkomst.
    """

    if not tekst_a or not tekst_b:
        return 0.0

    return SequenceMatcher(
        None,
        tekst_a,
        tekst_b,
    ).ratio()


# ============================================================
# Totale kandidaat-score
# ============================================================

def bereken_score(
    inbreng,
    verslag,
):
    """
    Voorselectiescore.

    Dit is GEEN inhoudelijk oordeel of het schriftelijk overleg
    is beantwoord.

    Gewichten:
        45% containment
        35% Jaccard
        20% SequenceMatcher
    """

    tekst_inbreng = (
        maak_vergelijkingstekst(
            {
                "onderwerp": inbreng.get(
                    "inbreng_onderwerp"
                ),
                "titel": inbreng.get(
                    "inbreng_titel"
                ),
            }
        )
    )

    tekst_verslag = (
        maak_vergelijkingstekst(
            verslag
        )
    )

    containment = containment_score(
        tekst_inbreng,
        tekst_verslag,
    )

    jaccard = jaccard_score(
        tekst_inbreng,
        tekst_verslag,
    )

    sequence = sequence_score(
        tekst_inbreng,
        tekst_verslag,
    )

    totaal = (
        0.45 * containment
        + 0.35 * jaccard
        + 0.20 * sequence
    )

    return {
        "score": round(
            totaal,
            4,
        ),
        "containment": round(
            containment,
            4,
        ),
        "jaccard": round(
            jaccard,
            4,
        ),
        "sequence": round(
            sequence,
            4,
        ),
        "tekst_inbreng": (
            tekst_inbreng
        ),
        "tekst_verslag": (
            tekst_verslag
        ),
    }


# ============================================================
# Datumfilter
# ============================================================

def verslag_binnen_venster(
    inbreng,
    verslag,
):
    inbreng_datum = parse_datum(
        inbreng.get(
            "inbreng_datum"
        )
    )

    verslag_datum = parse_datum(
        verslag.get(
            "datum"
        )
    )

    if (
        inbreng_datum is None
        or verslag_datum is None
    ):
        return False

    vroegste = inbreng_datum

    laatste = (
        inbreng_datum
        + timedelta(
            days=MAX_DAGEN_NA_INBRENG
        )
    )

    return (
        verslag_datum >= vroegste
        and verslag_datum <= laatste
    )


# ============================================================
# Kandidaat opbouwen
# ============================================================

def maak_kandidaat(
    verslag,
    scores,
):
    return {
        "verslag_document_id": verslag.get(
            "document_id"
        ),
        "verslag_documentnummer": verslag.get(
            "documentnummer"
        ),
        "verslag_datum": verslag.get(
            "datum"
        ),
        "verslag_titel": verslag.get(
            "titel"
        ),
        "verslag_onderwerp": verslag.get(
            "onderwerp"
        ),

        # Dit hebben we straks nodig voor inhoudelijke AI-
        # matching, ook als er geen zaken zijn gevonden.
        "eerste_pagina_tekst": verslag.get(
            "eerste_pagina",
            {},
        ).get(
            "tekst"
        ),

        "geagendeerde_zaken": verslag.get(
            "geagendeerde_zaken",
            [],
        ),

        "kandidaatscore": scores[
            "score"
        ],

        "score_details": {
            "containment": scores[
                "containment"
            ],
            "jaccard": scores[
                "jaccard"
            ],
            "sequence": scores[
                "sequence"
            ],
        },
    }


# ============================================================
# Kandidaten voor één inbreng
# ============================================================

def build_candidates_for_inbreng(
    inbreng,
    verslagen,
):
    kandidaten = []

    for verslag in verslagen:
        if not verslag_binnen_venster(
            inbreng=inbreng,
            verslag=verslag,
        ):
            continue

        scores = bereken_score(
            inbreng=inbreng,
            verslag=verslag,
        )

        if scores[
            "score"
        ] < MIN_SCORE:
            continue

        kandidaten.append(
            maak_kandidaat(
                verslag=verslag,
                scores=scores,
            )
        )

    kandidaten.sort(
        key=lambda item: (
            -item[
                "kandidaatscore"
            ],
            parse_datum(
                item[
                    "verslag_datum"
                ]
            ),
            item.get(
                "verslag_documentnummer"
            )
            or "",
        )
    )

    return kandidaten[:TOP_N]


# ============================================================
# Outputrecord
# ============================================================

def build_record(
    inbreng,
    verslagen,
):
    kandidaten = (
        build_candidates_for_inbreng(
            inbreng=inbreng,
            verslagen=verslagen,
        )
    )

    return {
        "inbreng_document_id": (
            inbreng.get(
                "inbreng_document_id"
            )
        ),
        "inbreng_datum": (
            inbreng.get(
                "inbreng_datum"
            )
        ),
        "inbreng_titel": (
            inbreng.get(
                "inbreng_titel"
            )
        ),
        "inbreng_onderwerp": (
            inbreng.get(
                "inbreng_onderwerp"
            )
        ),
        "voortouwcommissies": (
            inbreng.get(
                "voortouwcommissies",
                [],
            )
        ),
        "inbreng_zaken": (
            inbreng.get(
                "inbreng_zaken",
                [],
            )
        ),
        "voorselectiestatus": (
            "kandidaten_gevonden"
            if kandidaten
            else "geen_kandidaten"
        ),
        "aantal_kandidaten": len(
            kandidaten
        ),
        "kandidaten": kandidaten,
    }


# ============================================================
# Diagnostiek
# ============================================================

def print_diagnostiek(record):
    print()
    print("=" * 80)

    print(
        f"Inbreng-ID : "
        f"{record.get('inbreng_document_id')}"
    )

    print(
        f"Datum      : "
        f"{record.get('inbreng_datum')}"
    )

    print(
        f"Onderwerp  : "
        f"{record.get('inbreng_onderwerp')}"
    )

    commissies = record.get(
        "voortouwcommissies",
        [],
    )

    if commissies:
        print(
            "Voortouw   : "
            + ", ".join(
                (
                    f"{commissie.get('afkorting')} - "
                    f"{commissie.get('naam')}"
                )
                for commissie in commissies
            )
        )

    print(
        f"Status     : "
        f"{record.get('voorselectiestatus')}"
    )

    print(
        f"Kandidaten : "
        f"{record.get('aantal_kandidaten')}"
    )

    for nummer, kandidaat in enumerate(
        record.get(
            "kandidaten",
            [],
        ),
        start=1,
    ):
        print()

        print(
            f"  Kandidaat {nummer}"
        )

        print(
            f"    Documentnr. : "
            f"{kandidaat.get('verslag_documentnummer')}"
        )

        print(
            f"    Datum       : "
            f"{kandidaat.get('verslag_datum')}"
        )

        print(
            f"    Score       : "
            f"{kandidaat.get('kandidaatscore')}"
        )

        print(
            f"    Onderwerp   : "
            f"{kandidaat.get('verslag_onderwerp')}"
        )


# ============================================================
# Main
# ============================================================

def main():
    if not MATCHES_PATH.exists():
        raise FileNotFoundError(
            f"Inputbestand ontbreekt: "
            f"{MATCHES_PATH}. "
            "Voer eerst src/match_overleggen.py uit."
        )

    if not VERSLAGEN_PATH.exists():
        raise FileNotFoundError(
            f"Inputbestand ontbreekt: "
            f"{VERSLAGEN_PATH}. "
            "Voer eerst src/resolve_verslagen.py uit."
        )

    with MATCHES_PATH.open(
        "r",
        encoding="utf-8",
    ) as bestand:
        matches = json.load(
            bestand
        )

    with VERSLAGEN_PATH.open(
        "r",
        encoding="utf-8",
    ) as bestand:
        verslagen = json.load(
            bestand
        )

    openstaande = [
        match
        for match in matches
        if match.get(
            "status"
        ) != "beantwoord_exact"
    ]

    print(
        f"Openstaande voor vervolganalyse: "
        f"{len(openstaande)}"
    )

    resultaten = []

    for index, inbreng in enumerate(
        openstaande,
        start=1,
    ):
        print()
        print(
            f"[{index}/{len(openstaande)}] "
            "AI-kandidaten bouwen..."
        )

        record = build_record(
            inbreng=inbreng,
            verslagen=verslagen,
        )

        resultaten.append(
            record
        )

        print_diagnostiek(
            record
        )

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

    met_kandidaten = sum(
        1
        for item in resultaten
        if item.get(
            "kandidaten"
        )
    )

    zonder_kandidaten = (
        len(resultaten)
        - met_kandidaten
    )

    totaal_kandidaten = sum(
        len(
            item.get(
                "kandidaten",
                [],
            )
        )
        for item in resultaten
    )

    print()
    print("=" * 80)
    print("SAMENVATTING")
    print("=" * 80)

    print(
        f"inbrengen_voor_ai: "
        f"{len(resultaten)}"
    )

    print(
        f"met_kandidaten: "
        f"{met_kandidaten}"
    )

    print(
        f"zonder_kandidaten: "
        f"{zonder_kandidaten}"
    )

    print(
        f"totaal_kandidaten: "
        f"{totaal_kandidaten}"
    )

    print(
        f"max_per_inbreng: "
        f"{TOP_N}"
    )

    print()
    print(
        f"Klaar. Kandidaten opgeslagen in "
        f"{OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
