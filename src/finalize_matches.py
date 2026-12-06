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

# Dit bestand bevat in de incrementele architectuur alleen de
# huidige actieve inbrengen.
INBRENGEN_PATH = DATA_DIR / (
    "inbrengen_definitief.json"
)

# Exacte matches uit de huidige actieve run.
EXACTE_MATCHES_PATH = DATA_DIR / (
    "matches.json"
)

# Deterministische vragenmatches uit de huidige actieve run.
QUESTION_SETS_PATH = DATA_DIR / (
    "question_sets.json"
)

SEMANTIC_MATCHES_PATH = DATA_DIR / (
    "semantic_matches.json"
)

# Permanente beantwoorde koppelingen uit eerdere runs.
MATCH_HISTORY_PATH = DATA_DIR / (
    "match_history.json"
)

OUTPUT_PATH = DATA_DIR / (
    "final_matches.json"
)

OPENSTAAND_PATH = DATA_DIR / (
    "openstaande_overleggen.json"
)

DEFAULT_VRAAGMATCHDREMPEL = 5

PERMANENTE_STATUSSEN = {
    "beantwoord_exact",
    "beantwoord_vragenmatch",
    "beantwoord_semantisch",
}


# ============================================================
# JSON-helpers
# ============================================================

def load_json(
    path,
    required=True,
):
    """
    Leest een JSON-bestand.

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


def verwacht_lijst(
    data,
    bronnaam,
):
    """
    Controleert dat een gegevensbron een JSON-lijst is.
    """

    if not isinstance(
        data,
        list,
    ):
        raise TypeError(
            f"{bronnaam} moet op hoofdniveau "
            "een JSON-lijst bevatten."
        )

    resultaat = []

    for positie, item in enumerate(
        data,
        start=1,
    ):
        if not isinstance(
            item,
            dict,
        ):
            raise TypeError(
                f"Ongeldig record in {bronnaam} "
                f"op positie {positie}."
            )

        resultaat.append(
            item
        )

    return resultaat


def haal_question_sets(
    data,
):
    """
    Haalt de kandidatenparen en matchdrempel uit
    question_sets.json.
    """

    if not isinstance(
        data,
        dict,
    ):
        raise TypeError(
            f"{QUESTION_SETS_PATH} moet op "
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
            f"Het veld 'paren' in "
            f"{QUESTION_SETS_PATH} moet een lijst zijn."
        )

    matchdrempel = data.get(
        "matchdrempel",
        DEFAULT_VRAAGMATCHDREMPEL,
    )

    if not isinstance(
        matchdrempel,
        int,
    ):
        raise TypeError(
            "matchdrempel moet een geheel getal zijn."
        )

    if matchdrempel < 1:
        raise ValueError(
            "matchdrempel moet minimaal 1 zijn."
        )

    geldige_paren = []

    for positie, paar in enumerate(
        paren,
        start=1,
    ):
        if not isinstance(
            paar,
            dict,
        ):
            raise TypeError(
                "Ongeldig vragenpaar op positie "
                f"{positie}."
            )

        geldige_paren.append(
            paar
        )

    return (
        geldige_paren,
        matchdrempel,
    )


# ============================================================
# Normalisatie
# ============================================================

def normaliseer_id(
    waarde,
):
    """
    Normaliseert een document-ID voor vergelijking.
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
    Haalt een inbreng-ID uit de structuren van de huidige
    pipeline.
    """

    return normaliseer_id(
        item.get(
            "inbreng_document_id"
        )
        or item.get(
            "document_id"
        )
    )


def parse_datum(
    waarde,
):
    """
    Zet een ISO-datum om naar datetime.date.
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
        or inbreng.get(
            "inbreng_datum"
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
    Maakt een ouderdomscategorie voor het dashboard.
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
# Actieve inbrengen valideren
# ============================================================

def valideer_unieke_inbrengen(
    inbrengen,
):
    """
    Controleert dat iedere actieve inbreng één uniek ID heeft.
    """

    gezien = set()

    for positie, inbreng in enumerate(
        inbrengen,
        start=1,
    ):
        inbreng_id = get_inbreng_id(
            inbreng
        )

        if not inbreng_id:
            raise ValueError(
                "Actieve inbreng zonder document-ID "
                f"op positie {positie}."
            )

        if inbreng_id in gezien:
            raise ValueError(
                "Dubbel inbreng-ID in actieve set: "
                f"{inbreng_id}"
            )

        gezien.add(
            inbreng_id
        )


# ============================================================
# Historische matches laden
# ============================================================

def laad_match_history():
    """
    Leest de permanente matchhistorie.

    Bij een eerste bootstrap zonder historie wordt een lege
    lijst gebruikt.
    """

    data = load_json(
        MATCH_HISTORY_PATH,
        required=False,
    )

    if data is None:
        print(
            "Geen match_history.json gevonden. "
            "Historische set is leeg."
        )

        return []

    if not isinstance(
        data,
        dict,
    ):
        raise TypeError(
            f"{MATCH_HISTORY_PATH} moet op "
            "hoofdniveau een object bevatten."
        )

    matches = data.get(
        "matches",
        [],
    )

    if not isinstance(
        matches,
        list,
    ):
        raise TypeError(
            f"Het veld 'matches' in "
            f"{MATCH_HISTORY_PATH} moet een lijst zijn."
        )

    resultaat = []

    gezien = set()

    for positie, match in enumerate(
        matches,
        start=1,
    ):
        if not isinstance(
            match,
            dict,
        ):
            raise TypeError(
                "Ongeldig historisch matchrecord "
                f"op positie {positie}."
            )

        status = match.get(
            "status"
        )

        if status not in PERMANENTE_STATUSSEN:
            continue

        inbreng_id = get_inbreng_id(
            match
        )

        if not inbreng_id:
            raise ValueError(
                "Historisch matchrecord zonder "
                f"inbreng-ID op positie {positie}."
            )

        if inbreng_id in gezien:
            raise ValueError(
                "Dubbele historische match voor inbreng "
                f"{inbreng_id}."
            )

        gezien.add(
            inbreng_id
        )

        resultaat.append(
            match
        )

    return resultaat


def bouw_historisch_record(
    historisch,
):
    """
    Zet één record uit match_history.json om naar dezelfde
    eindstructuur als een actief definitief record.

    De historie bevat de permanente waarheid over de
    inbreng-verslagkoppeling.
    """

    inbreng_id = get_inbreng_id(
        historisch
    )

    status = historisch.get(
        "status"
    )

    methode = historisch.get(
        "methode"
    )

    inbreng_info = historisch.get(
        "inbreng",
        {},
    )

    if not isinstance(
        inbreng_info,
        dict,
    ):
        inbreng_info = {}

    verslag_info = historisch.get(
        "verslag",
        {},
    )

    if not isinstance(
        verslag_info,
        dict,
    ):
        verslag_info = {}

    bewijs = historisch.get(
        "bewijs",
        {},
    )

    if not isinstance(
        bewijs,
        dict,
    ):
        bewijs = {}

    matchinformatie = {
        "methode": methode,
        "verslag_document_id": (
            historisch.get(
                "verslag_document_id"
            )
        ),
        "verslag_documentnummer": (
            verslag_info.get(
                "documentnummer"
            )
        ),
        "verslag_datum": (
            verslag_info.get(
                "datum"
            )
        ),
        "verslag_titel": (
            verslag_info.get(
                "titel"
            )
        ),
        "verslag_onderwerp": (
            verslag_info.get(
                "onderwerp"
            )
        ),
        "historisch": True,
        "vastgesteld_op": (
            historisch.get(
                "vastgesteld_op"
            )
        ),
    }

    if status == "beantwoord_exact":
        matchinformatie.update(
            {
                "matchende_zaak_ids": (
                    bewijs.get(
                        "matchende_zaak_ids",
                        [],
                    )
                ),
                "matchende_zaaknummers": (
                    bewijs.get(
                        "matchende_zaaknummers",
                        [],
                    )
                ),
                "matchende_kamerstuknummers": (
                    bewijs.get(
                        "matchende_kamerstuknummers",
                        [],
                    )
                ),
                "aantal_exacte_antwoorden": (
                    bewijs.get(
                        "aantal_exacte_antwoorden"
                    )
                ),
            }
        )

    elif (
        status
        == "beantwoord_vragenmatch"
    ):
        matchinformatie.update(
            {
                "matchdrempel": (
                    bewijs.get(
                        "matchdrempel"
                    )
                ),
                "aantal_vraagmatches": (
                    bewijs.get(
                        "aantal_vraagmatches"
                    )
                ),
                "aantal_inbrengvragen": (
                    bewijs.get(
                        "aantal_inbrengvragen"
                    )
                ),
                "aantal_verslagvragen": (
                    bewijs.get(
                        "aantal_verslagvragen"
                    )
                ),
                "kandidaatscore": (
                    bewijs.get(
                        "kandidaatscore"
                    )
                ),
                "vraagmatches": (
                    bewijs.get(
                        "vraagmatches",
                        [],
                    )
                ),
            }
        )

    elif (
        status
        == "beantwoord_semantisch"
    ):
        matchinformatie.update(
            {
                "provider": (
                    bewijs.get(
                        "provider"
                    )
                ),
                "model": (
                    bewijs.get(
                        "model"
                    )
                ),
                "matchdrempel": (
                    bewijs.get(
                        "matchdrempel"
                    )
                ),
                "aantal_deterministische_matches": (
                    bewijs.get(
                        "aantal_deterministische_matches",
                        0,
                    )
                ),
                "aantal_semantische_matches": (
                    bewijs.get(
                        "aantal_semantische_matches",
                        0,
                    )
                ),
                "aantal_matches_totaal": (
                    bewijs.get(
                        "aantal_matches_totaal",
                        0,
                    )
                ),
                "kandidaatscore": (
                    bewijs.get(
                        "kandidaatscore"
                    )
                ),
                "deterministische_matches": (
                    bewijs.get(
                        "deterministische_matches",
                        [],
                    )
                ),
                "semantische_matches": (
                    bewijs.get(
                        "semantische_matches",
                        [],
                    )
                ),
            }
        )

    return {
        "document_id": inbreng_id,
        "datum": inbreng_info.get(
            "datum"
        ),
        "titel": inbreng_info.get(
            "titel"
        ),
        "onderwerp": inbreng_info.get(
            "onderwerp"
        ),
        "voortouwcommissies": (
            inbreng_info.get(
                "voortouwcommissies",
                [],
            )
        ),
        "definitieve_status": status,
        "matchmethode": methode,
        "match": matchinformatie,
        "dagen_open": None,
        "ouderdomscategorie": None,
        "historisch": True,
        "vastgesteld_op": historisch.get(
            "vastgesteld_op"
        ),
    }


# ============================================================
# Exacte matches uit huidige run
# ============================================================

def bouw_exact_index(
    matches,
):
    """
    Indexeert positieve exacte matches uit de huidige actieve
    run.
    """

    index = {}

    gelezen = 0
    zonder_id = 0
    statussen = Counter()

    for match in matches:
        gelezen += 1

        status = match.get(
            "status"
        )

        statussen[
            str(status)
        ] += 1

        inbreng_id = get_inbreng_id(
            match
        )

        if not inbreng_id:
            zonder_id += 1
            continue

        if status != "beantwoord_exact":
            continue

        if inbreng_id in index:
            raise ValueError(
                "Meerdere positieve exacte matchrecords "
                f"voor inbreng {inbreng_id}."
            )

        index[
            inbreng_id
        ] = match

    print()
    print("DIAGNOSTIEK EXACTE MATCHES")
    print("-" * 80)

    print(
        f"Matchrecords gelezen        : "
        f"{gelezen}"
    )

    print(
        f"Records zonder inbreng-ID   : "
        f"{zonder_id}"
    )

    print(
        f"Unieke positieve inbrengen  : "
        f"{len(index)}"
    )

    print("Statusverdeling:")

    for status, aantal in sorted(
        statussen.items()
    ):
        print(
            f"  {status}: {aantal}"
        )

    return index


def maak_exact_matchinformatie(
    match,
):
    """
    Maakt de matchinformatie voor een nieuwe exacte match.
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
        "historisch": False,
    }


# ============================================================
# Deterministische vragenmatches uit huidige run
# ============================================================

def bouw_vragenmatch_index(
    question_sets,
    matchdrempel,
):
    """
    Indexeert positieve deterministische vragenmatches uit de
    huidige actieve run.
    """

    index = {}

    statussen = Counter()
    zonder_id = 0
    positieve_paren = 0

    for paar in question_sets:
        status = paar.get(
            "status"
        )

        statussen[
            str(status)
        ] += 1

        inbreng_id = get_inbreng_id(
            paar
        )

        if not inbreng_id:
            zonder_id += 1
            continue

        effectieve_matchdrempel = paar.get(
            "effectieve_matchdrempel",
            matchdrempel,
        )

        if not isinstance(
            effectieve_matchdrempel,
            int,
        ):
            # Niet-positieve en oude records hoeven de run niet
            # te blokkeren. Een positief record zonder geldige
            # drempel wordt hieronder niet geaccepteerd.
            effectieve_matchdrempel = (
                matchdrempel
            )

        if (
            effectieve_matchdrempel < 1
            or effectieve_matchdrempel
            > matchdrempel
        ):
            effectieve_matchdrempel = (
                matchdrempel
            )

        matches = paar.get(
            "letterlijke_matches",
            [],
        )

        if not isinstance(
            matches,
            list,
        ):
            matches = []

        gebruikte_inbrengvragen = set()
        gebruikte_verslagvragen = set()

        geldige_matches = []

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

        is_positief = (
            status
            == "match_deterministisch"
            and len(
                geldige_matches
            )
            >= effectieve_matchdrempel
        )

        if not is_positief:
            continue

        positieve_paren += 1

        if inbreng_id in index:
            raise ValueError(
                "Meerdere positieve vragenmatches "
                f"voor inbreng {inbreng_id}."
            )

        index[
            inbreng_id
        ] = {
            "paar": paar,
            "geldige_matches": (
                geldige_matches
            ),
            "effectieve_matchdrempel": (
                effectieve_matchdrempel
            ),
        }

    print()
    print("DIAGNOSTIEK VRAGENMATCHES")
    print("-" * 80)

    print(
        f"Vraagparen gelezen          : "
        f"{len(question_sets)}"
    )

    print(
        f"Paren zonder inbreng-ID     : "
        f"{zonder_id}"
    )

    print(
        f"Positieve vraagparen        : "
        f"{positieve_paren}"
    )

    print(
        f"Unieke positieve inbrengen  : "
        f"{len(index)}"
    )

    print(
        f"Matchdrempel                : "
        f"{matchdrempel}"
    )

    print("Statusverdeling:")

    for status, aantal in sorted(
        statussen.items()
    ):
        print(
            f"  {status}: {aantal}"
        )

    return index


def maak_vragenmatchinformatie(
    vragenmatch,
    matchdrempel,
):
    """
    Maakt de matchinformatie voor een nieuwe deterministische
    vragenmatch.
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
            vragenmatch.get(
                "effectieve_matchdrempel",
                matchdrempel,
            )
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
        "historisch": False,
    }

# ============================================================
# Semantische matches uit huidige run
# ============================================================

def bouw_semantische_match_index():
    """
    Leest semantic_matches.json en indexeert uitsluitend
    positieve semantische matches.

    Alleen status 'beantwoord_semantisch' mag een inbreng
    als beantwoord markeren.

    'geen_semantische_match' en technische fouten veranderen
    dus niets aan de status van een inbreng.
    """

    data = load_json(
        SEMANTIC_MATCHES_PATH,
        required=False,
    )

    if data is None:
        print()
        print(
            "Geen semantic_matches.json gevonden. "
            "Lege semantische matchset gebruikt."
        )

        return {}

    if not isinstance(
        data,
        dict,
    ):
        raise TypeError(
            f"{SEMANTIC_MATCHES_PATH} moet op "
            "hoofdniveau een object bevatten."
        )

    resultaten = data.get(
        "resultaten",
        [],
    )

    if not isinstance(
        resultaten,
        list,
    ):
        raise TypeError(
            f"Het veld 'resultaten' in "
            f"{SEMANTIC_MATCHES_PATH} moet een lijst zijn."
        )

    index = {}

    statussen = Counter()

    zonder_id = 0

    for resultaat in resultaten:
        if not isinstance(
            resultaat,
            dict,
        ):
            continue

        status = resultaat.get(
            "status"
        )

        statussen[
            str(status)
        ] += 1

        inbreng_id = get_inbreng_id(
            resultaat
        )

        if not inbreng_id:
            zonder_id += 1
            continue

        # Alleen expliciet positieve semantische matches.
        if status != "beantwoord_semantisch":
            continue

        totaal_matches = resultaat.get(
            "aantal_matches_totaal",
            0,
        )

        matchdrempel = resultaat.get(
            "matchdrempel",
            DEFAULT_VRAAGMATCHDREMPEL,
        )

        if not isinstance(
            totaal_matches,
            int,
        ):
            continue

        if not isinstance(
            matchdrempel,
            int,
        ):
            continue

        # Harde tweede controle. We vertrouwen niet alleen
        # de status uit semantic_question_matcher.py.
        if totaal_matches < matchdrempel:
            continue

        if inbreng_id in index:
            raise ValueError(
                "Meerdere positieve semantische matches "
                f"voor inbreng {inbreng_id}."
            )

        index[
            inbreng_id
        ] = resultaat

    print()
    print("DIAGNOSTIEK SEMANTISCHE MATCHES")
    print("-" * 80)

    print(
        f"Resultaten gelezen          : "
        f"{len(resultaten)}"
    )

    print(
        f"Records zonder inbreng-ID   : "
        f"{zonder_id}"
    )

    print(
        f"Unieke positieve inbrengen  : "
        f"{len(index)}"
    )

    print("Statusverdeling:")

    for status, aantal in sorted(
        statussen.items()
    ):
        print(
            f"  {status}: {aantal}"
        )

    return index


def maak_semantische_matchinformatie(
    semantische_match,
):
    """
    Maakt de definitieve matchinformatie voor een positieve
    semantische vragenmatch.
    """

    return {
        "methode": "semantisch",
        "verslag_document_id": (
            semantische_match.get(
                "verslag_document_id"
            )
        ),
        "verslag_documentnummer": (
            semantische_match.get(
                "verslag_documentnummer"
            )
        ),
        "verslag_datum": (
            semantische_match.get(
                "verslag_datum"
            )
        ),
        "verslag_titel": (
            semantische_match.get(
                "verslag_titel"
            )
        ),
        "verslag_onderwerp": (
            semantische_match.get(
                "verslag_onderwerp"
            )
        ),
        "kandidaatscore": (
            semantische_match.get(
                "kandidaatscore"
            )
        ),
        "provider": (
            semantische_match.get(
                "provider"
            )
        ),
        "model": (
            semantische_match.get(
                "model"
            )
        ),
        "matchdrempel": (
            semantische_match.get(
                "matchdrempel"
            )
        ),
        "aantal_deterministische_matches": (
            semantische_match.get(
                "aantal_deterministische_matches",
                0,
            )
        ),
        "aantal_semantische_matches": (
            semantische_match.get(
                "aantal_semantische_matches",
                0,
            )
        ),
        "aantal_matches_totaal": (
            semantische_match.get(
                "aantal_matches_totaal",
                0,
            )
        ),
        "deterministische_matches": (
            semantische_match.get(
                "deterministische_matches",
                [],
            )
        ),
        "semantische_matches": (
            semantische_match.get(
                "semantische_matches",
                [],
            )
        ),
        "historisch": False,
    }

# ============================================================
# Actief definitief record bouwen
# ============================================================

def bouw_actief_record(
    inbreng,
    exacte_match,
    vragenmatch,
    semantische_match,
    matchdrempel,
):
    """
    Prioriteit binnen de actieve run:

    1. exacte match;
    2. deterministische vragenmatch;
    3. semantische vragenmatch;
    4. openstaand.

    Een zwakkere matchroute overschrijft nooit een sterkere.
    """

    record = dict(
        inbreng
    )

    if exacte_match is not None:
        status = "beantwoord_exact"

        methode = "exact"

        matchinformatie = (
            maak_exact_matchinformatie(
                exacte_match
            )
        )

    elif vragenmatch is not None:
        status = (
            "beantwoord_vragenmatch"
        )

        methode = "vragenmatch"

        matchinformatie = (
            maak_vragenmatchinformatie(
                vragenmatch=vragenmatch,
                matchdrempel=matchdrempel,
            )
        )

    elif semantische_match is not None:
        status = (
            "beantwoord_semantisch"
        )

        methode = "semantisch"

        matchinformatie = (
            maak_semantische_matchinformatie(
                semantische_match
            )
        )

    else:
        status = "openstaand"
        methode = None
        matchinformatie = None

    if status == "openstaand":
        dagen_open = (
            bereken_dagen_open(
                inbreng
            )
        )

        categorie = (
            ouderdomscategorie(
                dagen_open
            )
        )

    else:
        dagen_open = None
        categorie = None

    record[
        "definitieve_status"
    ] = status

    record[
        "matchmethode"
    ] = methode

    record[
        "match"
    ] = matchinformatie

    record[
        "dagen_open"
    ] = dagen_open

    record[
        "ouderdomscategorie"
    ] = categorie

    record[
        "historisch"
    ] = False

    return record

# ============================================================
# Historische en actieve records combineren
# ============================================================

def combineer_records(
    historische_records,
    actieve_records,
):
    """
    Combineert historie en huidige actieve staat.

    Een inbreng mag nooit tegelijk historisch en actief zijn.
    Als dat toch gebeurt, stoppen we de run. Daarmee voorkomen
    we dat een permanente historische match stilzwijgend wordt
    overschreven.
    """

    index = {}

    for record in historische_records:
        inbreng_id = get_inbreng_id(
            record
        )

        if not inbreng_id:
            raise ValueError(
                "Historisch eindrecord zonder inbreng-ID."
            )

        if inbreng_id in index:
            raise ValueError(
                "Dubbel historisch eindrecord voor "
                f"{inbreng_id}."
            )

        index[
            inbreng_id
        ] = record

    overlap_ids = []

    for record in actieve_records:
        inbreng_id = get_inbreng_id(
            record
        )

        if not inbreng_id:
            raise ValueError(
                "Actief eindrecord zonder inbreng-ID."
            )

        if inbreng_id in index:
            overlap_ids.append(
                inbreng_id
            )

            continue

        index[
            inbreng_id
        ] = record

    if overlap_ids:
        raise RuntimeError(
            "Een of meer inbrengen komen zowel in "
            "match_history.json als in de actieve set voor: "
            + ", ".join(
                overlap_ids[
                    :10
                ]
            )
        )

    records = list(
        index.values()
    )

    records.sort(
        key=lambda item: (
            item.get(
                "datum"
            )
            or ""
        ),
        reverse=True,
    )

    return records


# ============================================================
# Koppelcontrole
# ============================================================

def print_koppelcontrole(
    actieve_inbrengen,
    exact_index,
    vragenmatch_index,
    semantische_match_index,
):
    """
    Toont of de match-ID's aan actieve inbrengen gekoppeld
    kunnen worden.
    """

    actieve_ids = {
        get_inbreng_id(
            inbreng
        )
        for inbreng in actieve_inbrengen
    }

    actieve_ids.discard(
        None
    )

    exact_ids = set(
        exact_index
    )

    vraag_ids = set(
        vragenmatch_index
    )

    semantische_ids = set(
        semantische_match_index
    )

    print()
    print("KOPPELCONTROLE")
    print("-" * 80)

    print(
        f"Inbrengen met unieke ID     : "
        f"{len(actieve_ids)}"
    )

    print(
        f"Exacte match-ID's gekoppeld : "
        f"{len(exact_ids & actieve_ids)}"
    )

    print(
        f"Vraagmatch-ID's gekoppeld   : "
        f"{len(vraag_ids & actieve_ids)}"
    )

    print(
        f"Semantische ID's gekoppeld  : "
        f"{len(semantische_ids & actieve_ids)}"
    )

    print(
        f"Exacte ID's niet in inbrengen: "
        f"{len(exact_ids - actieve_ids)}"
    )

    print(
        f"Vraag-ID's niet in inbrengen : "
        f"{len(vraag_ids - actieve_ids)}"
    )

    print(
        f"Semantische ID's niet in inbrengen: "
        f"{len(semantische_ids - actieve_ids)}"
    )


# ============================================================
# Recorddiagnostiek
# ============================================================

def print_record_diagnostiek(
    record,
):
    """
    Toont alleen de actieve records.

    De honderden historische records worden niet opnieuw
    volledig naar de Actions-log geschreven.
    """

    print()
    print("=" * 80)

    print(
        f"Inbreng-ID : "
        f"{get_inbreng_id(record)}"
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

        elif (
            record.get(
                "definitieve_status"
            )
            == "beantwoord_semantisch"
        ):
            print(
                "Deterministisch: "
                f"{matchinformatie.get('aantal_deterministische_matches')}"
            )
            print(
                "Semantisch     : "
                f"{matchinformatie.get('aantal_semantische_matches')}"
            )
            print(
                "Totaal         : "
                f"{matchinformatie.get('aantal_matches_totaal')}"
            )
            print(
                "Drempel        : "
                f"{matchinformatie.get('matchdrempel')}"
            )
            print(
                "Provider       : "
                f"{matchinformatie.get('provider')}"
            )
            print(
                "Model          : "
                f"{matchinformatie.get('model')}"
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
    print("=" * 80)
    print(
        "DEFINITIEVE MATCHES SAMENSTELLEN"
    )
    print("=" * 80)

    print(
        f"Actieve inbrengen : "
        f"{INBRENGEN_PATH}"
    )

    print(
        f"Exacte matches    : "
        f"{EXACTE_MATCHES_PATH}"
    )

    print(
        f"Vragenmatches     : "
        f"{QUESTION_SETS_PATH}"
    )

    print(
        f"Matchhistorie     : "
        f"{MATCH_HISTORY_PATH}"
    )

    actieve_inbrengen = verwacht_lijst(
        load_json(
            INBRENGEN_PATH,
            required=True,
        ),
        str(
            INBRENGEN_PATH
        ),
    )

    exacte_matches = verwacht_lijst(
        load_json(
            EXACTE_MATCHES_PATH,
            required=True,
        ),
        str(
            EXACTE_MATCHES_PATH
        ),
    )

    question_sets_data = load_json(
        QUESTION_SETS_PATH,
        required=True,
    )

    (
        question_sets,
        matchdrempel,
    ) = haal_question_sets(
        question_sets_data
    )

    historische_matches = (
        laad_match_history()
    )

    valideer_unieke_inbrengen(
        actieve_inbrengen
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

    semantische_match_index = (
        bouw_semantische_match_index()
    )

    print_koppelcontrole(
        actieve_inbrengen=(
            actieve_inbrengen
        ),
        exact_index=exact_index,
        vragenmatch_index=(
            vragenmatch_index
        ),
        semantische_match_index=(
            semantische_match_index
        ),
    )

    historische_records = [
        bouw_historisch_record(
            historisch
        )
        for historisch
        in historische_matches
    ]

    actieve_records = []

    for inbreng in actieve_inbrengen:
        inbreng_id = get_inbreng_id(
            inbreng
        )

        record = bouw_actief_record(
            inbreng=inbreng,

            exacte_match=(
                exact_index.get(
                    inbreng_id
                )
            ),

            vragenmatch=(
                vragenmatch_index.get(
                    inbreng_id
                )
            ),

            semantische_match=(
                semantische_match_index.get(
                    inbreng_id
                )
            ),

            matchdrempel=(
                matchdrempel
            ),
        )

        actieve_records.append(
            record
        )

        print_record_diagnostiek(
            record
        )

    volledige_records = combineer_records(
        historische_records=(
            historische_records
        ),
        actieve_records=(
            actieve_records
        ),
    )

    openstaande_records = [
        record
        for record in volledige_records
        if record.get(
            "definitieve_status"
        )
        == "openstaand"
    ]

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
                get_inbreng_id(
                    item
                )
                or ""
            ),
        )
    )

    statustelling = Counter(
        record.get(
            "definitieve_status"
        )
        for record in volledige_records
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

    gegenereerd_op = datetime.now(
        timezone.utc
    ).isoformat()

    final_output = {
        "gegenereerd_op": (
            gegenereerd_op
        ),
        "matchdrempel_vragen": (
            matchdrempel
        ),
        "aantal_historisch": len(
            historische_records
        ),
        "aantal_actief": len(
            actieve_records
        ),
        "aantal_inbrengen": len(
            volledige_records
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
            "beantwoord_semantisch": (
                statustelling.get(
                    "beantwoord_semantisch",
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
        "inbrengen": (
            volledige_records
        ),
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

    write_json(
        OUTPUT_PATH,
        final_output,
    )

    write_json(
        OPENSTAAND_PATH,
        openstaand_output,
    )

    print()
    print("=" * 80)
    print("RESULTAAT")
    print("=" * 80)

    print(
        f"Historische records       : "
        f"{len(historische_records)}"
    )

    print(
        f"Actieve records           : "
        f"{len(actieve_records)}"
    )

    print(
        f"Inbrengen totaal          : "
        f"{len(volledige_records)}"
    )

    print(
        "Beantwoord exact          : "
        f"{statustelling.get('beantwoord_exact', 0)}"
    )

    print(
        "Beantwoord vragenmatch    : "
        f"{statustelling.get('beantwoord_vragenmatch', 0)}"
    )

    print(
        "Beantwoord semantisch     : "
        f"{statustelling.get('beantwoord_semantisch', 0)}"
    )

    print(
        "Openstaand                : "
        f"{statustelling.get('openstaand', 0)}"
    )

    print(
        f"Matchdrempel vragen       : "
        f"{matchdrempel}"
    )

    print()
    print(
        f"Volledig resultaat        : "
        f"{OUTPUT_PATH}"
    )

    print(
        f"Openstaand overzicht      : "
        f"{OPENSTAAND_PATH}"
    )


if __name__ == "__main__":
    main()
