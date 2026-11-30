import json
from pathlib import Path

import requests


# ============================================================
# Configuratie
# ============================================================

ODATA_BASE_URL = (
    "https://gegevensmagazijn.tweedekamer.nl/OData/v4/2.0"
)

INPUT_PATH = Path(
    "data/inbrengen_met_kandidaten.json"
)

OUTPUT_PATH = Path(
    "data/inbrengen_met_zaken.json"
)

TIMEOUT = 30


# ============================================================
# Algemene OData-helper
# ============================================================

def odata_get(endpoint, params=None):
    """
    Voert een GET-request uit op de OData API.

    Bij een HTTP-fout wordt ook de responsebody opgenomen,
    zodat een foutieve OData-query gericht kan worden
    onderzocht.
    """

    url = f"{ODATA_BASE_URL}/{endpoint}"

    response = requests.get(
        url,
        params=params,
        timeout=TIMEOUT,
    )

    try:
        response.raise_for_status()

    except requests.HTTPError as exc:
        raise requests.HTTPError(
            "OData-request mislukt. "
            f"URL: {response.url}. "
            f"Status: {response.status_code}. "
            f"Response: {response.text[:2000]}"
        ) from exc

    return response.json()


# ============================================================
# Kamerstuknummer ontleden
# ============================================================

def parse_kamerstuknummer(kamerstuknummer):
    """
    Ontleedt ons genormaliseerde Kamerstuknummer.

    Voorbeelden:

        32011-140

    wordt:

        dossier = 32011
        toevoeging = None
        volgnummer = 140


        21501-04-308

    wordt:

        dossier = 21501
        toevoeging = 04
        volgnummer = 308


        37020-VII-7

    wordt:

        dossier = 37020
        toevoeging = VII
        volgnummer = 7
    """

    if not kamerstuknummer:
        raise ValueError(
            "Leeg Kamerstuknummer."
        )

    delen = kamerstuknummer.split("-")

    if len(delen) == 2:
        dossier, volgnummer = delen

        toevoeging = None

    elif len(delen) == 3:
        dossier, toevoeging, volgnummer = delen

    else:
        raise ValueError(
            "Onverwacht Kamerstuknummerformaat: "
            f"{kamerstuknummer}"
        )

    try:
        volgnummer_int = int(volgnummer)

    except ValueError as exc:
        raise ValueError(
            "Volgnummer is niet numeriek in "
            f"{kamerstuknummer}"
        ) from exc

    return {
        "dossier": dossier,
        "toevoeging": toevoeging,
        "volgnummer": volgnummer_int,
    }


# ============================================================
# Bestaande zaakroute controleren
# ============================================================

def zoek_bestaande_zaakmatch(
    inbreng,
    kamerstuknummer,
):
    """
    Controleert eerst of het Kamerstuknummer al via de
    bovenliggende zaak is gevonden.

    Als dat zo is, hoeven we geen aanvullende OData-query uit
    te voeren: de Zaak.Id is dan al bekend.
    """

    matches = []

    for zaak in inbreng.get(
        "zaken",
        [],
    ):
        zaak_kamerstuknummers = zaak.get(
            "kamerstuknummers",
            [],
        )

        if kamerstuknummer not in zaak_kamerstuknummers:
            continue

        matches.append(
            {
                "zaak_id": zaak.get("zaak_id"),
                "zaaknummer": zaak.get("zaaknummer"),
                "soort": zaak.get("soort"),
                "titel": zaak.get("titel"),
                "onderwerp": zaak.get("onderwerp"),
                "vergaderjaar": zaak.get(
                    "vergaderjaar"
                ),
                "volgnummer": zaak.get(
                    "volgnummer"
                ),
                "resolutiebron": (
                    "bestaande_bovenliggende_zaak"
                ),
            }
        )

    return matches


# ============================================================
# Kamerstukdossier zoeken
# ============================================================

def zoek_kamerstukdossiers(
    dossiernummer,
    toevoeging=None,
):
    """
    Zoekt Kamerstukdossiers op dossiernummer en eventuele
    toevoeging.

    Kamerstukdossier.Nummer is in OData een numeriek veld.
    Daarom wordt het dossiernummer zonder aanhalingstekens
    in het filter opgenomen.
    """

    try:
        dossiernummer_int = int(dossiernummer)

    except (TypeError, ValueError) as exc:
        raise ValueError(
            "Ongeldig dossiernummer: "
            f"{dossiernummer}"
        ) from exc

    filters = [
        f"Nummer eq {dossiernummer_int}",
        "Verwijderd eq false",
    ]

    if toevoeging is None:
        filters.append(
            "(Toevoeging eq null or Toevoeging eq '')"
        )

    else:
        escaped_toevoeging = str(
            toevoeging
        ).replace(
            "'",
            "''",
        )

        filters.append(
            f"Toevoeging eq '{escaped_toevoeging}'"
        )

    params = {
        "$filter": " and ".join(filters),
    }

    data = odata_get(
        "Kamerstukdossier",
        params=params,
    )

    return data.get("value", [])

# ============================================================
# Zaken van dossier ophalen
# ============================================================

def get_zaken_van_dossier(
    dossier_id,
    volgnummer=None,
):
    """
    Haalt zaken uit een Kamerstukdossier.

    Wanneer een volgnummer is opgegeven, gebeurt de filtering
    direct in OData.
    """

    endpoint = (
        f"Kamerstukdossier({dossier_id})/Zaak"
    )

    params = None

    if volgnummer is not None:
        params = {
            "$filter": (
                f"Volgnummer eq {int(volgnummer)} "
                "and Verwijderd eq false"
            )
        }

    data = odata_get(
        endpoint,
        params=params,
    )

    return data.get("value", [])

def get_documenten_van_dossier(
    dossier_id,
    volgnummer,
):
    """
    Haalt uitsluitend documenten op die binnen het
    Kamerstukdossier het gevraagde Volgnummer hebben.

    De filtering gebeurt door OData, zodat ook zeer grote
    Kamerstukdossiers zoals 22112 betrouwbaar doorzocht
    kunnen worden.
    """

    endpoint = (
        f"Kamerstukdossier({dossier_id})/Document"
    )

    params = {
        "$filter": (
            f"Volgnummer eq {int(volgnummer)} "
            "and Verwijderd eq false"
        )
    }

    data = odata_get(
        endpoint,
        params=params,
    )

    return data.get("value", [])


def get_zaken_van_document(document_id):
    """
    Haalt alle zaken op die aan een Document zijn gekoppeld.
    """

    endpoint = (
        f"Document({document_id})/Zaak"
    )

    data = odata_get(endpoint)

    return data.get("value", [])


def normaliseer_document(document):
    """
    Maakt een compacte weergave van een Document dat bij het
    gezochte Kamerstuknummer is gevonden.
    """

    return {
        "document_id": document.get("Id"),
        "documentnummer": document.get(
            "DocumentNummer"
        ),
        "soort": document.get("Soort"),
        "titel": document.get("Titel"),
        "onderwerp": document.get("Onderwerp"),
        "datum": document.get("Datum"),
        "vergaderjaar": document.get(
            "Vergaderjaar"
        ),
        "volgnummer": document.get(
            "Volgnummer"
        ),
    }

def resolve_via_document(
    dossiers,
    verwacht_volgnummer,
):
    """
    Probeert een Kamerstuknummer te resolveren via:

        Kamerstukdossier
        -> Document.Volgnummer
        -> Document
        -> Zaak

    Geeft alle gevonden documenten, gekoppelde zaken en
    eventuele fouten terug.
    """

    gevonden_documenten = []
    gevonden_zaken = []
    fouten = []

    for dossier in dossiers:
        dossier_id = dossier.get("Id")

        if not dossier_id:
            continue

        try:
            documenten = get_documenten_van_dossier(
                dossier_id=dossier_id,
                volgnummer=verwacht_volgnummer,
            )
        except requests.RequestException as exc:
            fouten.append(
                {
                    "stap": (
                        "documenten_van_dossier_ophalen"
                    ),
                    "kamerstukdossier_id": dossier_id,
                    "fout": str(exc),
                }
            )

            continue

        for document in documenten:
            if document.get(
                "Verwijderd",
                False,
            ):
                continue

            document_volgnummer = document.get(
                "Volgnummer"
            )

            # Sommige API-responses kunnen een getal als string
            # leveren. Daarom vergelijken we via int.
            try:
                document_volgnummer_int = int(
                    document_volgnummer
                )

            except (TypeError, ValueError):
                continue

            if (
                document_volgnummer_int
                != verwacht_volgnummer
            ):
                continue

            document_info = normaliseer_document(
                document
            )

            document_info[
                "kamerstukdossier_id"
            ] = dossier_id

            document_info[
                "dossiernummer"
            ] = dossier.get("Nummer")

            document_info[
                "toevoeging"
            ] = dossier.get("Toevoeging")

            gevonden_documenten.append(
                document_info
            )

            document_id = document.get("Id")

            if not document_id:
                continue

            try:
                zaken = get_zaken_van_document(
                    document_id
                )

            except requests.RequestException as exc:
                fouten.append(
                    {
                        "stap": (
                            "zaken_van_document_ophalen"
                        ),
                        "document_id": document_id,
                        "fout": str(exc),
                    }
                )

                continue

            for zaak in zaken:
                if zaak.get(
                    "Verwijderd",
                    False,
                ):
                    continue

                gevonden_zaken.append(
                    {
                        "zaak_id": zaak.get("Id"),
                        "zaaknummer": zaak.get(
                            "Nummer"
                        ),
                        "soort": zaak.get("Soort"),
                        "titel": zaak.get("Titel"),
                        "onderwerp": zaak.get(
                            "Onderwerp"
                        ),
                        "vergaderjaar": zaak.get(
                            "Vergaderjaar"
                        ),
                        "volgnummer": zaak.get(
                            "Volgnummer"
                        ),
                        "kamerstukdossier_id": (
                            dossier_id
                        ),
                        "dossiernummer": dossier.get(
                            "Nummer"
                        ),
                        "toevoeging": dossier.get(
                            "Toevoeging"
                        ),
                        "document_id": document_id,
                        "documentnummer": document.get(
                            "DocumentNummer"
                        ),
                        "documentsoort": document.get(
                            "Soort"
                        ),
                        "documentonderwerp": (
                            document.get("Onderwerp")
                        ),
                        "resolutiebron": (
                            "odata_document_en_zaakrelatie"
                        ),
                    }
                )

    # Dubbele documenten verwijderen.
    unieke_documenten = {}

    for document in gevonden_documenten:
        document_id = document.get(
            "document_id"
        )

        if document_id:
            unieke_documenten[
                document_id
            ] = document

    # Dubbele zaken verwijderen.
    unieke_zaken = {}

    for zaak in gevonden_zaken:
        zaak_id = zaak.get("zaak_id")

        if zaak_id:
            unieke_zaken[
                zaak_id
            ] = zaak

    return {
        "documenten": list(
            unieke_documenten.values()
        ),
        "zaken": list(
            unieke_zaken.values()
        ),
        "fouten": fouten,
    }

def resolve_via_zaak_volgnummer(
    dossiers,
    verwacht_volgnummer,
):
    """
    Fallbackroute:

        Kamerstukdossier
        -> Zaak.Volgnummer

    Deze route wordt alleen gebruikt wanneer de documentroute
    geen gekoppelde zaak heeft opgeleverd.
    """

    matches = []
    fouten = []

    for dossier in dossiers:
        dossier_id = dossier.get("Id")

        if not dossier_id:
            continue

        try:
            zaken = get_zaken_van_dossier(
                dossier_id=dossier_id,
                volgnummer=verwacht_volgnummer,
            )

        except requests.RequestException as exc:
            fouten.append(
                {
                    "stap": (
                        "zaken_van_dossier_ophalen"
                    ),
                    "kamerstukdossier_id": dossier_id,
                    "fout": str(exc),
                }
            )

            continue

        for zaak in zaken:
            if zaak.get(
                "Verwijderd",
                False,
            ):
                continue

            zaak_volgnummer = zaak.get(
                "Volgnummer"
            )

            try:
                zaak_volgnummer_int = int(
                    zaak_volgnummer
                )

            except (TypeError, ValueError):
                continue

            if (
                zaak_volgnummer_int
                != verwacht_volgnummer
            ):
                continue

            matches.append(
                normaliseer_zaak(
                    zaak=zaak,
                    dossier=dossier,
                )
            )

    unieke_matches = {}

    for match in matches:
        zaak_id = match.get("zaak_id")

        if zaak_id:
            unieke_matches[
                zaak_id
            ] = match

    return {
        "zaken": list(
            unieke_matches.values()
        ),
        "fouten": fouten,
    }

# ============================================================
# Zaak normaliseren
# ============================================================

def normaliseer_zaak(
    zaak,
    dossier,
):
    """
    Maakt compacte resolver-output van een gevonden Zaak.
    """

    return {
        "zaak_id": zaak.get("Id"),
        "zaaknummer": zaak.get("Nummer"),
        "soort": zaak.get("Soort"),
        "titel": zaak.get("Titel"),
        "onderwerp": zaak.get("Onderwerp"),
        "vergaderjaar": zaak.get(
            "Vergaderjaar"
        ),
        "volgnummer": zaak.get(
            "Volgnummer"
        ),
        "kamerstukdossier_id": dossier.get(
            "Id"
        ),
        "dossiernummer": dossier.get(
            "Nummer"
        ),
        "toevoeging": dossier.get(
            "Toevoeging"
        ),
        "resolutiebron": "odata_dossier_en_volgnummer",
    }


# ============================================================
# Eén Kamerstuknummer resolveren
# ============================================================

def resolve_kamerstuknummer(
    inbreng,
    kamerstuknummer,
):
    """
    Resolveert één Kamerstuknummer.

    Volgorde:

    1. bestaande bovenliggende zaak;
    2. Kamerstukdossier -> Document.Volgnummer
       -> Document -> Zaak;
    3. fallback via Kamerstukdossier
       -> Zaak.Volgnummer.

    Mogelijke statussen:

        resolved
        document_found_no_case
        not_found
        multiple_matches
        invalid_number
        api_error
    """

    # --------------------------------------------------------
    # 1. Bestaande bovenliggende zaak hergebruiken
    # --------------------------------------------------------

    bestaande_matches = zoek_bestaande_zaakmatch(
        inbreng=inbreng,
        kamerstuknummer=kamerstuknummer,
    )

    if len(bestaande_matches) == 1:
        return {
            "kamerstuknummer": kamerstuknummer,
            "status": "resolved",
            "resolutiepad": (
                "bestaande_bovenliggende_zaak"
            ),
            "documenten": [],
            "matches": bestaande_matches,
        }

    if len(bestaande_matches) > 1:
        return {
            "kamerstuknummer": kamerstuknummer,
            "status": "multiple_matches",
            "resolutiepad": (
                "bestaande_bovenliggende_zaak"
            ),
            "documenten": [],
            "matches": bestaande_matches,
        }

    # --------------------------------------------------------
    # 2. Kamerstuknummer ontleden
    # --------------------------------------------------------

    try:
        parsed = parse_kamerstuknummer(
            kamerstuknummer
        )

    except ValueError as exc:
        return {
            "kamerstuknummer": kamerstuknummer,
            "status": "invalid_number",
            "resolutiepad": None,
            "documenten": [],
            "matches": [],
            "fout": str(exc),
        }

    # --------------------------------------------------------
    # 3. Kamerstukdossier zoeken
    # --------------------------------------------------------

    try:
        dossiers = zoek_kamerstukdossiers(
            dossiernummer=parsed["dossier"],
            toevoeging=parsed["toevoeging"],
        )

    except (
        requests.RequestException,
        ValueError,
    ) as exc:
        return {
            "kamerstuknummer": kamerstuknummer,
            "status": "api_error",
            "resolutiepad": (
                "kamerstukdossier_zoeken"
            ),
            "documenten": [],
            "matches": [],
            "fout": str(exc),
        }

    if not dossiers:
        return {
            "kamerstuknummer": kamerstuknummer,
            "status": "not_found",
            "resolutiepad": (
                "kamerstukdossier_zoeken"
            ),
            "documenten": [],
            "matches": [],
            "reden": (
                "kamerstukdossier_niet_gevonden"
            ),
        }

    # --------------------------------------------------------
    # 4. Eerst via Document.Volgnummer
    # --------------------------------------------------------

    documentresolutie = resolve_via_document(
        dossiers=dossiers,
        verwacht_volgnummer=(
            parsed["volgnummer"]
        ),
    )

    document_matches = documentresolutie[
        "zaken"
    ]

    documenten = documentresolutie[
        "documenten"
    ]

    if len(document_matches) == 1:
        return {
            "kamerstuknummer": kamerstuknummer,
            "status": "resolved",
            "resolutiepad": (
                "kamerstukdossier_document_zaak"
            ),
            "documenten": documenten,
            "matches": document_matches,
            "fouten": documentresolutie[
                "fouten"
            ],
        }

    if len(document_matches) > 1:
        return {
            "kamerstuknummer": kamerstuknummer,
            "status": "multiple_matches",
            "resolutiepad": (
                "kamerstukdossier_document_zaak"
            ),
            "documenten": documenten,
            "matches": document_matches,
            "fouten": documentresolutie[
                "fouten"
            ],
        }

    # --------------------------------------------------------
    # 5. Fallback via Zaak.Volgnummer
    # --------------------------------------------------------

    zaakresolutie = (
        resolve_via_zaak_volgnummer(
            dossiers=dossiers,
            verwacht_volgnummer=(
                parsed["volgnummer"]
            ),
        )
    )

    zaak_matches = zaakresolutie[
        "zaken"
    ]

    alle_fouten = (
        documentresolutie["fouten"]
        + zaakresolutie["fouten"]
    )

    if len(zaak_matches) == 1:
        return {
            "kamerstuknummer": kamerstuknummer,
            "status": "resolved",
            "resolutiepad": (
                "fallback_zaak_volgnummer"
            ),
            "documenten": documenten,
            "matches": zaak_matches,
            "fouten": alle_fouten,
        }

    if len(zaak_matches) > 1:
        return {
            "kamerstuknummer": kamerstuknummer,
            "status": "multiple_matches",
            "resolutiepad": (
                "fallback_zaak_volgnummer"
            ),
            "documenten": documenten,
            "matches": zaak_matches,
            "fouten": alle_fouten,
        }

    # --------------------------------------------------------
    # 6. Document gevonden maar geen Zaakrelatie
    # --------------------------------------------------------

    if documenten:
        return {
            "kamerstuknummer": kamerstuknummer,
            "status": "document_found_no_case",
            "resolutiepad": (
                "kamerstukdossier_document_zaak"
            ),
            "documenten": documenten,
            "matches": [],
            "fouten": alle_fouten,
            "reden": (
                "document_gevonden_maar_"
                "geen_gekoppelde_zaak"
            ),
        }

    # --------------------------------------------------------
    # 7. Helemaal niet gevonden
    # --------------------------------------------------------

    if alle_fouten:
        return {
            "kamerstuknummer": kamerstuknummer,
            "status": "api_error",
            "resolutiepad": (
                "document_en_zaak_fallback"
            ),
            "documenten": [],
            "matches": [],
            "fouten": alle_fouten,
            "fout": (
                "Een of meer OData-stappen zijn "
                "mislukt."
            ),
        }

    return {
        "kamerstuknummer": kamerstuknummer,
        "status": "not_found",
        "resolutiepad": (
            "document_en_zaak_fallback"
        ),
        "documenten": [],
        "matches": [],
        "reden": (
            "geen_document_of_zaak_met_"
            "dit_volgnummer"
        ),
    }

# ============================================================
# Eén inbreng resolveren
# ============================================================

def resolve_inbreng(inbreng):
    """
    Resolveert alle automatisch geagendeerde
    Kamerstuknummers van één inbreng.
    """

    resultaat = dict(inbreng)

    resoluties = []

    unieke_zaken = {}

    for kamerstuknummer in inbreng.get(
        "geagendeerde_kamerstuknummers",
        [],
    ):
        resolutie = resolve_kamerstuknummer(
            inbreng=inbreng,
            kamerstuknummer=kamerstuknummer,
        )

        resoluties.append(
            resolutie
        )

        for match in resolutie.get(
            "matches",
            [],
        ):
            zaak_id = match.get("zaak_id")

            if zaak_id:
                unieke_zaken[
                    zaak_id
                ] = match

    resultaat[
        "kamerstuk_resoluties"
    ] = resoluties

    resultaat[
        "geagendeerde_zaken"
    ] = list(
        unieke_zaken.values()
    )

    return resultaat


# ============================================================
# Diagnostiek
# ============================================================

def print_diagnostiek(inbreng):
    """
    Toont per inbreng hoe de Kamerstuknummers zijn opgelost.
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

    resoluties = inbreng.get(
        "kamerstuk_resoluties",
        [],
    )

    if not resoluties:
        print()
        print(
            "Geen Kamerstuknummers om te resolveren."
        )

    for resolutie in resoluties:
        print()

        print(
            f"Kamerstuk   : "
            f"{resolutie.get('kamerstuknummer')}"
        )

        print(
            f"Status      : "
            f"{resolutie.get('status')}"
        )

        print(
            f"Route       : "
            f"{resolutie.get('resolutiepad')}"
        )

        if resolutie.get("reden"):
            print(
                f"Reden       : "
                f"{resolutie.get('reden')}"
            )

        if resolutie.get("fout"):
            print(
                f"Fout        : "
                f"{resolutie.get('fout')}"
            )

        for document in resolutie.get(
            "documenten",
            [],
        ):
            print(
                f"  Document-ID : "
                f"{document.get('document_id')}"
            )

            print(
                f"  Documentnr. : "
                f"{document.get('documentnummer')}"
            )

            print(
                f"  Doc.soort   : "
                f"{document.get('soort')}"
            )

            print(
                f"  Doc.onderw. : "
                f"{document.get('onderwerp')}"
            )
        
        for match in resolutie.get(
            "matches",
            [],
        ):
            print(
                f"  Zaak-ID     : "
                f"{match.get('zaak_id')}"
            )

            print(
                f"  Zaaknummer  : "
                f"{match.get('zaaknummer')}"
            )

            print(
                f"  Soort       : "
                f"{match.get('soort')}"
            )

            print(
                f"  Onderwerp   : "
                f"{match.get('onderwerp')}"
            )

            print(
                f"  Bron        : "
                f"{match.get('resolutiebron')}"
            )

    print()
    print(
        "Unieke geagendeerde zaken: "
        f"{len(inbreng.get('geagendeerde_zaken', []))}"
    )


# ============================================================
# Samenvatting
# ============================================================

def maak_samenvatting(resultaten):
    """
    Telt de resolutiestatussen.
    """

    statussen = {}

    for inbreng in resultaten:
        for resolutie in inbreng.get(
            "kamerstuk_resoluties",
            [],
        ):
            status = resolutie.get(
                "status",
                "onbekend",
            )

            statussen[status] = (
                statussen.get(status, 0) + 1
            )

    return statussen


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
            "src/combine_kamerstuknummers.py uit."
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
            "Kamerstuknummers resolveren..."
        )

        verwerkt = resolve_inbreng(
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

    statussen = maak_samenvatting(
        resultaten
    )

    print()
    print("=" * 80)
    print("SAMENVATTING")
    print("=" * 80)

    for status, aantal in sorted(
        statussen.items()
    ):
        print(
            f"{status}: {aantal}"
        )

    print()
    print(
        f"Klaar. Resultaat opgeslagen in "
        f"{OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
