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
    "data/ai_compact.json"
)

# De Groq-limiet in de huidige tier is 8.000 invoertokens.
# Nederlandse parlementaire tekst komt grofweg uit op meerdere
# tekens per token. We blijven bewust ruim onder die grens.
#
# De uiteindelijke prompt bevat daarnaast metadata,
# instructies en het JSON-schema.
MAX_COMPACTE_TEKENS_TOTAAL = 18000

MAX_TEKENS_INBRENG = 8500
MAX_TEKENS_VERSLAG = 8500

# Zeer kleine blokken zijn meestal kopregels, paginanummers of
# losse opmaakresten.
MIN_BLOK_TEKENS = 20

# Een enkel blok mag niet onbeperkt lang worden.
MAX_BLOK_TEKENS = 1800


# ============================================================
# Tekst opschonen
# ============================================================

def normaliseer_witruimte(tekst):
    """
    Normaliseert witruimte zonder de inhoudelijke woorden te
    veranderen.
    """

    if not tekst:
        return ""

    regels = [
        re.sub(
            r"[ \t]+",
            " ",
            regel,
        ).strip()
        for regel in str(
            tekst
        ).splitlines()
    ]

    return "\n".join(
        regels
    ).strip()


def verwijder_paginamarkeringen(tekst):
    """
    Verwijdert de door prepare_ai_documents.py toegevoegde
    paginamarkeringen uit een los tekstdeel.
    """

    return re.sub(
        r"=+\s*PAGINA\s+\d+\s*=+",
        " ",
        tekst,
        flags=re.IGNORECASE,
    ).strip()


# ============================================================
# Pagina’s herkennen
# ============================================================

PAGINA_PATROON = re.compile(
    r"===== PAGINA (\d+) ====="
)


def splits_paginas(tekst):
    """
    Zet de volledige geëxtraheerde documenttekst om naar:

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
                "tekst": (
                    normaliseer_witruimte(
                        tekst
                    )
                ),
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
        ]

        paginantekst = (
            verwijder_paginamarkeringen(
                paginantekst
            )
        )

        paginantekst = (
            normaliseer_witruimte(
                paginantekst
            )
        )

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
# Paragrafen maken
# ============================================================

def splits_paragrafen(tekst):
    """
    Splitst een pagina eerst op lege regels.

    Zeer lange paragrafen worden vervolgens op zinsgrenzen
    opgebroken.
    """

    if not tekst:
        return []

    ruwe_paragrafen = re.split(
        r"\n\s*\n+",
        tekst,
    )

    paragrafen = []

    for ruwe_paragraaf in ruwe_paragrafen:
        paragraaf = " ".join(
            ruwe_paragraaf.split()
        ).strip()

        if len(paragraaf) < MIN_BLOK_TEKENS:
            continue

        if len(paragraaf) <= MAX_BLOK_TEKENS:
            paragrafen.append(
                paragraaf
            )
            continue

        zinnen = re.split(
            r"(?<=[.!?])\s+",
            paragraaf,
        )

        huidig = ""

        for zin in zinnen:
            zin = zin.strip()

            if not zin:
                continue

            kandidaat = (
                f"{huidig} {zin}".strip()
            )

            if (
                huidig
                and len(kandidaat)
                > MAX_BLOK_TEKENS
            ):
                paragrafen.append(
                    huidig
                )

                huidig = zin

            else:
                huidig = kandidaat

        if huidig:
            paragrafen.append(
                huidig
            )

    return paragrafen


# ============================================================
# Bronblokken maken
# ============================================================

def maak_bronblokken(
    tekst,
    prefix,
):
    """
    Maakt stabiele blok-ID's.

    Voorbeelden:

        I-P002-B003
        V-P007-B004

    I = inbreng
    V = verslag
    """

    paginas = splits_paginas(
        tekst
    )

    blokken = []

    for pagina_item in paginas:
        pagina = pagina_item[
            "pagina"
        ]

        paragrafen = splits_paragrafen(
            pagina_item["tekst"]
        )

        for bloknummer, paragraaf in enumerate(
            paragrafen,
            start=1,
        ):
            if pagina is None:
                blok_id = (
                    f"{prefix}-P000-"
                    f"B{bloknummer:03d}"
                )
            else:
                blok_id = (
                    f"{prefix}-P"
                    f"{pagina:03d}-"
                    f"B{bloknummer:03d}"
                )

            blokken.append(
                {
                    "blok_id": blok_id,
                    "pagina": pagina,
                    "tekst": paragraaf,
                }
            )

    return blokken


# ============================================================
# Blokken classificeren
# ============================================================

VRAAG_SIGNALEN = [
    "?",
    "kan de minister",
    "kan het kabinet",
    "kan de staatssecretaris",
    "hoe",
    "welke",
    "waarom",
    "wanneer",
    "wat",
    "wie",
    "in hoeverre",
    "is de minister bereid",
    "is het kabinet bereid",
    "is de staatssecretaris bereid",
    "vragen de minister",
    "vragen het kabinet",
    "vragen de staatssecretaris",
    "willen weten",
    "verzoeken de minister",
]

ANTWOORD_SIGNALEN = [
    "antwoord",
    "het kabinet",
    "de minister",
    "de staatssecretaris",
    "ik verwijs",
    "zoals aangegeven",
    "ja,",
    "nee,",
    "op dit moment",
    "de regering",
]


def bevat_signaal(
    tekst,
    signalen,
):
    tekst_klein = tekst.lower()

    return any(
        signaal in tekst_klein
        for signaal in signalen
    )


def is_vraagblok(blok):
    """
    Herkent blokken waarin waarschijnlijk een concrete vraag
    of een reeks vragen staat.
    """

    tekst = blok.get(
        "tekst",
        ""
    )

    return bevat_signaal(
        tekst,
        VRAAG_SIGNALEN,
    )


def is_antwoordblok(blok):
    """
    Herkent blokken waarin waarschijnlijk een antwoord of
    kabinetsreactie staat.
    """

    tekst = blok.get(
        "tekst",
        ""
    )

    return bevat_signaal(
        tekst,
        ANTWOORD_SIGNALEN,
    )


def is_kopblok(blok):
    """
    Herkent inhoudelijke koppen die context geven aan een
    vraag- of antwoordblok.
    """

    tekst = blok.get(
        "tekst",
        ""
    ).strip()

    if not tekst:
        return False

    tekst_klein = tekst.lower()

    kop_signalen = [
        "vragen en opmerkingen",
        "antwoord van het kabinet",
        "antwoord van de minister",
        "antwoord van de staatssecretaris",
        "inbreng van de leden",
        "fractie",
        "rapporteur",
    ]

    return (
        len(tekst) <= 250
        and any(
            signaal in tekst_klein
            for signaal in kop_signalen
        )
    )


# ============================================================
# Relevante context selecteren
# ============================================================

def selecteer_met_context(
    blokken,
    selectie_functie,
):
    """
    Selecteert kernblokken en voegt steeds het direct vorige en
    volgende blok toe.

    Hiermee blijven fractiekoppen, vraagcontext en aansluitende
    antwoordpassages beter behouden.
    """

    geselecteerde_indexes = set()

    for index, blok in enumerate(
        blokken
    ):
        if not selectie_functie(
            blok
        ):
            continue

        geselecteerde_indexes.add(
            index
        )

        if index > 0:
            geselecteerde_indexes.add(
                index - 1
            )

        if index + 1 < len(
            blokken
        ):
            geselecteerde_indexes.add(
                index + 1
            )

    # Relevante korte koppen ook bewaren.
    for index, blok in enumerate(
        blokken
    ):
        if is_kopblok(
            blok
        ):
            geselecteerde_indexes.add(
                index
            )

    return [
        blok
        for index, blok in enumerate(
            blokken
        )
        if index in geselecteerde_indexes
    ]


def selecteer_inbrengblokken(
    blokken,
):
    """
    Selecteert vragen uit de inbreng plus omliggende context.
    """

    geselecteerd = selecteer_met_context(
        blokken=blokken,
        selectie_functie=is_vraagblok,
    )

    # Van het begin van het document bewaren we hoogstens de
    # eerste twee blokken als identificerende context.
    eerste_blokken = blokken[
        :2
    ]

    gecombineerd = (
        eerste_blokken
        + geselecteerd
    )

    return dedupliceer_blokken(
        gecombineerd
    )


def selecteer_verslagblokken(
    blokken,
):
    """
    Selecteert antwoordpassages plus omliggende context.

    Blokken met vragen blijven ook behouden wanneer ze in het
    verslag direct boven het antwoord zijn overgenomen.
    """

    antwoord_context = (
        selecteer_met_context(
            blokken=blokken,
            selectie_functie=(
                is_antwoordblok
            ),
        )
    )

    vraag_context = (
        selecteer_met_context(
            blokken=blokken,
            selectie_functie=(
                is_vraagblok
            ),
        )
    )

    eerste_blokken = blokken[
        :2
    ]

    gecombineerd = (
        eerste_blokken
        + antwoord_context
        + vraag_context
    )

    return dedupliceer_blokken(
        gecombineerd
    )


def dedupliceer_blokken(blokken):
    """
    Houdt ieder blok-ID één keer en herstelt de oorspronkelijke
    documentvolgorde.
    """

    uniek = {}

    for blok in blokken:
        blok_id = blok.get(
            "blok_id"
        )

        if blok_id:
            uniek[
                blok_id
            ] = blok

    return sorted(
        uniek.values(),
        key=lambda item: (
            item.get(
                "pagina"
            )
            if item.get(
                "pagina"
            ) is not None
            else 0,
            item.get(
                "blok_id",
                "",
            ),
        ),
    )


# ============================================================
# Tekenbudget toepassen
# ============================================================

def blok_als_tekst(blok):
    """
    Formaat dat straks letterlijk naar het model gaat.
    """

    return (
        f"[{blok['blok_id']}]\n"
        f"{blok['tekst']}"
    )


def beperk_tot_budget(
    blokken,
    maximaal_tekens,
):
    """
    Neemt blokken in documentvolgorde op totdat het budget is
    bereikt.

    Er worden nooit halve blokken opgenomen.
    """

    geselecteerd = []
    gebruikt = 0

    for blok in blokken:
        bloktekst = blok_als_tekst(
            blok
        )

        kosten = len(
            bloktekst
        ) + 2

        if (
            geselecteerd
            and gebruikt + kosten
            > maximaal_tekens
        ):
            break

        if kosten > maximaal_tekens:
            continue

        geselecteerd.append(
            blok
        )

        gebruikt += kosten

    return {
        "blokken": geselecteerd,
        "tekens": gebruikt,
        "afgekapt": (
            len(geselecteerd)
            < len(blokken)
        ),
        "beschikbare_blokken": len(
            blokken
        ),
        "opgenomen_blokken": len(
            geselecteerd
        ),
    }


def blokken_naar_modeltekst(
    blokken,
):
    return "\n\n".join(
        blok_als_tekst(
            blok
        )
        for blok in blokken
    )


# ============================================================
# Eén paar compact maken
# ============================================================

def maak_compact_paar(
    paar,
    documentteksten,
):
    """
    Maakt een compact pakket voor één inbreng-verslagpaar.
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

    inbreng_tekst = (
        inbreng_document.get(
            "tekst",
            ""
        )
    )

    verslag_tekst = (
        verslag_document.get(
            "tekst",
            ""
        )
    )

    if not inbreng_tekst or not verslag_tekst:
        return {
            **paar,
            "status": (
                "documenttekst_ontbreekt"
            ),
        }

    alle_inbrengblokken = (
        maak_bronblokken(
            tekst=inbreng_tekst,
            prefix="I",
        )
    )

    alle_verslagblokken = (
        maak_bronblokken(
            tekst=verslag_tekst,
            prefix="V",
        )
    )

    relevante_inbrengblokken = (
        selecteer_inbrengblokken(
            alle_inbrengblokken
        )
    )

    relevante_verslagblokken = (
        selecteer_verslagblokken(
            alle_verslagblokken
        )
    )

    beperkte_inbreng = (
        beperk_tot_budget(
            blokken=(
                relevante_inbrengblokken
            ),
            maximaal_tekens=(
                MAX_TEKENS_INBRENG
            ),
        )
    )

    beperkte_verslag = (
        beperk_tot_budget(
            blokken=(
                relevante_verslagblokken
            ),
            maximaal_tekens=(
                MAX_TEKENS_VERSLAG
            ),
        )
    )

    compacte_inbrengtekst = (
        blokken_naar_modeltekst(
            beperkte_inbreng[
                "blokken"
            ]
        )
    )

    compacte_verslagtekst = (
        blokken_naar_modeltekst(
            beperkte_verslag[
                "blokken"
            ]
        )
    )

    totaal_tekens = (
        len(compacte_inbrengtekst)
        + len(compacte_verslagtekst)
    )

    status = "klaar_voor_compacte_ai"

    if (
        not beperkte_inbreng[
            "blokken"
        ]
        or not beperkte_verslag[
            "blokken"
        ]
    ):
        status = "onvoldoende_blokken"

    if (
        totaal_tekens
        > MAX_COMPACTE_TEKENS_TOTAAL
    ):
        status = (
            "compact_pakket_te_groot"
        )

    return {
        **paar,
        "status": status,

        "compacte_inbrengtekst": (
            compacte_inbrengtekst
        ),

        "compacte_verslagtekst": (
            compacte_verslagtekst
        ),

        # Alleen geselecteerde blokken worden bewaard. Daarmee
        # kunnen blok-ID's later deterministisch terugvertaald
        # worden naar exacte brontekst.
        "inbrengblokken": (
            beperkte_inbreng[
                "blokken"
            ]
        ),

        "verslagblokken": (
            beperkte_verslag[
                "blokken"
            ]
        ),

        "compact_statistieken": {
            "inbreng_tekens": len(
                compacte_inbrengtekst
            ),
            "verslag_tekens": len(
                compacte_verslagtekst
            ),
            "totaal_tekens": (
                totaal_tekens
            ),

            "inbreng_blokken_beschikbaar": (
                beperkte_inbreng[
                    "beschikbare_blokken"
                ]
            ),
            "inbreng_blokken_opgenomen": (
                beperkte_inbreng[
                    "opgenomen_blokken"
                ]
            ),
            "inbreng_afgekapt": (
                beperkte_inbreng[
                    "afgekapt"
                ]
            ),

            "verslag_blokken_beschikbaar": (
                beperkte_verslag[
                    "beschikbare_blokken"
                ]
            ),
            "verslag_blokken_opgenomen": (
                beperkte_verslag[
                    "opgenomen_blokken"
                ]
            ),
            "verslag_afgekapt": (
                beperkte_verslag[
                    "afgekapt"
                ]
            ),
        },
    }


# ============================================================
# Diagnostiek
# ============================================================

def print_diagnostiek(paar):
    print()
    print("=" * 80)

    print(
        f"Inbreng : "
        f"{paar.get('inbreng_onderwerp')}"
    )

    print(
        f"Verslag : "
        f"{paar.get('verslag_onderwerp')}"
    )

    print(
        f"Status  : "
        f"{paar.get('status')}"
    )

    stats = paar.get(
        "compact_statistieken",
        {},
    )

    if stats:
        print(
            f"Inbrengtekens : "
            f"{stats.get('inbreng_tekens')}"
        )

        print(
            f"Verslagtekens : "
            f"{stats.get('verslag_tekens')}"
        )

        print(
            f"Totaaltekens  : "
            f"{stats.get('totaal_tekens')}"
        )

        print(
            "Inbrengblokken : "
            f"{stats.get('inbreng_blokken_opgenomen')}"
            "/"
            f"{stats.get('inbreng_blokken_beschikbaar')}"
        )

        print(
            "Verslagblokken : "
            f"{stats.get('verslag_blokken_opgenomen')}"
            "/"
            f"{stats.get('verslag_blokken_beschikbaar')}"
        )

        print(
            f"Inbreng afgekapt: "
            f"{stats.get('inbreng_afgekapt')}"
        )

        print(
            f"Verslag afgekapt: "
            f"{stats.get('verslag_afgekapt')}"
        )

    print()
    print("Eerste inbrengblokken:")

    for blok in paar.get(
        "inbrengblokken",
        [],
    )[:3]:
        print(
            f"  {blok.get('blok_id')} "
            f"pagina={blok.get('pagina')}"
        )

        print(
            f"  {blok.get('tekst')[:300]}"
        )

    print()
    print("Eerste verslagblokken:")

    for blok in paar.get(
        "verslagblokken",
        [],
    )[:3]:
        print(
            f"  {blok.get('blok_id')} "
            f"pagina={blok.get('pagina')}"
        )

        print(
            f"  {blok.get('tekst')[:300]}"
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
        f"Paren om compact te maken: "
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
            "Compact AI-pakket maken..."
        )

        compact_paar = (
            maak_compact_paar(
                paar=paar,
                documentteksten=(
                    documentteksten
                ),
            )
        )

        resultaten.append(
            compact_paar
        )

        print_diagnostiek(
            compact_paar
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
        for paar in resultaten
        if paar.get(
            "status"
        ) == "klaar_voor_compacte_ai"
    )

    afgekapt = sum(
        1
        for paar in resultaten
        if (
            paar.get(
                "compact_statistieken",
                {},
            ).get(
                "inbreng_afgekapt"
            )
            or paar.get(
                "compact_statistieken",
                {},
            ).get(
                "verslag_afgekapt"
            )
        )
    )

    totaal_tekens = [
        paar.get(
            "compact_statistieken",
            {},
        ).get(
            "totaal_tekens"
        )
        for paar in resultaten
        if paar.get(
            "compact_statistieken"
        )
    ]

    print()
    print("=" * 80)
    print("SAMENVATTING")
    print("=" * 80)

    print(
        f"paren: {len(resultaten)}"
    )

    print(
        f"klaar_voor_compacte_ai: "
        f"{klaar}"
    )

    print(
        f"paren_met_afkapping: "
        f"{afgekapt}"
    )

    print(
        "grootste_pakket_tekens: "
        + str(
            max(totaal_tekens)
            if totaal_tekens
            else 0
        )
    )

    print()
    print(
        f"Compacte AI-pakketten opgeslagen in "
        f"{OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
