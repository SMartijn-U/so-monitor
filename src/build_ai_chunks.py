import json
import re
from difflib import SequenceMatcher
from pathlib import Path

from prepare_ai_compact import (
    maak_bronblokken,
)


# ============================================================
# Configuratie
# ============================================================

INPUT_PATH = Path(
    "data/ai_documents.json"
)

OUTPUT_PATH = Path(
    "data/ai_chunks.json"
)

# Een Groq-verzoek mag in jouw huidige service tier maximaal
# 8.000 tokens per minuut vragen.
#
# De chunktekst zelf houden we daarom ruim kleiner. De prompt,
# het JSON-schema en de antwoordtokens moeten immers ook nog
# binnen die limiet passen.
MAX_TEKENS_PER_CHUNK = 5500

# Een vraag in het verslag moet voldoende herkenbaar zijn in
# de oorspronkelijke inbreng.
MIN_VRAAGOVEREENKOMST = 0.35

# Een vraagblok mag uit maximaal dit aantal opeenvolgende
# verslagblokken bestaan.
MAX_VRAAGBLOKKEN = 3

# Een antwoord mag maximaal dit aantal blokken omvatten voordat
# een volgende vraag begint.
MAX_ANTWOORDBLOKKEN = 12


# ============================================================
# Algemene tekstfuncties
# ============================================================

def normaliseer_vergelijkingstekst(
    tekst,
):
    """
    Normaliseert tekst uitsluitend voor vergelijking.

    De oorspronkelijke tekst en bronblokken blijven ongewijzigd.
    """

    if not tekst:
        return ""

    tekst = str(
        tekst
    ).lower()

    # Afbreekstreepjes door PDF-layout zoveel mogelijk
    # neutraliseren.
    tekst = re.sub(
        r"(\w)-\s+(\w)",
        r"\1\2",
        tekst,
    )

    tekst = re.sub(
        r"[^a-zà-ÿ0-9]+",
        " ",
        tekst,
    )

    return " ".join(
        tekst.split()
    )


def woordenset(
    tekst,
):
    return set(
        normaliseer_vergelijkingstekst(
            tekst
        ).split()
    )


def jaccard_score(
    tekst_a,
    tekst_b,
):
    woorden_a = woordenset(
        tekst_a
    )

    woorden_b = woordenset(
        tekst_b
    )

    if not woorden_a or not woorden_b:
        return 0.0

    return (
        len(
            woorden_a
            & woorden_b
        )
        / len(
            woorden_a
            | woorden_b
        )
    )


def containment_score(
    tekst_a,
    tekst_b,
):
    woorden_a = woordenset(
        tekst_a
    )

    woorden_b = woordenset(
        tekst_b
    )

    if not woorden_a or not woorden_b:
        return 0.0

    return (
        len(
            woorden_a
            & woorden_b
        )
        / min(
            len(woorden_a),
            len(woorden_b),
        )
    )


def sequence_score(
    tekst_a,
    tekst_b,
):
    tekst_a = normaliseer_vergelijkingstekst(
        tekst_a
    )

    tekst_b = normaliseer_vergelijkingstekst(
        tekst_b
    )

    if not tekst_a or not tekst_b:
        return 0.0

    return SequenceMatcher(
        None,
        tekst_a,
        tekst_b,
    ).ratio()


def bereken_overeenkomst(
    tekst_a,
    tekst_b,
):
    """
    Vergelijkingsscore voor een vraag uit het verslag en een
    blok uit de oorspronkelijke inbreng.
    """

    containment = containment_score(
        tekst_a,
        tekst_b,
    )

    jaccard = jaccard_score(
        tekst_a,
        tekst_b,
    )

    sequence = sequence_score(
        tekst_a,
        tekst_b,
    )

    score = (
        0.45 * containment
        + 0.35 * jaccard
        + 0.20 * sequence
    )

    return round(
        score,
        4,
    )


def combineer_bloktekst(
    blokken,
):
    return "\n\n".join(
        blok.get(
            "tekst",
            "",
        )
        for blok in blokken
        if blok.get(
            "tekst"
        )
    ).strip()


# ============================================================
# Structuur herkennen
# ============================================================

ANTWOORD_MARKER_PATROON = re.compile(
    r"""
    ^\s*
    (?:
        \d+\s*[\.\)]\s*
    )?
    (?:
        antwoord
        (?:\s+van\s+het\s+kabinet)?
        |
        reactie
        (?:\s+van\s+de\s+minister)?
    )
    \s*[:.]?
    """,
    flags=(
        re.IGNORECASE
        | re.VERBOSE
    ),
)


GENUMMERDE_VRAAG_PATROON = re.compile(
    r"""
    ^\s*
    \d+\s*[\.\)]\s+
    (?:
        de\s+leden
        |
        het\s+lid
        |
        de\s+rapporteur
        |
        ook\s+vragen
        |
        daarnaast
    )
    """,
    flags=(
        re.IGNORECASE
        | re.VERBOSE
    ),
)


def is_antwoordmarker(
    blok,
):
    """
    Herkent onder andere:

        1. Antwoord van het kabinet:
        2. Antwoord
        Antwoord
        Reactie van de minister
    """

    tekst = blok.get(
        "tekst",
        "",
    ).strip()

    return bool(
        ANTWOORD_MARKER_PATROON.search(
            tekst
        )
    )


def is_waarschijnlijk_vraagblok(
    blok,
):
    tekst = blok.get(
        "tekst",
        "",
    )

    return (
        "?" in tekst
        or bool(
            GENUMMERDE_VRAAG_PATROON.search(
                tekst
            )
        )
    )


def is_nieuwe_genummerde_vraag(
    blok,
):
    tekst = blok.get(
        "tekst",
        "",
    ).strip()

    return bool(
        GENUMMERDE_VRAAG_PATROON.search(
            tekst
        )
    )


def is_ruisblok(
    blok,
):
    """
    Herkent duidelijke briefkoppen, adressen, voetteksten en
    losse bronverwijzingen.

    Deze blokken worden niet als vraag of antwoord gebruikt.
    """

    tekst = blok.get(
        "tekst",
        "",
    ).strip()

    tekst_klein = tekst.lower()

    if not tekst:
        return True

    signalen = [
        "retouradres postbus",
        "bezoekadres",
        "postadres",
        "www.rijksoverheid.nl",
        "t 070",
        "f 070",
        "ons kenmerk",
        "ministerie van",
        "kamerstuk ",
        "http://",
        "https://",
    ]

    if (
        len(tekst) < 300
        and any(
            signaal in tekst_klein
            for signaal in signalen
        )
    ):
        return True

    return False

def maak_schone_antwoordtekst(
    antwoordblokken,
):
    """
    Verwijdert duidelijke kop-, adres- en voetnootblokken uit
    een antwoord, zonder inhoudelijke antwoordblokken te
    veranderen.
    """

    schone_blokken = [
        blok
        for blok in antwoordblokken
        if not is_ruisblok(blok)
    ]

    return combineer_bloktekst(
        schone_blokken
    )


def antwoord_lijkt_op_nieuwe_vraag(
    antwoordtekst,
):
    """
    Herkent dat de parser per ongeluk de volgende vraag als
    antwoord heeft genomen.
    """

    tekst = antwoordtekst.strip()

    if not tekst:
        return True

    if GENUMMERDE_VRAAG_PATROON.search(
        tekst
    ):
        return True

    eerste_deel = tekst[:500]

    if (
        "?" in eerste_deel
        and not bevat_antwoordtaal(
            eerste_deel
        )
    ):
        return True

    return False


def bevat_antwoordtaal(
    tekst,
):
    tekst_klein = tekst.lower()

    signalen = [
        "het kabinet",
        "de minister",
        "de staatssecretaris",
        "ja,",
        "nee,",
        "zoals aangegeven",
        "dit betekent",
        "hierover",
        "daarom",
        "wordt",
        "zal",
        "zijn",
    ]

    return any(
        signaal in tekst_klein
        for signaal in signalen
    )


def valideer_qa_paar(
    vraagtekst,
    antwoordtekst,
    inbrengmatch,
):
    """
    Technische kwaliteitscontrole vóór een QA-paar in een
    AI-chunk terechtkomt.
    """

    redenen = []

    if not inbrengmatch.get(
        "gevalideerd"
    ):
        redenen.append(
            "vraag_niet_gevonden_in_inbreng"
        )

    if len(
        antwoordtekst.strip()
    ) < 80:
        redenen.append(
            "antwoord_te_kort"
        )

    if antwoord_lijkt_op_nieuwe_vraag(
        antwoordtekst
    ):
        redenen.append(
            "antwoord_lijkt_op_volgende_vraag"
        )

    return {
        "geldig": not redenen,
        "redenen": redenen,
    }

# ============================================================
# Vraag vóór een antwoordmarker zoeken
# ============================================================

def zoek_vraagblokken(
    verslagblokken,
    marker_index,
    vorige_antwoordgrens,
):
    """
    Loopt vanaf het blok vóór de antwoordmarker terug.

    We bewaren maximaal MAX_VRAAGBLOKKEN opeenvolgende
    vraagblokken. Zo kunnen vragen die door een pagina- of
    alineaovergang zijn gesplitst alsnog samen worden genomen.
    """

    vraagblokken = []

    index = marker_index - 1

    while (
        index >= 0
        and index > vorige_antwoordgrens
        and len(vraagblokken)
        < MAX_VRAAGBLOKKEN
    ):
        blok = verslagblokken[
            index
        ]

        if is_antwoordmarker(
            blok
        ):
            break

        if is_ruisblok(
            blok
        ):
            index -= 1
            continue

        tekst = blok.get(
            "tekst",
            "",
        )

        if vraagblokken:
            # Zodra al een vraag is gevonden, nemen we alleen
            # een direct voorafgaand blok mee als dat eveneens
            # een vraag bevat of duidelijk inhoudelijke context
            # is.
            if (
                "?" not in tekst
                and len(tekst) < 120
            ):
                break

        vraagblokken.insert(
            0,
            blok,
        )

        if is_waarschijnlijk_vraagblok(
            blok
        ):
            # Eén sterk vraagblok is meestal voldoende. Alleen
            # als de tekst zeer kort is, lopen we nog één blok
            # verder terug.
            if len(tekst) >= 180:
                break

        index -= 1

    vraagtekst = combineer_bloktekst(
        vraagblokken
    )

    if "?" not in vraagtekst:
        return []

    return vraagblokken


# ============================================================
# Antwoord na een antwoordmarker zoeken
# ============================================================

def zoek_antwoordblokken(
    verslagblokken,
    marker_index,
    volgende_marker_index,
):
    """
    Neemt de blokken na de antwoordmarker op tot de volgende
    vraag begint.

    Een antwoord mag over meerdere pagina's lopen. We stoppen
    bij:

    - een nieuwe genummerde vraag;
    - het blok direct vóór de volgende antwoordmarker wanneer
      dat een vraag bevat;
    - MAX_ANTWOORDBLOKKEN.
    """

    antwoordblokken = []

    einde = (
        volgende_marker_index
        if volgende_marker_index
        is not None
        else len(
            verslagblokken
        )
    )

    for index in range(
        marker_index + 1,
        einde,
    ):
        blok = verslagblokken[
            index
        ]

        if is_antwoordmarker(
            blok
        ):
            break

        if is_ruisblok(
            blok
        ):
            continue

        # Een nieuwe genummerde vraag markeert het einde van
        # het huidige antwoord.
        if (
            antwoordblokken
            and is_nieuwe_genummerde_vraag(
                blok
            )
        ):
            break

        # Als het volgende blok de volgende antwoordmarker is,
        # dan is het huidige blok doorgaans de volgende vraag.
        if (
            antwoordblokken
            and index + 1
            < len(verslagblokken)
            and is_antwoordmarker(
                verslagblokken[
                    index + 1
                ]
            )
            and is_waarschijnlijk_vraagblok(
                blok
            )
        ):
            break

        antwoordblokken.append(
            blok
        )

        if (
            len(antwoordblokken)
            >= MAX_ANTWOORDBLOKKEN
        ):
            break

    return antwoordblokken


# ============================================================
# Vraag koppelen aan oorspronkelijke inbreng
# ============================================================

def zoek_beste_inbrengmatch(
    vraagtekst,
    inbrengblokken,
):
    """
    Zoekt het inbrengblok dat het sterkst overeenkomt met de
    vraag die in het verslag opnieuw is afgedrukt.
    """

    beste_blok = None
    beste_score = 0.0

    for blok in inbrengblokken:
        if is_ruisblok(
            blok
        ):
            continue

        score = bereken_overeenkomst(
            vraagtekst,
            blok.get(
                "tekst",
                "",
            ),
        )

        if score > beste_score:
            beste_score = score
            beste_blok = blok

    return {
        "blok": beste_blok,
        "score": round(
            beste_score,
            4,
        ),
        "gevalideerd": bool(
            beste_blok
            and beste_score
            >= MIN_VRAAGOVEREENKOMST
        ),
    }


# ============================================================
# Vraag-antwoordparen extraheren
# ============================================================

def extraheer_qa_paren(
    inbrengblokken,
    verslagblokken,
):
    """
    Extraheert alle herkenbare vraag-antwoordgroepen uit het
    verslag.
    """

    marker_indexes = [
        index
        for index, blok in enumerate(
            verslagblokken
        )
        if is_antwoordmarker(
            blok
        )
    ]

    qa_paren = []

    vorige_marker_index = -1

    for marker_nummer, marker_index in enumerate(
        marker_indexes,
        start=1,
    ):
        if marker_nummer < len(
            marker_indexes
        ):
            volgende_marker_index = (
                marker_indexes[
                    marker_nummer
                ]
            )
        else:
            volgende_marker_index = None

        vraagblokken = zoek_vraagblokken(
            verslagblokken=verslagblokken,
            marker_index=marker_index,
            vorige_antwoordgrens=(
                vorige_marker_index
            ),
        )

        antwoordblokken = zoek_antwoordblokken(
            verslagblokken=verslagblokken,
            marker_index=marker_index,
            volgende_marker_index=(
                volgende_marker_index
            ),
        )

        vorige_marker_index = (
            marker_index
        )

        vraagtekst = combineer_bloktekst(
            vraagblokken
        )

        antwoordtekst = maak_schone_antwoordtekst(
            antwoordblokken
        )

        if not vraagtekst:
            continue

        if not antwoordtekst:
            continue

        inbrengmatch = (
            zoek_beste_inbrengmatch(
                vraagtekst=vraagtekst,
                inbrengblokken=(
                    inbrengblokken
                ),
            )
        )

        kwaliteitscontrole = valideer_qa_paar(
            vraagtekst=vraagtekst,
            antwoordtekst=antwoordtekst,
            inbrengmatch=inbrengmatch,
        )
        
        qa_paren.append(
            {
                "qa_id": (
                    f"QA-{len(qa_paren) + 1:03d}"
                ),

                "vraag_blok_ids_verslag": [
                    blok["blok_id"]
                    for blok in vraagblokken
                ],

                "antwoord_marker_id": (
                    verslagblokken[
                        marker_index
                    ]["blok_id"]
                ),

                "antwoord_blok_ids": [
                    blok["blok_id"]
                    for blok in antwoordblokken
                ],

                "vraagtekst": vraagtekst,
                "antwoordtekst": (
                    antwoordtekst
                ),

                "inbreng_blok_id": (
                    inbrengmatch["blok"][
                        "blok_id"
                    ]
                    if inbrengmatch[
                        "blok"
                    ]
                    else None
                ),

                "inbreng_tekst": (
                    inbrengmatch["blok"][
                        "tekst"
                    ]
                    if inbrengmatch[
                        "blok"
                    ]
                    else None
                ),

                "vraagovereenkomst": (
                    inbrengmatch[
                        "score"
                    ]
                ),

                "vraag_gevalideerd": (
                    inbrengmatch[
                        "gevalideerd"
                    ]
                ),
                "qa_geldig": (
                    kwaliteitscontrole[
                        "geldig"
                    ]
                ),
                "qa_afwijsredenen": (
                    kwaliteitscontrole[
                        "redenen"
                    ]
                ),
            }
        )

    return qa_paren


# ============================================================
# Chunks maken
# ============================================================

def qa_paar_als_tekst(
    qa_paar,
):
    """
    Compacte modeltekst met uitsluitend bestaande bron-ID's.
    """

    return (
        f"[{qa_paar['qa_id']}]\n"
        f"INBRENG-BRON: "
        f"{qa_paar.get('inbreng_blok_id')}\n"
        f"VERSLAG-VRAAGBRONNEN: "
        f"{', '.join(qa_paar['vraag_blok_ids_verslag'])}\n"
        f"VERSLAG-ANTWOORDBRONNEN: "
        f"{', '.join(qa_paar['antwoord_blok_ids'])}\n\n"
        f"VRAAG:\n"
        f"{qa_paar['vraagtekst']}\n\n"
        f"ANTWOORD:\n"
        f"{qa_paar['antwoordtekst']}"
    )


def maak_chunks(
    qa_paren,
):
    """
    Groepeert volledige QA-paren zonder een paar halverwege af
    te kappen.
    """

    chunks = []

    huidige_paren = []
    huidige_tekens = 0

    for qa_paar in qa_paren:
        tekst = qa_paar_als_tekst(
            qa_paar
        )

        kosten = len(
            tekst
        ) + 4

        if kosten > MAX_TEKENS_PER_CHUNK:
            # Eén zeer lang QA-paar krijgt een eigen chunk. De
            # status maakt zichtbaar dat dit paar alsnog boven
            # het gewenste budget zit.
            if huidige_paren:
                chunks.append(
                    huidige_paren
                )

                huidige_paren = []
                huidige_tekens = 0

            chunks.append(
                [qa_paar]
            )

            continue

        if (
            huidige_paren
            and huidige_tekens + kosten
            > MAX_TEKENS_PER_CHUNK
        ):
            chunks.append(
                huidige_paren
            )

            huidige_paren = []
            huidige_tekens = 0

        huidige_paren.append(
            qa_paar
        )

        huidige_tekens += kosten

    if huidige_paren:
        chunks.append(
            huidige_paren
        )

    resultaten = []

    for nummer, chunk_paren in enumerate(
        chunks,
        start=1,
    ):
        chunktekst = "\n\n".join(
            qa_paar_als_tekst(
                qa_paar
            )
            for qa_paar in chunk_paren
        )

        resultaten.append(
            {
                "chunk_id": (
                    f"CHUNK-{nummer:03d}"
                ),

                "qa_ids": [
                    qa_paar["qa_id"]
                    for qa_paar
                    in chunk_paren
                ],

                "aantal_qa_paren": len(
                    chunk_paren
                ),

                "tekens": len(
                    chunktekst
                ),

                "boven_budget": (
                    len(chunktekst)
                    > MAX_TEKENS_PER_CHUNK
                ),

                "tekst": chunktekst,
            }
        )

    return resultaten


# ============================================================
# Eén documentpaar verwerken
# ============================================================

def verwerk_paar(
    paar,
    documentteksten,
):
    inbreng_id = paar.get(
        "inbreng_document_id"
    )

    verslag_id = paar.get(
        "verslag_document_id"
    )

    inbreng_document = (
        documentteksten.get(
            inbreng_id,
            {},
        )
    )

    verslag_document = (
        documentteksten.get(
            verslag_id,
            {},
        )
    )

    inbrengtekst = (
        inbreng_document.get(
            "tekst",
            ""
        )
    )

    verslagtekst = (
        verslag_document.get(
            "tekst",
            ""
        )
    )

    if not inbrengtekst or not verslagtekst:
        return {
            **paar,
            "status": (
                "documenttekst_ontbreekt"
            ),
            "qa_paren": [],
            "chunks": [],
        }

    inbrengblokken = (
        maak_bronblokken(
            tekst=inbrengtekst,
            prefix="I",
        )
    )

    verslagblokken = (
        maak_bronblokken(
            tekst=verslagtekst,
            prefix="V",
        )
    )

    qa_paren = extraheer_qa_paren(
        inbrengblokken=inbrengblokken,
        verslagblokken=verslagblokken,
    )

    geldige_qa_paren = [
        qa_paar
        for qa_paar in qa_paren
        if qa_paar.get(
            "qa_geldig"
        )
    ]

    chunks = maak_chunks(
        geldige_qa_paren
    )

    gevalideerde_vragen = sum(
        1
        for qa_paar in qa_paren
        if qa_paar.get(
            "vraag_gevalideerd"
        )
    )

    chunks_boven_budget = sum(
        1
        for chunk in chunks
        if chunk.get(
            "boven_budget"
        )
    )

    if not qa_paren:
        status = (
            "geen_qa_structuur_gevonden"
        )

    elif not chunks:
        status = (
            "geen_chunks_gemaakt"
        )

    elif chunks_boven_budget:
        status = (
            "chunks_boven_budget"
        )

    else:
        status = (
            "klaar_voor_chunk_ai"
        )

    return {
        **paar,

        "status": status,

        "qa_paren": qa_paren,

        "chunks": chunks,

        "chunk_statistieken": {
            "qa_paren": len(
                qa_paren
            ),
            "vragen_gevalideerd": (
                gevalideerde_vragen
            ),
            "vragen_niet_gevalideerd": (
                len(qa_paren)
                - gevalideerde_vragen
            ),
            "chunks": len(
                chunks
            ),
            "chunks_boven_budget": (
                chunks_boven_budget
            ),
            "grootste_chunk_tekens": (
                max(
                    (
                        chunk["tekens"]
                        for chunk in chunks
                    ),
                    default=0,
                )
            ),
            "qa_paren_geldig": len(
                geldige_qa_paren
            ),

            "qa_paren_afgewezen": (
                len(qa_paren)
                - len(geldige_qa_paren)
            ),
        },
    }


# ============================================================
# Diagnostiek
# ============================================================

def print_diagnostiek(
    resultaat,
):
    print()
    print("=" * 80)

    print(
        f"Inbreng : "
        f"{resultaat.get('inbreng_onderwerp')}"
    )

    print(
        f"Verslag : "
        f"{resultaat.get('verslag_onderwerp')}"
    )

    print(
        f"Status  : "
        f"{resultaat.get('status')}"
    )

    stats = resultaat.get(
        "chunk_statistieken",
        {},
    )

    print(
        f"QA-paren             : "
        f"{stats.get('qa_paren', 0)}"
    )

    print(
        f"Vragen gevalideerd   : "
        f"{stats.get('vragen_gevalideerd', 0)}"
    )

    print(
        f"Vragen niet gevalid. : "
        f"{stats.get('vragen_niet_gevalideerd', 0)}"
    )

    print(
        f"Chunks               : "
        f"{stats.get('chunks', 0)}"
    )

    print(
        f"Chunks boven budget  : "
        f"{stats.get('chunks_boven_budget', 0)}"
    )

    print(
        f"Grootste chunk       : "
        f"{stats.get('grootste_chunk_tekens', 0)} "
        "tekens"
    )

    print()
    print("Eerste QA-paren:")

    for qa_paar in resultaat.get(
        "qa_paren",
        [],
    )[:3]:
        print()

        print(
            f"  {qa_paar.get('qa_id')}"
        )

        print(
            f"  Inbrengmatch : "
            f"{qa_paar.get('inbreng_blok_id')}"
        )

        print(
            f"  Score        : "
            f"{qa_paar.get('vraagovereenkomst')}"
        )

        print(
            f"  Gevalideerd  : "
            f"{qa_paar.get('vraag_gevalideerd')}"
        )

        print(
            f"  Vraag        : "
            f"{qa_paar.get('vraagtekst', '')[:300]}"
        )

        print(
            f"  Antwoord     : "
            f"{qa_paar.get('antwoordtekst', '')[:300]}"
        )


# ============================================================
# Main
# ============================================================

def main():
    if not INPUT_PATH.exists():
        raise FileNotFoundError(
            f"Inputbestand ontbreekt: "
            f"{INPUT_PATH}. "
            "Voer eerst "
            "src/prepare_ai_documents.py uit."
        )

    with INPUT_PATH.open(
        "r",
        encoding="utf-8",
    ) as bestand:
        data = json.load(
            bestand
        )

    documentteksten = data.get(
        "documentteksten",
        {},
    )

    paren = [
        paar
        for paar in data.get(
            "paren",
            [],
        )
        if paar.get(
            "status"
        ) == "klaar_voor_ai"
    ]

    print(
        f"Paren om te chunken: "
        f"{len(paren)}"
    )

    resultaten = []

    for index, paar in enumerate(
        paren,
        start=1,
    ):
        print()
        print(
            f"[{index}/{len(paren)}] "
            "QA-chunks bouwen..."
        )

        resultaat = verwerk_paar(
            paar=paar,
            documentteksten=(
                documentteksten
            ),
        )

        resultaten.append(
            resultaat
        )

        print_diagnostiek(
            resultaat
        )

    output = {
        "paren": resultaten,
    }

    OUTPUT_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with OUTPUT_PATH.open(
        "w",
        encoding="utf-8",
    ) as bestand:
        json.dump(
            output,
            bestand,
            ensure_ascii=False,
            indent=2,
        )

    klaar = sum(
        1
        for resultaat in resultaten
        if resultaat.get(
            "status"
        ) == "klaar_voor_chunk_ai"
    )

    totaal_qa = sum(
        len(
            resultaat.get(
                "qa_paren",
                [],
            )
        )
        for resultaat in resultaten
    )

    totaal_chunks = sum(
        len(
            resultaat.get(
                "chunks",
                [],
            )
        )
        for resultaat in resultaten
    )

    grootste_chunks = [
        resultaat.get(
            "chunk_statistieken",
            {},
        ).get(
            "grootste_chunk_tekens",
            0,
        )
        for resultaat in resultaten
    ]

    print()
    print("=" * 80)
    print("SAMENVATTING")
    print("=" * 80)

    print(
        f"paren: {len(resultaten)}"
    )

    print(
        f"klaar_voor_chunk_ai: "
        f"{klaar}"
    )

    print(
        f"totaal_qa_paren: "
        f"{totaal_qa}"
    )

    print(
        f"totaal_chunks: "
        f"{totaal_chunks}"
    )

    print(
        "grootste_chunk_tekens: "
        + str(
            max(
                grootste_chunks,
                default=0,
            )
        )
    )

    print()
    print(
        f"AI-chunks opgeslagen in "
        f"{OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
