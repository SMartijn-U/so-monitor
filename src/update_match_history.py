import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


# ============================================================
# Configuratie
# ============================================================

FINAL_MATCHES_PATH = Path(
    "data/final_matches.json"
)

HISTORY_PATH = Path(
    "data/match_history.json"
)

# Alleen deze eindstatussen worden permanent opgeslagen.
PERMANENTE_STATUSSEN = {
    "beantwoord_exact",
    "beantwoord_vragenmatch",
}

HISTORY_VERSIE = 1


# ============================================================
# JSON helpers
# ============================================================

def load_json(
    path,
    required=True,
):
    """
    Leest JSON.

    Wanneer required=False en het bestand ontbreekt,
    wordt None teruggegeven.
    """

    if not path.exists():
        if required:
            raise FileNotFoundError(
                f"Vereist bestand ontbreekt: {path}"
            )

        return None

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


def schrijf_json(
    path,
    data,
):
    """
    Schrijft JSON UTF-8 en leesbaar ingesprongen.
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
# Normalisatie
# ============================================================

def normaliseer_id(
    waarde,
):
    """
    Normaliseert een GUID/document-ID voor vergelijking.
    """

    if waarde is None:
        return None

    resultaat = str(
        waarde
    ).strip().lower()

    return resultaat or None


def unieke_lijst(
    waarden,
):
    """
    Verwijdert lege waarden en dubbelen met behoud van
    oorspronkelijke volgorde.
    """

    resultaat = []

    gezien = set()

    for waarde in waarden:
        if waarde is None:
            continue

        if isinstance(
            waarde,
            str,
        ):
            waarde = waarde.strip()

            if not waarde:
                continue

        sleutel = json.dumps(
            waarde,
            ensure_ascii=False,
            sort_keys=True,
        )

        if sleutel in gezien:
            continue

        gezien.add(
            sleutel
        )

        resultaat.append(
            waarde
        )

    return resultaat


# ============================================================
# Input valideren
# ============================================================

def laad_final_matches():
    """
    Leest final_matches.json.

    Verwachte structuur:

        {
            "inbrengen": [...]
        }
    """

    data = load_json(
        FINAL_MATCHES_PATH,
        required=True,
    )

    if not isinstance(
        data,
        dict,
    ):
        raise TypeError(
            f"{FINAL_MATCHES_PATH} moet op "
            "hoofdniveau een object bevatten."
        )

    inbrengen = data.get(
        "inbrengen"
    )

    if not isinstance(
        inbrengen,
        list,
    ):
        raise TypeError(
            f"Het veld 'inbrengen' in "
            f"{FINAL_MATCHES_PATH} moet een lijst zijn."
        )

    return [
        item
        for item in inbrengen
        if isinstance(
            item,
            dict,
        )
    ]


def lege_historie():
    """
    Maakt de initiële structuur van match_history.json.
    """

    nu = datetime.now(
        timezone.utc
    ).isoformat()

    return {
        "versie": HISTORY_VERSIE,
        "aangemaakt_op": nu,
        "bijgewerkt_op": nu,
        "aantal_matches": 0,
        "samenvatting": {
            "beantwoord_exact": 0,
            "beantwoord_vragenmatch": 0,
        },
        "matches": [],
    }


def laad_historie():
    """
    Leest een bestaande historie.

    Bij de eerste run bestaat match_history.json nog niet.
    Dan starten we met een lege historie.
    """

    data = load_json(
        HISTORY_PATH,
        required=False,
    )

    if data is None:
        print(
            "Nog geen bestaande matchhistorie gevonden. "
            "Nieuwe historie wordt aangemaakt."
        )

        return lege_historie()

    if not isinstance(
        data,
        dict,
    ):
        raise TypeError(
            f"{HISTORY_PATH} moet op hoofdniveau "
            "een object bevatten."
        )

    matches = data.get(
        "matches"
    )

    if not isinstance(
        matches,
        list,
    ):
        raise TypeError(
            f"Het veld 'matches' in {HISTORY_PATH} "
            "moet een lijst zijn."
        )

    versie = data.get(
        "versie"
    )

    if versie != HISTORY_VERSIE:
        raise ValueError(
            "Onverwachte versie van match_history.json. "
            f"Verwacht: {HISTORY_VERSIE}; "
            f"gevonden: {versie}."
        )

    return data


# ============================================================
# Matchgegevens uit final_matches.json halen
# ============================================================

def get_inbreng_id(
    record,
):
    """
    Haalt het document-ID van de inbreng op.
    """

    return normaliseer_id(
        record.get(
            "document_id"
        )
        or record.get(
            "inbreng_document_id"
        )
    )


def get_status(
    record,
):
    """
    Haalt de definitieve status op.
    """

    waarde = record.get(
        "definitieve_status"
    )

    if waarde is None:
        return None

    return str(
        waarde
    ).strip()


def get_matchinformatie(
    record,
):
    """
    Haalt het matchobject uit het definitieve record.
    """

    match = record.get(
        "match"
    )

    if isinstance(
        match,
        dict,
    ):
        return match

    return {}


def get_verslag_id(
    record,
):
    """
    Haalt het gekoppelde verslag-ID uit het definitieve
    matchobject.
    """

    match = get_matchinformatie(
        record
    )

    return normaliseer_id(
        match.get(
            "verslag_document_id"
        )
    )


# ============================================================
# Permanent historierecord bouwen
# ============================================================

def bouw_historierecord(
    record,
    vastgesteld_op,
):
    """
    Bouwt één permanent historierecord.

    Dit record bevat voldoende informatie om later vast te
    stellen:
    - welke inbreng was gematcht;
    - met welk verslag;
    - via welke methode;
    - welk bewijs destijds beschikbaar was.
    """

    status = get_status(
        record
    )

    if status not in (
        PERMANENTE_STATUSSEN
    ):
        raise ValueError(
            "Kan alleen permanente matchstatussen "
            "naar de historie schrijven. "
            f"Gevonden status: {status}"
        )

    inbreng_id = get_inbreng_id(
        record
    )

    if not inbreng_id:
        raise ValueError(
            "Definitieve match heeft geen "
            "inbreng-document-ID."
        )

    match = get_matchinformatie(
        record
    )

    verslag_id = get_verslag_id(
        record
    )

    if not verslag_id:
        raise ValueError(
            "Definitieve match heeft geen "
            "verslag-document-ID. "
            f"Inbreng: {inbreng_id}"
        )

    basis = {
        "inbreng_document_id": (
            inbreng_id
        ),
        "verslag_document_id": (
            verslag_id
        ),
        "status": status,
        "methode": record.get(
            "matchmethode"
        ),
        "vastgesteld_op": (
            vastgesteld_op
        ),

        "inbreng": {
            "datum": record.get(
                "datum"
            ),
            "titel": record.get(
                "titel"
            ),
            "onderwerp": record.get(
                "onderwerp"
            ),
            "voortouwcommissies": (
                record.get(
                    "voortouwcommissies",
                    [],
                )
            ),
        },

        "verslag": {
            "documentnummer": match.get(
                "verslag_documentnummer"
            ),
            "datum": match.get(
                "verslag_datum"
            ),
            "titel": match.get(
                "verslag_titel"
            ),
            "onderwerp": match.get(
                "verslag_onderwerp"
            ),
        },
    }

    # --------------------------------------------------------
    # Bewijs exacte match
    # --------------------------------------------------------

    if status == "beantwoord_exact":
        basis[
            "bewijs"
        ] = {
            "type": "zaak_overlap",

            "matchende_zaak_ids": (
                unieke_lijst(
                    match.get(
                        "matchende_zaak_ids",
                        [],
                    )
                )
            ),

            "matchende_zaaknummers": (
                unieke_lijst(
                    match.get(
                        "matchende_zaaknummers",
                        [],
                    )
                )
            ),

            "matchende_kamerstuknummers": (
                unieke_lijst(
                    match.get(
                        "matchende_kamerstuknummers",
                        [],
                    )
                )
            ),

            "aantal_exacte_antwoorden": (
                match.get(
                    "aantal_exacte_antwoorden"
                )
            ),
        }

    # --------------------------------------------------------
    # Bewijs vragenmatch
    # --------------------------------------------------------

    elif (
        status
        == "beantwoord_vragenmatch"
    ):
        vraagmatches = match.get(
            "vraagmatches",
            [],
        )

        if not isinstance(
            vraagmatches,
            list,
        ):
            vraagmatches = []

        basis[
            "bewijs"
        ] = {
            "type": "vragenmatch",

            "matchdrempel": (
                match.get(
                    "matchdrempel"
                )
            ),

            "aantal_vraagmatches": (
                match.get(
                    "aantal_vraagmatches"
                )
            ),

            "aantal_inbrengvragen": (
                match.get(
                    "aantal_inbrengvragen"
                )
            ),

            "aantal_verslagvragen": (
                match.get(
                    "aantal_verslagvragen"
                )
            ),

            "kandidaatscore": (
                match.get(
                    "kandidaatscore"
                )
            ),

            "vraagmatches": (
                vraagmatches
            ),
        }

    return basis


# ============================================================
# Bestaande historie indexeren
# ============================================================

def bouw_historie_index(
    historie,
):
    """
    Indexeert historische matches op inbreng_document_id.

    Een inbreng mag in deze architectuur maar één permanente
    koppeling hebben.
    """

    index = {}

    for positie, match in enumerate(
        historie.get(
            "matches",
            [],
        ),
        start=1,
    ):
        if not isinstance(
            match,
            dict,
        ):
            raise TypeError(
                "Ongeldig matchrecord in historie "
                f"op positie {positie}."
            )

        inbreng_id = normaliseer_id(
            match.get(
                "inbreng_document_id"
            )
        )

        if not inbreng_id:
            raise ValueError(
                "Historierecord zonder "
                "inbreng_document_id op positie "
                f"{positie}."
            )

        if inbreng_id in index:
            raise ValueError(
                "Dubbele permanente match voor "
                f"inbreng {inbreng_id} in "
                f"{HISTORY_PATH}."
            )

        index[
            inbreng_id
        ] = match

    return index


# ============================================================
# Conflictcontrole
# ============================================================

def controleer_bestaande_match(
    bestaand,
    nieuw,
):
    """
    Een bestaande match wordt nooit automatisch vervangen.

    Wanneer de nieuwe pipeline dezelfde inbreng aan een ander
    verslag koppelt, stoppen we de run bewust met een fout.
    Zo kan een historische koppeling nooit ongemerkt wijzigen.
    """

    bestaand_verslag_id = (
        normaliseer_id(
            bestaand.get(
                "verslag_document_id"
            )
        )
    )

    nieuw_verslag_id = (
        normaliseer_id(
            nieuw.get(
                "verslag_document_id"
            )
        )
    )

    if (
        bestaand_verslag_id
        != nieuw_verslag_id
    ):
        raise RuntimeError(
            "CONFLICT IN MATCHHISTORIE. "
            f"Inbreng "
            f"{nieuw.get('inbreng_document_id')} "
            "is historisch gekoppeld aan verslag "
            f"{bestaand_verslag_id}, "
            "maar de huidige pipeline koppelt hem aan "
            f"{nieuw_verslag_id}. "
            "De bestaande historie is NIET gewijzigd."
        )

    bestaand_status = bestaand.get(
        "status"
    )

    nieuw_status = nieuw.get(
        "status"
    )

    # Dezelfde inbreng-verslagcombinatie kan theoretisch via
    # een sterkere methode opnieuw worden gevonden. We wijzigen
    # de historie dan nog steeds niet automatisch.
    if (
        bestaand_status
        != nieuw_status
    ):
        print(
            "OPMERKING: bestaande historische match "
            "heeft een andere huidige matchmethode. "
            f"Inbreng: "
            f"{nieuw.get('inbreng_document_id')}; "
            f"historisch: {bestaand_status}; "
            f"huidig: {nieuw_status}. "
            "Historisch record blijft ongewijzigd."
        )


# ============================================================
# Samenvatting historie
# ============================================================

def maak_samenvatting(
    matches,
):
    """
    Telt permanente matchstatussen.
    """

    telling = Counter(
        match.get(
            "status"
        )
        for match in matches
    )

    return {
        "beantwoord_exact": (
            telling.get(
                "beantwoord_exact",
                0,
            )
        ),
        "beantwoord_vragenmatch": (
            telling.get(
                "beantwoord_vragenmatch",
                0,
            )
        ),
    }


# ============================================================
# Main
# ============================================================

def main():
    print("=" * 80)
    print(
        "PERMANENTE MATCHHISTORIE BIJWERKEN"
    )
    print("=" * 80)

    print(
        f"Definitieve matches : "
        f"{FINAL_MATCHES_PATH}"
    )

    print(
        f"Historiebestand     : "
        f"{HISTORY_PATH}"
    )

    print()

    # --------------------------------------------------------
    # Input lezen
    # --------------------------------------------------------

    final_records = (
        laad_final_matches()
    )

    historie = laad_historie()

    historie_index = (
        bouw_historie_index(
            historie
        )
    )

    # --------------------------------------------------------
    # Alleen beantwoorde inbrengen uit de huidige run
    # --------------------------------------------------------

    permanente_records = [
        record
        for record in final_records
        if get_status(
            record
        )
        in PERMANENTE_STATUSSEN
    ]

    print(
        f"Inbrengen in huidige run : "
        f"{len(final_records)}"
    )

    print(
        f"Definitief beantwoord    : "
        f"{len(permanente_records)}"
    )

    print(
        f"Historische matches vooraf: "
        f"{len(historie_index)}"
    )

    print()

    vastgesteld_op = (
        datetime.now(
            timezone.utc
        ).isoformat()
    )

    nieuwe_matches = []

    reeds_bestaand = 0

    # --------------------------------------------------------
    # Nieuwe matches toevoegen
    # --------------------------------------------------------

    for record in permanente_records:
        nieuw = bouw_historierecord(
            record=record,
            vastgesteld_op=(
                vastgesteld_op
            ),
        )

        inbreng_id = nieuw[
            "inbreng_document_id"
        ]

        bestaand = historie_index.get(
            inbreng_id
        )

        if bestaand is not None:
            controleer_bestaande_match(
                bestaand=bestaand,
                nieuw=nieuw,
            )

            reeds_bestaand += 1

            continue

        historie[
            "matches"
        ].append(
            nieuw
        )

        historie_index[
            inbreng_id
        ] = nieuw

        nieuwe_matches.append(
            nieuw
        )

    # --------------------------------------------------------
    # Metadata historie bijwerken
    # --------------------------------------------------------

    historie[
        "bijgewerkt_op"
    ] = vastgesteld_op

    historie[
        "aantal_matches"
    ] = len(
        historie[
            "matches"
        ]
    )

    historie[
        "samenvatting"
    ] = maak_samenvatting(
        historie[
            "matches"
        ]
    )

    # Sorteer historie deterministisch:
    # oudste inbrengdatum eerst, daarna inbreng-ID.
    historie[
        "matches"
    ].sort(
        key=lambda item: (
            str(
                item.get(
                    "inbreng",
                    {},
                ).get(
                    "datum"
                )
                or ""
            ),
            str(
                item.get(
                    "inbreng_document_id"
                )
                or ""
            ),
        )
    )

    # --------------------------------------------------------
    # Bestand pas NA alle conflictcontroles schrijven
    # --------------------------------------------------------

    schrijf_json(
        HISTORY_PATH,
        historie,
    )

    # --------------------------------------------------------
    # Diagnostiek
    # --------------------------------------------------------

    print(
        f"Reeds historisch bekend : "
        f"{reeds_bestaand}"
    )

    print(
        f"Nieuwe matches toegevoegd: "
        f"{len(nieuwe_matches)}"
    )

    print(
        f"Historische matches na afloop: "
        f"{len(historie_index)}"
    )

    print()

    if nieuwe_matches:
        print(
            "NIEUWE PERMANENTE MATCHES"
        )

        print("-" * 80)

        for match in nieuwe_matches:
            print(
                f"Inbreng : "
                f"{match.get('inbreng_document_id')}"
            )

            print(
                f"Verslag : "
                f"{match.get('verslag_document_id')}"
            )

            print(
                f"Status  : "
                f"{match.get('status')}"
            )

            print(
                f"Methode : "
                f"{match.get('methode')}"
            )

            bewijs = match.get(
                "bewijs",
                {},
            )

            if (
                match.get(
                    "status"
                )
                == "beantwoord_vragenmatch"
            ):
                print(
                    "Vraagmatches: "
                    f"{bewijs.get('aantal_vraagmatches')}"
                )

            elif (
                match.get(
                    "status"
                )
                == "beantwoord_exact"
            ):
                zaaknummers = bewijs.get(
                    "matchende_zaaknummers",
                    [],
                )

                print(
                    "Zaaknummers: "
                    + (
                        ", ".join(
                            zaaknummers
                        )
                        or "NIETS"
                    )
                )

            print()

    print("=" * 80)
    print("SAMENVATTING")
    print("=" * 80)

    print(
        f"Historische matches : "
        f"{historie['aantal_matches']}"
    )

    print(
        "Exact              : "
        f"{historie['samenvatting'].get('beantwoord_exact', 0)}"
    )

    print(
        "Vragenmatch        : "
        f"{historie['samenvatting'].get('beantwoord_vragenmatch', 0)}"
    )

    print(
        f"Nieuw deze run     : "
        f"{len(nieuwe_matches)}"
    )

    print(
        f"Reeds bekend       : "
        f"{reeds_bestaand}"
    )

    print()

    print(
        f"Historie opgeslagen in "
        f"{HISTORY_PATH}"
    )


if __name__ == "__main__":
    main()
