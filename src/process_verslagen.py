import json
from pathlib import Path

from extract_kamerstuknummers import (
    extract_kamerstuknummers,
    extract_documentkop_kamerstuknummer,
)

from extract_eerste_pagina import (
    download_document,
    bepaal_bestandsformaat,
    converteer_word_naar_pdf,
    extract_eerste_pagina_pdf,
)

from combine_kamerstuknummers import (
    verwijder_onvolledige_deelmatches,
)

import tempfile


# ============================================================
# Configuratie
# ============================================================

INPUT_PATH = Path(
    "data/verslagen.json"
)

OUTPUT_PATH = Path(
    "data/verslagen_verwerkt.json"
)


# ============================================================
# Nummerextractie uit Titel / Onderwerp
# ============================================================

def extract_uit_metadata(verslag):
    """
    Zoekt Kamerstuknummers in Onderwerp en Titel.

    Dezelfde extractor wordt gebruikt als bij de inbrengen.
    """

    gevonden = {}

    for veldnaam in (
        "onderwerp",
        "titel",
    ):
        tekst = verslag.get(
            veldnaam
        )

        if not tekst:
            continue

        extracties = extract_kamerstuknummers(
            tekst,
            context_hint=veldnaam,
        )

        documentkop = (
            extract_documentkop_kamerstuknummer(
                tekst
            )
        )

        if documentkop:
            extracties.insert(
                0,
                documentkop
            )

        for extractie in extracties:
            nummer = extractie.get(
                "kamerstuknummer"
            )

            if not nummer:
                continue

            if nummer not in gevonden:
                gevonden[nummer] = {
                    "kamerstuknummer": nummer,
                    "gevonden_via": [],
                    "originele_teksten": [],
                }

            gevonden[
                nummer
            ]["gevonden_via"].append(
                veldnaam
            )

            gevonden[
                nummer
            ]["originele_teksten"].append(
                extractie.get(
                    "originele_tekst"
                )
            )

    for item in gevonden.values():
        item["gevonden_via"] = list(
            dict.fromkeys(
                item["gevonden_via"]
            )
        )

        item["originele_teksten"] = [
            tekst
            for tekst in dict.fromkeys(
                item["originele_teksten"]
            )
            if tekst
        ]

    return list(
        gevonden.values()
    )


# ============================================================
# Eerste pagina verwerken
# ============================================================

def verwerk_eerste_pagina(
    verslag,
):
    """
    Downloadt het verslag, converteert DOC/DOCX zo nodig naar
    PDF en leest uitsluitend pagina 1.

    Voetnoten worden wel uitgelezen, maar niet als automatische
    matchidentifier gebruikt.
    """

    document_id = verslag.get(
        "document_id"
    )

    resultaat = {
        "status": None,
        "bronformaat": None,
        "verwerkingsroute": None,
        "tekst": None,
        "kamerstuknummers": [],
        "contextuele_verwijzingen": [],
        "fout": None,
    }

    if not document_id:
        resultaat[
            "status"
        ] = "geen_document_id"

        return resultaat

    try:
        gedownload = download_document(
            document_id
        )

        content = gedownload[
            "content"
        ]

        formaat = bepaal_bestandsformaat(
            content=content,
            content_type=gedownload.get(
                "content_type",
                "",
            ),
            content_disposition=gedownload.get(
                "content_disposition",
                "",
            ),
        )

        resultaat[
            "bronformaat"
        ] = formaat

        if formaat == "pdf":
            pdf_content = content

            resultaat[
                "verwerkingsroute"
            ] = "pdf_rechtstreeks"

        elif formaat in {
            "doc",
            "docx",
        }:
            with tempfile.TemporaryDirectory(
                prefix="so-verslag-"
            ) as tijdelijke_map:
                conversie = (
                    converteer_word_naar_pdf(
                        content=content,
                        bestandsformaat=formaat,
                        werkmap=Path(
                            tijdelijke_map
                        ),
                    )
                )

                pdf_content = conversie[
                    "pdf_content"
                ]

            resultaat[
                "verwerkingsroute"
            ] = (
                f"{formaat}_via_"
                "libreoffice_naar_pdf"
            )

        else:
            resultaat[
                "status"
            ] = "onbekend_bestandsformaat"

            return resultaat

        tekst = extract_eerste_pagina_pdf(
            pdf_content
        )

        resultaat[
            "tekst"
        ] = tekst

        if not tekst.strip():
            resultaat[
                "status"
            ] = "geen_tekst"

            return resultaat

        extracties = extract_kamerstuknummers(
            tekst
        )

        automatisch = {}
        contextueel = {}

        for extractie in extracties:
            nummer = extractie.get(
                "kamerstuknummer"
            )

            if not nummer:
                continue

            item = {
                "kamerstuknummer": nummer,
                "gevonden_via": (
                    "eerste_pagina"
                ),
                "context": extractie.get(
                    "context"
                ),
                "originele_tekst": (
                    extractie.get(
                        "originele_tekst"
                    )
                ),
            }

            if extractie.get(
                "automatisch_geagendeerd",
                False,
            ):
                automatisch[
                    nummer
                ] = item

            else:
                contextueel[
                    nummer
                ] = item

        resultaat[
            "kamerstuknummers"
        ] = list(
            automatisch.values()
        )

        resultaat[
            "contextuele_verwijzingen"
        ] = list(
            contextueel.values()
        )

        resultaat[
            "status"
        ] = "ok"

        return resultaat

    except Exception as exc:
        resultaat[
            "status"
        ] = "verwerkingsfout"

        resultaat[
            "fout"
        ] = (
            f"{type(exc).__name__}: "
            f"{exc}"
        )

        return resultaat


# ============================================================
# Metadata + pagina combineren
# ============================================================

def combineer_nummers(
    metadata_nummers,
    eerste_pagina,
):
    """
    Maakt één unieke verzameling Kamerstuknummers uit:

    - Titel/Onderwerp
    - eerste pagina

    Voetnootverwijzingen worden niet in deze automatische
    verzameling opgenomen.
    """

    gecombineerd = {}

    for item in metadata_nummers:
        nummer = item.get(
            "kamerstuknummer"
        )

        if not nummer:
            continue

        if nummer not in gecombineerd:
            gecombineerd[nummer] = {
                "kamerstuknummer": nummer,
                "gevonden_via": [],
            }

        gecombineerd[
            nummer
        ]["gevonden_via"].extend(
            item.get(
                "gevonden_via",
                [],
            )
        )

    for item in eerste_pagina.get(
        "kamerstuknummers",
        [],
    ):
        nummer = item.get(
            "kamerstuknummer"
        )

        if not nummer:
            continue

        if nummer not in gecombineerd:
            gecombineerd[nummer] = {
                "kamerstuknummer": nummer,
                "gevonden_via": [],
            }

        gecombineerd[
            nummer
        ]["gevonden_via"].append(
            "eerste_pagina"
        )

    for item in gecombineerd.values():
        item[
            "gevonden_via"
        ] = list(
            dict.fromkeys(
                item["gevonden_via"]
            )
        )

    # De bestaande helper verwacht dezelfde basisstructuur
    # als onze kandidaatdictionary. We vullen daarom tijdelijk
    # de benodigde velden aan.
    kandidaten_voor_filter = {}

    for nummer, item in gecombineerd.items():
        kandidaten_voor_filter[
            nummer
        ] = {
            "kamerstuknummer": nummer,
            "gevonden_via": item[
                "gevonden_via"
            ],
            "contexten": [],
            "originele_teksten": [],
            "automatisch_geagendeerd": True,
        }

    kandidaten_voor_filter = (
        verwijder_onvolledige_deelmatches(
            kandidaten_voor_filter
        )
    )

    toegestane_nummers = set(
        kandidaten_voor_filter.keys()
    )

    gecombineerd = {
        nummer: item
        for nummer, item in gecombineerd.items()
        if nummer in toegestane_nummers
    }

    return list(
        gecombineerd.values()
    )

# ============================================================
# Eén verslag verwerken
# ============================================================

def verwerk_verslag(
    verslag,
):
    """
    Verwerkt één Verslag van een schriftelijk overleg.
    """

    resultaat = dict(
        verslag
    )

    metadata_nummers = (
        extract_uit_metadata(
            verslag
        )
    )

    eerste_pagina = (
        verwerk_eerste_pagina(
            verslag
        )
    )

    kandidaten = combineer_nummers(
        metadata_nummers=metadata_nummers,
        eerste_pagina=eerste_pagina,
    )

    resultaat[
        "kamerstuknummers_metadata"
    ] = metadata_nummers

    resultaat[
        "eerste_pagina"
    ] = eerste_pagina

    resultaat[
        "kamerstukkandidaten"
    ] = kandidaten

    resultaat[
        "geagendeerde_kamerstuknummers"
    ] = [
        item[
            "kamerstuknummer"
        ]
        for item in kandidaten
    ]

    return resultaat


# ============================================================
# Diagnostiek
# ============================================================

def print_diagnostiek(
    verslag,
):
    """
    Toont alleen de relevante uitkomst.
    """

    print()
    print("=" * 80)

    print(
        f"Documentnummer : "
        f"{verslag.get('documentnummer')}"
    )

    print(
        f"Datum          : "
        f"{verslag.get('datum')}"
    )

    print(
        f"Onderwerp      : "
        f"{verslag.get('onderwerp')}"
    )

    pagina = verslag.get(
        "eerste_pagina",
        {},
    )

    print(
        f"Bronformaat    : "
        f"{pagina.get('bronformaat')}"
    )

    print(
        f"Status pagina  : "
        f"{pagina.get('status')}"
    )

    print()
    print(
        "Kamerstuknummers:"
    )

    kandidaten = verslag.get(
        "kamerstukkandidaten",
        [],
    )

    if not kandidaten:
        print(
            "  NIETS"
        )

    for kandidaat in kandidaten:
        print(
            f"  "
            f"{kandidaat['kamerstuknummer']}"
        )

        print(
            "    via: "
            + ", ".join(
                kandidaat[
                    "gevonden_via"
                ]
            )
        )

    contextueel = pagina.get(
        "contextuele_verwijzingen",
        [],
    )

    if contextueel:
        print()
        print(
            "Alleen contextueel/voetnoot:"
        )

        for item in contextueel:
            print(
                f"  "
                f"{item.get('kamerstuknummer')}"
            )


# ============================================================
# Main
# ============================================================

def main():
    if not INPUT_PATH.exists():
        raise FileNotFoundError(
            f"Inputbestand ontbreekt: "
            f"{INPUT_PATH}. "
            "Voer eerst src/get_verslagen.py uit."
        )

    with INPUT_PATH.open(
        "r",
        encoding="utf-8",
    ) as bestand:
        verslagen = json.load(
            bestand
        )

    print(
        f"Gevonden: {len(verslagen)} verslagen"
    )

    resultaten = []

    for index, verslag in enumerate(
        verslagen,
        start=1,
    ):
        print()
        print(
            f"[{index}/{len(verslagen)}] "
            "Verslag verwerken..."
        )

        verwerkt = verwerk_verslag(
            verslag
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

    ok = sum(
        1
        for item in resultaten
        if item.get(
            "eerste_pagina",
            {},
        ).get("status") == "ok"
    )

    print()
    print("=" * 80)
    print("SAMENVATTING")
    print("=" * 80)

    print(
        f"verslagen: {len(resultaten)}"
    )

    print(
        f"pagina_ok: {ok}"
    )

    print(
        "met_kamerstuknummers: "
        + str(
            sum(
                1
                for item in resultaten
                if item.get(
                    "kamerstukkandidaten"
                )
            )
        )
    )

    print(
        "zonder_kamerstuknummers: "
        + str(
            sum(
                1
                for item in resultaten
                if not item.get(
                    "kamerstukkandidaten"
                )
            )
        )
    )

    print()
    print(
        f"Klaar. Resultaat opgeslagen in "
        f"{OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
