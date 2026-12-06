import json
from pathlib import Path


# ============================================================
# Configuratie
# ============================================================

INPUT_PATH = Path(
    "data/inbrengen_met_zaken.json"
)

OUTPUT_PATH = Path(
    "data/inbrengen_definitief.json"
)


# ============================================================
# Hulpfuncties
# ============================================================

STERKE_ROUTES = {
    "bovenliggende_zaak",
    "eerste_pagina",
}

TEKST_ROUTES = {
    "onderwerp",
    "titel",
}


def maak_kandidatenindex(inbreng):
    """
    Maakt een index van de eerder samengestelde
    Kamerstukkandidaten.
    """

    index = {}

    for kandidaat in inbreng.get(
        "kamerstukkandidaten",
        [],
    ):
        nummer = kandidaat.get(
            "kamerstuknummer"
        )

        if nummer:
            index[nummer] = kandidaat

    return index


def maak_resolutieindex(inbreng):
    """
    Maakt een index van de technische Kamerstukresoluties.
    """

    index = {}

    for resolutie in inbreng.get(
        "kamerstuk_resoluties",
        [],
    ):
        nummer = resolutie.get(
            "kamerstuknummer"
        )

        if nummer:
            index[nummer] = resolutie

    return index


def get_routes(kandidaat):
    """
    Geeft de gevonden routes als set terug.
    """

    return set(
        kandidaat.get(
            "gevonden_via",
            [],
        )
    )


def is_sterke_kandidaat(kandidaat):
    """
    Een kandidaat is sterk wanneer deze is gevonden via
    de bovenliggende zaak of de eerste pagina.
    """

    routes = get_routes(kandidaat)

    return bool(
        routes & STERKE_ROUTES
    )


def is_alleen_tekst(kandidaat):
    """
    True wanneer kandidaat uitsluitend uit Titel/Onderwerp
    afkomstig is.
    """

    routes = get_routes(kandidaat)

    if not routes:
        return False

    return routes.issubset(
        TEKST_ROUTES
    )


def eerste_resolved_match(resolutie):
    """
    Geeft de eerste zaakmatch van een succesvolle technische
    resolutie terug.

    In deze fase accepteren we alleen eenduidige resoluties.
    """

    if not resolutie:
        return None

    if resolutie.get("status") != "resolved":
        return None

    matches = resolutie.get(
        "matches",
        [],
    )

    if len(matches) != 1:
        return None

    return matches[0]


# ============================================================
# Conflictdetectie
# ============================================================

def sterke_matches(inbreng, kandidatenindex, resolutieindex):
    """
    Verzamelt de zaak-ID's die via een sterke route zijn
    bevestigd.
    """

    matches = {}

    for nummer, kandidaat in (
        kandidatenindex.items()
    ):
        if not is_sterke_kandidaat(
            kandidaat
        ):
            continue

        resolutie = resolutieindex.get(
            nummer
        )

        match = eerste_resolved_match(
            resolutie
        )

        if not match:
            continue

        zaak_id = match.get(
            "zaak_id"
        )

        if zaak_id:
            matches[zaak_id] = {
                "kamerstuknummer": nummer,
                "zaak": match,
                "routes": sorted(
                    get_routes(
                        kandidaat
                    )
                ),
            }

    return matches


def tekstkandidaat_conflicteert(
    kamerstuknummer,
    kandidaat,
    resolutie,
    sterke_zaakmatches,
):
    """
    Bepaalt of een kandidaat die uitsluitend in Titel/Onderwerp
    is gevonden moet worden afgewezen.

    Een technisch opgeloste tekstkandidaat wordt als conflict
    behandeld als:

    - er minimaal één sterke zaakmatch bestaat;
    - deze tekstkandidaat naar een andere Zaak.Id verwijst;
    - en de kandidaat zelf niet via een sterke route is bevestigd.
    """

    if not is_alleen_tekst(
        kandidaat
    ):
        return False

    if not sterke_zaakmatches:
        return False

    match = eerste_resolved_match(
        resolutie
    )

    if not match:
        return False

    zaak_id = match.get(
        "zaak_id"
    )

    if not zaak_id:
        return False

    if zaak_id in sterke_zaakmatches:
        return False

    return True


# ============================================================
# Accepteren / afwijzen
# ============================================================

def beoordeel_kandidaat(
    kamerstuknummer,
    kandidaat,
    resolutie,
    sterke_zaakmatches,
):
    """
    Geeft een acceptatiebesluit voor één kandidaat terug.
    """

    routes = sorted(
        get_routes(
            kandidaat
        )
    )

    if not kandidaat.get(
        "automatisch_geagendeerd",
        False,
    ):
        return {
            "kamerstuknummer": kamerstuknummer,
            "geaccepteerd": False,
            "reden": (
                "alleen_contextuele_verwijzing"
            ),
            "gevonden_via": routes,
        }

    if not resolutie:
        return {
            "kamerstuknummer": kamerstuknummer,
            "geaccepteerd": False,
            "reden": (
                "geen_technische_resolutie"
            ),
            "gevonden_via": routes,
        }

    if resolutie.get("status") != "resolved":
        return {
            "kamerstuknummer": kamerstuknummer,
            "geaccepteerd": False,
            "reden": (
                "resolutie_niet_eenduidig"
            ),
            "resolutiestatus": resolutie.get(
                "status"
            ),
            "gevonden_via": routes,
        }

    match = eerste_resolved_match(
        resolutie
    )

    if not match:
        return {
            "kamerstuknummer": kamerstuknummer,
            "geaccepteerd": False,
            "reden": (
                "geen_eenduidige_zaakmatch"
            ),
            "gevonden_via": routes,
        }

    if is_sterke_kandidaat(
        kandidaat
    ):
        return {
            "kamerstuknummer": kamerstuknummer,
            "geaccepteerd": True,
            "reden": "sterke_bron",
            "gevonden_via": routes,
            "zaak": match,
        }

    if tekstkandidaat_conflicteert(
        kamerstuknummer=kamerstuknummer,
        kandidaat=kandidaat,
        resolutie=resolutie,
        sterke_zaakmatches=(
            sterke_zaakmatches
        ),
    ):
        return {
            "kamerstuknummer": kamerstuknummer,
            "geaccepteerd": False,
            "reden": (
                "tekstbron_conflicteert_met_"
                "sterke_bron"
            ),
            "gevonden_via": routes,
            "zaak": match,
        }

    # Alleen Titel/Onderwerp, maar geen conflict.
    return {
        "kamerstuknummer": kamerstuknummer,
        "geaccepteerd": True,
        "reden": (
            "tekstbron_zonder_conflict"
        ),
        "gevonden_via": routes,
        "zaak": match,
    }


# ============================================================
# Voortouwcommissie bepalen
# ============================================================

def get_voortouwcommissie(inbreng):
    """
    Neemt de voortouwcommissie over uit de bovenliggende zaak.

    In onze huidige dataset staat deze informatie reeds in
    inbreng['zaken'].
    """

    gevonden = []

    for zaak in inbreng.get(
        "zaken",
        [],
    ):
        for commissie in zaak.get(
            "voortouwcommissies",
            [],
        ):
            commissie_id = commissie.get(
                "commissie_id"
            )

            sleutel = (
                commissie_id,
                commissie.get("afkorting"),
                commissie.get("naam"),
            )

            if sleutel not in [
                (
                    item.get("commissie_id"),
                    item.get("afkorting"),
                    item.get("naam"),
                )
                for item in gevonden
            ]:
                gevonden.append(
                    {
                        "commissie_id": (
                            commissie_id
                        ),
                        "afkorting": commissie.get(
                            "afkorting"
                        ),
                        "naam": commissie.get(
                            "naam"
                        ),
                    }
                )

    return gevonden


# ============================================================
# Eén inbreng finaliseren
# ============================================================

def finalize_inbreng(inbreng):
    """
    Maakt de definitieve inhoudelijke representatie van één
    inbreng.
    """

    kandidatenindex = (
        maak_kandidatenindex(
            inbreng
        )
    )

    resolutieindex = (
        maak_resolutieindex(
            inbreng
        )
    )

    sterke_zaakmatches = sterke_matches(
        inbreng=inbreng,
        kandidatenindex=kandidatenindex,
        resolutieindex=resolutieindex,
    )

    beoordelingen = []

    definitieve_zaken = {}

    # --------------------------------------------------------
    # Bovenliggende zaken altijd opnemen
    # --------------------------------------------------------
    #
    # Een zaak kan al aan de inbreng gekoppeld zijn terwijl
    # nog geen Kamerstukdossier/volgnummer beschikbaar is.
    # De directe Document -> Zaakrelatie is zelf een geldige
    # route en mag daarom niet afhankelijk zijn van het bestaan
    # van een Kamerstuknummer.

    for zaak in inbreng.get(
        "zaken",
        [],
    ):
        zaak_id = zaak.get(
            "zaak_id"
        )

        if not zaak_id:
            continue

        definitieve_zaken[
            zaak_id
        ] = {
            "zaak_id": zaak_id,
            "zaaknummer": zaak.get(
                "zaaknummer"
            ),
            "soort": zaak.get(
                "soort"
            ),
            "titel": zaak.get(
                "titel"
            ),
            "onderwerp": zaak.get(
                "onderwerp"
            ),
            "vergaderjaar": zaak.get(
                "vergaderjaar"
            ),
            "kamerstuknummers": list(
                zaak.get(
                    "kamerstuknummers",
                    [],
                )
            ),
            "gevonden_via": [
                "bovenliggende_zaak"
            ],
        }
    
    for kamerstuknummer, kandidaat in (
        kandidatenindex.items()
    ):
        resolutie = resolutieindex.get(
            kamerstuknummer
        )

        beoordeling = beoordeel_kandidaat(
            kamerstuknummer=kamerstuknummer,
            kandidaat=kandidaat,
            resolutie=resolutie,
            sterke_zaakmatches=(
                sterke_zaakmatches
            ),
        )

        beoordelingen.append(
            beoordeling
        )

        if not beoordeling.get(
            "geaccepteerd",
            False,
        ):
            continue

        zaak = beoordeling.get(
            "zaak"
        )

        if not zaak:
            continue

        zaak_id = zaak.get(
            "zaak_id"
        )

        if not zaak_id:
            continue

        if zaak_id not in definitieve_zaken:
            definitieve_zaken[
                zaak_id
            ] = {
                "zaak_id": zaak_id,
                "zaaknummer": zaak.get(
                    "zaaknummer"
                ),
                "soort": zaak.get(
                    "soort"
                ),
                "titel": zaak.get(
                    "titel"
                ),
                "onderwerp": zaak.get(
                    "onderwerp"
                ),
                "vergaderjaar": zaak.get(
                    "vergaderjaar"
                ),
                "kamerstuknummers": [],
                "gevonden_via": [],
            }

        definitieve_zaken[
            zaak_id
        ]["kamerstuknummers"].append(
            kamerstuknummer
        )

        definitieve_zaken[
            zaak_id
        ]["gevonden_via"].extend(
            beoordeling.get(
                "gevonden_via",
                [],
            )
        )

    # Dubbelen verwijderen.
    for zaak in (
        definitieve_zaken.values()
    ):
        zaak[
            "kamerstuknummers"
        ] = list(
            dict.fromkeys(
                zaak[
                    "kamerstuknummers"
                ]
            )
        )

        zaak[
            "gevonden_via"
        ] = list(
            dict.fromkeys(
                zaak[
                    "gevonden_via"
                ]
            )
        )

    verworpen = [
        beoordeling
        for beoordeling in beoordelingen
        if not beoordeling.get(
            "geaccepteerd",
            False,
        )
    ]

    voortouwcommissies = (
        get_voortouwcommissie(
            inbreng
        )
    )

    return {
        "document_id": inbreng.get(
            "document_id"
        ),

        "documentnummer": inbreng.get(
            "documentnummer"
        ),

        "datum": inbreng.get(
            "datum"
        ),
        "titel": inbreng.get(
            "titel"
        ),
        "onderwerp": inbreng.get(
            "onderwerp"
        ),

        "soort": inbreng.get(
            "soort"
        ),
        "voortouwcommissies": (
            voortouwcommissies
        ),
        "geagendeerde_zaken": list(
            definitieve_zaken.values()        ),
        "verworpen_kandidaten": (
            verworpen
        ),
        "contextuele_verwijzingen": (
            inbreng.get(
                "alleen_contextuele_verwijzingen",
                [],
            )
        ),
    }


# ============================================================
# Diagnostiek
# ============================================================

def print_diagnostiek(inbreng):
    """
    Toont alleen de inhoudelijk relevante einduitkomst.
    """

    print()
    print("=" * 80)

    print(
        f"Document-ID : "
        f"{inbreng.get('document_id')}"
    )

    print(
        f"Documentnummer: "
        f"{inbreng.get('documentnummer')}"
    )

    print(
        f"Onderwerp   : "
        f"{inbreng.get('onderwerp')}"
    )

    commissies = inbreng.get(
        "voortouwcommissies",
        [],
    )

    if commissies:
        print(
            "Voortouw    : "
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
            "Voortouw    : NIET GEVONDEN"
        )

    print()
    print("Definitieve geagendeerde zaken:")

    zaken = inbreng.get(
        "geagendeerde_zaken",
        [],
    )

    if not zaken:
        print("  NIETS")

    for zaak in zaken:
        print()
        print(
            f"  Zaaknummer : "
            f"{zaak.get('zaaknummer')}"
        )

        print(
            f"  Soort      : "
            f"{zaak.get('soort')}"
        )

        print(
            f"  Onderwerp  : "
            f"{zaak.get('onderwerp')}"
        )

        print(
            "  Kamerstuk  : "
            + ", ".join(
                zaak.get(
                    "kamerstuknummers",
                    [],
                )
            )
        )

        print(
            "  Via        : "
            + ", ".join(
                zaak.get(
                    "gevonden_via",
                    [],
                )
            )
        )

    verworpen = inbreng.get(
        "verworpen_kandidaten",
        [],
    )

    print()
    print("Verworpen kandidaten:")

    if not verworpen:
        print("  NIETS")

    for kandidaat in verworpen:
        print(
            f"  "
            f"{kandidaat.get('kamerstuknummer')} "
            f"-> {kandidaat.get('reden')}"
        )


# ============================================================
# Samenvatting
# ============================================================

def maak_samenvatting(resultaten):
    """
    Telt de kernresultaten.
    """

    return {
        "inbrengen": len(resultaten),
        "met_zaken": sum(
            1
            for item in resultaten
            if item.get(
                "geagendeerde_zaken"
            )
        ),
        "zonder_zaken": sum(
            1
            for item in resultaten
            if not item.get(
                "geagendeerde_zaken"
            )
        ),
        "verworpen_kandidaten": sum(
            len(
                item.get(
                    "verworpen_kandidaten",
                    [],
                )
            )
            for item in resultaten
        ),
    }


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
            "src/resolve_kamerstuknummers.py uit."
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
            "Inbreng finaliseren..."
        )

        verwerkt = finalize_inbreng(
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
        f"Klaar. Definitieve inbrengen opgeslagen in "
        f"{OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
