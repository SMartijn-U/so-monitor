import json
import re
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path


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

# Alleen de hoogst scorende kandidaat wordt geselecteerd.
TOP_N = 1

# Deze score is uitsluitend een voorselectiedrempel.
# De score bepaalt niet of een schriftelijk overleg
# daadwerkelijk is beantwoord.
MIN_SCORE = 0.50


# ============================================================
# Datums
# ============================================================

def parse_datum(waarde):
    """
    Zet een ISO-datum om naar een datetime.

    Voorbeeld:
        2026-11-25T00:00:00+01:00
    """

    if not waarde:
        return None

    try:
        return datetime.fromisoformat(
            str(waarde).replace(
                "Z",
                "+00:00",
            )
        )

    except ValueError as exc:
        raise ValueError(
            f"Ongeldige datumwaarde: {waarde}"
        ) from exc


# ============================================================
# Tekstnormalisatie
# ============================================================

STOPWOORDEN = {
    # Algemene Nederlandse stopwoorden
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
    "naar",
    "bij",
    "uit",
    "door",
    "om",
    "als",
    "tot",
    "te",

    # Generieke parlementaire formuleringen
    "inzake",
    "betreffende",
    "verslag",
    "schriftelijk",
    "overleg",
    "inbreng",
    "kamerstuk",
    "geannoteerde",
    "agenda",
    "raad",
    "formele",
    "informele",
    "brief",
    "reactie",

    # Maanden leveren bij veel nabijgelegen overleggen
    # weinig inhoudelijk onderscheid op.
    "januari",
    "februari",
    "maart",
    "april",
    "mei",
    "juni",
    "juli",
    "augustus",
    "september",
    "oktober",
    "november",
    "december",
}


def normaliseer_tekst(tekst):
    """
    Normaliseert Titel of Onderwerp voor kandidaatselectie.

    Kamerstuknummers, jaartallen, losse datumgetallen en
    generieke parlementaire termen worden verwijderd.

    De datum zelf wordt afzonderlijk als hard filter gebruikt
    en hoeft daarom niet ook nog de inhoudelijke score te
    beïnvloeden.
    """

    if not tekst:
        return ""

    tekst = str(tekst).lower()

    # Verschillende vormen van "o.a." verwijderen.
    tekst = re.sub(
        r"\bo\s*\.\s*a\s*\.\s*",
        " ",
        tekst,
    )

    # Verschillende vormen van "d.d." verwijderen.
    tekst = re.sub(
        r"\bd\s*\.\s*d\s*\.\s*",
        " ",
        tekst,
    )

    # Jaartallen verwijderen.
    tekst = re.sub(
        r"\b20\d{2}\b",
        " ",
        tekst,
    )

    # Expliciete Kamerstukverwijzingen verwijderen.
    #
    # Voorbeelden:
    #   Kamerstuk 32011-140
    #   Kamerstuk 21501-04-308
    #   Kamerstuk 29398, nr. 1255
    tekst = re.sub(
        r"""
        \bkamerstuk
        \s+
        \d{2}\s?\d{3}
        (?:
            \s*-\s*
            [a-z0-9]+
        ){0,2}
        (?:
            \s*,?\s*
            nr\.?
            \s*
            \d+
        )?
        """,
        " ",
        tekst,
        flags=re.IGNORECASE | re.VERBOSE,
    )

    # Losse genormaliseerde Kamerstuknummers verwijderen.
    tekst = re.sub(
        r"\b\d{4,6}(?:-[a-z0-9]+){1,2}\b",
        " ",
        tekst,
    )

    # Losse daggetallen verwijderen.
    #
    # Getallen van drie of meer cijfers blijven staan omdat
    # die soms inhoudelijk onderdeel zijn van een naam.
    tekst = re.sub(
        r"\b\d{1,2}\b",
        " ",
        tekst,
    )

    # Overige leestekens vervangen door spaties.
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

    return " ".join(
        woorden
    )


def maak_vergelijkingstekst(item):
    """
    Combineert Onderwerp en Titel.

    Dezelfde genormaliseerde tekst wordt niet dubbel
    toegevoegd.
    """

    teksten = []

    for veld in (
        "onderwerp",
        "titel",
    ):
        tekst = item.get(
            veld
        )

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

    return " ".join(
        teksten
    )


# ============================================================
# Overeenkomstscores
# ============================================================

def token_set(tekst):
    """
    Geeft de unieke woorden in een tekst terug.
    """

    return set(
        tekst.split()
    )


def jaccard_score(
    tekst_a,
    tekst_b,
):
    """
    Meet de verhouding tussen gemeenschappelijke en alle
    unieke woorden.
    """

    woorden_a = token_set(
        tekst_a
    )

    woorden_b = token_set(
        tekst_b
    )

    if not woorden_a or not woorden_b:
        return 0.0

    doorsnede = (
        woorden_a
        & woorden_b
    )

    unie = (
        woorden_a
        | woorden_b
    )

    return (
        len(doorsnede)
        / len(unie)
    )


def containment_score(
    tekst_a,
    tekst_b,
):
    """
    Meet welk deel van de kortste tekst ook in de andere
    tekst voorkomt.

    Dit helpt wanneer een verslagonderwerp iets korter is dan
    het onderwerp van de inbreng, maar dezelfde inhoudelijke
    kern bevat.
    """

    woorden_a = token_set(
        tekst_a
    )

    woorden_b = token_set(
        tekst_b
    )

    if not woorden_a or not woorden_b:
        return 0.0

    kleinste_aantal = min(
        len(woorden_a),
        len(woorden_b),
    )

    return (
        len(
            woorden_a
            & woorden_b
        )
        / kleinste_aantal
    )


def sequence_score(
    tekst_a,
    tekst_b,
):
    """
    Meet de globale volgorde-overeenkomst tussen twee
    genormaliseerde tekenreeksen.
    """

    if not tekst_a or not tekst_b:
        return 0.0

    return SequenceMatcher(
        None,
        tekst_a,
        tekst_b,
    ).ratio()


def bereken_score(
    inbreng,
    verslag,
):
    """
    Berekent een voorselectiescore.

    De score is uitsluitend bedoeld om het meest plausibele
    verslag te selecteren. Dit is geen oordeel over de vraag
    of de antwoorden inhoudelijk volledig zijn.

    Gewichten:
        45% containment
        35% Jaccard
        20% SequenceMatcher
    """

    tekst_inbreng = maak_vergelijkingstekst(
        {
            "onderwerp": inbreng.get(
                "inbreng_onderwerp"
            ),
            "titel": inbreng.get(
                "inbreng_titel"
            ),
        }
    )

    tekst_verslag = maak_vergelijkingstekst(
        verslag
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

def verslag_is_niet_eerder(
    inbreng,
    verslag,
):
    """
    Een verslag kan kandidaat zijn wanneer het op of na de
    inbrengdatum is gepubliceerd.

    Er geldt bewust geen bovengrens meer. Ook een verslag dat
    pas na zes maanden of langer verschijnt, moet een nog
    openstaande inbreng alsnog kunnen afsluiten.
    """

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

    return (
        verslag_datum.date()
        >= inbreng_datum.date()
    )


# ============================================================
# Kandidaat opbouwen
# ============================================================

def maak_kandidaat(
    verslag,
    scores,
    gevonden_via,
    matchende_dossiers,
):
    """
    Maakt een compact kandidaatverslag voor de volgende
    verwerkingsfase.
    """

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
        "kandidaatscore": scores.get(
            "score"
        ),
        "score_details": {
            "containment": scores.get(
                "containment"
            ),
            "jaccard": scores.get(
                "jaccard"
            ),
            "sequence": scores.get(
                "sequence"
            ),
        },
        "genormaliseerde_tekst": {
            "inbreng": scores.get(
                "tekst_inbreng"
            ),
            "verslag": scores.get(
                "tekst_verslag"
            ),
        },
        "gevonden_via": (
            gevonden_via
        ),
        "matchende_kamerstukdossiers": (
            matchende_dossiers
        ),
    }

def kamerstukdossier_sleutel(
    kamerstuknummer,
):
    """
    Zet een volledig Kamerstuknummer om naar de
    dossiersleutel zonder volgnummer.

    Voorbeelden:
        36740-VII-0 -> 36740-VII
        36740-VII-1 -> 36740-VII
        21501-20-2470 -> 21501-20
    """
    if not kamerstuknummer:
        return None

    delen = str(
        kamerstuknummer
    ).strip().split("-")

    if len(delen) < 3:
        return None

    return "-".join(
        delen[:-1]
    )


def get_inbreng_dossiers(
    inbreng,
):
    """
    Verzamelt de Kamerstukdossiers uit de reeds
    geresolveerde inbrengzaken.
    """
    dossiers = set()

    for zaak in inbreng.get(
        "inbreng_zaken",
        [],
    ):
        for nummer in zaak.get(
            "kamerstuknummers",
            [],
        ):
            sleutel = (
                kamerstukdossier_sleutel(
                    nummer
                )
            )

            if sleutel:
                dossiers.add(
                    sleutel
                )

    return dossiers


def get_verslag_dossiers(
    verslag,
):
    """
    Verzamelt de Kamerstukdossiers uit de reeds
    geresolveerde verslagzaken.
    """
    dossiers = set()

    for zaak in verslag.get(
        "geagendeerde_zaken",
        [],
    ):
        for nummer in zaak.get(
            "kamerstuknummers",
            [],
        ):
            sleutel = (
                kamerstukdossier_sleutel(
                    nummer
                )
            )

            if sleutel:
                dossiers.add(
                    sleutel
                )

    return dossiers


def gemeenschappelijke_dossiers(
    inbreng,
    verslag,
):
    return sorted(
        get_inbreng_dossiers(
            inbreng
        )
        & get_verslag_dossiers(
            verslag
        )
    )

# ============================================================
# Kandidaten voor één inbreng
# ============================================================

def build_candidates_for_inbreng(
    inbreng,
    verslagen,
):
    """
    Selecteert maximaal TOP_N kandidaatverslagen.

    Alleen verslagen op of na de inbrengdatum worden bekeken.
    Er geldt geen maximale tijd tussen inbreng en verslag.
    """

    kandidaten = []

    for verslag in verslagen:
        if not verslag_is_niet_eerder(
            inbreng=inbreng,
            verslag=verslag,
        ):
            continue

        scores = bereken_score(
            inbreng=inbreng,
            verslag=verslag,
        )

        matchende_dossiers = (
            gemeenschappelijke_dossiers(
                inbreng=inbreng,
                verslag=verslag,
            )
        )

        if matchende_dossiers:
            gevonden_via = (
                "gemeenschappelijk_kamerstukdossier"
            )

        elif (
            scores["score"]
            >= MIN_SCORE
        ):
            gevonden_via = (
                "tekstscore"
            )

        else:
            continue

        kandidaten.append(
            maak_kandidaat(
                verslag=verslag,
                scores=scores,
                gevonden_via=(
                    gevonden_via
                ),
                matchende_dossiers=(
                    matchende_dossiers
                ),
            )
        )

    kandidaten.sort(
        key=lambda item: (
            (
                0
                if item.get(
                    "gevonden_via"
                )
                == (
                    "gemeenschappelijk_"
                    "kamerstukdossier"
                )
                else 1
            ),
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

    return kandidaten[
        :TOP_N
    ]


# ============================================================
# Outputrecord per inbreng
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

    if kandidaten:
        voorselectiestatus = (
            "kandidaat_gevonden"
        )

    else:
        voorselectiestatus = (
            "geen_voldoende_kandidaat"
        )

    return {
        "inbreng_document_id": (
            inbreng.get(
                "inbreng_document_id"
            )
        ),
        "inbreng_documentnummer": (
            inbreng.get(
                "inbreng_documentnummer"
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
            voorselectiestatus
        ),
        "selectievoorwaarden": {
            "minimumscore": MIN_SCORE,
            "maximum_kandidaten": TOP_N,
            "vroegste_verslagdatum": (
                inbreng.get(
                    "inbreng_datum"
                )
            ),
            "maximum_verslagdatum": None,
        },
        "aantal_kandidaten": len(
            kandidaten
        ),
        "kandidaten": kandidaten,
    }


# ============================================================
# Diagnostiek
# ============================================================

def print_diagnostiek(record):
    """
    Print de voorselectie per inbreng.
    """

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

    else:
        print(
            "Voortouw   : NIET GEVONDEN"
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

        score_details = kandidaat.get(
            "score_details",
            {},
        )

        print(
            "    Details     : "
            f"containment="
            f"{score_details.get('containment')}, "
            f"jaccard="
            f"{score_details.get('jaccard')}, "
            f"sequence="
            f"{score_details.get('sequence')}"
        )


# ============================================================
# Samenvatting
# ============================================================

def maak_samenvatting(resultaten):
    """
    Maakt een samenvatting van de kandidaatselectie.
    """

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

    scores = [
        kandidaat.get(
            "kandidaatscore"
        )
        for item in resultaten
        for kandidaat in item.get(
            "kandidaten",
            [],
        )
        if kandidaat.get(
            "kandidaatscore"
        ) is not None
    ]

    return {
        "inbrengen_voor_ai": len(
            resultaten
        ),
        "met_kandidaten": (
            met_kandidaten
        ),
        "zonder_kandidaten": (
            zonder_kandidaten
        ),
        "totaal_kandidaten": (
            totaal_kandidaten
        ),
        "max_per_inbreng": TOP_N,
        "minimumscore": MIN_SCORE,
        "laagste_geselecteerde_score": (
            min(scores)
            if scores
            else None
        ),
        "hoogste_geselecteerde_score": (
            max(scores)
            if scores
            else None
        ),
    }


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

    print(
        f"Minimumscore: {MIN_SCORE}"
    )

    print(
        f"Maximaal aantal kandidaten per inbreng: "
        f"{TOP_N}"
    )

    print(
        "Tijdvenster: ieder verslag op of na de "
        "inbrengdatum"
    )

    resultaten = []

    for index, inbreng in enumerate(
        openstaande,
        start=1,
    ):
        print()
        print(
            f"[{index}/{len(openstaande)}] "
            "AI-kandidaat bouwen..."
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

    samenvatting = maak_samenvatting(
        resultaten
    )

    print()
    print("=" * 80)
    print("SAMENVATTING")
    print("=" * 80)

    for naam, waarde in (
        samenvatting.items()
    ):
        print(
            f"{naam}: {waarde}"
        )

    print()
    print(
        f"Klaar. Kandidaten opgeslagen in "
        f"{OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
