import json
import os
import random
import time
from pathlib import Path
from typing import Literal

from google import genai
from google.genai import types
from groq import Groq
from pydantic import BaseModel, ConfigDict, Field


# ============================================================
# Configuratie
# ============================================================

INPUT_PATH = Path(
    "data/ai_documents.json"
)

OUTPUT_PATH = Path(
    "data/ai_matches.json"
)

# Groq is primair.
#
# GPT-OSS 20B eerst vanwege de lagere belasting.
# 120B is fallback binnen Groq.
GROQ_MODELLEN = [
    "openai/gpt-oss-20b",
    "openai/gpt-oss-120b",
]

# Gemini wordt alleen gebruikt wanneer alle Groq-modellen
# geen geldige beoordeling opleveren.
GEMINI_MODELLEN = [
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
]

MAX_POGINGEN_PER_MODEL = 2

WACHTTIJD_MIN = 10.0
WACHTTIJD_MAX = 20.0

MAX_OUTPUT_TOKENS = 3000


# ============================================================
# Gestructureerde output
# ============================================================

class Bewijsfragment(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )

    pagina: int | None

    fragment: str = Field(
        min_length=1,
    )


class BeoordelingSO(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )

    zelfde_schriftelijk_overleg: bool

    beantwoord: bool

    zekerheid: Literal[
        "hoog",
        "middel",
        "laag",
    ]

    bewijs_inbreng: list[
        Bewijsfragment
    ]

    bewijs_verslag: list[
        Bewijsfragment
    ]

    ontbrekende_onderdelen: list[str]

    motivering: str


# ============================================================
# Prompt
# ============================================================

def maak_prompt(
    paar,
    inbrengtekst,
    verslagtekst,
):
    return f"""
Je beoordeelt of een verslag van een schriftelijk overleg
daadwerkelijk antwoord geeft op een eerdere inbreng voor een
schriftelijk overleg van de Tweede Kamer.

Je krijgt precies twee openbare parlementaire documenten:

1. de INBRENG met de door Kamerfracties gestelde vragen;
2. het kandidaat-VERSLAG met antwoorden of reacties.

BEOORDELINGSOPDRACHT

Stel vast:

A. of beide documenten bij hetzelfde schriftelijk overleg
   horen;

B. of het kandidaat-verslag inhoudelijk antwoord geeft op de
   vragen uit de inbreng.

METADATA INBRENG

Document-ID:
{paar.get("inbreng_document_id")}

Datum:
{paar.get("inbreng_datum")}

Onderwerp:
{paar.get("inbreng_onderwerp")}

METADATA KANDIDAAT-VERSLAG

Document-ID:
{paar.get("verslag_document_id")}

Documentnummer:
{paar.get("verslag_documentnummer")}

Datum:
{paar.get("verslag_datum")}

Onderwerp:
{paar.get("verslag_onderwerp")}

Voorselectiescore:
{paar.get("kandidaatscore")}

REGELS

1. Een gelijk of vergelijkbaar onderwerp is op zichzelf geen
   bewijs dat de vragen zijn beantwoord.

2. Onderzoek welke concrete vragen in de inbreng staan.

3. Controleer of het kandidaat-verslag inhoudelijk antwoord
   geeft op die vragen.

4. Het verslag hoeft niet precies dezelfde formulering of
   volgorde te gebruiken.

5. Zet "zelfde_schriftelijk_overleg" alleen op true als uit de
   inhoud duidelijk blijkt dat beide documenten bij hetzelfde
   schriftelijk overleg horen.

6. Zet "beantwoord" alleen op true als de vragen uit de
   inbreng in voldoende mate daadwerkelijk zijn beantwoord.

7. Als wezenlijke vragen ontbreken, zet "beantwoord" op false
   en beschrijf ze in "ontbrekende_onderdelen".

8. Een aankondiging dat antwoorden later volgen geldt niet als
   beantwoording.

9. Gebruik "zekerheid": "hoog" alleen als zowel de identiteit
   van het schriftelijk overleg als de beantwoording duidelijk
   uit de documenten blijkt.

10. Geef bij een positieve beoordeling bewijs uit BEIDE
    VOLLEDIGE DOCUMENTTEKSTEN.

11. De metadata boven de documentteksten, zoals Onderwerp,
    Document-ID, Documentnummer en Datum, zijn uitsluitend
    context. Deze metadata mogen NOOIT als bewijsfragment
    worden gebruikt.

12. Ieder bewijsfragment moet door letterlijk kopiëren worden
    overgenomen uit de tekst die staat tussen:

    ====================
    INBRENG VOLLEDIGE TEKST
    ====================

    respectievelijk:

    ====================
    VERSLAG VOLLEDIGE TEKST
    ====================

13. Het bewijsfragment moet een exacte, letterlijke en
    aaneengesloten passage zijn. Verander geen enkel woord,
    teken, hoofdletter of interpunctieteken.

14. VERBODEN bij bewijsfragmenten:
    - een titel zelf reconstrueren;
    - metadata gebruiken;
    - tekst parafraseren;
    - spelling of hoofdletters corrigeren;
    - tekst zelf aanvullen;
    - verschillende passages samenvoegen;
    - tekst inkorten met "..." of "…".

15. Kopieer bij voorkeur een korte passage van één of twee
    volledige zinnen rechtstreeks uit het document. Kies bij
    de INBRENG bij voorkeur een passage waarin daadwerkelijk
    een vraag wordt gesteld. Kies bij het VERSLAG bij voorkeur
    de passage waarin die vraag daadwerkelijk wordt
    beantwoord.

16. Gebruik de markeringen "===== PAGINA N =====" uitsluitend
    om het paginanummer vast te stellen. Neem de markering zelf
    niet op in het bewijsfragment.

17. Baseer het oordeel uitsluitend op de twee hieronder
    opgenomen documentteksten.

====================
INBRENG VOLLEDIGE TEKST
====================

{inbrengtekst}

====================
VERSLAG VOLLEDIGE TEKST
====================

{verslagtekst}
""".strip()


# ============================================================
# Foutclassificatie
# ============================================================

def is_tijdelijke_fout(exc):
    fouttekst = str(exc).lower()

    signalen = [
        "429",
        "500",
        "502",
        "503",
        "504",
        "rate limit",
        "rate_limit",
        "resource_exhausted",
        "resource exhausted",
        "unavailable",
        "high demand",
        "deadline_exceeded",
        "deadline exceeded",
        "deadline expired",
        "timeout",
        "timed out",
        "connection reset",
        "connection error",
        "internal server error",
        "service unavailable",
        "temporarily unavailable",
    ]

    return any(
        signaal in fouttekst
        for signaal in signalen
    )

def is_verzoek_te_groot(exc):
    """
    Herkent een Groq 413 waarbij het verzoek structureel
    groter is dan de beschikbare tokenlimiet.

    Opnieuw proberen heeft dan geen zin.
    """

    fouttekst = str(exc).lower()

    signalen = [
        "413",
        "request too large",
        "tokens per minute",
        "reduce your message size",
    ]

    return any(
        signaal in fouttekst
        for signaal in signalen
    )

def is_dagquotum_bereikt(exc):
    """
    Herkent een expliciet uitgeput Gemini-dagquotum.

    Een korte retry heeft dan geen nut. We gaan direct naar
    het volgende Gemini-model.
    """

    fouttekst = str(exc).lower()

    signalen = [
        "requests per day limit exceeded",
        "generaterequestsperday",
        "per day",
        "daily quota",
    ]

    return (
        "429" in fouttekst
        and any(
            signaal in fouttekst
            for signaal in signalen
        )
    )

def is_model_niet_beschikbaar(exc):
    fouttekst = str(exc).lower()

    signalen = [
        "model_not_found",
        "model not found",
        "model_decommissioned",
        "decommissioned",
        "not available",
        "not supported",
        "permission_blocked",
        "permission denied",
        "does not exist",
        "404",
    ]

    return any(
        signaal in fouttekst
        for signaal in signalen
    )


def wacht_voor_retry():
    wachttijd = random.uniform(
        WACHTTIJD_MIN,
        WACHTTIJD_MAX,
    )

    print(
        f"{wachttijd:.1f} seconden wachten..."
    )

    time.sleep(
        wachttijd
    )


# ============================================================
# Groq - PRIMAIRE PROVIDER
# ============================================================

def maak_groq_response_format():
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "beoordeling_so",
            "strict": True,
            "schema": (
                BeoordelingSO.model_json_schema()
            ),
        },
    }


def beoordeel_met_groq(
    prompt,
):
    """
    Primaire beoordelingsroute.

    Probeert eerst GPT-OSS 20B en daarna GPT-OSS 120B.
    """

    api_key = os.environ.get(
        "GROQ_API_KEY"
    )

    if not api_key:
        raise RuntimeError(
            "GROQ_API_KEY ontbreekt."
        )

    client = Groq(
        api_key=api_key
    )

    laatste_fout = None

    for model in GROQ_MODELLEN:
        print(
            f"Groq-model proberen: {model}"
        )

        for poging in range(
            1,
            MAX_POGINGEN_PER_MODEL + 1,
        ):
            try:
                response = (
                    client.chat.completions.create(
                        model=model,
                        messages=[
                            {
                                "role": "system",
                                "content": (
                                    "Je beoordeelt openbare "
                                    "parlementaire documenten "
                                    "nauwkeurig en conservatief. "
                                    "Volg exact het opgegeven "
                                    "JSON-schema."
                                ),
                            },
                            {
                                "role": "user",
                                "content": prompt,
                            },
                        ],
                        temperature=0,
                        max_completion_tokens=(
                            MAX_OUTPUT_TOKENS
                        ),
                        response_format=(
                            maak_groq_response_format()
                        ),
                    )
                )

                content = (
                    response
                    .choices[0]
                    .message
                    .content
                )

                if not content:
                    raise RuntimeError(
                        "Groq gaf een lege response."
                    )

                beoordeling = (
                    BeoordelingSO
                    .model_validate_json(
                        content
                    )
                )

                print(
                    f"Groq geslaagd met {model}"
                )

                return {
                    "beoordeling": beoordeling,
                    "provider": "groq",
                    "model": model,
                }

            except Exception as exc:
                laatste_fout = exc

                print(
                    f"Groq-fout met {model}, "
                    f"poging {poging}/"
                    f"{MAX_POGINGEN_PER_MODEL}: "
                    f"{type(exc).__name__}: {exc}"
                )

                if is_verzoek_te_groot(
                    exc
                ):
                    raise RuntimeError(
                        "Groq-verzoek is groter dan de "
                        "beschikbare tokenlimiet."
                    ) from exc
                
                if is_model_niet_beschikbaar(
                    exc
                ):
                    print(
                        "Groq-model niet beschikbaar; "
                        "volgend Groq-model proberen."
                    )
                    break

                if not is_tijdelijke_fout(
                    exc
                ):
                    print(
                        "Niet-tijdelijke Groq-fout; "
                        "volgend Groq-model proberen."
                    )
                    break

                if (
                    poging
                    < MAX_POGINGEN_PER_MODEL
                ):
                    wacht_voor_retry()

        print(
            f"Groq-model {model} heeft geen "
            "beoordeling opgeleverd."
        )

    raise RuntimeError(
        "Alle Groq-modellen zijn mislukt. "
        f"Laatste fout: {laatste_fout}"
    )


# ============================================================
# Gemini - FALLBACK
# ============================================================

def beoordeel_met_gemini(
    prompt,
):
    """
    Wordt pas aangeroepen als alle Groq-modellen zijn mislukt.
    """

    api_key = os.environ.get(
        "GEMINI_API_KEY"
    )

    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY ontbreekt."
        )

    client = genai.Client(
        api_key=api_key
    )

    laatste_fout = None

    for model in GEMINI_MODELLEN:
        print(
            f"Gemini-model proberen: {model}"
        )

        for poging in range(
            1,
            MAX_POGINGEN_PER_MODEL + 1,
        ):
            try:
                response = (
                    client.models.generate_content(
                        model=model,
                        contents=prompt,
                        config=(
                            types.GenerateContentConfig(
                                response_mime_type=(
                                    "application/json"
                                ),
                                response_json_schema=(
                                    BeoordelingSO
                                    .model_json_schema()
                                ),
                                temperature=0,
                                max_output_tokens=(
                                    MAX_OUTPUT_TOKENS
                                ),
                            )
                        ),
                    )
                )

                if not response.text:
                    raise RuntimeError(
                        "Gemini gaf een lege response."
                    )

                beoordeling = (
                    BeoordelingSO
                    .model_validate_json(
                        response.text
                    )
                )

                print(
                    f"Gemini geslaagd met {model}"
                )

                return {
                    "beoordeling": beoordeling,
                    "provider": "gemini",
                    "model": model,
                }

            except Exception as exc:
                laatste_fout = exc

                print(
                    f"Gemini-fout met {model}, "
                    f"poging {poging}/"
                    f"{MAX_POGINGEN_PER_MODEL}: "
                    f"{type(exc).__name__}: {exc}"
                )

                if is_dagquotum_bereikt(
                    exc
                ):
                    print(
                        "Gemini-dagquotum voor dit model "
                        "bereikt; direct volgend "
                        "Gemini-model proberen."
                    )
                    break
                
                if is_model_niet_beschikbaar(
                    exc
                ):
                    print(
                        "Gemini-model niet beschikbaar; "
                        "volgend Gemini-model proberen."
                    )
                    break

                if not is_tijdelijke_fout(
                    exc
                ):
                    print(
                        "Niet-tijdelijke Gemini-fout; "
                        "volgend Gemini-model proberen."
                    )
                    break

                if (
                    poging
                    < MAX_POGINGEN_PER_MODEL
                ):
                    wacht_voor_retry()

        print(
            f"Gemini-model {model} heeft geen "
            "beoordeling opgeleverd."
        )

    raise RuntimeError(
        "Alle Gemini-modellen zijn mislukt. "
        f"Laatste fout: {laatste_fout}"
    )


# ============================================================
# Providerfallback: GROQ -> GEMINI
# ============================================================

def beoordeel_met_fallback(
    prompt,
):
    """
    Volledige keten:

        Groq GPT-OSS 20B
        ↓
        Groq GPT-OSS 120B
        ↓
        Gemini-modellen

    Gemini wordt dus alleen gebruikt wanneer Groq geen geldige
    beoordeling oplevert.
    """

    fouten = []

    try:
        return beoordeel_met_groq(
            prompt
        )

    except Exception as exc:
        fouten.append(
            {
                "provider": "groq",
                "fout": (
                    f"{type(exc).__name__}: "
                    f"{exc}"
                ),
            }
        )

        print()
        print(
            "Alle Groq-modellen zijn mislukt. "
            "Overschakelen naar Gemini."
        )

    try:
        return beoordeel_met_gemini(
            prompt
        )

    except Exception as exc:
        fouten.append(
            {
                "provider": "gemini",
                "fout": (
                    f"{type(exc).__name__}: "
                    f"{exc}"
                ),
            }
        )

    raise RuntimeError(
        "Zowel Groq als Gemini zijn mislukt. "
        f"Fouten: "
        f"{json.dumps(fouten, ensure_ascii=False)}"
    )


# ============================================================
# Bewijs valideren
# ============================================================

def vereenvoudig_voor_validatie(
    tekst,
):
    if not tekst:
        return ""

    return " ".join(
        str(tekst).split()
    )


def valideer_bewijsfragmenten(
    fragmenten,
    documenttekst,
):
    """
    Controleert of elk bewijsfragment letterlijk terugkomt in
    het document.

    Alleen witruimteverschillen door PDF-layout worden
    genegeerd.
    """

    genormaliseerd_document = (
        vereenvoudig_voor_validatie(
            documenttekst
        )
    )

    resultaten = []

    for bewijs in fragmenten:
        fragment = bewijs.fragment

        genormaliseerd_fragment = (
            vereenvoudig_voor_validatie(
                fragment
            )
        )

        geldig = bool(
            genormaliseerd_fragment
            and genormaliseerd_fragment
            in genormaliseerd_document
        )

        resultaten.append(
            {
                "pagina": bewijs.pagina,
                "fragment": fragment,
                "geldig": geldig,
            }
        )

    return resultaten


# ============================================================
# Acceptatieregel
# ============================================================

def bepaal_acceptatie(
    beoordeling,
    validatie_inbreng,
    validatie_verslag,
):
    """
    Conservatieve acceptatieregel voor een AI-match.

    Een schriftelijk overleg wordt alleen automatisch als
    beantwoord aangemerkt wanneer:

    1. het model vaststelt dat beide documenten bij hetzelfde
       schriftelijk overleg horen;

    2. het model vaststelt dat de vragen inhoudelijk zijn
       beantwoord;

    3. de zekerheid 'hoog' is;

    4. minimaal één letterlijk gevalideerd bewijsfragment uit
       de inbreng aanwezig is;

    5. minimaal één letterlijk gevalideerd bewijsfragment uit
       het verslag aanwezig is;

    6. het model geen wezenlijke onbeantwoorde onderdelen
       rapporteert.

    Niet ieder door het model aangeleverd bewijsfragment hoeft
    geldig te zijn. Een extra foutief of niet-letterlijk citaat
    diskwalificeert de match dus niet zolang aan beide kanten
    minimaal één geldig bewijsfragment beschikbaar is.
    """

    # --------------------------------------------------------
    # Is er überhaupt bewijs aangeleverd?
    # --------------------------------------------------------

    bewijs_inbreng_aanwezig = bool(
        validatie_inbreng
    )

    bewijs_verslag_aanwezig = bool(
        validatie_verslag
    )

    # --------------------------------------------------------
    # Minimaal één geldig bewijsfragment uit de inbreng
    # --------------------------------------------------------

    bewijs_inbreng_geldig = (
        bewijs_inbreng_aanwezig
        and any(
            item.get(
                "geldig",
                False,
            )
            for item in validatie_inbreng
        )
    )

    # --------------------------------------------------------
    # Minimaal één geldig bewijsfragment uit het verslag
    # --------------------------------------------------------

    bewijs_verslag_geldig = (
        bewijs_verslag_aanwezig
        and any(
            item.get(
                "geldig",
                False,
            )
            for item in validatie_verslag
        )
    )

    # --------------------------------------------------------
    # Definitieve acceptatie
    # --------------------------------------------------------

    accepteer = (
        beoordeling
        .zelfde_schriftelijk_overleg
        and beoordeling.beantwoord
        and beoordeling.zekerheid == "hoog"
        and bewijs_inbreng_geldig
        and bewijs_verslag_geldig
        and not beoordeling
        .ontbrekende_onderdelen
    )

    # --------------------------------------------------------
    # Redenen bewaren waarom een match NIET is geaccepteerd
    # --------------------------------------------------------

    afwijsredenen = []

    if not beoordeling.zelfde_schriftelijk_overleg:
        afwijsredenen.append(
            "niet_hetzelfde_schriftelijk_overleg"
        )

    if not beoordeling.beantwoord:
        afwijsredenen.append(
            "niet_voldoende_beantwoord"
        )

    if beoordeling.zekerheid != "hoog":
        afwijsredenen.append(
            "zekerheid_niet_hoog"
        )

    if not bewijs_inbreng_geldig:
        afwijsredenen.append(
            "geen_geldig_bewijs_uit_inbreng"
        )

    if not bewijs_verslag_geldig:
        afwijsredenen.append(
            "geen_geldig_bewijs_uit_verslag"
        )

    if beoordeling.ontbrekende_onderdelen:
        afwijsredenen.append(
            "wezenlijke_onderdelen_ontbreken"
        )

    # --------------------------------------------------------
    # Extra diagnostiek
    # --------------------------------------------------------

    aantal_bewijs_inbreng = len(
        validatie_inbreng
    )

    aantal_geldig_inbreng = sum(
        1
        for item in validatie_inbreng
        if item.get(
            "geldig",
            False,
        )
    )

    aantal_bewijs_verslag = len(
        validatie_verslag
    )

    aantal_geldig_verslag = sum(
        1
        for item in validatie_verslag
        if item.get(
            "geldig",
            False,
        )
    )

    return {
        "beantwoord_ai": accepteer,

        "bewijs_inbreng_geldig": (
            bewijs_inbreng_geldig
        ),

        "bewijs_verslag_geldig": (
            bewijs_verslag_geldig
        ),

        "aantal_bewijs_inbreng": (
            aantal_bewijs_inbreng
        ),

        "aantal_geldig_bewijs_inbreng": (
            aantal_geldig_inbreng
        ),

        "aantal_bewijs_verslag": (
            aantal_bewijs_verslag
        ),

        "aantal_geldig_bewijs_verslag": (
            aantal_geldig_verslag
        ),

        "afwijsredenen": (
            afwijsredenen
        ),
    }

# ============================================================
# Eén paar beoordelen
# ============================================================

def beoordeel_paar(
    paar,
    documentteksten,
):
    inbreng_id = paar.get(
        "inbreng_document_id"
    )

    verslag_id = paar.get(
        "verslag_document_id"
    )

    inbreng_document = (
        documentteksten.get(
            inbreng_id,
            {},
        )
    )

    verslag_document = (
        documentteksten.get(
            verslag_id,
            {},
        )
    )

    inbrengtekst = (
        inbreng_document.get(
            "tekst"
        )
    )

    verslagtekst = (
        verslag_document.get(
            "tekst"
        )
    )

    if (
        not inbrengtekst
        or not verslagtekst
    ):
        return {
            **paar,
            "status": "niet_beoordeeld",
            "fout": (
                "Volledige documenttekst ontbreekt."
            ),
        }

    prompt = maak_prompt(
        paar=paar,
        inbrengtekst=inbrengtekst,
        verslagtekst=verslagtekst,
    )

    try:
        ai_resultaat = (
            beoordeel_met_fallback(
                prompt
            )
        )

    except Exception as exc:
        return {
            **paar,
            "status": "ai_fout",
            "fout": (
                f"{type(exc).__name__}: "
                f"{exc}"
            ),
        }

    beoordeling = ai_resultaat[
        "beoordeling"
    ]

    validatie_inbreng = (
        valideer_bewijsfragmenten(
            beoordeling.bewijs_inbreng,
            inbrengtekst,
        )
    )

    validatie_verslag = (
        valideer_bewijsfragmenten(
            beoordeling.bewijs_verslag,
            verslagtekst,
        )
    )

    acceptatie = bepaal_acceptatie(
        beoordeling=beoordeling,
        validatie_inbreng=(
            validatie_inbreng
        ),
        validatie_verslag=(
            validatie_verslag
        ),
    )

    return {
        **paar,
        "status": "beoordeeld",
        "provider": (
            ai_resultaat["provider"]
        ),
        "model": (
            ai_resultaat["model"]
        ),
        "zelfde_schriftelijk_overleg": (
            beoordeling
            .zelfde_schriftelijk_overleg
        ),
        "beantwoord": (
            beoordeling.beantwoord
        ),
        "zekerheid": (
            beoordeling.zekerheid
        ),
        "ontbrekende_onderdelen": (
            beoordeling
            .ontbrekende_onderdelen
        ),
        "motivering": (
            beoordeling.motivering
        ),
        "bewijs_inbreng": (
            validatie_inbreng
        ),
        "bewijs_verslag": (
            validatie_verslag
        ),
        **acceptatie,
    }


# ============================================================
# Diagnostiek
# ============================================================

def print_resultaat(
    resultaat,
):
    print(
        f"Status       : "
        f"{resultaat.get('status')}"
    )

    if resultaat.get(
        "status"
    ) == "beoordeeld":
        print(
            f"Provider     : "
            f"{resultaat.get('provider')}"
        )

        print(
            f"Model        : "
            f"{resultaat.get('model')}"
        )

        print(
            f"Zelfde SO    : "
            f"{resultaat.get('zelfde_schriftelijk_overleg')}"
        )

        print(
            f"Beantwoord   : "
            f"{resultaat.get('beantwoord')}"
        )

        print(
            f"Zekerheid    : "
            f"{resultaat.get('zekerheid')}"
        )

        print(
            f"Beantwoord AI: "
            f"{resultaat.get('beantwoord_ai')}"
        )

        print(
            "Afwijsredenen: "
            + (
                ", ".join(
                    resultaat.get(
                        "afwijsredenen",
                        [],
                    )
                )
                or "GEEN"
            )
        )

        print(
            f"Motivering   : "
            f"{resultaat.get('motivering')}"
        )

        print()
        print("Bewijs inbreng:")

        bewijs_inbreng = resultaat.get(
            "bewijs_inbreng",
            [],
        )

        if not bewijs_inbreng:
            print("  GEEN")

        for bewijs in bewijs_inbreng:
            print(
                f"  pagina={bewijs.get('pagina')} "
                f"geldig={bewijs.get('geldig')}"
            )
            print(
                f"  fragment={bewijs.get('fragment')!r}"
            )

        print()
        print("Bewijs verslag:")

        bewijs_verslag = resultaat.get(
            "bewijs_verslag",
            [],
        )

        if not bewijs_verslag:
            print("  GEEN")

        for bewijs in bewijs_verslag:
            print(
                f"  pagina={bewijs.get('pagina')} "
                f"geldig={bewijs.get('geldig')}"
            )
            print(
                f"  fragment={bewijs.get('fragment')!r}"
            )

    if resultaat.get(
        "fout"
    ):
        print(
            f"Fout         : "
            f"{resultaat.get('fout')}"
        )


# ============================================================
# Main
# ============================================================

def main():
    if not INPUT_PATH.exists():
        raise FileNotFoundError(
            f"Inputbestand ontbreekt: "
            f"{INPUT_PATH}."
        )

    with INPUT_PATH.open(
        "r",
        encoding="utf-8",
    ) as bestand:
        data = json.load(
            bestand
        )

    documentteksten = data.get(
        "documentteksten",
        {},
    )

    paren = [
        paar
        for paar in data.get(
            "paren",
            [],
        )
        if paar.get(
            "status"
        ) == "klaar_voor_ai"
    ]

    print(
        f"Paren klaar voor AI: "
        f"{len(paren)}"
    )

    print(
        "Provider-volgorde: Groq -> Gemini"
    )

    resultaten = []

    for index, paar in enumerate(
        paren,
        start=1,
    ):
        print()
        print("=" * 80)

        print(
            f"[{index}/{len(paren)}] "
            "Schriftelijk overleg beoordelen"
        )

        print(
            f"Inbreng : "
            f"{paar.get('inbreng_onderwerp')}"
        )

        print(
            f"Verslag : "
            f"{paar.get('verslag_onderwerp')}"
        )

        resultaat = beoordeel_paar(
            paar=paar,
            documentteksten=documentteksten,
        )

        resultaten.append(
            resultaat
        )

        print_resultaat(
            resultaat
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
    print("SAMENVATTING")
    print("=" * 80)

    print(
        f"paren: {len(resultaten)}"
    )

    print(
        "beantwoord_ai: "
        + str(
            sum(
                1
                for item in resultaten
                if item.get(
                    "beantwoord_ai"
                )
            )
        )
    )

    print(
        "beoordeeld_niet_geaccepteerd: "
        + str(
            sum(
                1
                for item in resultaten
                if (
                    item.get(
                        "status"
                    ) == "beoordeeld"
                    and not item.get(
                        "beantwoord_ai"
                    )
                )
            )
        )
    )

    print(
        "via_groq: "
        + str(
            sum(
                1
                for item in resultaten
                if item.get(
                    "provider"
                ) == "groq"
            )
        )
    )

    print(
        "via_gemini: "
        + str(
            sum(
                1
                for item in resultaten
                if item.get(
                    "provider"
                ) == "gemini"
            )
        )
    )

    print(
        "ai_fouten: "
        + str(
            sum(
                1
                for item in resultaten
                if item.get(
                    "status"
                ) == "ai_fout"
            )
        )
    )

    print()
    print(
        f"Resultaten opgeslagen in "
        f"{OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
