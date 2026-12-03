import json
import os
import re
import time
from difflib import SequenceMatcher
from pathlib import Path

from groq import Groq


# ============================================================
# Configuratie
# ============================================================

INPUT_PATH = Path(
    "data/question_sets.json"
)

OUTPUT_PATH = Path(
    "data/semantic_matches.json"
)

SEMANTISCHE_STATUS = (
    "klaar_voor_semantische_matching"
)

DEFAULT_MATCHDREMPEL = 5

GROQ_MODEL = (
    "openai/gpt-oss-20b"
)

# Per inbrengvraag bewaren we lokaal hoogstens de twee beste
# kandidaat-vragen uit het verslag.
TOP_KANDIDATEN_PER_VRAAG = 2

# Kandidaten met vrijwel geen tekstuele verwantschap sturen we
# niet naar het model.
MIN_LOKALE_SCORE = 0.04

# Een kleine batch voorkomt dat Groq opnieuw tegen de TPM-limiet
# van de huidige service tier loopt.
MAX_PAREN_PER_BATCH = 6

# Lange vraagpassages kunnen veel context bevatten. We bewaren
# daarom begin én einde, omdat de concrete vraag vaak aan het
# einde staat.
MAX_TEKENS_PER_VRAAG = 1200

MAX_POGINGEN = 2

WACHTTIJD_TUSSEN_POGINGEN = 8

# Zodra genoeg unieke matches zijn gevonden, stoppen we.
STOP_BIJ_MATCHDREMPEL = True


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


def parse_json_object(
    tekst,
):
    """
    Leest een JSON-object uit modeloutput.

    Accepteert zuivere JSON en verwijdert zo nodig een
    markdown-codeblok.
    """

    if not tekst:
        raise ValueError(
            "Lege modeloutput ontvangen."
        )

    tekst = str(
        tekst
    ).strip()

    if tekst.startswith(
        "```"
    ):
        tekst = re.sub(
            r"^```(?:json)?\s*",
            "",
            tekst,
            flags=re.IGNORECASE,
        )

        tekst = re.sub(
            r"\s*```$",
            "",
            tekst,
        )

    try:
        data = json.loads(
            tekst
        )

    except json.JSONDecodeError:
        begin = tekst.find(
            "{"
        )

        einde = tekst.rfind(
            "}"
        )

        if (
            begin == -1
            or einde == -1
            or einde <= begin
        ):
            raise ValueError(
                "Modeloutput bevat geen leesbaar "
                "JSON-object."
            )

        try:
            data = json.loads(
                tekst[
                    begin:einde + 1
                ]
            )

        except json.JSONDecodeError as exc:
            raise ValueError(
                "Modeloutput bevat ongeldig JSON: "
                f"{exc.msg}"
            ) from exc

    if not isinstance(
        data,
        dict,
    ):
        raise TypeError(
            "De modeloutput moet een JSON-object zijn."
        )

    return data


# ============================================================
# Vraaghelpers
# ============================================================

def get_vraag_id(
    vraag,
):
    """
    Leest het vraag-ID uit een vraagrecord.
    """

    if not isinstance(
        vraag,
        dict,
    ):
        return None

    waarde = vraag.get(
        "vraag_id"
    )

    if not waarde:
        return None

    return str(
        waarde
    ).strip()


def get_vraagtekst(
    vraag,
):
    """
    Leest en normaliseert de zichtbare vraagtekst.
    """

    if not isinstance(
        vraag,
        dict,
    ):
        return ""

    return " ".join(
        str(
            vraag.get(
                "tekst",
                "",
            )
        ).split()
    ).strip()


def indexeer_vragen(
    vragen,
    soort,
):
    """
    Maakt een index:

        vraag_id -> vraagrecord

    en controleert dat de IDs uniek zijn.
    """

    if not isinstance(
        vragen,
        list,
    ):
        raise TypeError(
            f"{soort} moet een lijst zijn."
        )

    index = {}

    for positie, vraag in enumerate(
        vragen,
        start=1,
    ):
        vraag_id = get_vraag_id(
            vraag
        )

        if not vraag_id:
            raise ValueError(
                f"{soort} bevat een vraag zonder "
                f"vraag_id op positie {positie}."
            )

        if vraag_id in index:
            raise ValueError(
                f"Dubbel vraag-ID in {soort}: "
                f"{vraag_id}"
            )

        index[
            vraag_id
        ] = vraag

    return index


def verkort_vraagtekst(
    tekst,
):
    """
    Beperkt lange passages zonder het concrete vraagdeel aan
    het einde zomaar te verliezen.
    """

    tekst = " ".join(
        str(
            tekst
        ).split()
    ).strip()

    if len(
        tekst
    ) <= MAX_TEKENS_PER_VRAAG:
        return tekst

    beginlengte = 500

    eindlengte = (
        MAX_TEKENS_PER_VRAAG
        - beginlengte
        - 20
    )

    return (
        tekst[
            :beginlengte
        ]
        + " [...] "
        + tekst[
            -eindlengte:
        ]
    )


# ============================================================
# Tekstvergelijking voor lokale voorselectie
# ============================================================

STOPWOORDEN = {
    "aan",
    "als",
    "bij",
    "dat",
    "de",
    "deze",
    "die",
    "dit",
    "door",
    "een",
    "en",
    "er",
    "het",
    "hoe",
    "hun",
    "in",
    "is",
    "kan",
    "met",
    "naar",
    "niet",
    "of",
    "om",
    "op",
    "over",
    "te",
    "tot",
    "uit",
    "van",
    "voor",
    "wat",
    "welke",
    "worden",
    "wordt",
    "zijn",
}


def normaliseer_vergelijkingstekst(
    tekst,
):
    """
    Normaliseert tekst uitsluitend voor lokale voorselectie.
    """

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


def betekeniswoorden(
    tekst,
):
    """
    Maakt een set betekenisdragende woorden.
    """

    woorden = (
        normaliseer_vergelijkingstekst(
            tekst
        ).split()
    )

    return {
        woord
        for woord in woorden
        if (
            woord not in STOPWOORDEN
            and len(woord) >= 3
        )
    }


def lokale_score(
    tekst_a,
    tekst_b,
):
    """
    Goedkope lokale score voor voorselectie.

    Deze score beslist nooit of sprake is van een match.
    De score bepaalt alleen welke vraagparen Groq te zien
    krijgt.
    """

    woorden_a = betekeniswoorden(
        tekst_a
    )

    woorden_b = betekeniswoorden(
        tekst_b
    )

    if not woorden_a or not woorden_b:
        return 0.0

    overlap = (
        woorden_a
        & woorden_b
    )

    containment = (
        len(overlap)
        / min(
            len(woorden_a),
            len(woorden_b),
        )
    )

    jaccard = (
        len(overlap)
        / len(
            woorden_a
            | woorden_b
        )
    )

    norm_a = (
        normaliseer_vergelijkingstekst(
            tekst_a
        )
    )

    norm_b = (
        normaliseer_vergelijkingstekst(
            tekst_b
        )
    )

    sequence = SequenceMatcher(
        None,
        norm_a,
        norm_b,
    ).ratio()

    score = (
        0.50 * containment
        + 0.30 * jaccard
        + 0.20 * sequence
    )

    return round(
        score,
        4,
    )


# ============================================================
# Deterministische matches valideren
# ============================================================

def valideer_deterministische_matches(
    paar,
    inbreng_index,
    verslag_index,
):
    """
    Valideert de bestaande letterlijke matches.

    Eén vraag-ID mag per document maximaal één keer meetellen.
    """

    ruwe_matches = paar.get(
        "letterlijke_matches",
        [],
    )

    if not isinstance(
        ruwe_matches,
        list,
    ):
        raise TypeError(
            "letterlijke_matches moet een lijst zijn."
        )

    geldige_matches = []

    gebruikte_inbreng_ids = set()

    gebruikte_verslag_ids = set()

    for match in ruwe_matches:
        if not isinstance(
            match,
            dict,
        ):
            continue

        inbreng_id = match.get(
            "inbreng_vraag_id"
        )

        verslag_id = match.get(
            "verslag_vraag_id"
        )

        if inbreng_id not in inbreng_index:
            continue

        if verslag_id not in verslag_index:
            continue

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

        geldige_matches.append(
            {
                "inbreng_vraag_id": (
                    inbreng_id
                ),
                "verslag_vraag_id": (
                    verslag_id
                ),
                "score": match.get(
                    "score"
                ),
                "methode": "deterministisch",
            }
        )

    return geldige_matches


# ============================================================
# Lokale kandidaatparen maken
# ============================================================

def bouw_lokale_kandidaatparen(
    inbrengvragen,
    verslagvragen,
    gebruikte_inbreng_ids,
    gebruikte_verslag_ids,
):
    """
    Selecteert per nog ongebruikte inbrengvraag hoogstens de
    beste twee verslagvragen.

    De hoogste lokale scores komen eerst.
    """

    kandidaten = []

    for inbrengvraag in inbrengvragen:
        inbreng_id = get_vraag_id(
            inbrengvraag
        )

        if inbreng_id in gebruikte_inbreng_ids:
            continue

        inbrengtekst = get_vraagtekst(
            inbrengvraag
        )

        scores = []

        for verslagvraag in verslagvragen:
            verslag_id = get_vraag_id(
                verslagvraag
            )

            if verslag_id in gebruikte_verslag_ids:
                continue

            verslagtekst = get_vraagtekst(
                verslagvraag
            )

            score = lokale_score(
                inbrengtekst,
                verslagtekst,
            )

            if score < MIN_LOKALE_SCORE:
                continue

            scores.append(
                {
                    "inbreng_vraag_id": (
                        inbreng_id
                    ),
                    "verslag_vraag_id": (
                        verslag_id
                    ),
                    "inbrengtekst": (
                        inbrengtekst
                    ),
                    "verslagtekst": (
                        verslagtekst
                    ),
                    "lokale_score": (
                        score
                    ),
                }
            )

        scores.sort(
            key=lambda item: (
                -item[
                    "lokale_score"
                ],
                item[
                    "verslag_vraag_id"
                ],
            )
        )

        kandidaten.extend(
            scores[
                :TOP_KANDIDATEN_PER_VRAAG
            ]
        )

    # Globaal de meest kansrijke combinaties eerst.
    kandidaten.sort(
        key=lambda item: (
            -item[
                "lokale_score"
            ],
            item[
                "inbreng_vraag_id"
            ],
            item[
                "verslag_vraag_id"
            ],
        )
    )

    return kandidaten


# ============================================================
# Batches
# ============================================================

def maak_batches(
    kandidaten,
    batchgrootte,
):
    """
    Verdeelt kandidaatparen in vaste kleine batches.
    """

    return [
        kandidaten[
            index:index + batchgrootte
        ]
        for index in range(
            0,
            len(kandidaten),
            batchgrootte,
        )
    ]


# ============================================================
# Groq-prompt
# ============================================================

def bouw_prompt(
    batch,
):
    """
    Bouwt een compacte, strikt afgebakende beoordelingsprompt.
    """

    regels = [
        (
            "Je vergelijkt vragen uit twee parlementaire "
            "documenten."
        ),
        (
            "Bepaal per kandidaatpaar uitsluitend of beide "
            "passages inhoudelijk dezelfde concrete vraag of "
            "dezelfde set concrete vragen stellen."
        ),
        "",
        "Regels:",
        (
            "1. Formulering, volgorde en context mogen "
            "verschillen."
        ),
        (
            "2. Alleen hetzelfde brede onderwerp is niet "
            "voldoende."
        ),
        (
            "3. Een vraag over een andere vergadering, datum, "
            "regeling, rapportage of beleidsmaatregel is geen "
            "match."
        ),
        (
            "4. Beoordeel niet of een vraag is beantwoord."
        ),
        (
            "5. Gebruik uitsluitend de opgegeven IDs."
        ),
        (
            "6. Geef alleen paren terug die volgens jou "
            "inhoudelijk dezelfde vraag zijn."
        ),
        "",
        (
            "Geef uitsluitend geldig JSON in deze vorm:"
        ),
        (
            '{"matches":[{"inbreng_vraag_id":"I-Q001",'
            '"verslag_vraag_id":"V-Q002"}]}'
        ),
        "",
        "KANDIDAAT-PAREN:",
    ]

    for nummer, kandidaat in enumerate(
        batch,
        start=1,
    ):
        regels.extend(
            [
                "",
                f"PAAR {nummer}",
                (
                    "INBRENG-ID: "
                    f"{kandidaat['inbreng_vraag_id']}"
                ),
                (
                    "INBRENGVRAAG: "
                    + verkort_vraagtekst(
                        kandidaat[
                            "inbrengtekst"
                        ]
                    )
                ),
                (
                    "VERSLAG-ID: "
                    f"{kandidaat['verslag_vraag_id']}"
                ),
                (
                    "VERSLAGVRAAG: "
                    + verkort_vraagtekst(
                        kandidaat[
                            "verslagtekst"
                        ]
                    )
                ),
            ]
        )

    return "\n".join(
        regels
    )


# ============================================================
# Groq aanroepen
# ============================================================

def maak_groq_client():
    """
    Maakt de Groq-client.
    """

    api_key = os.environ.get(
        "GROQ_API_KEY"
    )

    if not api_key:
        raise RuntimeError(
            "Environment variable GROQ_API_KEY ontbreekt."
        )

    return Groq(
        api_key=api_key
    )


def beoordeel_batch_met_groq(
    client,
    batch,
):
    """
    Laat Groq één kleine batch kandidaatparen beoordelen.
    """

    prompt = bouw_prompt(
        batch
    )

    laatste_fout = None

    for poging in range(
        1,
        MAX_POGINGEN + 1,
    ):
        try:
            response = (
                client.chat.completions.create(
                    model=GROQ_MODEL,
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "Je bent een nauwkeurige "
                                "semantische vergelijker. "
                                "Je antwoordt uitsluitend "
                                "met geldig JSON."
                            ),
                        },
                        {
                            "role": "user",
                            "content": prompt,
                        },
                    ],
                    temperature=0,
                    response_format={
                        "type": "json_object"
                    },
                )
            )

            inhoud = (
                response.choices[
                    0
                ].message.content
            )

            data = parse_json_object(
                inhoud
            )

            return data

        except Exception as exc:
            laatste_fout = exc

            print(
                "Groq-fout, poging "
                f"{poging}/{MAX_POGINGEN}: "
                f"{type(exc).__name__}: {exc}"
            )

            if poging < MAX_POGINGEN:
                print(
                    f"{WACHTTIJD_TUSSEN_POGINGEN} "
                    "seconden wachten..."
                )

                time.sleep(
                    WACHTTIJD_TUSSEN_POGINGEN
                )

    raise RuntimeError(
        "Groq heeft geen geldige beoordeling "
        "opgeleverd."
    ) from laatste_fout


# ============================================================
# Modeloutput valideren
# ============================================================

def valideer_semantische_matches(
    modeldata,
    batch,
    inbreng_index,
    verslag_index,
    gebruikte_inbreng_ids,
    gebruikte_verslag_ids,
):
    """
    Accepteert uitsluitend paren die:

    - daadwerkelijk in de beoordeelde batch stonden;
    - bestaande vraag-ID's gebruiken;
    - nog niet eerder zijn gebruikt;
    - binnen deze modeloutput uniek zijn.
    """

    ruwe_matches = modeldata.get(
        "matches",
        [],
    )

    if not isinstance(
        ruwe_matches,
        list,
    ):
        raise TypeError(
            "Het modelveld 'matches' moet een lijst zijn."
        )

    toegestane_paren = {
        (
            kandidaat[
                "inbreng_vraag_id"
            ],
            kandidaat[
                "verslag_vraag_id"
            ],
        ): kandidaat
        for kandidaat in batch
    }

    geldige_matches = []

    lokaal_gebruikte_inbreng = set()

    lokaal_gebruikte_verslag = set()

    for match in ruwe_matches:
        if not isinstance(
            match,
            dict,
        ):
            continue

        inbreng_id = match.get(
            "inbreng_vraag_id"
        )

        verslag_id = match.get(
            "verslag_vraag_id"
        )

        sleutel = (
            inbreng_id,
            verslag_id,
        )

        if sleutel not in toegestane_paren:
            continue

        if inbreng_id not in inbreng_index:
            continue

        if verslag_id not in verslag_index:
            continue

        if inbreng_id in gebruikte_inbreng_ids:
            continue

        if verslag_id in gebruikte_verslag_ids:
            continue

        if inbreng_id in lokaal_gebruikte_inbreng:
            continue

        if verslag_id in lokaal_gebruikte_verslag:
            continue

        lokaal_gebruikte_inbreng.add(
            inbreng_id
        )

        lokaal_gebruikte_verslag.add(
            verslag_id
        )

        kandidaat = toegestane_paren[
            sleutel
        ]

        geldige_matches.append(
            {
                "inbreng_vraag_id": (
                    inbreng_id
                ),
                "verslag_vraag_id": (
                    verslag_id
                ),
                "lokale_score": kandidaat[
                    "lokale_score"
                ],
                "methode": "semantisch_groq",
            }
        )

    return geldige_matches


# ============================================================
# Eén kandidaatpaar beoordelen
# ============================================================

def beoordeel_kandidaat(
    client,
    paar,
    matchdrempel,
):
    """
    Beoordeelt één documentpaar.

    Python bepaalt de eindstatus op basis van minimaal vijf
    unieke deterministische + semantische matches.
    """

    inbrengvragen = paar.get(
        "inbrengvragen",
        [],
    )

    verslagvragen = paar.get(
        "verslagvragen",
        [],
    )

    inbreng_index = indexeer_vragen(
        inbrengvragen,
        "inbrengvragen",
    )

    verslag_index = indexeer_vragen(
        verslagvragen,
        "verslagvragen",
    )

    deterministische_matches = (
        valideer_deterministische_matches(
            paar=paar,
            inbreng_index=inbreng_index,
            verslag_index=verslag_index,
        )
    )

    gebruikte_inbreng_ids = {
        match[
            "inbreng_vraag_id"
        ]
        for match in deterministische_matches
    }

    gebruikte_verslag_ids = {
        match[
            "verslag_vraag_id"
        ]
        for match in deterministische_matches
    }

    nog_nodig = max(
        0,
        matchdrempel
        - len(
            deterministische_matches
        ),
    )

    lokale_kandidaten = (
        bouw_lokale_kandidaatparen(
            inbrengvragen=inbrengvragen,
            verslagvragen=verslagvragen,
            gebruikte_inbreng_ids=(
                gebruikte_inbreng_ids
            ),
            gebruikte_verslag_ids=(
                gebruikte_verslag_ids
            ),
        )
    )

    batches = maak_batches(
        lokale_kandidaten,
        MAX_PAREN_PER_BATCH,
    )

    semantische_matches = []

    technische_fout = None

    beoordeelde_batches = 0

    for batchnummer, batch in enumerate(
        batches,
        start=1,
    ):
        huidig_totaal = (
            len(
                deterministische_matches
            )
            + len(
                semantische_matches
            )
        )

        if (
            STOP_BIJ_MATCHDREMPEL
            and huidig_totaal
            >= matchdrempel
        ):
            break

        print(
            f"  Groq-batch "
            f"{batchnummer}/{len(batches)} "
            f"({len(batch)} kandidaatparen)..."
        )

        try:
            modeldata = (
                beoordeel_batch_met_groq(
                    client=client,
                    batch=batch,
                )
            )

        except Exception as exc:
            technische_fout = (
                f"{type(exc).__name__}: "
                f"{exc}"
            )

            print(
                "  Technische Groq-fout; "
                "beoordeling van dit documentpaar "
                "wordt gestopt."
            )

            break

        beoordeelde_batches += 1

        nieuwe_matches = (
            valideer_semantische_matches(
                modeldata=modeldata,
                batch=batch,
                inbreng_index=inbreng_index,
                verslag_index=verslag_index,
                gebruikte_inbreng_ids=(
                    gebruikte_inbreng_ids
                ),
                gebruikte_verslag_ids=(
                    gebruikte_verslag_ids
                ),
            )
        )

        for match in nieuwe_matches:
            inbreng_id = match[
                "inbreng_vraag_id"
            ]

            verslag_id = match[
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

            semantische_matches.append(
                match
            )

        print(
            f"  Nieuwe geldige matches: "
            f"{len(nieuwe_matches)}"
        )

        print(
            f"  Totaal uniek: "
            f"{len(deterministische_matches) + len(semantische_matches)}"
        )

    aantal_totaal = (
        len(
            deterministische_matches
        )
        + len(
            semantische_matches
        )
    )

    if aantal_totaal >= matchdrempel:
        status = (
            "beantwoord_semantisch"
        )

    elif technische_fout:
        status = (
            "semantische_beoordeling_mislukt"
        )

    else:
        status = (
            "geen_semantische_match"
        )

    return {
        "inbreng_document_id": (
            paar.get(
                "inbreng_document_id"
            )
        ),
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
        "inbreng_datum": (
            paar.get(
                "inbreng_datum"
            )
        ),
        "inbreng_onderwerp": (
            paar.get(
                "inbreng_onderwerp"
            )
        ),
        "verslag_datum": (
            paar.get(
                "verslag_datum"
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
        "provider": (
            "groq"
            if beoordeelde_batches
            else None
        ),
        "model": (
            GROQ_MODEL
            if beoordeelde_batches
            else None
        ),
        "matchdrempel": (
            matchdrempel
        ),
        "aantal_deterministische_matches": (
            len(
                deterministische_matches
            )
        ),
        "aantal_semantische_matches": (
            len(
                semantische_matches
            )
        ),
        "aantal_matches_totaal": (
            aantal_totaal
        ),
        "nog_nodig_bij_start": (
            nog_nodig
        ),
        "lokale_kandidaatparen": (
            len(
                lokale_kandidaten
            )
        ),
        "beoordeelde_batches": (
            beoordeelde_batches
        ),
        "deterministische_matches": (
            deterministische_matches
        ),
        "semantische_matches": (
            semantische_matches
        ),
        "status": status,
        "technische_fout": (
            technische_fout
        ),
    }


# ============================================================
# Diagnostiek
# ============================================================

def print_resultaat(
    resultaat,
):
    """
    Toont de semantische eindbeoordeling per documentpaar.
    """

    print()
    print("-" * 80)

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
        f"Deterministisch : "
        f"{resultaat.get('aantal_deterministische_matches')}"
    )

    print(
        f"Semantisch      : "
        f"{resultaat.get('aantal_semantische_matches')}"
    )

    print(
        f"Totaal          : "
        f"{resultaat.get('aantal_matches_totaal')}"
    )

    print(
        f"Lokale paren    : "
        f"{resultaat.get('lokale_kandidaatparen')}"
    )

    print(
        f"Groq-batches    : "
        f"{resultaat.get('beoordeelde_batches')}"
    )

    if resultaat.get(
        "technische_fout"
    ):
        print(
            f"Technische fout : "
            f"{resultaat.get('technische_fout')}"
        )

    matches = resultaat.get(
        "semantische_matches",
        [],
    )

    if matches:
        print(
            "Semantische matches:"
        )

        for match in matches:
            print(
                "  "
                f"{match.get('inbreng_vraag_id')} "
                "<-> "
                f"{match.get('verslag_vraag_id')} "
                f"lokale_score="
                f"{match.get('lokale_score')}"
            )


# ============================================================
# Main
# ============================================================

def main():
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

    paren = data.get(
        "paren",
        [],
    )

    if not isinstance(
        paren,
        list,
    ):
        raise TypeError(
            "Het veld 'paren' moet een lijst zijn."
        )

    matchdrempel = data.get(
        "matchdrempel",
        DEFAULT_MATCHDREMPEL,
    )

    if not isinstance(
        matchdrempel,
        int,
    ):
        raise TypeError(
            "matchdrempel moet een geheel getal zijn."
        )

    semantische_paren = [
        paar
        for paar in paren
        if (
            isinstance(
                paar,
                dict,
            )
            and paar.get(
                "status"
            )
            == SEMANTISCHE_STATUS
        )
    ]

    print("=" * 80)
    print("SEMANTISCHE VRAGENMATCHING")
    print("=" * 80)

    print(
        f"Vraagparen totaal         : "
        f"{len(paren)}"
    )

    print(
        f"Semantische kandidaten    : "
        f"{len(semantische_paren)}"
    )

    print(
        f"Matchdrempel              : "
        f"{matchdrempel}"
    )

    print(
        f"Groq-model                : "
        f"{GROQ_MODEL}"
    )

    print()

    client = maak_groq_client()

    resultaten = []

    for index, paar in enumerate(
        semantische_paren,
        start=1,
    ):
        print()
        print("=" * 80)

        print(
            f"[{index}/{len(semantische_paren)}] "
            "Documentpaar semantisch beoordelen"
        )

        resultaat = beoordeel_kandidaat(
            client=client,
            paar=paar,
            matchdrempel=matchdrempel,
        )

        resultaten.append(
            resultaat
        )

        print_resultaat(
            resultaat
        )

    output = {
        "matchdrempel": (
            matchdrempel
        ),
        "providerstrategie": (
            "groq"
        ),
        "model": (
            GROQ_MODEL
        ),
        "aantal_resultaten": len(
            resultaten
        ),
        "resultaten": resultaten,
    }

    write_json(
        OUTPUT_PATH,
        output,
    )

    statustelling = {}

    for resultaat in resultaten:
        status = resultaat.get(
            "status",
            "status_ontbreekt",
        )

        statustelling[
            status
        ] = (
            statustelling.get(
                status,
                0,
            )
            + 1
        )

    print()
    print("=" * 80)
    print("SAMENVATTING")
    print("=" * 80)

    print(
        f"Resultaten              : "
        f"{len(resultaten)}"
    )

    for status, aantal in sorted(
        statustelling.items()
    ):
        print(
            f"{status}: {aantal}"
        )

    print()

    print(
        f"Resultaten opgeslagen in "
        f"{OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
