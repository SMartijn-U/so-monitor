import json
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path


# ============================================================
# Configuratie
# ============================================================

DATA_DIR = Path("data")

INBRENGEN_PATH = DATA_DIR / "inbrengen_definitief.json"
EXACTE_MATCHES_PATH = DATA_DIR / "matches.json"
QUESTION_SETS_PATH = DATA_DIR / "question_sets.json"

OUTPUT_PATH = DATA_DIR / "final_matches.json"
OPENSTAAND_PATH = DATA_DIR / "openstaande_overleggen.json"

DEFAULT_VRAAGMATCHDREMPEL = 5

POSITIEVE_EXACTE_STATUSSEN = {
    "beantwoord_exact",
    "exact_match",
    "match_exact",
    "matched_exact",
}

POSITIEVE_VRAAGMATCHSTATUSSEN = {
    "match_deterministisch",
    "beantwoord_vragenmatch",
    "vragenmatch",
}


# ============================================================
# JSON inlezen
# ============================================================

def load_json(path):
    if not path.exists():
        raise FileNotFoundError(
            f"Vereist bestand ontbreekt: {path}"
        )

    try:
        return json.loads(
            path.read_text(encoding="utf-8")
        )
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Ongeldige JSON in {path}: "
            f"regel {exc.lineno}, "
            f"kolom {exc.colno}: {exc.msg}"
        ) from exc


def haal_lijst_uit_json(
    data,
    bronnaam,
    mogelijke_velden,
):
    """
    Ondersteunt zowel een JSON-lijst als een object waarin
    de lijst onder een bekend veld staat.
    """

    if isinstance(data, list):
        return [
            item
            for item in data
            if isinstance(item, dict)
        ]

    if isinstance(data, dict):
        for veld in mogelijke_velden:
            waarde = data.get(veld)

            if isinstance(waarde, list):
                return [
                    item
                    for item in waarde
                    if isinstance(item, dict)
                ]

    raise TypeError(
        f"{bronnaam} moet een JSON-lijst bevatten, "
        "of een object met een van de velden: "
        + ", ".join(mogelijke_velden)
    )


def haal_paren_uit_question_sets(data):
    if not isinstance(data, dict):
        raise TypeError(
            "question_sets.json moet op hoofdniveau "
            "een object bevatten."
        )

    paren = data.get("paren", [])

    if not isinstance(paren, list):
        raise TypeError(
            "Het veld 'paren' in question_sets.json "
            "moet een lijst zijn."
        )

    return [
        paar
        for paar in paren
        if isinstance(paar, dict)
    ]


# ============================================================
# Algemene helpers
# ============================================================

def normaliseer_id(waarde):
    if waarde is None:
        return None

    resultaat = str(waarde).strip().lower()

    return resultaat or None


def normaliseer_status(waarde):
    if waarde is None:
        return ""

    return str(waarde).strip().lower()


def eerste_waarde(item, veldnamen):
    for veldnaam in veldnamen:
        waarde = item.get(veldnaam)

        if waarde not in (None, ""):
            return waarde

    return None


def get_inbreng_id(item):
    """
    Ondersteunt de veldnamen die in de pipeline kunnen
    voorkomen.
    """

    waarde = eerste_waarde(
        item,
        (
            "inbreng_document_id",
            "document_id",
            "inbreng_id",
            "id",
            "Id",
        ),
    )

    if waarde is None:
        geneste_inbreng = item.get("inbreng")

        if isinstance(geneste_inbreng, dict):
            waarde = eerste_waarde(
                geneste_inbreng,
                (
                    "document_id",
                    "inbreng_document_id",
                    "id",
                    "Id",
                ),
            )

    return normaliseer_id(waarde)


def parse_datum(waarde):
    if not waarde:
        return None

    tekst = str(waarde).strip()

    try:
        return datetime.fromisoformat(
            tekst.replace("Z", "+00:00")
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


def haal_inbrengdatum(inbreng):
    waarde = eerste_waarde(
        inbreng,
        (
            "datum",
            "documentdatum",
            "document_datum",
            "inbreng_datum",
            "Datum",
        ),
    )

    return parse_datum(waarde)


def bereken_dagen_open(inbreng):
    inbrengdatum = haal_inbrengdatum(inbreng)

    if inbrengdatum is None:
        return None

    return max(
        0,
        (date.today() - inbrengdatum).days,
    )


def ouderdomscategorie(dagen_open):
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


def lijstlengte(waarde):
    if isinstance(waarde, list):
        return len(waarde)

    return 0


# ============================================================
# Inbrengen valideren
# ============================================================

def valideer_unieke_inbrengen(inbrengen):
    telling = Counter()
    ontbrekend = []

    for positie, inbreng in enumerate(
        inbrengen,
        start=1,
    ):
        inbreng_id = get_inbreng_id(inbreng)

        if inbreng_id is None:
            ontbrekend.append(positie)
            continue

        telling[inbreng_id] += 1

    if ontbrekend:
        raise ValueError(
            "Niet alle definitieve inbrengen hebben "
            "een document-ID. Ontbrekend op positie(s): "
            + ", ".join(
                str(positie)
                for positie in ontbrekend[:20]
            )
        )

    dubbele_ids = [
        inbreng_id
        for inbreng_id, aantal in telling.items()
        if aantal > 1
    ]

    if dubbele_ids:
        raise ValueError(
            "Dubbele inbreng-ID's aangetroffen: "
            + ", ".join(dubbele_ids[:10])
        )


# ============================================================
# Exacte matches
# ============================================================

def is_positieve_exacte_match(match):
    status = normaliseer_status(
        match.get("status")
    )

    if status in POSITIEVE_EXACTE_STATUSSEN:
        return True

    # Sommige structuren gebruiken een expliciete boolean.
    for veld in (
        "beantwoord_exact",
        "exact_match",
        "is_exact_match",
    ):
        waarde = match.get(veld)

        if waarde is True:
            return True

    # Als er daadwerkelijk exacte antwoorden zijn opgeslagen,
    # behandelen we dit eveneens als een positieve exacte match.
    exacte_antwoorden = match.get("exacte_antwoorden")

    if (
        isinstance(exacte_antwoorden, list)
        and len(exacte_antwoorden) > 0
    ):
        return True

    primair = match.get("primair_exact_antwoord")

    if isinstance(primair, dict) and primair:
        return True

    return False


def bouw_exact_index(matches):
    """
    Indexeert alle positieve exacte matches per inbreng-ID.
    """

    index = {}
    statustelling = Counter()
    ontbrekende_ids = 0

    for positie, match in enumerate(
        matches,
        start=1,
    ):
        status = normaliseer_status(
            match.get("status")
        ) or "status_ontbreekt"

        statustelling[status] += 1

        inbreng_id = get_inbreng_id(match)

        if inbreng_id is None:
            ontbrekende_ids += 1

            print(
                "WAARSCHUWING: exact matchrecord zonder "
                f"inbreng-ID op positie {positie}."
            )
            continue

        if not is_positieve_exacte_match(match):
            continue

        index[inbreng_id] = match

    print()
    print("DIAGNOSTIEK EXACTE MATCHES")
    print("-" * 80)
    print(f"Matchrecords gelezen        : {len(matches)}")
    print(f"Records zonder inbreng-ID   : {ontbrekende_ids}")
    print(f"Unieke positieve inbrengen  : {len(index)}")
    print("Statusverdeling:")

    for status, aantal in sorted(
        statustelling.items()
    ):
        print(f"  {status}: {aantal}")

    return index


def haal_primair_exact_antwoord(match):
    primair = match.get("primair_exact_antwoord")

    if isinstance(primair, dict):
        return primair

    antwoorden = match.get(
        "exacte_antwoorden",
        [],
    )

    if (
        isinstance(antwoorden, list)
        and antwoorden
        and isinstance(antwoorden[0], dict)
    ):
        return antwoorden[0]

    # Ondersteun ook een matchrecord waarin de verslagvelden
    # direct op hoofdniveau staan.
    return match


def maak_exact_matchinformatie(match):
    primair = haal_primair_exact_antwoord(match)

    exacte_antwoorden = match.get(
        "exacte_antwoorden",
        [],
    )

    if not isinstance(exacte_antwoorden, list):
        exacte_antwoorden = []

    return {
        "methode": "exact",
        "verslag_document_id": eerste_waarde(
            primair,
            (
                "verslag_document_id",
                "document_id",
            ),
        ),
        "verslag_documentnummer": eerste_waarde(
            primair,
            (
                "verslag_documentnummer",
                "documentnummer",
            ),
        ),
        "verslag_datum": eerste_waarde(
            primair,
            (
                "verslag_datum",
                "datum",
            ),
        ),
        "verslag_titel": eerste_waarde(
            primair,
            (
                "verslag_titel",
                "titel",
            ),
        ),
        "verslag_onderwerp": eerste_waarde(
            primair,
            (
                "verslag_onderwerp",
                "onderwerp",
            ),
        ),
        "matchende_zaak_ids": primair.get(
            "matchende_zaak_ids",
            [],
        ),
        "matchende_zaaknummers": primair.get(
            "matchende_zaaknummers",
            [],
        ),
        "matchende_kamerstuknummers": primair.get(
            "matchende_kamerstuknummers",
            [],
        ),
        "aantal_exacte_antwoorden": match.get(
            "aantal_exacte_antwoorden",
            len(exacte_antwoorden),
        ),
    }


# ============================================================
# Deterministische vragenmatches
# ============================================================

def haal_opgeslagen_vraagmatches(paar):
    """
    Ondersteunt meerdere mogelijke veldnamen.

    De opgeslagen matches zijn bewijs. De positieve status van
    build_question_sets.py is leidend voor de eindbeslissing.
    """

    for veldnaam in (
        "letterlijke_matches",
        "vraagmatches",
        "matches",
        "overeenkomsten",
        "matched_questions",
    ):
        waarde = paar.get(veldnaam)

        if isinstance(waarde, list):
            return waarde

    return []


def tel_unieke_vraagmatches(matches):
    """
    Telt unieke koppelingen als de matchrecords vraag-ID's
    bevatten. Als alleen een vooraf berekend aantal bestaat,
    wordt dat elders gebruikt.
    """

    geldige_matches = []
    gebruikte_inbrengvragen = set()
    gebruikte_verslagvragen = set()

    for match in matches:
        if not isinstance(match, dict):
            continue

        inbreng_vraag_id = eerste_waarde(
            match,
            (
                "inbreng_vraag_id",
                "inbrengvraag_id",
                "vraag_id_inbreng",
            ),
        )

        verslag_vraag_id = eerste_waarde(
            match,
            (
                "verslag_vraag_id",
                "verslagvraag_id",
                "vraag_id_verslag",
            ),
        )

        if not inbreng_vraag_id:
            continue

        if not verslag_vraag_id:
            continue

        if inbreng_vraag_id in gebruikte_inbrengvragen:
            continue

        if verslag_vraag_id in gebruikte_verslagvragen:
            continue

        gebruikte_inbrengvragen.add(inbreng_vraag_id)
        gebruikte_verslagvragen.add(verslag_vraag_id)

        geldige_matches.append(
            {
                "inbreng_vraag_id": inbreng_vraag_id,
                "verslag_vraag_id": verslag_vraag_id,
                "score": match.get("score"),
            }
        )

    return geldige_matches


def haal_aantal_vraagmatches(
    paar,
    geldige_matches,
):
    """
    Gebruikt bij voorkeur het expliciet opgeslagen aantal.
    Zo hoeft finalize_matches.py de eerdere matchbeslissing
    niet opnieuw en mogelijk anders te berekenen.
    """

    for veldnaam in (
        "aantal_letterlijke_matches",
        "aantal_vraagmatches",
        "matchaantal",
        "aantal_matches",
    ):
        waarde = paar.get(veldnaam)

        if isinstance(waarde, int):
            return waarde

        if (
            isinstance(waarde, str)
            and waarde.strip().isdigit()
        ):
            return int(waarde.strip())

    if geldige_matches:
        return len(geldige_matches)

    return None


def is_positieve_vragenmatch(paar):
    """
    De door build_question_sets.py vastgestelde status is
    leidend. finalize_matches.py beoordeelt het paar niet
    opnieuw.
    """

    status = normaliseer_status(
        paar.get("status")
    )

    return status in POSITIEVE_VRAAGMATCHSTATUSSEN


def bouw_vragenmatch_index(
    question_sets,
    matchdrempel,
):
    """
    Indexeert ieder paar dat door build_question_sets.py als
    deterministische match is aangemerkt.

    Wanneer meerdere positieve verslagen bij dezelfde inbreng
    worden gevonden, kiest het script het paar met:
    1. het hoogste opgeslagen aantal vraagmatches;
    2. daarna de hoogste kandidaatscore.
    """

    index = {}
    statustelling = Counter()
    ontbrekende_ids = 0
    positieve_paren = 0

    for positie, paar in enumerate(
        question_sets,
        start=1,
    ):
        status = normaliseer_status(
            paar.get("status")
        ) or "status_ontbreekt"

        statustelling[status] += 1

        inbreng_id = get_inbreng_id(paar)

        if inbreng_id is None:
            ontbrekende_ids += 1

            print(
                "WAARSCHUWING: vragenpaar zonder "
                f"inbreng-ID op positie {positie}."
            )
            continue

        if not is_positieve_vragenmatch(paar):
            continue

        positieve_paren += 1

        opgeslagen_matches = (
            haal_opgeslagen_vraagmatches(paar)
        )

        geldige_matches = tel_unieke_vraagmatches(
            opgeslagen_matches
        )

        aantal_vraagmatches = haal_aantal_vraagmatches(
            paar=paar,
            geldige_matches=geldige_matches,
        )

        kandidaat = {
            "paar": paar,
            "geldige_matches": geldige_matches,
            "aantal_vraagmatches": aantal_vraagmatches,
            "matchdrempel": matchdrempel,
        }

        bestaand = index.get(inbreng_id)

        if bestaand is None:
            index[inbreng_id] = kandidaat
            continue

        bestaand_aantal = (
            bestaand.get("aantal_vraagmatches")
            if isinstance(
                bestaand.get("aantal_vraagmatches"),
                int,
            )
            else -1
        )

        nieuw_aantal = (
            aantal_vraagmatches
            if isinstance(aantal_vraagmatches, int)
            else -1
        )

        bestaand_score = (
            bestaand["paar"].get("kandidaatscore")
            or 0
        )

        nieuwe_score = (
            paar.get("kandidaatscore")
            or 0
        )

        if (
            nieuw_aantal,
            nieuwe_score,
        ) > (
            bestaand_aantal,
            bestaand_score,
        ):
            index[inbreng_id] = kandidaat

    print()
    print("DIAGNOSTIEK VRAGENMATCHES")
    print("-" * 80)
    print(f"Vraagparen gelezen          : {len(question_sets)}")
    print(f"Paren zonder inbreng-ID     : {ontbrekende_ids}")
    print(f"Positieve vraagparen        : {positieve_paren}")
    print(f"Unieke positieve inbrengen  : {len(index)}")
    print(f"Matchdrempel                : {matchdrempel}")
    print("Statusverdeling:")

    for status, aantal in sorted(
        statustelling.items()
    ):
        print(f"  {status}: {aantal}")

    return index


def maak_vragenmatchinformatie(
    vragenmatch,
    matchdrempel,
):
    paar = vragenmatch["paar"]
    geldige_matches = vragenmatch[
        "geldige_matches"
    ]
    aantal_vraagmatches = vragenmatch.get(
        "aantal_vraagmatches"
    )

    return {
        "methode": "vragenmatch",
        "bronstatus": paar.get("status"),
        "verslag_document_id": paar.get(
            "verslag_document_id"
        ),
        "verslag_documentnummer": paar.get(
            "verslag_documentnummer"
        ),
        "verslag_datum": paar.get(
            "verslag_datum"
        ),
        "verslag_titel": eerste_waarde(
            paar,
            (
                "verslag_titel",
                "verslag_onderwerp",
            ),
        ),
        "verslag_onderwerp": paar.get(
            "verslag_onderwerp"
        ),
        "kandidaatscore": paar.get(
            "kandidaatscore"
        ),
        "matchdrempel": matchdrempel,
        "aantal_vraagmatches": aantal_vraagmatches,
        "aantal_inbrengvragen": paar.get(
            "aantal_inbrengvragen",
            lijstlengte(
                paar.get("inbrengvragen")
            ),
        ),
        "aantal_verslagvragen": paar.get(
            "aantal_verslagvragen",
            lijstlengte(
                paar.get("verslagvragen")
            ),
        ),
        "vraagmatches": geldige_matches,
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
    resultaat = dict(inbreng)

    if exacte_match is not None:
        status = "beantwoord_exact"
        matchmethode = "exact"
        matchinformatie = maak_exact_matchinformatie(
            exacte_match
        )

    elif vragenmatch is not None:
        status = "beantwoord_vragenmatch"
        matchmethode = "vragenmatch"
        matchinformatie = maak_vragenmatchinformatie(
            vragenmatch=vragenmatch,
            matchdrempel=matchdrempel,
        )

    else:
        status = "openstaand"
        matchmethode = None
        matchinformatie = None

    if status == "openstaand":
        dagen_open = bereken_dagen_open(inbreng)
        ouderdom = ouderdomscategorie(dagen_open)
    else:
        dagen_open = None
        ouderdom = None

    resultaat["definitieve_status"] = status
    resultaat["matchmethode"] = matchmethode
    resultaat["match"] = matchinformatie
    resultaat["dagen_open"] = dagen_open
    resultaat["ouderdomscategorie"] = ouderdom

    return resultaat


# ============================================================
# Diagnostiek
# ============================================================

def print_record_diagnostiek(record):
    print()
    print("=" * 80)
    print(
        f"Inbreng-ID : {get_inbreng_id(record)}"
    )
    print(
        f"Datum      : "
        f"{eerste_waarde(record, ('datum', 'documentdatum', 'inbreng_datum'))}"
    )
    print(
        f"Onderwerp  : "
        f"{eerste_waarde(record, ('onderwerp', 'titel'))}"
    )
    print(
        f"Status     : "
        f"{record.get('definitieve_status')}"
    )
    print(
        f"Methode    : "
        f"{record.get('matchmethode')}"
    )

    matchinformatie = record.get("match")

    if isinstance(matchinformatie, dict):
        print(
            "Verslag    : "
            f"{matchinformatie.get('verslag_documentnummer')}"
        )
        print(
            "Verslagdatum: "
            f"{matchinformatie.get('verslag_datum')}"
        )

        if (
            record.get("definitieve_status")
            == "beantwoord_exact"
        ):
            zaaknummers = matchinformatie.get(
                "matchende_zaaknummers",
                [],
            )

            print(
                "Zaaknummers: "
                + (
                    ", ".join(
                        str(item)
                        for item in zaaknummers
                    )
                    or "NIETS"
                )
            )

        if (
            record.get("definitieve_status")
            == "beantwoord_vragenmatch"
        ):
            print(
                "Vraagmatches: "
                f"{matchinformatie.get('aantal_vraagmatches')}"
            )
            print(
                "Bronstatus  : "
                f"{matchinformatie.get('bronstatus')}"
            )
            print(
                "Matchdrempel: "
                f"{matchinformatie.get('matchdrempel')}"
            )

    if (
        record.get("definitieve_status")
        == "openstaand"
    ):
        print(
            f"Dagen open : {record.get('dagen_open')}"
        )
        print(
            "Categorie  : "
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
    print("DEFINITIEVE MATCHES SAMENSTELLEN")
    print("=" * 80)
    print(f"Inbrengenbestand : {INBRENGEN_PATH}")
    print(f"Exacte matches   : {EXACTE_MATCHES_PATH}")
    print(f"Vragenmatches    : {QUESTION_SETS_PATH}")
    print()

    inbrengen_data = load_json(
        INBRENGEN_PATH
    )
    exacte_matches_data = load_json(
        EXACTE_MATCHES_PATH
    )
    question_sets_data = load_json(
        QUESTION_SETS_PATH
    )

    inbrengen = haal_lijst_uit_json(
        data=inbrengen_data,
        bronnaam=str(INBRENGEN_PATH),
        mogelijke_velden=(
            "inbrengen",
            "results",
            "items",
            "data",
        ),
    )

    exacte_matches = haal_lijst_uit_json(
        data=exacte_matches_data,
        bronnaam=str(EXACTE_MATCHES_PATH),
        mogelijke_velden=(
            "matches",
            "inbrengen",
            "results",
            "items",
            "data",
        ),
    )

    question_sets = haal_paren_uit_question_sets(
        question_sets_data
    )

    matchdrempel = question_sets_data.get(
        "matchdrempel",
        DEFAULT_VRAAGMATCHDREMPEL,
    )

    if not isinstance(matchdrempel, int):
        raise TypeError(
            "matchdrempel in question_sets.json "
            "moet een geheel getal zijn."
        )

    if matchdrempel < 1:
        raise ValueError(
            "matchdrempel moet minimaal 1 zijn."
        )

    valideer_unieke_inbrengen(inbrengen)

    inbreng_ids = {
        get_inbreng_id(inbreng)
        for inbreng in inbrengen
    }

    exact_index = bouw_exact_index(
        exacte_matches
    )

    vragenmatch_index = bouw_vragenmatch_index(
        question_sets=question_sets,
        matchdrempel=matchdrempel,
    )

    onbekende_exact_ids = sorted(
        set(exact_index) - inbreng_ids
    )
    onbekende_vragen_ids = sorted(
        set(vragenmatch_index) - inbreng_ids
    )

    print()
    print("KOPPELCONTROLE")
    print("-" * 80)
    print(f"Inbrengen met unieke ID     : {len(inbreng_ids)}")
    print(
        "Exacte match-ID's gekoppeld : "
        f"{len(set(exact_index) & inbreng_ids)}"
    )
    print(
        "Vraagmatch-ID's gekoppeld    : "
        f"{len(set(vragenmatch_index) & inbreng_ids)}"
    )
    print(
        "Exacte ID's niet in inbrengen: "
        f"{len(onbekende_exact_ids)}"
    )
    print(
        "Vraag-ID's niet in inbrengen : "
        f"{len(onbekende_vragen_ids)}"
    )

    if onbekende_exact_ids:
        print(
            "Voorbeelden onbekende exacte ID's: "
            + ", ".join(onbekende_exact_ids[:5])
        )

    if onbekende_vragen_ids:
        print(
            "Voorbeelden onbekende vraag-ID's: "
            + ", ".join(onbekende_vragen_ids[:5])
        )

    final_records = []

    for inbreng in inbrengen:
        inbreng_id = get_inbreng_id(inbreng)

        record = maak_definitief_record(
            inbreng=inbreng,
            exacte_match=exact_index.get(
                inbreng_id
            ),
            vragenmatch=vragenmatch_index.get(
                inbreng_id
            ),
            matchdrempel=matchdrempel,
        )

        final_records.append(record)
        print_record_diagnostiek(record)

    openstaande_records = [
        record
        for record in final_records
        if (
            record.get("definitieve_status")
            == "openstaand"
        )
    ]

    openstaande_records.sort(
        key=lambda item: (
            item.get("dagen_open") is None,
            -(item.get("dagen_open") or 0),
            str(get_inbreng_id(item) or ""),
        )
    )

    gegenereerd_op = datetime.now(
        timezone.utc
    ).isoformat()

    statustelling = Counter(
        record["definitieve_status"]
        for record in final_records
    )

    ouderdomstelling = Counter(
        record.get("ouderdomscategorie")
        for record in openstaande_records
    )

    ouderdomstelling.pop(None, None)

    final_output = {
        "gegenereerd_op": gegenereerd_op,
        "matchdrempel_vragen": matchdrempel,
        "aantal_inbrengen": len(final_records),
        "samenvatting": {
            "beantwoord_exact": statustelling.get(
                "beantwoord_exact",
                0,
            ),
            "beantwoord_vragenmatch": statustelling.get(
                "beantwoord_vragenmatch",
                0,
            ),
            "openstaand": statustelling.get(
                "openstaand",
                0,
            ),
        },
        "openstaand_per_ouderdom": dict(
            sorted(ouderdomstelling.items())
        ),
        "inbrengen": final_records,
    }

    openstaand_output = {
        "gegenereerd_op": gegenereerd_op,
        "aantal_openstaand": len(
            openstaande_records
        ),
        "openstaand_per_ouderdom": dict(
            sorted(ouderdomstelling.items())
        ),
        "inbrengen": openstaande_records,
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
        f"Volledig resultaat       : {OUTPUT_PATH}"
    )
    print(
        f"Openstaand overzicht     : {OPENSTAAND_PATH}"
    )


if __name__ == "__main__":
    main()
