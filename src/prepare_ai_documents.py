import io
import json
import tempfile
from pathlib import Path

from pypdf import PdfReader

from extract_eerste_pagina import (
    download_document,
    bepaal_bestandsformaat,
    converteer_word_naar_pdf,
)


# ============================================================
# Configuratie
# ============================================================

INPUT_PATH = Path(
    "data/ai_candidates.json"
)

OUTPUT_PATH = Path(
    "data/ai_documents.json"
)

# Veiligheidsgrens voor uitzonderlijk grote documenten.
MAX_PAGINAS = 250

# Geen inhoud afkappen in deze voorbereidingsstap.
# De modelstap kan later zo nodig gericht chunking toepassen.
MAX_TEKST_LENGTE = None


# ============================================================
# Volledige PDF uitlezen
# ============================================================

def extract_volledige_pdftekst(pdf_content):
    """
    Extraheert tekst van alle pagina's uit een PDF.

    De pagina-indeling blijft expliciet herkenbaar in de
    opgeslagen tekst, zodat later ook kan worden vastgesteld
    waar bewijsfragmenten vandaan komen.
    """

    reader = PdfReader(
        io.BytesIO(pdf_content)
    )

    aantal_paginas = len(
        reader.pages
    )

    if aantal_paginas == 0:
        return {
            "tekst": "",
            "aantal_paginas": 0,
            "paginas_met_tekst": 0,
        }

    if aantal_paginas > MAX_PAGINAS:
        raise RuntimeError(
            f"Document heeft {aantal_paginas} pagina's; "
            f"maximum is {MAX_PAGINAS}."
        )

    pagina_teksten = []
    paginas_met_tekst = 0

    for index, pagina in enumerate(
        reader.pages,
        start=1,
    ):
        tekst = pagina.extract_text(
            extraction_mode="layout",
            layout_mode_space_vertically=True,
            layout_mode_strip_rotated=False,
        )

        tekst = tekst or ""

        if tekst.strip():
            paginas_met_tekst += 1

        pagina_teksten.append(
            (
                f"\n\n===== PAGINA {index} =====\n\n"
                f"{tekst.strip()}"
            )
        )

    volledige_tekst = "".join(
        pagina_teksten
    ).strip()

    if (
        MAX_TEKST_LENGTE is not None
        and len(volledige_tekst)
        > MAX_TEKST_LENGTE
    ):
        volledige_tekst = (
            volledige_tekst[
                :MAX_TEKST_LENGTE
            ]
        )

    return {
        "tekst": volledige_tekst,
        "aantal_paginas": aantal_paginas,
        "paginas_met_tekst": paginas_met_tekst,
    }


# ============================================================
# Eén document volledig verwerken
# ============================================================

def verwerk_document(document_id):
    """
    Downloadt één document en extraheert de volledige tekst.

    Ondersteund:
        PDF
        DOCX
        DOC

    Word-documenten worden eerst via LibreOffice naar PDF
    gerenderd, net zoals bij onze pagina-1-extractie.
    """

    resultaat = {
        "document_id": document_id,
        "status": None,
        "bronformaat": None,
        "verwerkingsroute": None,
        "aantal_paginas": 0,
        "paginas_met_tekst": 0,
        "tekst": None,
        "tekens": 0,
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
                prefix="so-ai-"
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

            resultaat[
                "fout"
            ] = (
                "Document is niet herkend als "
                "PDF, DOCX of DOC."
            )

            return resultaat

        extractie = extract_volledige_pdftekst(
            pdf_content
        )

        tekst = extractie[
            "tekst"
        ]

        resultaat[
            "aantal_paginas"
        ] = extractie[
            "aantal_paginas"
        ]

        resultaat[
            "paginas_met_tekst"
        ] = extractie[
            "paginas_met_tekst"
        ]

        resultaat[
            "tekst"
        ] = tekst

        resultaat[
            "tekens"
        ] = len(
            tekst
        )

        if tekst.strip():
            resultaat[
                "status"
            ] = "ok"

        else:
            resultaat[
                "status"
            ] = "geen_tekst"

        return resultaat

    except Exception as exc:
        resultaat[
            "status"
        ] = "verwerkingsfout"

        resultaat[
            "fout"
        ] = (
            f"{type(exc).__name__}: {exc}"
        )

        return resultaat


# ============================================================
# Unieke documenten verzamelen
# ============================================================

def verzamel_document_ids(records):
    """
    Verzamelt alle unieke inbreng- en verslagdocumenten die
    werkelijk voor AI-beoordeling geselecteerd zijn.

    Inbrengen zonder kandidaat worden niet integraal
    gedownload.
    """

    document_ids = []

    for record in records:
        kandidaten = record.get(
            "kandidaten",
            [],
        )

        if not kandidaten:
            continue

        inbreng_id = record.get(
            "inbreng_document_id"
        )

        if (
            inbreng_id
            and inbreng_id not in document_ids
        ):
            document_ids.append(
                inbreng_id
            )

        for kandidaat in kandidaten:
            verslag_id = kandidaat.get(
                "verslag_document_id"
            )

            if (
                verslag_id
                and verslag_id not in document_ids
            ):
                document_ids.append(
                    verslag_id
                )

    return document_ids


# ============================================================
# AI-paren opbouwen
# ============================================================

def bouw_paren(
    records,
    documentteksten,
):
    """
    Maakt de daadwerkelijke kandidaatparen.

    De volledige teksten worden niet in ieder paar gedupliceerd.
    Het paar verwijst via Document-ID naar documentteksten.
    """

    paren = []

    for record in records:
        kandidaten = record.get(
            "kandidaten",
            [],
        )

        if not kandidaten:
            continue

        inbreng_id = record.get(
            "inbreng_document_id"
        )

        inbreng_document = documentteksten.get(
            inbreng_id
        )

        for kandidaat in kandidaten:
            verslag_id = kandidaat.get(
                "verslag_document_id"
            )

            verslag_document = documentteksten.get(
                verslag_id
            )

            inbreng_ok = (
                inbreng_document is not None
                and inbreng_document.get(
                    "status"
                ) == "ok"
            )

            verslag_ok = (
                verslag_document is not None
                and verslag_document.get(
                    "status"
                ) == "ok"
            )

            if inbreng_ok and verslag_ok:
                status = "klaar_voor_ai"

            else:
                status = (
                    "documenttekst_onvolledig"
                )

            paren.append(
                {
                    "inbreng_document_id": (
                        inbreng_id
                    ),
                    "inbreng_datum": record.get(
                        "inbreng_datum"
                    ),
                    "inbreng_onderwerp": record.get(
                        "inbreng_onderwerp"
                    ),
                    "voortouwcommissies": (
                        record.get(
                            "voortouwcommissies",
                            [],
                        )
                    ),
                    "verslag_document_id": (
                        verslag_id
                    ),
                    "verslag_documentnummer": (
                        kandidaat.get(
                            "verslag_documentnummer"
                        )
                    ),
                    "verslag_datum": (
                        kandidaat.get(
                            "verslag_datum"
                        )
                    ),
                    "verslag_titel": (
                        kandidaat.get(
                            "verslag_titel"
                        )
                    ),
                    "verslag_onderwerp": (
                        kandidaat.get(
                            "verslag_onderwerp"
                        )
                    ),
                    "kandidaatscore": (
                        kandidaat.get(
                            "kandidaatscore"
                        )
                    ),
                    "status": status,
                }
            )

    return paren


# ============================================================
# Diagnostiek
# ============================================================

def print_document_diagnostiek(
    document,
):
    print(
        f"  Formaat : "
        f"{document.get('bronformaat')}"
    )

    print(
        f"  Route   : "
        f"{document.get('verwerkingsroute')}"
    )

    print(
        f"  Status  : "
        f"{document.get('status')}"
    )

    print(
        f"  Pagina's: "
        f"{document.get('aantal_paginas')}"
    )

    print(
        f"  Tekstpg.: "
        f"{document.get('paginas_met_tekst')}"
    )

    print(
        f"  Tekens  : "
        f"{document.get('tekens')}"
    )

    if document.get(
        "fout"
    ):
        print(
            f"  Fout    : "
            f"{document.get('fout')}"
        )


# ============================================================
# Main
# ============================================================

def main():
    if not INPUT_PATH.exists():
        raise FileNotFoundError(
            f"Inputbestand ontbreekt: "
            f"{INPUT_PATH}. "
            "Voer eerst "
            "src/build_ai_candidates.py uit."
        )

    with INPUT_PATH.open(
        "r",
        encoding="utf-8",
    ) as bestand:
        records = json.load(
            bestand
        )

    geselecteerde_records = [
        record
        for record in records
        if record.get(
            "kandidaten"
        )
    ]

    document_ids = verzamel_document_ids(
        geselecteerde_records
    )

    print(
        f"Inbrengen met kandidaat: "
        f"{len(geselecteerde_records)}"
    )

    print(
        f"Unieke documenten te verwerken: "
        f"{len(document_ids)}"
    )

    documentteksten = {}

    for index, document_id in enumerate(
        document_ids,
        start=1,
    ):
        print()
        print("=" * 80)

        print(
            f"[{index}/{len(document_ids)}] "
            f"Volledig document verwerken: "
            f"{document_id}"
        )

        resultaat = verwerk_document(
            document_id
        )

        documentteksten[
            document_id
        ] = resultaat

        print_document_diagnostiek(
            resultaat
        )

    paren = bouw_paren(
        records=geselecteerde_records,
        documentteksten=documentteksten,
    )

    output = {
        "documentteksten": (
            documentteksten
        ),
        "paren": paren,
    }

    OUTPUT_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with OUTPUT_PATH.open(
        "w",
        encoding="utf-8",
    ) as bestand:
        json.dump(
            output,
            bestand,
            ensure_ascii=False,
            indent=2,
        )

    documenten_ok = sum(
        1
        for document in (
            documentteksten.values()
        )
        if document.get(
            "status"
        ) == "ok"
    )

    klaar_voor_ai = sum(
        1
        for paar in paren
        if paar.get(
            "status"
        ) == "klaar_voor_ai"
    )

    print()
    print("=" * 80)
    print("SAMENVATTING")
    print("=" * 80)

    print(
        f"geselecteerde_inbrengen: "
        f"{len(geselecteerde_records)}"
    )

    print(
        f"unieke_documenten: "
        f"{len(documentteksten)}"
    )

    print(
        f"documenten_ok: "
        f"{documenten_ok}"
    )

    print(
        f"paren: "
        f"{len(paren)}"
    )

    print(
        f"paren_klaar_voor_ai: "
        f"{klaar_voor_ai}"
    )

    print(
        f"paren_met_documentprobleem: "
        f"{len(paren) - klaar_voor_ai}"
    )

    print()
    print(
        f"Klaar. AI-documenten opgeslagen in "
        f"{OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
