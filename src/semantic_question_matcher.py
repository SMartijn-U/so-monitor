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

# Per inbrengvraag bewaren we lokaal hoogstens twee mogelijke
# verslagvragen.
TOP_KANDIDATEN_PER_VRAAG = 2

# Maximaal aantal lokale kandidaatparen dat per documentpaar
# daadwerkelijk naar Groq kan gaan.
MAX_LOKALE_KANDIDATEN = 24

# Groq beoordeelt zes paren per call.
MAX_PAREN_PER_BATCH = 3

# Daarmee komen we per documentpaar nooit boven vier calls.
MAX_BATCHES_PER_DOCUMENTPAAR = 8

# Kandidaten met vrijwel geen tekstuele verwantschap worden
# niet aan Groq voorgelegd.
MIN_LOKALE_SCORE = 0.04

# Lange passages worden begrensd. Begin en eind blijven
# behouden, omdat de concrete vraag vaak achteraan staat.
MAX_TEKENS_PER_VRAAG = 1000

# Harde API-begrenzing.
GROQ_TIMEOUT_SECONDEN = 45

MAX_POGINGEN_PER_BATCH = 2

WACHTTIJD_TUSSEN_POGINGEN = 5

WACHTTIJD_TUSSEN_CALLS = 15


# ============================================================
# Logging
# ============================================================

def log(
    tekst="",
):
    """
    Print onmiddellijk naar GitHub Actions.

    flush=True voorkomt dat uitvoer minutenlang in een
    Python-buffer blijft staan.
    """

    print(
        tekst,
        flush=True,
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


def parse_json_object(
    tekst,
):
    """
    Leest een JSON-object uit de Groq-output.

    Zowel zuivere JSON als een JSON-codeblok wordt
    geaccepteerd.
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
                "Groq-output bevat geen leesbaar "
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
                "Groq-output bevat ongeldig JSON: "
                f"{exc.msg}"
            ) from exc

    if not isinstance(
        data,
        dict,
    ):
        raise TypeError(
            "De Groq-output moet een JSON-object zijn."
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
    Leest de zichtbare vraagtekst.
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
    Begrensst lange passages, met behoud van begin en einde.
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

    beginlengte = 420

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
# Lokale tekstvergelijking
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
    Normaliseert tekst voor lokale voorselectie.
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
    Goedkope voorselectiescore.

    Deze score bepaalt nooit de match. De score bepaalt
    uitsluitend welke paren Groq te zien krijgt.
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

    return round(
        (
            0.50 * containment
            + 0.30 * jaccard
            + 0.20 * sequence
        ),
        4,
    )


# ============================================================
# Deterministische matches
# ============================================================

def valideer_deterministische_matches(
    paar,
    inbreng_index,
    verslag_index,
):
    """
    Valideert de bestaande letterlijke matches.

    Eén inbrengvraag en één verslagvraag mogen ieder maximaal
    één keer meetellen.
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
# Lokale kandidaatselectie
# ============================================================

def bouw_lokale_kandidaatparen(
    inbrengvragen,
    verslagvragen,
    gebruikte_inbreng_ids,
    gebruikte_verslag_ids,
):
    """
    Selecteert hoogstens twee verslagvragen per inbrengvraag.

    Daarna worden globaal alleen de 24 meest kansrijke paren
    behouden.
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

    # Essentiële harde begrenzing.
    return kandidaten[
        :MAX_LOKALE_KANDIDATEN
    ]


def maak_batches(
    kandidaten,
):
    """
    Maakt maximaal vier batches van maximaal zes paren.
    """

    batches = [
        kandidaten[
            index:index + MAX_PAREN_PER_BATCH
        ]
        for index in range(
            0,
            len(kandidaten),
            MAX_PAREN_PER_BATCH,
        )
    ]

    return batches[
        :MAX_BATCHES_PER_DOCUMENTPAAR
    ]


# ============================================================
# Prompt
# ============================================================

def bouw_prompt(
    batch,
):
    """
    Bouwt een compacte Groq-prompt.
    """

    regels = [
        (
            "Je vergelijkt vragen uit twee parlementaire "
            "documenten."
        ),
        (
            "Bepaal per kandidaatpaar of beide passages "
            "inhoudelijk dezelfde concrete vraag of dezelfde "
            "set concrete vragen stellen."
        ),
        "",
        "Strikte regels:",
        (
            "1. Andere formulering, volgorde en context zijn "
            "toegestaan."
        ),
        (
            "2. Alleen hetzelfde brede beleidsonderwerp is "
            "niet voldoende."
        ),
        (
            "3. Een andere vergadering, datum, regeling, "
            "rapportage of beleidsmaatregel betekent normaal "
            "geen match."
        ),
        (
            "4. Beoordeel niet of de vraag is beantwoord."
        ),
        (
            "5. Gebruik uitsluitend de opgegeven IDs."
        ),
        (
            "6. Geef uitsluitend werkelijk overeenkomstige "
            "paren terug."
        ),
        "",
        "Geef uitsluitend geldig JSON in deze vorm:",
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
# Groq
# ============================================================

def maak_groq_client():
    """
    Maakt een Groq-client met een harde requesttimeout.
    """

    api_key = os.environ.get(
        "GROQ_API_KEY"
    )

    if not api_key:
        raise RuntimeError(
            "Environment variable GROQ_API_KEY ontbreekt."
        )

    return Groq(
        api_key=api_key,
        timeout=GROQ_TIMEOUT_SECONDEN,
        max_retries=0,
    )

def bepaal_retry_wachttijd(
    exc,
):
    """
    Haalt bij een Groq 429-fout de geadviseerde wachttijd
    uit de foutmelding.

    We voegen twee seconden veiligheidsmarge toe.
    """

    tekst = str(
        exc
    )

    match = re.search(
        r"Please try again in "
        r"([0-9]+(?:\.[0-9]+)?)s",
        tekst,
        flags=re.IGNORECASE,
    )

    if match:
        try:
            seconden = float(
                match.group(1)
            )

            return max(
                2,
                int(
                    seconden
                    + 2
                ),
            )

        except ValueError:
            pass

    return 15


def beoordeel_batch_met_groq(
    client,
    batch,
    documentnummer,
    batchnummer,
    totaal_batches,
):
    """
    Laat Groq één begrensde batch beoordelen.
    """

    prompt = bouw_prompt(
        batch
    )

    laatste_fout = None

    for poging in range(
        1,
        MAX_POGINGEN_PER_BATCH + 1,
    ):
        log(
            "  API-call starten: "
            f"document={documentnummer}, "
            f"batch={batchnummer}/{totaal_batches}, "
            f"poging={poging}/"
            f"{MAX_POGINGEN_PER_BATCH}, "
            f"paren={len(batch)}"
        )

        starttijd = time.monotonic()

        try:
            response = (
                client.chat.completions.create(
                    model=GROQ_MODEL,
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "Je bent een strikte "
                                "semantische vergelijker. "
                                "Antwoord uitsluitend met "
                                "geldig JSON."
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

            duur = (
                time.monotonic()
                - starttijd
            )

            log(
                f"  API-call gereed in "
                f"{duur:.1f} seconden."
            )

            inhoud = (
                response.choices[
                    0
                ].message.content
            )

            return parse_json_object(
                inhoud
            )

        except Exception as exc:
            duur = (
                time.monotonic()
                - starttijd
            )

            laatste_fout = exc

            log(
                "  Groq-fout na "
                f"{duur:.1f} seconden: "
                f"{type(exc).__name__}: {exc}"
            )

            if (
                poging
                < MAX_POGINGEN_PER_BATCH
            ):
                wachttijd = (
                    bepaal_retry_wachttijd(
                        exc
                    )
                )

                log(
                    f"  {wachttijd}s wachten "
                    "voor nieuwe poging."
                )

                time.sleep(
                    wachttijd
                )

    raise RuntimeError(
        "Groq heeft voor deze batch geen geldige "
        "beoordeling opgeleverd."
    ) from laatste_fout


# ============================================================
# Groq-output valideren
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
    Accepteert alleen paren die werkelijk in de beoordeelde
    batch aanwezig waren.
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
# Eén documentpaar beoordelen
# ============================================================

def beoordeel_kandidaat(
    client,
    paar,
    matchdrempel,
):
    """
    Beoordeelt één documentpaar met maximaal vier Groq-calls.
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
        lokale_kandidaten
    )

    semantische_matches = []

    technische_fout = None

    beoordeelde_batches = 0

    documentnummer = (
        paar.get(
            "verslag_documentnummer"
        )
        or paar.get(
            "verslag_document_id"
        )
        or "onbekend"
    )

    log(
        f"  Deterministische matches : "
        f"{len(deterministische_matches)}"
    )

    log(
        f"  Lokale kandidaten        : "
        f"{len(lokale_kandidaten)}"
    )

    log(
        f"  Groq-batches maximaal    : "
        f"{len(batches)}"
    )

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

        if huidig_totaal >= matchdrempel:
            log(
                "  Matchdrempel bereikt; "
                "resterende batches worden overgeslagen."
            )

            break

        try:
            modeldata = (
                beoordeel_batch_met_groq(
                    client=client,
                    batch=batch,
                    documentnummer=(
                        documentnummer
                    ),
                    batchnummer=(
                        batchnummer
                    ),
                    totaal_batches=len(
                        batches
                    ),
                )
            )

            beoordeelde_batches += 1

            nieuwe_matches = (
                valideer_semantische_matches(
                    modeldata=modeldata,
                    batch=batch,
                    inbreng_index=(
                        inbreng_index
                    ),
                    verslag_index=(
                        verslag_index
                    ),
                    gebruikte_inbreng_ids=(
                        gebruikte_inbreng_ids
                    ),
                    gebruikte_verslag_ids=(
                        gebruikte_verslag_ids
                    ),
                )
            )

        except Exception as exc:
            technische_fout = (
                f"{type(exc).__name__}: "
                f"{exc}"
            )

            log(
                "  Technische beoordeling mislukt; "
                "volgende documentpaar wordt verwerkt."
            )

            break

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

        log(
            f"  Nieuwe geldige matches   : "
            f"{len(nieuwe_matches)}"
        )

        log(
            f"  Uniek totaal             : "
            f"{len(deterministische_matches) + len(semantische_matches)}"
        )

        huidig_totaal = (
            len(deterministische_matches)
            + len(semantische_matches)
        )

        if (
            huidig_totaal < matchdrempel
            and batchnummer < len(batches)
        ):
            log(
                f"  {WACHTTIJD_TUSSEN_CALLS}s wachten "
                "voor TPM-ruimte..."
            )

            time.sleep(
                WACHTTIJD_TUSSEN_CALLS
            )

    totaal_matches = (
        len(
            deterministische_matches
        )
        + len(
            semantische_matches
        )
    )

    if totaal_matches >= matchdrempel:
        status = "beantwoord_semantisch"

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
            totaal_matches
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
# Resultaatdiagnostiek
# ============================================================

def print_resultaat(
    resultaat,
):
    """
    Toont de beoordeling van één documentpaar.
    """

    log()
    log("-" * 80)

    log(
        f"Inbreng : "
        f"{resultaat.get('inbreng_onderwerp')}"
    )

    log(
        f"Verslag : "
        f"{resultaat.get('verslag_onderwerp')}"
    )

    log(
        f"Status  : "
        f"{resultaat.get('status')}"
    )

    log(
        f"Deterministisch : "
        f"{resultaat.get('aantal_deterministische_matches')}"
    )

    log(
        f"Semantisch      : "
        f"{resultaat.get('aantal_semantische_matches')}"
    )

    log(
        f"Totaal          : "
        f"{resultaat.get('aantal_matches_totaal')}"
    )

    log(
        f"Matchdrempel    : "
        f"{resultaat.get('matchdrempel')}"
    )

    log(
        f"Lokale paren    : "
        f"{resultaat.get('lokale_kandidaatparen')}"
    )

    log(
        f"Groq-batches    : "
        f"{resultaat.get('beoordeelde_batches')}"
    )

    if resultaat.get(
        "technische_fout"
    ):
        log(
            f"Technische fout : "
            f"{resultaat.get('technische_fout')}"
        )

    matches = resultaat.get(
        "semantische_matches",
        [],
    )

    if matches:
        log(
            "Semantische matches:"
        )

        for match in matches:
            log(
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

    log("=" * 80)
    log("SEMANTISCHE VRAGENMATCHING")
    log("=" * 80)

    log(
        f"Vraagparen totaal      : "
        f"{len(paren)}"
    )

    log(
        f"Semantische kandidaten : "
        f"{len(semantische_paren)}"
    )

    log(
        f"Matchdrempel           : "
        f"{matchdrempel}"
    )

    log(
        f"Groq-model             : "
        f"{GROQ_MODEL}"
    )

    log(
        f"Max. kandidaten/paar   : "
        f"{MAX_LOKALE_KANDIDATEN}"
    )

    log(
        f"Max. batches/paar      : "
        f"{MAX_BATCHES_PER_DOCUMENTPAAR}"
    )

    log(
        f"Timeout per API-call   : "
        f"{GROQ_TIMEOUT_SECONDEN}s"
    )

    client = maak_groq_client()

    resultaten = []

    for index, paar in enumerate(
        semantische_paren,
        start=1,
    ):
        log()
        log("=" * 80)

        log(
            f"[{index}/{len(semantische_paren)}] "
            "Documentpaar semantisch beoordelen"
        )

        log(
            f"Inbreng: "
            f"{paar.get('inbreng_onderwerp')}"
        )

        log(
            f"Verslag: "
            f"{paar.get('verslag_onderwerp')}"
        )

        effectieve_matchdrempel = paar.get(
            "effectieve_matchdrempel",
            matchdrempel,
        )

        if not isinstance(
            effectieve_matchdrempel,
            int,
        ):
            raise TypeError(
                "effectieve_matchdrempel moet voor een "
                "semantisch kandidaatpaar een geheel getal zijn."
            )

        if effectieve_matchdrempel < 1:
            raise ValueError(
                "effectieve_matchdrempel moet voor een "
                "semantisch kandidaatpaar minimaal 1 zijn."
            )

        if effectieve_matchdrempel > matchdrempel:
            raise ValueError(
                "effectieve_matchdrempel mag niet hoger zijn "
                "dan de algemene matchdrempel."
            )

        log(
            f"Effectieve matchdrempel: "
            f"{effectieve_matchdrempel}"
        )

        try:
            resultaat = beoordeel_kandidaat(
                client=client,
                paar=paar,
                matchdrempel=(
                    effectieve_matchdrempel
                ),
            )

        except Exception as exc:
            # Eén onverwachte fout mag de overige kandidaten
            # niet blokkeren.
            log(
                "Onverwachte fout bij documentpaar: "
                f"{type(exc).__name__}: {exc}"
            )

            resultaat = {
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
                "provider": None,
                "model": None,
                "matchdrempel": (
                    effectieve_matchdrempel
                ),
                "aantal_deterministische_matches": 0,
                "aantal_semantische_matches": 0,
                "aantal_matches_totaal": 0,
                "lokale_kandidaatparen": 0,
                "beoordeelde_batches": 0,
                "deterministische_matches": [],
                "semantische_matches": [],
                "status": (
                    "semantische_beoordeling_mislukt"
                ),
                "technische_fout": (
                    f"{type(exc).__name__}: {exc}"
                ),
            }

        resultaten.append(
            resultaat
        )

        # Schrijf tussenresultaten na ieder documentpaar.
        # Bij een afgebroken workflow blijven de afgeronde
        # beoordelingen daardoor beschikbaar in het artifact.
        tussentijdse_output = {
            "matchdrempel": (
                matchdrempel
            ),
            "providerstrategie": "groq",
            "model": GROQ_MODEL,
            "aantal_resultaten": len(
                resultaten
            ),
            "resultaten": resultaten,
        }

        write_json(
            OUTPUT_PATH,
            tussentijdse_output,
        )

        print_resultaat(
            resultaat
        )

        if index < len(
            semantische_paren
        ):
            log(
                f"{WACHTTIJD_TUSSEN_CALLS}s wachten "
                "voor volgend documentpaar..."
            )

            time.sleep(
                WACHTTIJD_TUSSEN_CALLS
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

    output = {
        "matchdrempel": (
            matchdrempel
        ),
        "providerstrategie": "groq",
        "model": GROQ_MODEL,
        "aantal_resultaten": len(
            resultaten
        ),
        "samenvatting": (
            statustelling
        ),
        "resultaten": resultaten,
    }

    write_json(
        OUTPUT_PATH,
        output,
    )

    log()
    log("=" * 80)
    log("SAMENVATTING")
    log("=" * 80)

    log(
        f"Resultaten: "
        f"{len(resultaten)}"
    )

    for status, aantal in sorted(
        statustelling.items()
    ):
        log(
            f"{status}: {aantal}"
        )

    log()

    log(
        f"Resultaten opgeslagen in "
        f"{OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
