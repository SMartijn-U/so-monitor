import json
import re
from pathlib import Path


# ============================================================
# Configuratie
# ============================================================

INPUT_PATH = Path(
    "data/ai_documents.json"
)

OUTPUT_PATH = Path(
    "data/question_sets.json"
)

# Een losse vraag moet voldoende inhoud bevatten.
MIN_VRAAG_TEKENS = 20

# Erg lange vragen blijven toegestaan, maar worden voor
# diagnostiek gemarkeerd.
LANGE_VRAAG_TEKENS = 1500

# Identieke vragen binnen één document worden samengevoegd.
DEDUPLICATIE_DREMPEL = 0.97

# Voor grotere schriftelijke overleggen zijn minimaal vijf
# unieke vraagmatches nodig. Bij een inbreng met minder dan
# vijf vragen moeten alle inbrengvragen worden teruggevonden.
DEFAULT_MATCHDREMPEL = 5


# ============================================================
# Pagina’s herkennen
# ============================================================

PAGINA_PATROON = re.compile(
    r"===== PAGINA (\d+) ====="
)


def splits_paginas(tekst):
    """
    Splitst een volledige documenttekst aan de hand van de
    paginamarkeringen uit prepare_ai_documents.py.

    Uitvoer:

        [
            {
                "pagina": 1,
                "tekst": "..."
            }
        ]
    """

    if not tekst:
        return []

    matches = list(
        PAGINA_PATROON.finditer(
            tekst
        )
    )

    if not matches:
        return [
            {
                "pagina": None,
                "tekst": str(
                    tekst
                ).strip(),
            }
        ]

    paginas = []

    for index, match in enumerate(
        matches
    ):
        begin = match.end()

        if index + 1 < len(matches):
            einde = matches[
                index + 1
            ].start()
        else:
            einde = len(tekst)

        paginantekst = tekst[
            begin:einde
        ].strip()

        paginas.append(
            {
                "pagina": int(
                    match.group(1)
                ),
                "tekst": paginantekst,
            }
        )

    return paginas


# ============================================================
# Tekst normaliseren
# ============================================================

def normaliseer_witruimte(tekst):
    """
    Normaliseert uitsluitend witruimte.

    De opgeslagen brontekst blijft verder letterlijk gelijk,
    zodat vragen later in het document gecontroleerd kunnen
    worden.
    """

    if not tekst:
        return ""

    return " ".join(
        str(tekst).split()
    )


def normaliseer_voor_vergelijking(
    tekst,
):
    """
    Maakt een vraag geschikt voor deduplicatie en vergelijking.

    Dit verandert niet de opgeslagen brontekst.
    """

    if not tekst:
        return ""

    tekst = str(
        tekst
    ).lower()

    # Afbreekstreepjes door PDF-layout neutraliseren.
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


# ============================================================
# Blokken maken
# ============================================================

def splits_blokken(
    pagina_tekst,
):
    """
    Splitst een pagina in alinea-achtige bronblokken.

    Lege regels zijn de primaire scheiding. PDF-regels binnen
    een alinea worden samengevoegd.
    """

    if not pagina_tekst:
        return []

    ruwe_blokken = re.split(
        r"\n\s*\n+",
        pagina_tekst,
    )

    blokken = []

    for ruw_blok in ruwe_blokken:
        tekst = normaliseer_witruimte(
            ruw_blok
        )

        if len(tekst) < 10:
            continue

        blokken.append(
            tekst
        )

    return blokken


def maak_bronblokken(
    tekst,
    prefix,
):
    """
    Maakt stabiele bronblok-ID's.

    Voorbeelden:

        I-P002-B003
        V-P018-B006
    """

    paginas = splits_paginas(
        tekst
    )

    bronblokken = []

    for pagina_item in paginas:
        pagina = pagina_item[
            "pagina"
        ]

        blokken = splits_blokken(
            pagina_item[
                "tekst"
            ]
        )

        for bloknummer, bloktekst in enumerate(
            blokken,
            start=1,
        ):
            pagina_nummer = (
                pagina
                if pagina is not None
                else 0
            )

            blok_id = (
                f"{prefix}-"
                f"P{pagina_nummer:03d}-"
                f"B{bloknummer:03d}"
            )

            bronblokken.append(
                {
                    "blok_id": blok_id,
                    "pagina": pagina,
                    "tekst": bloktekst,
                }
            )

    return bronblokken


# ============================================================
# Ruis herkennen
# ============================================================

def is_ruisblok(bloktekst):
    """
    Herkent duidelijke adres-, briefkop-, voetnoot- en
    navigatieruis.

    Een blok met een vraagteken wordt nooit alleen vanwege een
    ruiswoord verwijderd. Zo voorkomen we dat een echte vraag
    met bijvoorbeeld een kenmerkregel verloren gaat.
    """

    tekst = str(
        bloktekst
    ).strip()

    if not tekst:
        return True

    if "?" in tekst:
        return False

    tekst_klein = tekst.lower()

    ruissignalen = [
        "retouradres postbus",
        "bezoekadres",
        "postadres",
        "www.rijksoverheid.nl",
        "ons kenmerk",
        "uw kenmerk",
        "bijlage",
        "t 070",
        "f 070",
        "ministerie van",
        "pagina 1 van",
        "pagina 2 van",
        "pagina 3 van",
        "http://",
        "https://",
    ]

    return any(
        signaal in tekst_klein
        for signaal in ruissignalen
    )


# ============================================================
# Vragen uit één blok halen
# ============================================================

def splits_vragen_uit_blok(
    bloktekst,
):
    """
    Extraheert afzonderlijke vragen uit een bronblok.

    Een blok kan meerdere vragen bevatten. Iedere passage die
    eindigt op een vraagteken wordt als afzonderlijke vraag
    opgeslagen.

    Daaraan voorafgaande context binnen hetzelfde blok wordt
    zo veel mogelijk behouden.
    """

    tekst = normaliseer_witruimte(
        bloktekst
    )

    if "?" not in tekst:
        return []

    # Splits na ieder vraagteken, maar behoud het vraagteken.
    delen = re.split(
        r"(?<=\?)\s+",
        tekst,
    )

    vragen = []

    lopende_context = ""

    for deel in delen:
        deel = deel.strip()

        if not deel:
            continue

        if "?" not in deel:
            lopende_context = (
                f"{lopende_context} {deel}"
            ).strip()

            continue

        kandidaat = (
            f"{lopende_context} {deel}"
        ).strip()

        lopende_context = ""

        # Als een lang deel meerdere vraagtekens bevat, splitsen
        # we het alsnog op ieder vraagteken.
        subvragen = re.findall(
            r"[^?]*\?",
            kandidaat,
        )

        if not subvragen:
            subvragen = [
                kandidaat
            ]

        for subvraag in subvragen:
            subvraag = (
                normaliseer_witruimte(
                    subvraag
                )
            )

            if (
                len(subvraag)
                < MIN_VRAAG_TEKENS
            ):
                continue

            vragen.append(
                subvraag
            )

    return vragen


# ============================================================
# Vragen extraheren
# ============================================================

def maak_vraag_id(
    prefix,
    volgnummer,
):
    return (
        f"{prefix}-Q"
        f"{volgnummer:03d}"
    )


def extraheer_vragen(
    documenttekst,
    prefix,
):
    """
    Extraheert alle expliciete vragen uit een document.

    De volgorde wordt bewaard, maar is later geen onderdeel van
    de matchbeslissing.
    """

    bronblokken = maak_bronblokken(
        tekst=documenttekst,
        prefix=prefix,
    )

    vragen = []

    for blok in bronblokken:
        bloktekst = blok.get(
            "tekst",
            "",
        )

        if is_ruisblok(
            bloktekst
        ):
            continue

        blokvragen = (
            splits_vragen_uit_blok(
                bloktekst
            )
        )

        for vraagtekst in blokvragen:
            vragen.append(
                {
                    "vraag_id": maak_vraag_id(
                        prefix,
                        len(vragen) + 1,
                    ),
                    "bron_blok_id": blok.get(
                        "blok_id"
                    ),
                    "pagina": blok.get(
                        "pagina"
                    ),
                    "tekst": vraagtekst,
                    "vergelijkingstekst": (
                        normaliseer_voor_vergelijking(
                            vraagtekst
                        )
                    ),
                    "lange_vraag": (
                        len(vraagtekst)
                        > LANGE_VRAAG_TEKENS
                    ),
                }
            )

    return dedupliceer_vragen(
        vragen
    )


# ============================================================
# Vragen dedupliceren
# ============================================================

def woordenset(tekst):
    return set(
        normaliseer_voor_vergelijking(
            tekst
        ).split()
    )


def vraagovereenkomst(
    vraag_a,
    vraag_b,
):
    """
    Eenvoudige deduplicatiescore.

    Dit is nog geen inhoudelijke semantische match tussen
    inbreng en verslag.
    """

    woorden_a = woordenset(
        vraag_a
    )

    woorden_b = woordenset(
        vraag_b
    )

    if not woorden_a or not woorden_b:
        return 0.0

    containment = (
        len(
            woorden_a
            & woorden_b
        )
        / min(
            len(woorden_a),
            len(woorden_b),
        )
    )

    jaccard = (
        len(
            woorden_a
            & woorden_b
        )
        / len(
            woorden_a
            | woorden_b
        )
    )

    return (
        0.7 * containment
        + 0.3 * jaccard
    )


def dedupliceer_vragen(vragen):
    """
    Verwijdert vrijwel identieke, dubbel geëxtraheerde vragen
    binnen hetzelfde document.
    """

    uniek = []

    for vraag in vragen:
        is_dubbel = False

        for bestaande_vraag in uniek:
            score = vraagovereenkomst(
                vraag.get(
                    "tekst",
                    "",
                ),
                bestaande_vraag.get(
                    "tekst",
                    "",
                ),
            )

            if score >= DEDUPLICATIE_DREMPEL:
                is_dubbel = True
                break

        if not is_dubbel:
            uniek.append(
                vraag
            )

    # Na deduplicatie opnieuw oplopende IDs toekennen.
    for index, vraag in enumerate(
        uniek,
        start=1,
    ):
        prefix = (
            vraag.get(
                "vraag_id",
                "Q",
            ).split(
                "-Q"
            )[0]
        )

        vraag[
            "vraag_id"
        ] = maak_vraag_id(
            prefix,
            index,
        )

    return uniek


# ============================================================
# Deterministische letterlijke matches
# ============================================================

def vind_letterlijke_matches(
    inbrengvragen,
    verslagvragen,
):
    """
    Vindt alvast vrijwel letterlijke matches.

    Deze matches hebben geen AI nodig.
    """

    matches = []

    gebruikte_inbreng_ids = set()
    gebruikte_verslag_ids = set()

    kandidaten = []

    for inbrengvraag in inbrengvragen:
        for verslagvraag in verslagvragen:
            score = vraagovereenkomst(
                inbrengvraag.get(
                    "tekst",
                    "",
                ),
                verslagvraag.get(
                    "tekst",
                    "",
                ),
            )

            if score >= 0.90:
                kandidaten.append(
                    {
                        "inbreng_vraag_id": (
                            inbrengvraag[
                                "vraag_id"
                            ]
                        ),
                        "verslag_vraag_id": (
                            verslagvraag[
                                "vraag_id"
                            ]
                        ),
                        "score": round(
                            score,
                            4,
                        ),
                    }
                )

    kandidaten.sort(
        key=lambda item: (
            -item["score"],
            item[
                "inbreng_vraag_id"
            ],
            item[
                "verslag_vraag_id"
            ],
        )
    )

    for kandidaat in kandidaten:
        inbreng_id = kandidaat[
            "inbreng_vraag_id"
        ]

        verslag_id = kandidaat[
            "verslag_vraag_id"
        ]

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

        matches.append(
            kandidaat
        )

    return matches


# ============================================================
# Modeltekst maken
# ============================================================

def vraag_als_modeltekst(vraag):
    return (
        f"[{vraag['vraag_id']}] "
        f"{vraag['tekst']}"
    )


def vragen_naar_modeltekst(vragen):
    return "\n\n".join(
        vraag_als_modeltekst(
            vraag
        )
        for vraag in vragen
    )


# ============================================================
# Eén kandidaatpaar verwerken
# ============================================================

def verwerk_paar(
    paar,
    documentteksten,
):
    """
    Maakt twee ongeordende vraagsets:

    - vragen uit de inbreng;
    - vragen uit het verslag.

    De vragen worden niet per fractie, thema of volgorde aan
    elkaar gekoppeld.
    """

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

    inbrengtekst = inbreng_document.get(
        "tekst",
        "",
    )

    verslagtekst = verslag_document.get(
        "tekst",
        "",
    )

    if not inbrengtekst or not verslagtekst:
        return {
            **paar,
            "status": (
                "documenttekst_ontbreekt"
            ),
            "inbrengvragen": [],
            "verslagvragen": [],
            "letterlijke_matches": [],
        }

    inbrengvragen = extraheer_vragen(
        documenttekst=inbrengtekst,
        prefix="I",
    )

    verslagvragen = extraheer_vragen(
        documenttekst=verslagtekst,
        prefix="V",
    )

    letterlijke_matches = (
        vind_letterlijke_matches(
            inbrengvragen=inbrengvragen,
            verslagvragen=verslagvragen,
        )
    )

    aantal_inbrengvragen = len(
        inbrengvragen
    )
    aantal_verslagvragen = len(
        verslagvragen
    )

    if aantal_inbrengvragen == 0:
        effectieve_matchdrempel = None
        status = (
            "onvoldoende_vragen"
        )
        reden_onvoldoende_vragen = (
            "geen_inbrengvragen_gevonden"
        )

    else:
        effectieve_matchdrempel = min(
            DEFAULT_MATCHDREMPEL,
            aantal_inbrengvragen,
        )

        if aantal_verslagvragen == 0:
            status = (
                "onvoldoende_vragen"
            )
            reden_onvoldoende_vragen = (
                "geen_verslagvragen_gevonden"
            )

        elif (
            aantal_verslagvragen
            < effectieve_matchdrempel
        ):
            status = (
                "onvoldoende_vragen"
            )
            reden_onvoldoende_vragen = (
                "verslag_bevat_minder_vragen_"
                "dan_effectieve_matchdrempel"
            )

        elif (
            len(
                letterlijke_matches
            )
            >= effectieve_matchdrempel
        ):
            status = (
                "match_deterministisch"
            )
            reden_onvoldoende_vragen = None

        else:
            status = (
                "klaar_voor_semantische_matching"
            )
            reden_onvoldoende_vragen = None

    return {
        **paar,
        "status": status,

        "inbrengvragen": (
            inbrengvragen
        ),

        "verslagvragen": (
            verslagvragen
        ),

        "letterlijke_matches": (
            letterlijke_matches
        ),

        "aantal_inbrengvragen": len(
            inbrengvragen
        ),

        "aantal_verslagvragen": len(
            verslagvragen
        ),

        "aantal_letterlijke_matches": len(
            letterlijke_matches
        ),

        "effectieve_matchdrempel": (
            effectieve_matchdrempel
        ),
        "reden_onvoldoende_vragen": (
            reden_onvoldoende_vragen
        ),

        "inbrengvragen_modeltekst": (
            vragen_naar_modeltekst(
                inbrengvragen
            )
        ),

        "verslagvragen_modeltekst": (
            vragen_naar_modeltekst(
                verslagvragen
            )
        ),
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

    print(
        f"Inbrengvragen       : "
        f"{resultaat.get('aantal_inbrengvragen', 0)}"
    )

    print(
        f"Verslagvragen       : "
        f"{resultaat.get('aantal_verslagvragen', 0)}"
    )

    print(
        f"Letterlijke matches : "
        f"{resultaat.get('aantal_letterlijke_matches', 0)}"
    )

    print(
        f"Effectieve drempel   : "
        f"{resultaat.get('effectieve_matchdrempel')}"
    )

    if resultaat.get(
        "reden_onvoldoende_vragen"
    ):
        print(
            f"Reden onvoldoende   : "
            f"{resultaat.get('reden_onvoldoende_vragen')}"
        )

    print()
    print("Eerste inbrengvragen:")

    for vraag in resultaat.get(
        "inbrengvragen",
        [],
    )[:5]:
        print(
            f"  {vraag.get('vraag_id')} "
            f"pagina={vraag.get('pagina')} "
            f"blok={vraag.get('bron_blok_id')}"
        )

        print(
            f"  {vraag.get('tekst')[:400]}"
        )

    print()
    print("Eerste verslagvragen:")

    for vraag in resultaat.get(
        "verslagvragen",
        [],
    )[:5]:
        print(
            f"  {vraag.get('vraag_id')} "
            f"pagina={vraag.get('pagina')} "
            f"blok={vraag.get('bron_blok_id')}"
        )

        print(
            f"  {vraag.get('tekst')[:400]}"
        )

    print()
    print("Eerste letterlijke matches:")

    matches = resultaat.get(
        "letterlijke_matches",
        [],
    )

    if not matches:
        print("  NIETS")

    for match in matches[:10]:
        print(
            f"  "
            f"{match.get('inbreng_vraag_id')} "
            f"<-> "
            f"{match.get('verslag_vraag_id')} "
            f"score={match.get('score')}"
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
        f"Paren voor vragenextractie: "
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
            "Vraagsets bouwen..."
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

    OUTPUT_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    output = {
        "matchdrempel": (
            DEFAULT_MATCHDREMPEL
        ),
        "paren": resultaten,
    }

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

    deterministisch = sum(
        1
        for resultaat in resultaten
        if resultaat.get(
            "status"
        ) == "match_deterministisch"
    )

    semantisch = sum(
        1
        for resultaat in resultaten
        if resultaat.get(
            "status"
        ) == (
            "klaar_voor_semantische_matching"
        )
    )

    onvoldoende = sum(
        1
        for resultaat in resultaten
        if resultaat.get(
            "status"
        ) == "onvoldoende_vragen"
    )

    print()
    print("=" * 80)
    print("SAMENVATTING")
    print("=" * 80)

    print(
        f"paren: {len(resultaten)}"
    )

    print(
        f"match_deterministisch: "
        f"{deterministisch}"
    )

    print(
        "klaar_voor_semantische_matching: "
        f"{semantisch}"
    )

    print(
        f"onvoldoende_vragen: "
        f"{onvoldoende}"
    )

    print()
    print(
        f"Vraagsets opgeslagen in "
        f"{OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
