import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


# ============================================================
# Configuratie
# ============================================================

INPUT_PATH = Path(
    "data/openstaande_overleggen.json"
)

OUTPUT_PATH = Path(
    "data/dashboard-data.json"
)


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
# Algemene helpers
# ============================================================

def normaliseer_tekst(
    waarde,
):
    """
    Normaliseert witruimte in tekstvelden.
    """

    if waarde is None:
        return None

    tekst = " ".join(
        str(
            waarde
        ).split()
    ).strip()

    return tekst or None


def get_document_id(
    inbreng,
):
    """
    Haalt het Document.Id van de inbreng op.
    """

    return (
        normaliseer_tekst(
            inbreng.get(
                "document_id"
            )
        )
        or normaliseer_tekst(
            inbreng.get(
                "inbreng_document_id"
            )
        )
    )

def get_documentnummer(
    inbreng,
):
    """
    Haalt het openbare documentnummer van de inbreng op.

    Voorbeeld:
        2025D44935
    """
    return (
        normaliseer_tekst(
            inbreng.get(
                "documentnummer"
            )
        )
        or normaliseer_tekst(
            inbreng.get(
                "inbreng_documentnummer"
            )
        )
    )


# ============================================================
# Ouderdomscategorie
# ============================================================

def bepaal_ouderdom(
    dagen_open,
):
    """
    Bepaalt de betekenisvolle ouderdomscategorie.

    De presentatiekleuren worden bewust NIET hier bepaald.
    Die komen later in het HTML/CSS-dashboard.

    Categorieën:

        0-30 dagen
        31-60 dagen
        61-90 dagen
        91 dagen of langer
    """

    if not isinstance(
        dagen_open,
        int,
    ):
        return {
            "categorie": "datum_onbekend",
            "label": "Datum onbekend",
        }

    if dagen_open <= 30:
        return {
            "categorie": "0_30_dagen",
            "label": "0–30 dagen",
        }

    if dagen_open <= 60:
        return {
            "categorie": "31_60_dagen",
            "label": "31–60 dagen",
        }

    if dagen_open <= 90:
        return {
            "categorie": "61_90_dagen",
            "label": "61–90 dagen",
        }

    return {
        "categorie": "91_plus_dagen",
        "label": "91 dagen of langer",
    }


# ============================================================
# Commissiegegevens
# ============================================================

def normaliseer_commissies(
    inbreng,
):
    """
    Haalt de voortouwcommissies uit een openstaande inbreng.

    Geen commissies worden hard gecodeerd. Het dashboard volgt
    automatisch de commissies die in de actuele data voorkomen.
    """

    ruwe_commissies = inbreng.get(
        "voortouwcommissies",
        [],
    )

    if not isinstance(
        ruwe_commissies,
        list,
    ):
        return []

    commissies = []

    gezien = set()

    for commissie in ruwe_commissies:
        if not isinstance(
            commissie,
            dict,
        ):
            continue

        commissie_id = (
            normaliseer_tekst(
                commissie.get(
                    "commissie_id"
                )
            )
        )

        afkorting = normaliseer_tekst(
            commissie.get(
                "afkorting"
            )
        )

        naam = normaliseer_tekst(
            commissie.get(
                "naam"
            )
        )

        sleutel = (
            commissie_id
            or afkorting
            or naam
        )

        if not sleutel:
            continue

        if sleutel in gezien:
            continue

        gezien.add(
            sleutel
        )

        commissies.append(
            {
                "commissie_id": (
                    commissie_id
                ),
                "afkorting": (
                    afkorting
                ),
                "naam": (
                    naam
                ),
            }
        )

    return commissies


def commissie_sleutel(
    commissie,
):
    """
    Geeft een stabiele sleutel voor commissieaggregatie.
    """

    return (
        commissie.get(
            "commissie_id"
        )
        or commissie.get(
            "afkorting"
        )
        or commissie.get(
            "naam"
        )
    )


# ============================================================
# Eén dashboardrecord
# ============================================================

def maak_dashboard_record(
    inbreng,
):
    """
    Zet één openstaande inbreng om naar een compact
    dashboardrecord.
    """

    dagen_open = inbreng.get(
        "dagen_open"
    )

    ouderdom = bepaal_ouderdom(
        dagen_open
    )

    commissies = normaliseer_commissies(
        inbreng
    )

    return {
        "document_id": (
            get_document_id(
                inbreng
            )
        ),
        "documentnummer": (
            get_documentnummer(
                inbreng
            )
        ),
        "datum": (
            inbreng.get(
                "datum"
            )
        ),

        "titel": (
            normaliseer_tekst(
                inbreng.get(
                    "titel"
                )
            )
        ),

        "onderwerp": (
            normaliseer_tekst(
                inbreng.get(
                    "onderwerp"
                )
            )
        ),

        "dagen_open": (
            dagen_open
        ),

        "ouderdomscategorie": (
            ouderdom[
                "categorie"
            ]
        ),

        "ouderdomslabel": (
            ouderdom[
                "label"
            ]
        ),

        "commissies": (
            commissies
        ),
    }


# ============================================================
# Commissieaggregaties
# ============================================================

def maak_commissieaggregaties(
    overleggen,
):
    """
    Maakt per commissie een samenvatting.

    Per commissie bewaren we:
    - totaal openstaand;
    - aantal per ouderdomscategorie;
    - aantal vanaf 91 dagen;
    - ouderdom van het oudste openstaande SO.
    """

    index = {}

    for overleg in overleggen:
        commissies = overleg.get(
            "commissies",
            [],
        )

        for commissie in commissies:
            sleutel = commissie_sleutel(
                commissie
            )

            if not sleutel:
                continue

            if sleutel not in index:
                index[
                    sleutel
                ] = {
                    "commissie_id": (
                        commissie.get(
                            "commissie_id"
                        )
                    ),
                    "afkorting": (
                        commissie.get(
                            "afkorting"
                        )
                    ),
                    "naam": (
                        commissie.get(
                            "naam"
                        )
                    ),
                    "openstaand": 0,
                    "ouderdom": {
                        "0_30_dagen": 0,
                        "31_60_dagen": 0,
                        "61_90_dagen": 0,
                        "91_plus_dagen": 0,
                        "datum_onbekend": 0,
                    },
                    "91_plus_dagen": 0,
                    "oudste_dagen": None,
                }

            aggregaat = index[
                sleutel
            ]

            aggregaat[
                "openstaand"
            ] += 1

            categorie = overleg.get(
                "ouderdomscategorie",
                "datum_onbekend",
            )

            if (
                categorie
                not in aggregaat[
                    "ouderdom"
                ]
            ):
                categorie = (
                    "datum_onbekend"
                )

            aggregaat[
                "ouderdom"
            ][
                categorie
            ] += 1

            dagen_open = overleg.get(
                "dagen_open"
            )

            if isinstance(
                dagen_open,
                int,
            ):
                if dagen_open >= 91:
                    aggregaat[
                        "91_plus_dagen"
                    ] += 1

                huidige_oudste = (
                    aggregaat[
                        "oudste_dagen"
                    ]
                )

                if (
                    huidige_oudste
                    is None
                    or dagen_open
                    > huidige_oudste
                ):
                    aggregaat[
                        "oudste_dagen"
                    ] = dagen_open

    commissies = list(
        index.values()
    )

    # Commissies met de oudste openstaande gevallen komen
    # bovenaan. Bij gelijke ouderdom vervolgens alfabetisch.
    commissies.sort(
        key=lambda item: (
            -(
                item[
                    "oudste_dagen"
                ]
                or 0
            ),
            (
                item.get(
                    "afkorting"
                )
                or item.get(
                    "naam"
                )
                or ""
            ).lower(),
        )
    )

    return commissies


# ============================================================
# Algemene samenvatting
# ============================================================

def maak_samenvatting(
    overleggen,
):
    """
    Maakt de kerncijfers voor de bovenkant van het dashboard.
    """

    telling = Counter(
        overleg.get(
            "ouderdomscategorie",
            "datum_onbekend",
        )
        for overleg in overleggen
    )

    geldige_dagen = [
        overleg[
            "dagen_open"
        ]
        for overleg in overleggen
        if isinstance(
            overleg.get(
                "dagen_open"
            ),
            int,
        )
    ]

    oudste_dagen = (
        max(
            geldige_dagen
        )
        if geldige_dagen
        else None
    )

    return {
        "openstaand": len(
            overleggen
        ),

        "0_30_dagen": (
            telling.get(
                "0_30_dagen",
                0,
            )
        ),

        "31_60_dagen": (
            telling.get(
                "31_60_dagen",
                0,
            )
        ),

        "61_90_dagen": (
            telling.get(
                "61_90_dagen",
                0,
            )
        ),

        "91_plus_dagen": (
            telling.get(
                "91_plus_dagen",
                0,
            )
        ),

        "datum_onbekend": (
            telling.get(
                "datum_onbekend",
                0,
            )
        ),

        "oudste_dagen": (
            oudste_dagen
        ),
    }


# ============================================================
# Harde controles
# ============================================================

def controleer_dashboarddata(
    bronrecords,
    overleggen,
    commissies,
):
    """
    Controleert of bij de transformatie records verloren zijn
    gegaan of dubbele document-ID's zijn ontstaan.
    """

    if len(
        bronrecords
    ) != len(
        overleggen
    ):
        raise RuntimeError(
            "Dashboardcontrole mislukt: aantal bronrecords "
            "en dashboardrecords verschilt."
        )

    ids = []
    zonder_id = 0
    zonder_documentnummer = 0

    for overleg in overleggen:
        document_id = overleg.get(
            "document_id"
        )

        if not document_id:
            zonder_id += 1
            continue

        ids.append(
            document_id
        )

        documentnummer = overleg.get(
            "documentnummer"
        )

        if not documentnummer:
            zonder_documentnummer += 1

    if zonder_id:
        raise RuntimeError(
            "Dashboardcontrole mislukt: "
            f"{zonder_id} openstaande SO('s) hebben "
            "geen document-ID."
        )

    if zonder_documentnummer:
        raise RuntimeError(
            "Dashboardcontrole mislukt: "
            f"{zonder_documentnummer} openstaande SO('s) "
            "hebben geen documentnummer."
        )

    if len(ids) != len(set(ids)):
        raise RuntimeError(
            "Dashboardcontrole mislukt: "
            "dubbele document-ID's gevonden."
        )

    if not isinstance(
        commissies,
        list,
    ):
        raise RuntimeError(
            "Dashboardcontrole mislukt: "
            "commissieaggregatie is geen lijst."
        )


# ============================================================
# Main
# ============================================================

def main():
    print("=" * 80)
    print(
        "DASHBOARDDATA GENEREREN"
    )
    print("=" * 80)

    print(
        f"Input  : {INPUT_PATH}"
    )

    print(
        f"Output : {OUTPUT_PATH}"
    )

    print()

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

    bronrecords = data.get(
        "inbrengen",
        [],
    )

    if not isinstance(
        bronrecords,
        list,
    ):
        raise TypeError(
            f"Het veld 'inbrengen' in "
            f"{INPUT_PATH} moet een lijst zijn."
        )

    aangegeven_aantal = data.get(
        "aantal_openstaand"
    )

    if (
        isinstance(
            aangegeven_aantal,
            int,
        )
        and aangegeven_aantal
        != len(
            bronrecords
        )
    ):
        raise ValueError(
            "Aantal openstaande inbrengen in metadata "
            "komt niet overeen met het werkelijke aantal "
            "records."
        )

    overleggen = [
        maak_dashboard_record(
            inbreng
        )
        for inbreng in bronrecords
    ]

    # Standaard oudste openstaande SO bovenaan.
    overleggen.sort(
        key=lambda item: (
            item.get(
                "dagen_open"
            )
            is None,
            -(
                item.get(
                    "dagen_open"
                )
                or 0
            ),
            item.get(
                "datum"
            )
            or "",
        )
    )

    commissies = (
        maak_commissieaggregaties(
            overleggen
        )
    )

    samenvatting = (
        maak_samenvatting(
            overleggen
        )
    )

    controleer_dashboarddata(
        bronrecords=bronrecords,
        overleggen=overleggen,
        commissies=commissies,
    )

    gegenereerd_op = datetime.now(
        timezone.utc
    ).isoformat()

    output = {
        "gegenereerd_op": (
            gegenereerd_op
        ),

        "bron_gegenereerd_op": (
            data.get(
                "gegenereerd_op"
            )
        ),

        "ouderdomscategorieen": [
            {
                "categorie": "0_30_dagen",
                "label": "0–30 dagen",
                "minimum_dagen": 0,
                "maximum_dagen": 30,
            },
            {
                "categorie": "31_60_dagen",
                "label": "31–60 dagen",
                "minimum_dagen": 31,
                "maximum_dagen": 60,
            },
            {
                "categorie": "61_90_dagen",
                "label": "61–90 dagen",
                "minimum_dagen": 61,
                "maximum_dagen": 90,
            },
            {
                "categorie": "91_plus_dagen",
                "label": "91 dagen of langer",
                "minimum_dagen": 91,
                "maximum_dagen": None,
            },
        ],

        "samenvatting": (
            samenvatting
        ),

        "aantal_commissies": len(
            commissies
        ),

        "commissies": (
            commissies
        ),

        "overleggen": (
            overleggen
        ),
    }

    write_json(
        OUTPUT_PATH,
        output,
    )

    print(
        f"Openstaande SO's : "
        f"{samenvatting['openstaand']}"
    )

    print(
        f"Commissies       : "
        f"{len(commissies)}"
    )

    print()
    print("Ouderdom:")

    print(
        f"  0–30 dagen     : "
        f"{samenvatting['0_30_dagen']}"
    )

    print(
        f"  31–60 dagen    : "
        f"{samenvatting['31_60_dagen']}"
    )

    print(
        f"  61–90 dagen    : "
        f"{samenvatting['61_90_dagen']}"
    )

    print(
        f"  91+ dagen      : "
        f"{samenvatting['91_plus_dagen']}"
    )

    if samenvatting[
        "datum_onbekend"
    ]:
        print(
            f"  Datum onbekend : "
            f"{samenvatting['datum_onbekend']}"
        )

    print()

    print(
        f"Oudste SO        : "
        f"{samenvatting['oudste_dagen']} dagen"
    )

    print()

    print(
        f"Dashboarddata opgeslagen in "
        f"{OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
