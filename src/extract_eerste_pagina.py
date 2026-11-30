import io
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import requests
from pypdf import PdfReader

from extract_kamerstuknummers import extract_kamerstuknummers


# ============================================================
# Configuratie
# ============================================================

ODATA_BASE_URL = (
    "https://gegevensmagazijn.tweedekamer.nl/OData/v4/2.0"
)

INPUT_PATH = Path(
    "data/inbrengen_met_tekstnummers.json"
)

OUTPUT_PATH = Path(
    "data/inbrengen_met_eerste_pagina.json"
)

TIMEOUT = 90

LIBREOFFICE_TIMEOUT = 120

# Om te voorkomen dat een uitzonderlijk grote of beschadigde
# PDF-pagina onbegrensd geheugen gebruikt.
MAX_CONTENT_STREAM_BYTES = 50 * 1024 * 1024


# ============================================================
# Document downloaden
# ============================================================

def download_document(document_id):
    """
    Downloadt het bestand dat bij een Document hoort via
    Document(<id>)/resource.

    Geeft de bestandsinhoud, Content-Type en Content-Disposition
    terug.
    """

    url = (
        f"{ODATA_BASE_URL}/"
        f"Document({document_id})/resource"
    )

    response = requests.get(
        url,
        timeout=TIMEOUT,
    )

    response.raise_for_status()

    return {
        "content": response.content,
        "content_type": response.headers.get(
            "Content-Type",
            "",
        ),
        "content_disposition": response.headers.get(
            "Content-Disposition",
            "",
        ),
    }


# ============================================================
# Bestandsformaat herkennen
# ============================================================

def bepaal_bestandsformaat(
    content,
    content_type="",
    content_disposition="",
):
    """
    Bepaalt of een gedownload bestand PDF, DOCX of DOC is.

    De herkenning gebruikt in deze volgorde:

    1. bestandsheader;
    2. Content-Type;
    3. bestandsnaam uit Content-Disposition.

    Mogelijke uitkomsten:
        pdf
        docx
        doc
        onbekend
    """

    content_type_lower = (
        content_type
        .split(";")[0]
        .strip()
        .lower()
    )

    disposition_lower = (
        content_disposition.lower()
    )

    # PDF-magic bytes.
    if content.startswith(b"%PDF"):
        return "pdf"

    # Oud binair Microsoft Office Compound File-formaat.
    # Dit is de gebruikelijke header van een klassiek .doc-bestand.
    if content.startswith(
        bytes.fromhex("D0CF11E0A1B11AE1")
    ):
        return "doc"

    # DOCX is intern een ZIP-container.
    # Eerst de specifieke MIME-/bestandsnaaminformatie bekijken.
    if content.startswith(b"PK"):
        if (
            "wordprocessingml.document"
            in content_type_lower
            or ".docx" in disposition_lower
        ):
            return "docx"

        # Als Content-Type generiek is, controleren we de
        # interne DOCX-structuur.
        if is_docx_container(content):
            return "docx"

    if content_type_lower == "application/pdf":
        return "pdf"

    if content_type_lower in {
        "application/msword",
        "application/doc",
        "application/vnd.ms-word",
    }:
        return "doc"

    if content_type_lower == (
        "application/vnd.openxmlformats-officedocument."
        "wordprocessingml.document"
    ):
        return "docx"

    if ".docx" in disposition_lower:
        return "docx"

    if ".doc" in disposition_lower:
        return "doc"

    if ".pdf" in disposition_lower:
        return "pdf"

    return "onbekend"


def is_docx_container(content):
    """
    Controleert of een ZIP-bestand de kenmerkende bestanden
    van een DOCX bevat.
    """

    import zipfile

    try:
        with zipfile.ZipFile(
            io.BytesIO(content)
        ) as archief:
            namen = set(
                archief.namelist()
            )

            return (
                "[Content_Types].xml" in namen
                and "word/document.xml" in namen
            )

    except zipfile.BadZipFile:
        return False


# ============================================================
# LibreOffice controleren
# ============================================================

def controleer_libreoffice():
    """
    Controleert of LibreOffice/soffice beschikbaar is.
    """

    executable = shutil.which("soffice")

    if not executable:
        executable = shutil.which("libreoffice")

    if not executable:
        raise RuntimeError(
            "LibreOffice is niet geïnstalleerd of "
            "'soffice' staat niet in PATH."
        )

    return executable


# ============================================================
# Word naar PDF converteren
# ============================================================

def converteer_word_naar_pdf(
    content,
    bestandsformaat,
    werkmap,
):
    """
    Converteert een DOC- of DOCX-bestand headless naar PDF.

    Het resultaat is de binaire inhoud van de gegenereerde PDF.
    """

    if bestandsformaat not in {
        "doc",
        "docx",
    }:
        raise ValueError(
            "Alleen DOC en DOCX kunnen via deze functie "
            "worden geconverteerd."
        )

    executable = controleer_libreoffice()

    input_path = (
        werkmap
        / f"bronbestand.{bestandsformaat}"
    )

    input_path.write_bytes(content)

    output_map = werkmap / "pdf"

    output_map.mkdir(
        parents=True,
        exist_ok=True,
    )

    # Een afzonderlijk LibreOffice-profiel voorkomt conflicten
    # met andere LibreOffice-processen.
    profielmap = werkmap / "libreoffice-profiel"

    profielmap.mkdir(
        parents=True,
        exist_ok=True,
    )

    profiel_uri = profielmap.resolve().as_uri()

    opdracht = [
        executable,
        "--headless",
        "--nologo",
        "--nodefault",
        "--nofirststartwizard",
        f"-env:UserInstallation={profiel_uri}",
        "--convert-to",
        "pdf:writer_pdf_Export",
        "--outdir",
        str(output_map),
        str(input_path),
    ]

    resultaat = subprocess.run(
        opdracht,
        capture_output=True,
        text=True,
        timeout=LIBREOFFICE_TIMEOUT,
        check=False,
    )

    pdf_path = (
        output_map
        / f"{input_path.stem}.pdf"
    )

    if resultaat.returncode != 0:
        raise RuntimeError(
            "LibreOffice-conversie mislukt. "
            f"Exitcode: {resultaat.returncode}. "
            f"STDOUT: {resultaat.stdout.strip()} "
            f"STDERR: {resultaat.stderr.strip()}"
        )

    if not pdf_path.exists():
        raise RuntimeError(
            "LibreOffice rapporteerde geen harde fout, "
            "maar de verwachte PDF ontbreekt. "
            f"STDOUT: {resultaat.stdout.strip()} "
            f"STDERR: {resultaat.stderr.strip()}"
        )

    pdf_content = pdf_path.read_bytes()

    if not pdf_content.startswith(b"%PDF"):
        raise RuntimeError(
            "Het door LibreOffice gegenereerde bestand "
            "is geen herkenbare PDF."
        )

    return {
        "pdf_content": pdf_content,
        "conversie_stdout": resultaat.stdout.strip(),
        "conversie_stderr": resultaat.stderr.strip(),
    }


# ============================================================
# Eerste PDF-pagina uitlezen
# ============================================================

def extract_eerste_pagina_pdf(pdf_content):
    """
    Extraheert alle beschikbare tekstobjecten van pagina 1.

    Omdat het volledige gerenderde paginavlak wordt gelezen,
    worden ook voetnoten, kopteksten en voetteksten meegenomen
    voor zover zij als tekstobjecten op pagina 1 aanwezig zijn.
    """

    reader = PdfReader(
        io.BytesIO(pdf_content)
    )

    if len(reader.pages) == 0:
        return ""

    pagina = reader.pages[0]

    contents = pagina.get_contents()

    if contents is not None:
        content_stream = contents.get_data()

        if (
            len(content_stream)
            > MAX_CONTENT_STREAM_BYTES
        ):
            raise RuntimeError(
                "De content stream van pagina 1 is groter "
                f"dan {MAX_CONTENT_STREAM_BYTES} bytes."
            )

    # Layoutmodus houdt de horizontale en verticale plaatsing
    # beter intact dan de standaardextractie.
    tekst = pagina.extract_text(
        extraction_mode="layout",
        layout_mode_space_vertically=True,
        layout_mode_strip_rotated=False,
    )

    return tekst or ""


# ============================================================
# Kamerstuknummers uit pagina 1 halen
# ============================================================

def maak_pagina_kamerstukresultaten(tekst):
    """
    Gebruikt de gedeelde extractor om Kamerstuknummers uit
    pagina 1 te halen.

    Alle gevonden verwijzingen worden bewaard.

    Verwijzingen uit een herkenbare voetnoot krijgen
    automatisch_geagendeerd = false en worden dus later niet
    zonder aanvullende bevestiging als geagendeerde zaak
    gebruikt.
    """

    extracties = extract_kamerstuknummers(
        tekst
    )

    resultaten = []

    for extractie in extracties:
        resultaten.append(
            {
                "kamerstuknummer": extractie[
                    "kamerstuknummer"
                ],
                "gevonden_via": [
                    "eerste_pagina"
                ],
                "context": extractie[
                    "context"
                ],
                "automatisch_geagendeerd": (
                    extractie[
                        "automatisch_geagendeerd"
                    ]
                ),
                "originele_tekst": extractie[
                    "originele_tekst"
                ],
                "regel": extractie[
                    "regel"
                ],
                "patroon": extractie[
                    "patroon"
                ],
            }
        )

    return resultaten

# ============================================================
# Eén inbreng verwerken
# ============================================================

def verwerk_inbreng(inbreng):
    """
    Downloadt het document, herkent PDF/DOCX/DOC, converteert
    Word-documenten naar PDF en extraheert pagina 1.
    """

    resultaat = dict(inbreng)

    resultaat["eerste_pagina"] = {
        "status": None,
        "bronformaat": None,
        "verwerkingsroute": None,
        "content_type": None,
        "content_disposition": None,
        "tekst": None,
        "kamerstuknummers": [],
        "fout": None,
        "conversie_stdout": None,
        "conversie_stderr": None,
    }

    document_id = inbreng.get(
        "document_id"
    )

    if not document_id:
        resultaat["eerste_pagina"][
            "status"
        ] = "geen_document_id"

        return resultaat

    try:
        gedownload = download_document(
            document_id
        )

    except requests.RequestException as exc:
        resultaat["eerste_pagina"][
            "status"
        ] = "download_fout"

        resultaat["eerste_pagina"][
            "fout"
        ] = str(exc)

        return resultaat

    content = gedownload["content"]
    content_type = gedownload[
        "content_type"
    ]
    content_disposition = gedownload[
        "content_disposition"
    ]

    resultaat["eerste_pagina"][
        "content_type"
    ] = content_type

    resultaat["eerste_pagina"][
        "content_disposition"
    ] = content_disposition

    bestandsformaat = bepaal_bestandsformaat(
        content=content,
        content_type=content_type,
        content_disposition=content_disposition,
    )

    resultaat["eerste_pagina"][
        "bronformaat"
    ] = bestandsformaat

    try:
        if bestandsformaat == "pdf":
            pdf_content = content

            resultaat["eerste_pagina"][
                "verwerkingsroute"
            ] = "pdf_rechtstreeks"

        elif bestandsformaat in {
            "doc",
            "docx",
        }:
            with tempfile.TemporaryDirectory(
                prefix="so-monitor-"
            ) as tijdelijke_map:
                werkmap = Path(
                    tijdelijke_map
                )

                conversie = (
                    converteer_word_naar_pdf(
                        content=content,
                        bestandsformaat=bestandsformaat,
                        werkmap=werkmap,
                    )
                )

                pdf_content = conversie[
                    "pdf_content"
                ]

                resultaat["eerste_pagina"][
                    "conversie_stdout"
                ] = conversie[
                    "conversie_stdout"
                ]

                resultaat["eerste_pagina"][
                    "conversie_stderr"
                ] = conversie[
                    "conversie_stderr"
                ]

            resultaat["eerste_pagina"][
                "verwerkingsroute"
            ] = (
                f"{bestandsformaat}_via_"
                "libreoffice_naar_pdf"
            )

        else:
            resultaat["eerste_pagina"][
                "status"
            ] = "onbekend_bestandsformaat"

            resultaat["eerste_pagina"][
                "fout"
            ] = (
                "Het bestand is niet herkend als "
                "PDF, DOCX of DOC."
            )

            return resultaat

        tekst = extract_eerste_pagina_pdf(
            pdf_content
        )

    except subprocess.TimeoutExpired:
        resultaat["eerste_pagina"][
            "status"
        ] = "conversie_timeout"

        resultaat["eerste_pagina"][
            "fout"
        ] = (
            "LibreOffice-conversie duurde langer "
            f"dan {LIBREOFFICE_TIMEOUT} seconden."
        )

        return resultaat

    except Exception as exc:
        resultaat["eerste_pagina"][
            "status"
        ] = "verwerkingsfout"

        resultaat["eerste_pagina"][
            "fout"
        ] = (
            f"{type(exc).__name__}: {exc}"
        )

        return resultaat

    resultaat["eerste_pagina"][
        "tekst"
    ] = tekst

    if not tekst.strip():
        resultaat["eerste_pagina"][
            "status"
        ] = "geen_tekst"

        return resultaat

    kamerstuknummers = (
        maak_pagina_kamerstukresultaten(
            tekst
        )
    )

    resultaat["eerste_pagina"][
        "kamerstuknummers"
    ] = kamerstuknummers

    resultaat["eerste_pagina"][
        "status"
    ] = "ok"

    return resultaat


# ============================================================
# Diagnostische hulpmiddelen
# ============================================================

def get_nummers_via_zaak(inbreng):
    """
    Geeft de in stap 1b via de zaak gevonden Kamerstuknummers.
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
        dict.fromkeys(nummers)
    )


def get_nummers_via_titel_onderwerp(inbreng):
    """
    Geeft de in stap 2a gevonden Kamerstuknummers.
    """

    return [
        item["kamerstuknummer"]
        for item in inbreng.get(
            "kamerstuknummers_tekst",
            [],
        )
    ]


def get_nummers_eerste_pagina(inbreng):
    """
    Geeft alleen pagina-1-verwijzingen die automatisch als
    geagendeerde zaak mogen worden gebruikt.

    Voetnootverwijzingen blijven wel in de JSON bewaard.
    """

    eerste_pagina = inbreng.get(
        "eerste_pagina",
        {},
    )

    return [
        item["kamerstuknummer"]
        for item in eerste_pagina.get(
            "kamerstuknummers",
            [],
        )
        if item.get(
            "automatisch_geagendeerd",
            False,
        )
    ]

def get_voetnootnummers_eerste_pagina(inbreng):
    """
    Geeft apart de op pagina 1 gevonden voetnootverwijzingen.
    """

    eerste_pagina = inbreng.get(
        "eerste_pagina",
        {},
    )

    return [
        item["kamerstuknummer"]
        for item in eerste_pagina.get(
            "kamerstuknummers",
            [],
        )
        if item.get("context") == "voetnoot"
    ]

def print_lijst(label, waarden):
    """
    Print een lijst compact voor de Actions-log.
    """

    print(
        f"{label:<19}: "
        + (
            ", ".join(waarden)
            if waarden
            else "NIETS"
        )
    )


def print_diagnostiek(inbreng):
    """
    Toont de verwerking en de drie onafhankelijke routes.
    """

    eerste_pagina = inbreng.get(
        "eerste_pagina",
        {},
    )

    print()
    print("=" * 80)

    print(
        f"Document-ID        : "
        f"{inbreng.get('document_id')}"
    )

    print(
        f"Onderwerp          : "
        f"{inbreng.get('onderwerp')}"
    )

    print(
        f"Status             : "
        f"{eerste_pagina.get('status')}"
    )

    print(
        f"Bronformaat        : "
        f"{eerste_pagina.get('bronformaat')}"
    )

    print(
        f"Verwerkingsroute   : "
        f"{eerste_pagina.get('verwerkingsroute')}"
    )

    print(
        f"Content-Type       : "
        f"{eerste_pagina.get('content_type')}"
    )

    if eerste_pagina.get(
        "content_disposition"
    ):
        print(
            f"Bestandsinformatie : "
            f"{eerste_pagina.get('content_disposition')}"
        )

    if eerste_pagina.get("fout"):
        print(
            f"Fout               : "
            f"{eerste_pagina.get('fout')}"
        )

    print()

    print_lijst(
        "Via zaak",
        get_nummers_via_zaak(
            inbreng
        ),
    )

    print_lijst(
        "Via titel/onderwerp",
        get_nummers_via_titel_onderwerp(
            inbreng
        ),
    )

    print_lijst(
        "Via eerste pagina",
        get_nummers_eerste_pagina(
            inbreng
        ),
    )

    print_lijst(
        "Via voetnoten",
        get_voetnootnummers_eerste_pagina(
            inbreng
        ),
    )

    tekst = eerste_pagina.get(
        "tekst"
    )

    if tekst:
        print()
        print("--- BEGIN PAGINA 1 ---")
        print()

        print(tekst.strip())

        print()
        print("--- EINDE PAGINA 1 ---")


# ============================================================
# Samenvatting
# ============================================================

def maak_samenvatting(resultaten):
    """
    Telt de resultaten per status en bronformaat.
    """

    statussen = {}
    formaten = {}

    for inbreng in resultaten:
        eerste_pagina = inbreng.get(
            "eerste_pagina",
            {},
        )

        status = (
            eerste_pagina.get("status")
            or "onbekend"
        )

        formaat = (
            eerste_pagina.get("bronformaat")
            or "onbekend"
        )

        statussen[status] = (
            statussen.get(status, 0) + 1
        )

        formaten[formaat] = (
            formaten.get(formaat, 0) + 1
        )

    return {
        "statussen": statussen,
        "formaten": formaten,
    }


# ============================================================
# Main
# ============================================================

def main():
    print(
        f"Inlezen van {INPUT_PATH}..."
    )

    if not INPUT_PATH.exists():
        raise FileNotFoundError(
            f"Inputbestand ontbreekt: {INPUT_PATH}. "
            "Voer eerst "
            "src/extract_kamerstuknummers.py uit."
        )

    with INPUT_PATH.open(
        "r",
        encoding="utf-8",
    ) as bestand:
        inbrengen = json.load(
            bestand
        )

    print(
        f"Gevonden: {len(inbrengen)} inbrengen"
    )

    resultaten = []

    for index, inbreng in enumerate(
        inbrengen,
        start=1,
    ):
        print()
        print(
            f"[{index}/{len(inbrengen)}] "
            "Document verwerken..."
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

    samenvatting = maak_samenvatting(
        resultaten
    )

    print()
    print("=" * 80)
    print("SAMENVATTING")
    print("=" * 80)

    print()
    print("Per bronformaat:")

    for formaat, aantal in sorted(
        samenvatting["formaten"].items()
    ):
        print(
            f"  {formaat}: {aantal}"
        )

    print()
    print("Per status:")

    for status, aantal in sorted(
        samenvatting["statussen"].items()
    ):
        print(
            f"  {status}: {aantal}"
        )

    aantal_ok = samenvatting[
        "statussen"
    ].get(
        "ok",
        0,
    )

    print()
    print(
        f"Klaar. Eerste pagina succesvol verwerkt "
        f"voor {aantal_ok} van {len(resultaten)} "
        "documenten."
    )

    print(
        f"Resultaat opgeslagen in {OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
