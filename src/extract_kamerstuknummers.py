import json
import re
from pathlib import Path


# ============================================================
# Configuratie
# ============================================================

INPUT_PATH = Path(
    "data/inbrengen_actief.json"
)

OUTPUT_PATH = Path(
    "data/inbrengen_met_tekstnummers.json"
)


# ============================================================
# Bouwstenen voor reguliere expressies
# ============================================================

# Dossiernummer van doorgaans vijf cijfers, waarbij in
# gepubliceerde documenten een spatie kan staan:
#
# 32011
# 32 011
# 21501
# 21 501
DOSSIER_DEEL = r"\d{2}\s?\d{3}"

# Toevoegingen kunnen numeriek of Romeins/alfabetisch zijn:
#
# 04
# 30
# VII
# VI
TOEVOEGING_DEEL = r"[A-Za-z0-9]+"

# Volgnummer bestaat uit cijfers.
VOLGNUMMER_DEEL = r"\d+"

# In Kamerstukken komen verschillende visuele streeptekens
# voor:
#
# -
# –
# —
#
# Voor nummerherkenning behandelen we deze als equivalent.
STREEP_DEEL = r"[-–—]"


# ============================================================
# Patronen met expliciet het woord Kamerstuk
# ============================================================

# Variant 1:
#
# Kamerstuk 29398, nr. 1255
# Kamerstuk 32 011, nr. 140
# Kamerstuk 29398 nr. 1255
# Kamerstuk 29398, nummer 1255
PATROON_KAMERSTUK_NR = re.compile(
    rf"""
    \bKamerstuk
    \s+
    (?P<dossier>{DOSSIER_DEEL})
    \s*,?\s*
    (?:
        nr\.?
        |
        nummer
    )
    \s*
    (?P<volgnummer>{VOLGNUMMER_DEEL})
    \b
    """,
    re.IGNORECASE | re.VERBOSE,
)


# Variant 2:
#
# Kamerstuk 21501-04, nr. 308
# Kamerstuk 21 501-04, nr. 308
# Kamerstuk 21501–04, nr. 308
# Kamerstuk 21501-VII, nr. 7
#
# Dit patroon moet vóór de eenvoudigere streepjesvorm worden
# toegepast. Anders zou 21501-04 ten onrechte als volledig
# Kamerstuknummer kunnen worden gezien.
PATROON_KAMERSTUK_TOEVOEGING_NR = re.compile(
    rf"""
    \bKamerstuk
    \s+
    (?P<dossier>{DOSSIER_DEEL})
    \s*{STREEP_DEEL}\s*
    (?P<toevoeging>{TOEVOEGING_DEEL})
    \s*,?\s*
    (?:
        nr\.?
        |
        nummer
    )
    \s*
    (?P<volgnummer>{VOLGNUMMER_DEEL})
    \b
    """,
    re.IGNORECASE | re.VERBOSE,
)


# Variant 3:
#
# Kamerstuk 32011-140
# Kamerstuk 21501-04-308
# Kamerstuk 21501–04–308
# Kamerstuk 37020-VII-7
# Kamerstuk 32 011-140
PATROON_KAMERSTUK_STREEPJES = re.compile(
    rf"""
    \bKamerstuk
    \s+
    (?P<dossier>{DOSSIER_DEEL})
    \s*{STREEP_DEEL}\s*
    (?:
        (?P<toevoeging>{TOEVOEGING_DEEL})
        \s*{STREEP_DEEL}\s*
    )?
    (?P<volgnummer>{VOLGNUMMER_DEEL})
    \b
    """,
    re.IGNORECASE | re.VERBOSE,
)


# ============================================================
# Volledige verwijzingen tussen haakjes met "nr."
# ============================================================

# Voorbeelden:
#
# (21501-20, nr. 2470)
# (21 501-20, nr. 2470)
# (21501–20, nr. 2470)
# (29398, nr. 1255)
#
# Dit patroon is bewust begrensd tot een volledige verwijzing
# tussen haakjes. Daardoor worden niet willekeurig twee losse
# nummers uit lopende tekst gecombineerd.
PATROON_KAMERSTUK_HAAKJES_NR = re.compile(
    rf"""
    \(
    \s*
    (?P<dossier>{DOSSIER_DEEL})
    (?:
        \s*{STREEP_DEEL}\s*
        (?P<toevoeging>{TOEVOEGING_DEEL})
    )?
    \s*,?\s*
    (?:
        nr\.?
        |
        nummer
    )
    \s*
    (?P<volgnummer>{VOLGNUMMER_DEEL})
    \s*
    \)
    """,
    re.IGNORECASE | re.VERBOSE,
)


# ============================================================
# Zelfstandig volledig Kamerstuknummer tussen haakjes
# ============================================================

# Voorbeelden:
#
# (37020-VII-7)
# (21501-04-308)
# (21501–04–308)
# (32011-140)
#
# Ook dit patroon is bewust beperkt tot een volledig nummer
# tussen haakjes.
PATROON_ZELFSTANDIG_TUSSEN_HAAKJES = re.compile(
    rf"""
    \(
    \s*
    (?P<dossier>{DOSSIER_DEEL})
    \s*{STREEP_DEEL}\s*
    (?:
        (?P<toevoeging>{TOEVOEGING_DEEL})
        \s*{STREEP_DEEL}\s*
    )?
    (?P<volgnummer>{VOLGNUMMER_DEEL})
    \s*
    \)
    """,
    re.IGNORECASE | re.VERBOSE,
)


# ============================================================
# Herkenning van voetnootregels
# ============================================================

# Voorbeelden:
#
# 1 Kamerstuk 27 923, nr. 521
# 2 2026Z12345
#
# We classificeren een regel als voetnoot wanneer deze begint
# met één of meer cijfers, gevolgd door witruimte en tekst.
#
# De verwijzing wordt wel bewaard, maar niet automatisch als
# geagendeerde zaak gebruikt.
PATROON_VOETNOOTREGEL = re.compile(
    r"^\s*\d+\s+\S",
    re.IGNORECASE,
)


# ============================================================
# Normalisatie
# ============================================================

def normaliseer_dossiernummer(
    waarde,
):
    """
    Verwijdert witruimte uit een dossiernummer.

    Voorbeelden:

        32 011 -> 32011
        21 501 -> 21501
        37020  -> 37020
    """

    if waarde is None:
        return None

    genormaliseerd = re.sub(
        r"\s+",
        "",
        str(
            waarde
        ),
    )

    return genormaliseerd or None


def normaliseer_toevoeging(
    waarde,
):
    """
    Normaliseert een dossier-toevoeging.

    Numerieke toevoegingen behouden eventuele voorloopnullen:

        04 -> 04

    Niet-numerieke toevoegingen worden hoofdletters:

        vii -> VII
    """

    if waarde is None:
        return None

    genormaliseerd = re.sub(
        r"\s+",
        "",
        str(
            waarde
        ).strip(),
    )

    if not genormaliseerd:
        return None

    if not genormaliseerd.isdigit():
        genormaliseerd = (
            genormaliseerd.upper()
        )

    return genormaliseerd


def normaliseer_volgnummer(
    waarde,
):
    """
    Normaliseert het volgnummer.
    """

    if waarde is None:
        return None

    genormaliseerd = re.sub(
        r"\s+",
        "",
        str(
            waarde
        ),
    )

    return genormaliseerd or None


def maak_kamerstuknummer(
    dossier,
    volgnummer,
    toevoeging=None,
):
    """
    Bouwt één genormaliseerd Kamerstuknummer.

    Voorbeelden:

        32 011 + 140
        -> 32011-140

        21 501 + 04 + 308
        -> 21501-04-308

        37020 + VII + 7
        -> 37020-VII-7
    """

    dossier = normaliseer_dossiernummer(
        dossier
    )

    toevoeging = normaliseer_toevoeging(
        toevoeging
    )

    volgnummer = normaliseer_volgnummer(
        volgnummer
    )

    if not dossier or not volgnummer:
        return None

    delen = [
        dossier
    ]

    if toevoeging:
        delen.append(
            toevoeging
        )

    delen.append(
        volgnummer
    )

    return "-".join(
        delen
    )


# ============================================================
# Context bepalen
# ============================================================

def bepaal_context(
    regel,
    context_hint=None,
):
    """
    Bepaalt of een gevonden verwijzing in de hoofdtekst,
    in een agenda/opsomming of in een herkenbare voetnoot
    staat.

    context_hint kan door een aanroepend script worden
    gebruikt om vooraf een context door te geven.
    """

    if context_hint:
        return context_hint

    if PATROON_VOETNOOTREGEL.search(
        regel
    ):
        return "voetnoot"

    opgeschoond = regel.strip()

    if opgeschoond.startswith(
        (
            "•",
            "",
            "-",
            "–",
            "—",
        )
    ):
        return "agenda_of_opsomming"

    return "hoofdtekst"


# ============================================================
# Eén gevonden nummer opbouwen
# ============================================================

def maak_resultaat(
    match,
    regel,
    patroon,
    context_hint=None,
):
    """
    Zet één regexmatch om naar een gestandaardiseerd
    resultaat.
    """

    groepen = match.groupdict()

    kamerstuknummer = maak_kamerstuknummer(
        dossier=groepen.get(
            "dossier"
        ),
        toevoeging=groepen.get(
            "toevoeging"
        ),
        volgnummer=groepen.get(
            "volgnummer"
        ),
    )

    if not kamerstuknummer:
        return None

    context = bepaal_context(
        regel=regel,
        context_hint=context_hint,
    )

    # Voetnoten worden wel opgeslagen, maar niet automatisch
    # als geagendeerde zaak gebruikt.
    automatisch_geagendeerd = (
        context != "voetnoot"
    )

    return {
        "kamerstuknummer": (
            kamerstuknummer
        ),
        "originele_tekst": (
            match.group(0)
        ),
        "context": (
            context
        ),
        "automatisch_geagendeerd": (
            automatisch_geagendeerd
        ),
        "patroon": (
            patroon
        ),
        "regel": (
            regel.strip()
        ),
    }


# ============================================================
# Regelvensters
# ============================================================

def maak_regelvensters(
    tekst,
    maximaal_regels=3,
):
    """
    Maakt overlappende tekstvensters van maximaal drie regels.

    Hierdoor kunnen Kamerstukverwijzingen worden herkend die
    door PDF- of Word-paginering over regels zijn verdeeld:

        Kamerstuk
        32317, nr. 1040

    of:

        (21501-20, nr.
        2470)

    Een voetnootregel wordt niet aan voorafgaande hoofdtekst
    vastgeplakt. Daardoor blijft de context 'voetnoot'
    afzonderlijk herkenbaar.
    """

    if not tekst:
        return []

    regels = [
        regel.strip()
        for regel in str(
            tekst
        ).splitlines()
        if regel.strip()
    ]

    vensters = []

    for start_index, eerste_regel in enumerate(
        regels
    ):
        eerste_is_voetnoot = bool(
            PATROON_VOETNOOTREGEL.search(
                eerste_regel
            )
        )

        onderdelen = [
            eerste_regel
        ]

        vensters.append(
            {
                "tekst": (
                    eerste_regel
                ),
                "context_hint": (
                    "voetnoot"
                    if eerste_is_voetnoot
                    else None
                ),
                "bronregels": [
                    eerste_regel
                ],
            }
        )

        for offset in range(
            1,
            maximaal_regels,
        ):
            volgende_index = (
                start_index
                + offset
            )

            if volgende_index >= len(
                regels
            ):
                break

            volgende_regel = regels[
                volgende_index
            ]

            volgende_is_voetnoot = bool(
                PATROON_VOETNOOTREGEL.search(
                    volgende_regel
                )
            )

            # Hoofdtekst nooit combineren met het begin van
            # een voetnoot.
            if (
                not eerste_is_voetnoot
                and volgende_is_voetnoot
            ):
                break

            # Een voetnoot alleen met vervolgregels combineren
            # zolang geen nieuwe genummerde voetnoot begint.
            if (
                eerste_is_voetnoot
                and volgende_is_voetnoot
            ):
                break

            onderdelen.append(
                volgende_regel
            )

            vensters.append(
                {
                    "tekst": " ".join(
                        onderdelen
                    ),
                    "context_hint": (
                        "voetnoot"
                        if eerste_is_voetnoot
                        else None
                    ),
                    "bronregels": list(
                        onderdelen
                    ),
                }
            )

    return vensters


# ============================================================
# Documentkop herkennen
# ============================================================

def extract_documentkop_kamerstuknummer(
    tekst,
):
    """
    Herkent het Kamerstuknummer van het document zelf uit de
    standaard documentkop op pagina 1.

    Voorbeeld 1:

        21 501-08 Milieuraad
        ...
        Nr. 1042 VERSLAG VAN EEN SCHRIFTELIJK OVERLEG

    wordt:

        21501-08-1042

    Voorbeeld 2:

        22 112 Nieuwe Commissievoorstellen en initiatieven
        van de lidstaten van de Europese Unie
        ...
        Nr. 4481 VERSLAG VAN EEN SCHRIFTELIJK OVERLEG

    wordt:

        22112-4481

    Deze extractor is bewust streng:

    - alleen het eerste deel van pagina 1 wordt bekeken;
    - de dossierregel moet met een dossiernummer beginnen;
    - daarna moet binnen een beperkt aantal niet-lege regels
      een regel met 'Nr.' of 'Nummer' volgen.
    """

    if not tekst:
        return None

    regels = [
        regel.strip()
        for regel in str(
            tekst
        ).splitlines()
        if regel.strip()
    ]

    # De Kamerstukkop hoort vroeg op pagina 1 te staan.
    regels = regels[
        :30
    ]

    dossier_patronen = re.compile(
        rf"""
        ^
        (?P<dossier>{DOSSIER_DEEL})
        (?:
            \s*{STREEP_DEEL}\s*
            (?P<toevoeging>{TOEVOEGING_DEEL})
        )?
        (?:\s+.*)?
        $
        """,
        re.IGNORECASE | re.VERBOSE,
    )

    nummer_patronen = re.compile(
        rf"""
        ^
        (?:
            nr\.?
            |
            nummer
        )
        \s*
        (?P<volgnummer>{VOLGNUMMER_DEEL})
        \b
        """,
        re.IGNORECASE | re.VERBOSE,
    )

    for dossier_index, regel in enumerate(
        regels
    ):
        dossier_match = (
            dossier_patronen.search(
                regel
            )
        )

        if not dossier_match:
            continue

        # Zoek na de dossierregel binnen maximaal tien
        # niet-lege regels naar "Nr. xxxx".
        einde = min(
            len(
                regels
            ),
            dossier_index + 11,
        )

        for nummer_regel in regels[
            dossier_index + 1:einde
        ]:
            nummer_match = (
                nummer_patronen.search(
                    nummer_regel
                )
            )

            if not nummer_match:
                continue

            kamerstuknummer = (
                maak_kamerstuknummer(
                    dossier=(
                        dossier_match.group(
                            "dossier"
                        )
                    ),
                    toevoeging=(
                        dossier_match.group(
                            "toevoeging"
                        )
                    ),
                    volgnummer=(
                        nummer_match.group(
                            "volgnummer"
                        )
                    ),
                )
            )

            if not kamerstuknummer:
                continue

            return {
                "kamerstuknummer": (
                    kamerstuknummer
                ),
                "originele_tekst": (
                    f"{regel} | "
                    f"{nummer_regel}"
                ),
                "context": (
                    "documentkop"
                ),
                "automatisch_geagendeerd": True,
                "patroon": (
                    "documentkop_kamerstuknummer"
                ),
                "regel": (
                    f"{regel} | "
                    f"{nummer_regel}"
                ),
                "bronregels": [
                    regel,
                    nummer_regel,
                ],
            }

    return None


# ============================================================
# Positie-overlap
# ============================================================

def positie_overlap(
    positie,
    gebruikte_posities,
):
    """
    Controleert of een regexmatch overlapt met een al eerder
    gebruikte match in hetzelfde tekstvenster.
    """

    begin, einde = positie

    for (
        gebruikt_begin,
        gebruikt_einde,
    ) in gebruikte_posities:
        if (
            begin < gebruikt_einde
            and einde > gebruikt_begin
        ):
            return True

    return False


# ============================================================
# Resultaten dedupliceren
# ============================================================

def context_prioriteit(
    context,
):
    """
    Bepaalt welke context bij hetzelfde Kamerstuknummer
    voorrang krijgt.

    De documentkop is het sterkst, gevolgd door metadata en
    normale hoofdtekst. Voetnoten zijn het zwakst.
    """

    prioriteiten = {
        "documentkop": 6,
        "onderwerp": 5,
        "titel": 5,
        "agenda_of_opsomming": 4,
        "hoofdtekst": 3,
        "voetnoot": 1,
    }

    return prioriteiten.get(
        context,
        2,
    )


def dedupliceer_resultaten(
    resultaten,
):
    """
    Houdt per Kamerstuknummer één beste vondst over.

    Dit voorkomt dat hetzelfde nummer door overlappende
    regelvensters of verschillende patronen meerdere keren
    terugkomt.

    Bij gelijke nummers krijgt de sterkste context voorrang.
    Bij gelijke context krijgt de meest volledige originele
    tekst voorrang.
    """

    uniek_per_nummer = {}

    for resultaat in resultaten:
        nummer = resultaat.get(
            "kamerstuknummer"
        )

        if not nummer:
            continue

        bestaand = uniek_per_nummer.get(
            nummer
        )

        if bestaand is None:
            uniek_per_nummer[
                nummer
            ] = resultaat

            continue

        bestaande_prioriteit = (
            context_prioriteit(
                bestaand.get(
                    "context"
                )
            )
        )

        nieuwe_prioriteit = (
            context_prioriteit(
                resultaat.get(
                    "context"
                )
            )
        )

        if (
            nieuwe_prioriteit
            > bestaande_prioriteit
        ):
            uniek_per_nummer[
                nummer
            ] = resultaat

            continue

        if (
            nieuwe_prioriteit
            < bestaande_prioriteit
        ):
            continue

        bestaande_lengte = len(
            bestaand.get(
                "originele_tekst",
                "",
            )
        )

        nieuwe_lengte = len(
            resultaat.get(
                "originele_tekst",
                "",
            )
        )

        if nieuwe_lengte > bestaande_lengte:
            uniek_per_nummer[
                nummer
            ] = resultaat

    return list(
        uniek_per_nummer.values()
    )


# ============================================================
# Kamerstuknummers uit tekst halen
# ============================================================

def extract_kamerstuknummers(
    tekst,
    context_hint=None,
):
    """
    Zoekt Kamerstukverwijzingen in tekst.

    Ondersteunde vormen zijn onder meer:

        Kamerstuk 29398, nr. 1255
        Kamerstuk 21501-04, nr. 308
        Kamerstuk 21501–04, nr. 308
        Kamerstuk 21501-04-308
        (21501-20, nr. 2470)
        (21501-20-2470)

    Er worden overlappende tekstvensters van maximaal drie
    regels gebruikt. Daardoor worden ook afgebroken
    verwijzingen herkend.

    Voetnootverwijzingen worden bewaard, maar krijgen
    automatisch_geagendeerd = false.
    """

    if not tekst:
        return []

    resultaten = []

    # Bij onderwerp en titel is meerregelige reconstructie niet
    # nodig. Voor geëxtraheerde paginatekst gebruiken we wel
    # regelvensters.
    if context_hint:
        vensters = [
            {
                "tekst": " ".join(
                    str(
                        tekst
                    ).split()
                ),
                "context_hint": (
                    context_hint
                ),
                "bronregels": [
                    str(
                        tekst
                    ).strip()
                ],
            }
        ]

    else:
        vensters = maak_regelvensters(
            tekst=tekst,
            maximaal_regels=3,
        )

    for venster in vensters:
        regel = venster[
            "tekst"
        ]

        venster_context = (
            context_hint
            or venster[
                "context_hint"
            ]
        )

        gebruikte_posities = []

        # ----------------------------------------------------
        # Kamerstuk met toevoeging en "nr."
        #
        # Kamerstuk 21501-04, nr. 308
        # Kamerstuk 21501–04, nr. 308
        # ----------------------------------------------------

        for match in (
            PATROON_KAMERSTUK_TOEVOEGING_NR.finditer(
                regel
            )
        ):
            resultaat = maak_resultaat(
                match=match,
                regel=regel,
                patroon=(
                    "kamerstuk_toevoeging_nr"
                ),
                context_hint=venster_context,
            )

            if resultaat:
                resultaat[
                    "bronregels"
                ] = venster[
                    "bronregels"
                ]

                resultaten.append(
                    resultaat
                )

                gebruikte_posities.append(
                    match.span()
                )

        # ----------------------------------------------------
        # Gewone vorm met "nr."
        #
        # Kamerstuk 32 011, nr. 140
        # ----------------------------------------------------

        for match in (
            PATROON_KAMERSTUK_NR.finditer(
                regel
            )
        ):
            if positie_overlap(
                match.span(),
                gebruikte_posities,
            ):
                continue

            resultaat = maak_resultaat(
                match=match,
                regel=regel,
                patroon=(
                    "kamerstuk_nr"
                ),
                context_hint=venster_context,
            )

            if resultaat:
                resultaat[
                    "bronregels"
                ] = venster[
                    "bronregels"
                ]

                resultaten.append(
                    resultaat
                )

                gebruikte_posities.append(
                    match.span()
                )

        # ----------------------------------------------------
        # Volledige streepjesvorm met woord Kamerstuk
        #
        # Kamerstuk 21501-04-308
        # ----------------------------------------------------

        for match in (
            PATROON_KAMERSTUK_STREEPJES.finditer(
                regel
            )
        ):
            if positie_overlap(
                match.span(),
                gebruikte_posities,
            ):
                continue

            resultaat = maak_resultaat(
                match=match,
                regel=regel,
                patroon=(
                    "kamerstuk_streepjes"
                ),
                context_hint=venster_context,
            )

            if resultaat:
                resultaat[
                    "bronregels"
                ] = venster[
                    "bronregels"
                ]

                resultaten.append(
                    resultaat
                )

                gebruikte_posities.append(
                    match.span()
                )

        # ----------------------------------------------------
        # Volledige verwijzing tussen haakjes met "nr."
        #
        # (21501-20, nr. 2470)
        # (29398, nr. 1255)
        # ----------------------------------------------------

        for match in (
            PATROON_KAMERSTUK_HAAKJES_NR.finditer(
                regel
            )
        ):
            if positie_overlap(
                match.span(),
                gebruikte_posities,
            ):
                continue

            resultaat = maak_resultaat(
                match=match,
                regel=regel,
                patroon=(
                    "kamerstuk_haakjes_nr"
                ),
                context_hint=venster_context,
            )

            if resultaat:
                resultaat[
                    "bronregels"
                ] = venster[
                    "bronregels"
                ]

                resultaten.append(
                    resultaat
                )

                gebruikte_posities.append(
                    match.span()
                )

        # ----------------------------------------------------
        # Zelfstandige volledige streepjesvorm tussen haakjes
        #
        # (37020-VII-7)
        # (21501-04-308)
        # ----------------------------------------------------

        for match in (
            PATROON_ZELFSTANDIG_TUSSEN_HAAKJES.finditer(
                regel
            )
        ):
            if positie_overlap(
                match.span(),
                gebruikte_posities,
            ):
                continue

            resultaat = maak_resultaat(
                match=match,
                regel=regel,
                patroon=(
                    "zelfstandig_tussen_haakjes"
                ),
                context_hint=venster_context,
            )

            if resultaat:
                resultaat[
                    "bronregels"
                ] = venster[
                    "bronregels"
                ]

                resultaten.append(
                    resultaat
                )

                gebruikte_posities.append(
                    match.span()
                )

    return dedupliceer_resultaten(
        resultaten
    )


# ============================================================
# Eén inbreng verwerken
# ============================================================

def verwerk_inbreng(
    inbreng,
):
    """
    Zoekt in onderwerp en titel naar Kamerstukverwijzingen.

    Teksten van de bovenliggende zaak worden bewust niet
    onderzocht. Die zaakgegevens zijn al gestructureerd
    beschikbaar in het inbrengrecord.
    """

    resultaat_inbreng = dict(
        inbreng
    )

    gevonden = {}

    tekstvelden = [
        (
            "onderwerp",
            inbreng.get(
                "onderwerp"
            ),
        ),
        (
            "titel",
            inbreng.get(
                "titel"
            ),
        ),
    ]

    for veldnaam, tekst in tekstvelden:
        extracties = extract_kamerstuknummers(
            tekst,
            context_hint=veldnaam,
        )

        for extractie in extracties:
            nummer = extractie[
                "kamerstuknummer"
            ]

            if nummer not in gevonden:
                gevonden[
                    nummer
                ] = {
                    "kamerstuknummer": (
                        nummer
                    ),
                    "gevonden_via": [],
                    "originele_teksten": [],
                    "contexten": [],
                    "automatisch_geagendeerd": True,
                }

            gevonden[
                nummer
            ][
                "gevonden_via"
            ].append(
                veldnaam
            )

            gevonden[
                nummer
            ][
                "originele_teksten"
            ].append(
                extractie[
                    "originele_tekst"
                ]
            )

            gevonden[
                nummer
            ][
                "contexten"
            ].append(
                extractie[
                    "context"
                ]
            )

    for item in gevonden.values():
        item[
            "gevonden_via"
        ] = list(
            dict.fromkeys(
                item[
                    "gevonden_via"
                ]
            )
        )

        item[
            "originele_teksten"
        ] = list(
            dict.fromkeys(
                item[
                    "originele_teksten"
                ]
            )
        )

        item[
            "contexten"
        ] = list(
            dict.fromkeys(
                item[
                    "contexten"
                ]
            )
        )

    resultaat_inbreng[
        "kamerstuknummers_tekst"
    ] = list(
        gevonden.values()
    )

    return resultaat_inbreng


# ============================================================
# Diagnostische hulpmiddelen
# ============================================================

def get_zaak_kamerstuknummers(
    inbreng,
):
    """
    Verzamelt de nummers uit de gestructureerde zaakroute.
    """

    nummers = []

    for zaak in inbreng.get(
        "zaken",
        [],
    ):
        nummers.extend(
            zaak.get(
                "kamerstuknummers",
                [],
            )
        )

    return list(
        dict.fromkeys(
            nummers
        )
    )


def get_tekst_kamerstuknummers(
    inbreng,
):
    """
    Geeft de nummers uit onderwerp en titel.
    """

    return [
        item[
            "kamerstuknummer"
        ]
        for item in inbreng.get(
            "kamerstuknummers_tekst",
            [],
        )
    ]


def print_diagnostiek(
    inbreng,
):
    """
    Toont de resultaten uit de zaakroute en tekstvelden.
    """

    print()
    print("=" * 80)

    print(
        f"Document-ID    : "
        f"{inbreng.get('document_id')}"
    )

    print(
        f"Documentnummer : "
        f"{inbreng.get('documentnummer')}"
    )

    print(
        f"Onderwerp      : "
        f"{inbreng.get('onderwerp')}"
    )

    print(
        f"Titel          : "
        f"{inbreng.get('titel')}"
    )

    zaaknummers = get_zaak_kamerstuknummers(
        inbreng
    )

    tekstnummers = get_tekst_kamerstuknummers(
        inbreng
    )

    print()

    print(
        "Via zaak       : "
        + (
            ", ".join(
                zaaknummers
            )
            if zaaknummers
            else "NIETS"
        )
    )

    print(
        "Via tekst      : "
        + (
            ", ".join(
                tekstnummers
            )
            if tekstnummers
            else "NIETS"
        )
    )

    overlap = sorted(
        set(
            zaaknummers
        )
        & set(
            tekstnummers
        )
    )

    alleen_zaak = sorted(
        set(
            zaaknummers
        )
        - set(
            tekstnummers
        )
    )

    alleen_tekst = sorted(
        set(
            tekstnummers
        )
        - set(
            zaaknummers
        )
    )

    print(
        "Overlap        : "
        + (
            ", ".join(
                overlap
            )
            if overlap
            else "GEEN"
        )
    )

    if alleen_zaak:
        print(
            "Alleen zaak    : "
            + ", ".join(
                alleen_zaak
            )
        )

    if alleen_tekst:
        print(
            "Alleen tekst   : "
            + ", ".join(
                alleen_tekst
            )
        )

    details = inbreng.get(
        "kamerstuknummers_tekst",
        [],
    )

    if details:
        print()
        print(
            "Tekstdetails:"
        )

        for detail in details:
            print(
                f"  "
                f"{detail['kamerstuknummer']}"
            )

            print(
                "    gevonden via : "
                + ", ".join(
                    detail[
                        "gevonden_via"
                    ]
                )
            )

            print(
                "    context       : "
                + ", ".join(
                    detail[
                        "contexten"
                    ]
                )
            )

            print(
                "    origineel     : "
                + " | ".join(
                    detail[
                        "originele_teksten"
                    ]
                )
            )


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
            f"{INPUT_PATH}. "
            "Voer eerst src/get_inbrengen.py en daarna "
            "src/filter_active_inbrengen.py uit."
        )

    with INPUT_PATH.open(
        "r",
        encoding="utf-8",
    ) as bestand:
        inbrengen = json.load(
            bestand
        )

    if not isinstance(
        inbrengen,
        list,
    ):
        raise TypeError(
            f"{INPUT_PATH} moet op hoofdniveau "
            "een JSON-lijst bevatten."
        )

    print(
        f"Actieve inbrengen ingelezen: "
        f"{len(inbrengen)}"
    )

    resultaten = []

    for index, inbreng in enumerate(
        inbrengen,
        start=1,
    ):
        print()
        print(
            f"[{index}/{len(inbrengen)}] "
            "Kamerstuknummers analyseren..."
        )

        verwerkt = verwerk_inbreng(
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

    if not OUTPUT_PATH.exists():
        raise RuntimeError(
            f"Outputbestand is niet aangemaakt: "
            f"{OUTPUT_PATH}"
        )

    print()
    print("=" * 80)

    print(
        f"Klaar. {len(resultaten)} actieve inbrengen "
        f"opgeslagen in {OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
