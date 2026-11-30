import json
from pathlib import Path


# ============================================================
# Configuratie
# ============================================================

INPUT_PATH = Path(
    "data/inbrengen_met_eerste_pagina.json"
)

OUTPUT_PATH = Path(
    "data/inbrengen_met_kandidaten.json"
)


# ============================================================
# Kandidaat toevoegen
# ============================================================

def voeg_kandidaat_toe(
    kandidaten,
    kamerstuknummer,
    route,
    automatisch_geagendeerd=True,
    context=None,
    originele_tekst=None,
):
    """
    Voegt een Kamerstuknummer toe of vult de bestaande
    kandidaat met aanvullende herkomstinformatie aan.
    """

    if not kamerstuknummer:
        return

    if kamerstuknummer not in kandidaten:
        kandidaten[kamerstuknummer] = {
            "kamerstuknummer": kamerstuknummer,
            "gevonden_via": [],
            "contexten": [],
            "originele_teksten": [],
            "automatisch_geagendeerd": False,
        }

    kandidaat = kandidaten[
        kamerstuknummer
    ]

    kandidaat["gevonden_via"].append(
        route
    )

    if context:
        kandidaat["contexten"].append(
            context
        )

    if originele_tekst:
        kandidaat["originele_teksten"].append(
            originele_tekst
        )

    # Een kandidaat is automatisch bruikbaar zodra ten minste
    # één betrouwbare route hem als geagendeerd aanwijst.
    if automatisch_geagendeerd:
        kandidaat[
            "automatisch_geagendeerd"
        ] = True


# ============================================================
# Eén inbreng combineren
# ============================================================

def combineer_inbreng(inbreng):
    """
    Combineert de drie inhoudelijke routes en houdt voetnoten
    als afzonderlijke, niet-automatische verwijzingen bij.
    """

    resultaat = dict(inbreng)

    kandidaten = {}

    # --------------------------------------------------------
    # Route 1: bovenliggende zaak
    # --------------------------------------------------------

    for zaak in inbreng.get(
        "zaken",
        [],
    ):
        for kamerstuknummer in zaak.get(
            "kamerstuknummers",
            [],
        ):
            voeg_kandidaat_toe(
                kandidaten=kandidaten,
                kamerstuknummer=kamerstuknummer,
                route="bovenliggende_zaak",
                automatisch_geagendeerd=True,
                context="gestructureerde_zaakrelatie",
            )

    # --------------------------------------------------------
    # Route 2: Onderwerp en Titel
    # --------------------------------------------------------

    for tekstvondst in inbreng.get(
        "kamerstuknummers_tekst",
        [],
    ):
        kamerstuknummer = tekstvondst.get(
            "kamerstuknummer"
        )

        gevonden_via = tekstvondst.get(
            "gevonden_via",
            [],
        )

        originele_teksten = tekstvondst.get(
            "originele_teksten",
            [],
        )

        contexten = tekstvondst.get(
            "contexten",
            [],
        )

        for route in gevonden_via:
            voeg_kandidaat_toe(
                kandidaten=kandidaten,
                kamerstuknummer=kamerstuknummer,
                route=route,
                automatisch_geagendeerd=True,
                context=(
                    ", ".join(contexten)
                    if contexten
                    else route
                ),
                originele_tekst=(
                    " | ".join(
                        originele_teksten
                    )
                    if originele_teksten
                    else None
                ),
            )

    # --------------------------------------------------------
    # Route 3: eerste pagina
    # --------------------------------------------------------

    eerste_pagina = inbreng.get(
        "eerste_pagina",
        {},
    )

    for paginavondst in eerste_pagina.get(
        "kamerstuknummers",
        [],
    ):
        voeg_kandidaat_toe(
            kandidaten=kandidaten,
            kamerstuknummer=paginavondst.get(
                "kamerstuknummer"
            ),
            route="eerste_pagina",
            automatisch_geagendeerd=(
                paginavondst.get(
                    "automatisch_geagendeerd",
                    False,
                )
            ),
            context=paginavondst.get(
                "context"
            ),
            originele_tekst=paginavondst.get(
                "originele_tekst"
            ),
        )

    # --------------------------------------------------------
    # Dubbelen binnen metadata verwijderen
    # --------------------------------------------------------

    for kandidaat in kandidaten.values():
        kandidaat["gevonden_via"] = list(
            dict.fromkeys(
                kandidaat[
                    "gevonden_via"
                ]
            )
        )

        kandidaat["contexten"] = list(
            dict.fromkeys(
                kandidaat["contexten"]
            )
        )

        kandidaat[
            "originele_teksten"
        ] = list(
            dict.fromkeys(
                kandidaat[
                    "originele_teksten"
                ]
            )
        )

    resultaat[
        "kamerstukkandidaten"
    ] = list(
        kandidaten.values()
    )

    resultaat[
        "geagendeerde_kamerstuknummers"
    ] = [
        kandidaat[
            "kamerstuknummer"
        ]
        for kandidaat in kandidaten.values()
        if kandidaat[
            "automatisch_geagendeerd"
        ]
    ]

    resultaat[
        "alleen_contextuele_verwijzingen"
    ] = [
        kandidaat[
            "kamerstuknummer"
        ]
        for kandidaat in kandidaten.values()
        if not kandidaat[
            "automatisch_geagendeerd"
        ]
    ]

    return resultaat


# ============================================================
# Diagnostiek
# ============================================================

def print_diagnostiek(inbreng):
    """
    Toont de definitieve kandidaten per inbreng.
    """

    print()
    print("=" * 80)

    print(
        f"Document-ID : "
        f"{inbreng.get('document_id')}"
    )

    print(
        f"Onderwerp   : "
        f"{inbreng.get('onderwerp')}"
    )

    print()
    print("Geagendeerde kandidaten:")

    kandidaten = inbreng.get(
        "kamerstukkandidaten",
        [],
    )

    geagendeerd = [
        kandidaat
        for kandidaat in kandidaten
        if kandidaat.get(
            "automatisch_geagendeerd"
        )
    ]

    if not geagendeerd:
        print("  NIETS")

    for kandidaat in geagendeerd:
        print(
            f"  {kandidaat['kamerstuknummer']}"
        )

        print(
            "    via     : "
            + ", ".join(
                kandidaat["gevonden_via"]
            )
        )

    contextueel = [
        kandidaat
        for kandidaat in kandidaten
        if not kandidaat.get(
            "automatisch_geagendeerd"
        )
    ]

    print()
    print("Alleen contextueel/voetnoot:")

    if not contextueel:
        print("  NIETS")

    for kandidaat in contextueel:
        print(
            f"  {kandidaat['kamerstuknummer']}"
        )

        print(
            "    context : "
            + ", ".join(
                kandidaat["contexten"]
            )
        )


# ============================================================
# Main
# ============================================================

def main():
    print(
        f"Inlezen van {INPUT_PATH}..."
    )

    if not INPUT_PATH.exists():
        raise FileNotFoundError(
            f"Inputbestand ontbreekt: "
            f"{INPUT_PATH}. Voer eerst "
            "src/extract_eerste_pagina.py uit."
        )

    with INPUT_PATH.open(
        "r",
        encoding="utf-8",
    ) as bestand:
        inbrengen = json.load(
            bestand
        )

    print(
        f"Gevonden: {len(inbrengen)} inbrengen"
    )

    resultaten = []

    for index, inbreng in enumerate(
        inbrengen,
        start=1,
    ):
        print()
        print(
            f"[{index}/{len(inbrengen)}] "
            "Kandidaten combineren..."
        )

        verwerkt = combineer_inbreng(
            inbreng
        )

        resultaten.append(
            verwerkt
        )

        print_diagnostiek(
            verwerkt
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

    print()
    print("=" * 80)

    print(
        f"Klaar. Resultaat opgeslagen in "
        f"{OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
