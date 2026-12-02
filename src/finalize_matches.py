import json
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path


# ============================================================
# Configuratie
# ============================================================

DATA_DIR = Path(
    "data"
)

INBRENGEN_PATH = DATA_DIR / (
    "inbrengen_definitief.json"
)

EXACTE_MATCHES_PATH = DATA_DIR / (
    "matches.json"
)

QUESTION_SETS_PATH = DATA_DIR / (
    "question_sets.json"
)

OUTPUT_PATH = DATA_DIR / (
    "final_matches.json"
)

OPENSTAAND_PATH = DATA_DIR / (
    "openstaande_overleggen.json"
)

# Minimaal dit aantal unieke vragen moet overeenkomen om vast
# te stellen dat een verslag bij de inbreng hoort.
DEFAULT_VRAAGMATCHDREMPEL = 5


# ============================================================
# JSON inlezen
# ============================================================

def load_json(path):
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


def verwacht_lijst(
    data,
    bronnaam,
):
    """
    Controleert dat een invoerbestand een lijst bevat.
    """

    if not isinstance(
        data,
        list,
    ):
        raise TypeError(
            f"{bronnaam} moet op hoofdniveau "
            "een JSON-lijst bevatten."
        )

    return [
        item
        for item in data
        if isinstance(
            item,
            dict,
        )
    ]


def haal_paren_uit_question_sets(
    data,
):
    """
    Haalt de kandidatenparen uit question_sets.json.
    """

    if not isinstance(
        data,
        dict,
    ):
        raise TypeError(
            "question_sets.json moet op "
            "hoofdniveau een object bevatten."
        )

    paren = data.get(
        "paren",
        [],
    )

    if not isinstance(
        paren,
        list,
    ):
        raise TypeError(
            "Het veld 'paren' in "
            "question_sets.json moet een lijst zijn."
        )

    return [
        paar
        for paar in paren
        if isinstance(
            paar,
            dict,
        )
    ]


# ============================================================
# Algemene helpers
# ============================================================

def normaliseer_id(
    waarde,
):
    """
    Normaliseert een document-ID voor indexering.
    """

    if waarde is None:
        return None

    resultaat = str(
        waarde
    ).strip().lower()

    return resultaat or None


def get_inbreng_id(
    item,
):
    """
    Leest het inbreng-ID uit de structuren die de huidige
    pipeline produceert.
    """

    waarde = (
        item.get(
            "inbreng_document_id"
        )
        or item.get(
            "document_id"
        )
    )

    return normaliseer_id(
        waarde
    )


def parse_datum(
    waarde,
):
    """
    Ondersteunt ISO-datums met of zonder tijdzone.
    """

    if not waarde:
        return None

    tekst = str(
        waarde
    ).strip()

    try:
        return datetime.fromisoformat(
            tekst.replace(
                "Z",
                "+00:00",
            )
        ).date()

    except ValueError:
        pass

    for formaat in (
        "%Y-%m-%d",
        "%d-%m-%Y",
    ):
        try:
            return datetime.strptime(
                tekst,
                formaat,
            ).date()

        except ValueError:
            continue

    return None


def bereken_dagen_open(
    inbreng,
):
    """
    Berekent het aantal kalenderdagen sinds de inbrengdatum.
    """

    inbrengdatum = parse_datum(
        inbreng.get(
            "datum"
        )
    )

    if inbrengdatum is None:
        return None

    return max(
        0,
        (
            date.today()
            - inbrengdatum
        ).days,
    )


def ouderdomscategorie(
    dagen_open,
):
    """
    Maakt een bruikbare categorie voor het toekomstige
    dashboard.
    """

    if dagen_open is None:
        return "datum_onbekend"

    if dagen_open <= 30:
        return "0_30_dagen"

    if dagen_open <= 60:
        return "31_60_dagen"

    if dagen_open <= 90:
        return "61_90_dagen"

    if dagen_open <= 180:
        return "91_180_dagen"

    if dagen_open <= 365:
        return "181_365_dagen"

    return "meer_dan_365_dagen"


# ============================================================
# Inbrengen valideren
# ============================================================

def valideer_unieke_inbrengen(
    inbrengen,
):
    """
    Iedere inbreng moet precies één document-ID hebben.
    """

    telling = Counter()
    ontbrekend = []

    for positie, inbreng in enumerate(
        inbrengen,
        start=1,
    ):
        inbreng_id = get_inbreng_id(
            inbreng
        )

        if inbreng_id is None:
            ontbrekend.append(
                positie
            )
            continue

        telling[
            inbreng_id
        ] += 1

    if ontbrekend:
        raise ValueError(
            "Niet alle definitieve inbrengen "
            "hebben een document-ID. "
            "Ontbrekend op positie(s): "
            + ", ".join(
                str(positie)
                for positie in ontbrekend[
                    :20
                ]
            )
        )

    dubbele_ids = [
        inbreng_id
        for inbreng_id, aantal
        in telling.items()
        if aantal > 1
    ]

    if dubbele_ids:
        raise ValueError(
            "Dubbele inbreng-ID's aangetroffen: "
            + ", ".join(
                dubbele_ids[
                    :10
                ]
            )
        )


# ============================================================
# Exacte matches
# ============================================================

def bouw_exact_index(
    matches,
):
    """
    Indexeert records uit matches.json die door
    match_overleggen.py als beantwoord_exact zijn aangemerkt.
    """

    index = {}

    for positie, match in enumerate(
        matches,
        start=1,
    ):
        inbreng_id = get_inbreng_id(
            match
        )

        if inbreng_id is None:
            print(
                "WAARSCHUWING: matchrecord zonder "
                f"inbreng-ID op positie {positie}."
            )
            continue

        if (
            match.get(
                "status"
            )
            != "beantwoord_exact"
        ):
            continue

        index[
            inbreng_id
        ] = match

    return index


def maak_exact_matchinformatie(
    match,
):
    """
    Maakt één compacte eindrepresentatie van een exacte match.
    """

    primair = match.get(
        "primair_exact_antwoord"
    )

    if not isinstance(
        primair,
        dict,
    ):
        antwoorden = match.get(
            "exacte_antwoorden",
            [],
        )

        if (
            isinstance(
                antwoorden,
                list,
            )
            and antwoorden
            and isinstance(
                antwoorden[0],
                dict,
            )
        ):
            primair = antwoorden[
                0
            ]

        else:
            primair = {}

    return {
        "methode": "exact",
        "verslag_document_id": (
            primair.get(
                "verslag_document_id"
            )
        ),
        "verslag_documentnummer": (
            primair.get(
                "verslag_documentnummer"
            )
        ),
        "verslag_datum": (
            primair.get(
                "verslag_datum"
            )
        ),
        "verslag_titel": (
            primair.get(
                "verslag_titel"
            )
        ),
        "verslag_onderwerp": (
            primair.get(
                "verslag_onderwerp"
            )
        ),
        "matchende_zaak_ids": (
            primair.get(
                "matchende_zaak_ids",
                [],
            )
        ),
        "matchende_zaaknummers": (
            primair.get(
                "matchende_zaaknummers",
                [],
            )
        ),
        "matchende_kamerstuknummers": (
            primair.get(
                "matchende_kamerstuknummers",
                [],
            )
        ),
        "aantal_exacte_antwoorden": (
            match.get(
                "aantal_exacte_antwoorden",
                len(
                    match.get(
                        "exacte_antwoorden",
                        [],
                    )
                ),
            )
        ),
    }


# ============================================================
# Deterministische vragenmatches
# ============================================================

def bouw_vragenmatch_index(
    question_sets,
    matchdrempel,
):
    """
    Indexeert deterministische vragenmatches.

    Alleen unieke matches uit letterlijke_matches tellen mee.
    Dezelfde inbrengvraag of verslagvraag mag niet dubbel
    worden gebruikt.
    """

    index = {}

    for positie, paar in enumerate(
        question_sets,
        start=1,
    ):
        inbreng_id = get_inbreng_id(
            paar
        )

        if inbreng_id is None:
            print(
                "WAARSCHUWING: vragenpaar zonder "
                f"inbreng-ID op positie {positie}."
            )
            continue

        if (
            paar.get(
                "status"
            )
            != "match_deterministisch"
        ):
            continue

        matches = paar.get(
            "letterlijke_matches",
            [],
        )

        if not isinstance(
            matches,
            list,
        ):
            continue

        geldige_matches = []
        gebruikte_inbrengvragen = set()
        gebruikte_verslagvragen = set()

        for match in matches:
            if not isinstance(
                match,
                dict,
            ):
                continue

            inbreng_vraag_id = match.get(
                "inbreng_vraag_id"
            )

            verslag_vraag_id = match.get(
                "verslag_vraag_id"
            )

            if not inbreng_vraag_id:
                continue

            if not verslag_vraag_id:
                continue

            if (
                inbreng_vraag_id
                in gebruikte_inbrengvragen
            ):
                continue

            if (
                verslag_vraag_id
                in gebruikte_verslagvragen
            ):
                continue

            gebruikte_inbrengvragen.add(
                inbreng_vraag_id
            )

            gebruikte_verslagvragen.add(
                verslag_vraag_id
            )

            geldige_matches.append(
                {
                    "inbreng_vraag_id": (
                        inbreng_vraag_id
                    ),
                    "verslag_vraag_id": (
                        verslag_vraag_id
                    ),
                    "score": match.get(
                        "score"
                    ),
                }
            )

        if (
            len(geldige_matches)
            < matchdrempel
        ):
            continue

        index[
            inbreng_id
        ] = {
            "paar": paar,
            "geldige_matches": (
                geldige_matches
            ),
        }

    return index


def maak_vragenmatchinformatie(
    vragenmatch,
    matchdrempel,
):
    """
    Maakt één compacte eindrepresentatie van een
    deterministische vragenmatch.
    """

    paar = vragenmatch[
        "paar"
    ]

    geldige_matches = vragenmatch[
        "geldige_matches"
    ]

    return {
        "methode": "vragenmatch",
        "verslag_document_id": (
            paar.get(
                "verslag_document_id"
            )
        ),
        "verslag_documentnummer": (
            paar.get(
                "verslag_documentnummer"
            )
        ),
        "verslag_datum": (
            paar.get(
                "verslag_datum"
            )
        ),
        "verslag_titel": (
            paar.get(
                "verslag_titel"
            )
        ),
        "verslag_onderwerp": (
            paar.get(
                "verslag_onderwerp"
            )
        ),
        "kandidaatscore": (
            paar.get(
                "kandidaatscore"
            )
        ),
        "matchdrempel": (
            matchdrempel
        ),
        "aantal_vraagmatches": len(
            geldige_matches
        ),
        "aantal_inbrengvragen": (
            paar.get(
                "aantal_inbrengvragen",
                len(
                    paar.get(
                        "inbrengvragen",
                        [],
                    )
                ),
            )
        ),
        "aantal_verslagvragen": (
            paar.get(
                "aantal_verslagvragen",
                len(
                    paar.get(
                        "verslagvragen",
                        [],
                    )
                ),
            )
        ),
        "vraagmatches": (
            geldige_matches
        ),
    }


# ============================================================
# Definitieve records
# ============================================================

def maak_definitief_record(
    inbreng,
    exacte_match,
    vragenmatch,
    matchdrempel,
):
    """
    Prioriteit:

    1. exacte Zaak.Id-match;
    2. deterministische vragenmatch;
    3. openstaand.

    Een vragenmatch overschrijft dus nooit een exacte match.
    """

    resultaat = dict(
        inbreng
    )

    if exacte_match is not None:
        status = "beantwoord_exact"

        matchmethode = "exact"

        matchinformatie = (
            maak_exact_matchinformatie(
                exacte_match
            )
        )

    elif vragenmatch is not None:
        status = (
            "beantwoord_vragenmatch"
        )

        matchmethode = (
            "vragenmatch"
        )

        matchinformatie = (
            maak_vragenmatchinformatie(
                vragenmatch=vragenmatch,
                matchdrempel=matchdrempel,
            )
        )

    else:
        status = "openstaand"

        matchmethode = None

        matchinformatie = None

    if status == "openstaand":
        dagen_open = (
            bereken_dagen_open(
                inbreng
            )
        )

        ouderdom = (
            ouderdomscategorie(
                dagen_open
            )
        )

    else:
        dagen_open = None
        ouderdom = None

    resultaat[
        "definitieve_status"
    ] = status

    resultaat[
        "matchmethode"
    ] = matchmethode

    resultaat[
        "match"
    ] = matchinformatie

    resultaat[
        "dagen_open"
    ] = dagen_open

    resultaat[
        "ouderdomscategorie"
    ] = ouderdom

    return resultaat


# ============================================================
# Diagnostiek
# ============================================================

def print_diagnostiek(
    record,
):
    """
    Toont de definitieve status per inbreng.
    """

    print()
    print("=" * 80)

    print(
        f"Inbreng-ID : "
        f"{record.get('document_id')}"
    )

    print(
        f"Datum      : "
        f"{record.get('datum')}"
    )

    print(
        f"Onderwerp  : "
        f"{record.get('onderwerp')}"
    )

    print(
        f"Status     : "
        f"{record.get('definitieve_status')}"
    )

    print(
        f"Methode    : "
        f"{record.get('matchmethode')}"
    )

    matchinformatie = record.get(
        "match"
    )

    if isinstance(
        matchinformatie,
        dict,
    ):
        print(
            f"Verslag    : "
            f"{matchinformatie.get('verslag_documentnummer')}"
        )

        print(
            f"Verslagdatum: "
            f"{matchinformatie.get('verslag_datum')}"
        )

        if (
            record.get(
                "definitieve_status"
            )
            == "beantwoord_exact"
        ):
            print(
                "Zaaknummers: "
                + (
                    ", ".join(
                        matchinformatie.get(
                            "matchende_zaaknummers",
                            [],
                        )
                    )
                    or "NIETS"
                )
            )

        if (
            record.get(
                "definitieve_status"
            )
            == "beantwoord_vragenmatch"
        ):
            print(
                "Vraagmatches: "
                f"{matchinformatie.get('aantal_vraagmatches')}"
            )

            print(
                "Matchdrempel: "
                f"{matchinformatie.get('matchdrempel')}"
            )

    if (
        record.get(
            "definitieve_status"
        )
        == "openstaand"
    ):
        print(
            f"Dagen open : "
            f"{record.get('dagen_open')}"
        )

        print(
            f"Categorie  : "
            f"{record.get('ouderdomscategorie')}"
        )


# ============================================================
# Main
# ============================================================

def main():
    DATA_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    print("=" * 80)
    print(
        "DEFINITIEVE MATCHES SAMENSTELLEN"
    )
    print("=" * 80)

    print(
        f"Inbrengenbestand : "
        f"{INBRENGEN_PATH}"
    )

    print(
        f"Exacte matches   : "
        f"{EXACTE_MATCHES_PATH}"
    )

    print(
        f"Vragenmatches    : "
        f"{QUESTION_SETS_PATH}"
    )

    print()

    inbrengen = verwacht_lijst(
        load_json(
            INBRENGEN_PATH
        ),
        str(
            INBRENGEN_PATH
        ),
    )

    exacte_matches = verwacht_lijst(
        load_json(
            EXACTE_MATCHES_PATH
        ),
        str(
            EXACTE_MATCHES_PATH
        ),
    )

    question_sets_data = load_json(
        QUESTION_SETS_PATH
    )

    question_sets = (
        haal_paren_uit_question_sets(
            question_sets_data
        )
    )

    matchdrempel = (
        question_sets_data.get(
            "matchdrempel",
            DEFAULT_VRAAGMATCHDREMPEL,
        )
    )

    if not isinstance(
        matchdrempel,
        int,
    ):
        raise TypeError(
            "matchdrempel in question_sets.json "
            "moet een geheel getal zijn."
        )

    if matchdrempel < 1:
        raise ValueError(
            "matchdrempel moet minimaal 1 zijn."
        )

    valideer_unieke_inbrengen(
        inbrengen
    )

    exact_index = bouw_exact_index(
        exacte_matches
    )

    vragenmatch_index = (
        bouw_vragenmatch_index(
            question_sets=question_sets,
            matchdrempel=matchdrempel,
        )
    )

    final_records = []

    for inbreng in inbrengen:
        inbreng_id = get_inbreng_id(
            inbreng
        )

        record = maak_definitief_record(
            inbreng=inbreng,
            exacte_match=exact_index.get(
                inbreng_id
            ),
            vragenmatch=(
                vragenmatch_index.get(
                    inbreng_id
                )
            ),
            matchdrempel=matchdrempel,
        )

        final_records.append(
            record
        )

        print_diagnostiek(
            record
        )

    openstaande_records = [
        record
        for record in final_records
        if record.get(
            "definitieve_status"
        )
        == "openstaand"
    ]

    # Oudste openstaande inbreng eerst.
    openstaande_records.sort(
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
            str(
                item.get(
                    "document_id"
                )
                or ""
            ),
        )
    )

    gegenereerd_op = datetime.now(
        timezone.utc
    ).isoformat()

    statustelling = Counter(
        record[
            "definitieve_status"
        ]
        for record in final_records
    )

    ouderdomstelling = Counter(
        record.get(
            "ouderdomscategorie"
        )
        for record in openstaande_records
    )

    ouderdomstelling.pop(
        None,
        None,
    )

    final_output = {
        "gegenereerd_op": (
            gegenereerd_op
        ),
        "matchdrempel_vragen": (
            matchdrempel
        ),
        "aantal_inbrengen": len(
            final_records
        ),
        "samenvatting": {
            "beantwoord_exact": (
                statustelling.get(
                    "beantwoord_exact",
                    0,
                )
            ),
            "beantwoord_vragenmatch": (
                statustelling.get(
                    "beantwoord_vragenmatch",
                    0,
                )
            ),
            "openstaand": (
                statustelling.get(
                    "openstaand",
                    0,
                )
            ),
        },
        "openstaand_per_ouderdom": dict(
            sorted(
                ouderdomstelling.items()
            )
        ),
        "inbrengen": final_records,
    }

    openstaand_output = {
        "gegenereerd_op": (
            gegenereerd_op
        ),
        "aantal_openstaand": len(
            openstaande_records
        ),
        "openstaand_per_ouderdom": dict(
            sorted(
                ouderdomstelling.items()
            )
        ),
        "inbrengen": (
            openstaande_records
        ),
    }

    OUTPUT_PATH.write_text(
        json.dumps(
            final_output,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    OPENSTAAND_PATH.write_text(
        json.dumps(
            openstaand_output,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print()
    print("=" * 80)
    print("RESULTAAT")
    print("=" * 80)

    print(
        f"Inbrengen totaal         : "
        f"{len(final_records)}"
    )

    print(
        "Beantwoord exact         : "
        f"{statustelling.get('beantwoord_exact', 0)}"
    )

    print(
        "Beantwoord vragenmatch   : "
        f"{statustelling.get('beantwoord_vragenmatch', 0)}"
    )

    print(
        "Openstaand               : "
        f"{statustelling.get('openstaand', 0)}"
    )

    print(
        f"Matchdrempel vragen      : "
        f"{matchdrempel}"
    )

    print()
    print(
        f"Volledig resultaat       : "
        f"{OUTPUT_PATH}"
    )

    print(
        f"Openstaand overzicht     : "
        f"{OPENSTAAND_PATH}"
    )


if __name__ == "__main__":
    main()
