import html
import json
import shutil
from datetime import datetime
from pathlib import Path


# ============================================================
# Configuratie
# ============================================================

INPUT_PATH = Path(
    "data/dashboard-data.json"
)

DOCS_DIR = Path(
    "docs"
)

OUTPUT_HTML_PATH = DOCS_DIR / (
    "index.html"
)

OUTPUT_DATA_PATH = DOCS_DIR / (
    "dashboard-data.json"
)


# ============================================================
# Helpers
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


def escape(
    waarde,
):
    """
    Veilige HTML-weergave.
    """

    if waarde is None:
        return ""

    return html.escape(
        str(
            waarde
        ),
        quote=True,
    )


def json_voor_script(
    data,
):
    """
    Zet JSON veilig in een HTML-scriptblok.

    '<' wordt escaped om te voorkomen dat inhoud uit de data
    per ongeluk een scriptblok kan beëindigen.
    """

    tekst = json.dumps(
        data,
        ensure_ascii=False,
        separators=(
            ",",
            ":",
        ),
    )

    return tekst.replace(
        "<",
        "\\u003c",
    )


def format_datum(
    waarde,
):
    """
    Zet een ISO-datum om naar DD-MM-YYYY wanneer mogelijk.
    """

    if not waarde:
        return ""

    tekst = str(
        waarde
    )

    try:
        datum = datetime.fromisoformat(
            tekst.replace(
                "Z",
                "+00:00",
            )
        )

        return datum.strftime(
            "%d-%m-%Y"
        )

    except ValueError:
        return tekst

def maak_document_url(
    documentnummer,
):
    """
    Maakt de publieke Tweede Kamer-URL voor een document.

    Voorbeeld:
        2025D44935
        ->
        https://www.tweedekamer.nl/kamerstukken/detail
        ?id=2025D44935&did=2025D44935
    """
    if not documentnummer:
        return None

    nummer = str(
        documentnummer
    ).strip()

    if not nummer:
        return None

    return (
        "https://www.tweedekamer.nl/"
        "kamerstukken/detail"
        f"?id={nummer}"
        f"&did={nummer}"
    )

# ============================================================
# Initiële HTML voor tabel
# ============================================================

def maak_tabelrij(
    overleg,
):
    """
    Maakt één tabelrij.

    JavaScript zal dezelfde records opnieuw renderen bij
    filteren en zoeken. Deze server-side beginweergave zorgt
    ervoor dat de pagina ook direct inhoud bevat.
    """

    dagen_open = overleg.get(
        "dagen_open"
    )

    categorie = overleg.get(
        "ouderdomscategorie",
        "datum_onbekend",
    )

    commissies = overleg.get(
        "commissies",
        [],
    )

    commissie_labels = []

    for commissie in commissies:
        if not isinstance(
            commissie,
            dict,
        ):
            continue

        label = (
            commissie.get(
                "afkorting"
            )
            or commissie.get(
                "naam"
            )
        )

        if label:
            commissie_labels.append(
                str(
                    label
                )
            )

    commissie_tekst = (
        ", ".join(
            commissie_labels
        )
        or "Onbekend"
    )

    onderwerp = (
        overleg.get(
            "onderwerp"
        )
        or overleg.get(
            "titel"
        )
        or ""
    )

    dagen_tekst = (
        str(
            dagen_open
        )
        if isinstance(
            dagen_open,
            int,
        )
        else "?"
    )

    documentnummer = overleg.get(
        "documentnummer"
    )

    document_url = maak_document_url(
        documentnummer
    )

    if (
        documentnummer
        and document_url
    ):
        document_html = (
            '<a class="document-link" '
            f'href="{escape(document_url)}">'
            f'{escape(documentnummer)}'
            '</a>'
        )
    else:
        document_html = "–"
    
    return f"""
        <tr data-age="{escape(categorie)}">
            <td class="age-cell">
                <span class="age-badge age-{escape(categorie)}">
                    {escape(dagen_tekst)}
                </span>
            </td>
            <td>{escape(commissie_tekst)}</td>
             <td class="date-cell">
             {escape(format_datum(overleg.get("datum")))}
             </td>
             <td class="document-cell">
             {document_html}
             </td>
             <td class="subject-cell">
             {escape(onderwerp)}
             </td>
        </tr>
    """


def maak_initiele_tabel(
    overleggen,
):
    """
    Maakt de eerste ongefilterde tabelinhoud.
    """

    return "\n".join(
        maak_tabelrij(
            overleg
        )
        for overleg in overleggen
    )


# ============================================================
# Dashboard genereren
# ============================================================

def maak_html(
    data,
):
    """
    Bouwt de volledige dashboardpagina.
    """

    samenvatting = data.get(
        "samenvatting",
        {},
    )

    commissies = data.get(
        "commissies",
        [],
    )

    overleggen = data.get(
        "overleggen",
        [],
    )

    embedded_data = (
        json_voor_script(
            data
        )
    )

    eerste_tabel = (
        maak_initiele_tabel(
            overleggen
        )
    )

    gegenereerd_op = data.get(
        "gegenereerd_op"
    )

    bijgewerkt_label = ""

    if gegenereerd_op:
        try:
            moment = (
                datetime.fromisoformat(
                    str(
                        gegenereerd_op
                    ).replace(
                        "Z",
                        "+00:00",
                    )
                )
            )

            bijgewerkt_label = (
                moment.strftime(
                    "%d-%m-%Y %H:%M"
                )
            )

        except ValueError:
            bijgewerkt_label = str(
                gegenereerd_op
            )

    openstaand = samenvatting.get(
        "openstaand",
        0,
    )

    oudste = samenvatting.get(
        "oudste_dagen"
    )

    oudste_label = (
        f"{oudste} dagen"
        if isinstance(
            oudste,
            int,
        )
        else "Onbekend"
    )

    return f"""<!doctype html>
<html lang="nl">
<head>
    <meta charset="utf-8">
    <meta
        name="viewport"
        content="width=device-width, initial-scale=1"
    >
    <meta
        name="description"
        content="Monitor van openstaande schriftelijke overleggen van vaste Kamercommissies."
    >

    <title>Monitor schriftelijke overleggen</title>

    <style>
        :root {{
            --page-bg: #f5f7fa;
            --panel-bg: #ffffff;
            --text: #1f2937;
            --muted: #687386;
            --border: #d8dee8;
            --accent: #183a61;
            --accent-light: #eaf0f7;
            --focus: #005ea8;

            /*
             * De kleurgrenzen worden visueel hier bepaald.
             * Python levert alleen ouderdomscategorieën.
             */
            --age-green-bg: #dff3e4;
            --age-green-text: #185c2e;

            --age-yellow-bg: #fff4bd;
            --age-yellow-text: #6f5600;

            --age-orange-bg: #fbd6ae;
            --age-orange-text: #7a3800;

            --age-red-bg: #f5c2c2;
            --age-red-text: #7f1d1d;

            --age-unknown-bg: #e5e7eb;
            --age-unknown-text: #4b5563;
        }}

        * {{
            box-sizing: border-box;
        }}

        body {{
            margin: 0;
            background: var(--page-bg);
            color: var(--text);
            font-family:
                -apple-system,
                BlinkMacSystemFont,
                "Segoe UI",
                Arial,
                sans-serif;
            line-height: 1.5;
        }}

        button,
        input,
        select {{
            font: inherit;
        }}

        button:focus-visible,
        input:focus-visible,
        select:focus-visible {{
            outline: 3px solid var(--focus);
            outline-offset: 2px;
        }}

        .container {{
            width: min(1400px, calc(100% - 32px));
            margin: 0 auto;
        }}

        header {{
            background: var(--accent);
            color: #ffffff;
            padding: 28px 0;
        }}

        header h1 {{
            margin: 0;
            font-size: clamp(1.6rem, 3vw, 2.25rem);
            font-weight: 650;
        }}

        header p {{
            max-width: 850px;
            margin: 8px 0 0 0;
            color: #dce7f4;
        }}

        .updated {{
            margin-top: 10px;
            font-size: 0.88rem;
            color: #c7d5e6;
        }}

        main {{
            padding: 24px 0 48px;
        }}

        .summary {{
            display: grid;
            grid-template-columns:
                repeat(5, minmax(150px, 1fr));
            gap: 12px;
            margin-bottom: 24px;
        }}

        .summary-card {{
            background: var(--panel-bg);
            border: 1px solid var(--border);
            border-radius: 8px;
            padding: 16px;
        }}

        .summary-card .label {{
            color: var(--muted);
            font-size: 0.86rem;
            margin-bottom: 6px;
        }}

        .summary-card .value {{
            font-size: 1.65rem;
            line-height: 1.15;
            font-weight: 700;
        }}

        .summary-card.green {{
            border-top: 5px solid #4c9565;
        }}

        .summary-card.yellow {{
            border-top: 5px solid #d7b63e;
        }}

        .summary-card.orange {{
            border-top: 5px solid #dc7f27;
        }}

        .summary-card.red {{
            border-top: 5px solid #c94f4f;
        }}

        .panel {{
            background: var(--panel-bg);
            border: 1px solid var(--border);
            border-radius: 8px;
            margin-bottom: 24px;
            overflow: hidden;
        }}

        .panel-header {{
            padding: 16px 18px;
            border-bottom: 1px solid var(--border);
        }}

        .panel-header h2 {{
            margin: 0;
            font-size: 1.15rem;
        }}

        .panel-header p {{
            margin: 4px 0 0;
            color: var(--muted);
            font-size: 0.9rem;
        }}

        .filters {{
            display: grid;
            grid-template-columns:
                minmax(180px, 1fr)
                minmax(180px, 1fr)
                minmax(220px, 2fr);
            gap: 14px;
            padding: 18px;
        }}

        .field label {{
            display: block;
            margin-bottom: 5px;
            font-size: 0.85rem;
            font-weight: 600;
        }}

        .field select,
        .field input {{
            width: 100%;
            border: 1px solid #aeb8c6;
            border-radius: 5px;
            background: #ffffff;
            padding: 9px 10px;
            color: var(--text);
        }}

        .filter-footer {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 12px;
            border-top: 1px solid var(--border);
            padding: 12px 18px;
            color: var(--muted);
            font-size: 0.9rem;
        }}

        .reset-button {{
            appearance: none;
            border: 1px solid var(--border);
            color: var(--accent);
            background: var(--accent-light);
            border-radius: 5px;
            padding: 7px 10px;
            cursor: pointer;
        }}

        .commission-grid {{
            display: grid;
            grid-template-columns:
                repeat(auto-fill, minmax(220px, 1fr));
            gap: 12px;
            padding: 18px;
        }}

        .commission-card {{
            appearance: none;
            width: 100%;
            text-align: left;
            color: inherit;
            background: #ffffff;
            border: 1px solid var(--border);
            border-radius: 7px;
            padding: 14px;
            cursor: pointer;
        }}

        .commission-card:hover {{
            border-color: #8998aa;
            background: #fafbfd;
        }}

        .commission-card.active {{
            border-color: var(--accent);
            background: var(--accent-light);
        }}

        .commission-name {{
            min-height: 42px;
            font-weight: 650;
        }}

        .commission-stats {{
            display: flex;
            justify-content: space-between;
            gap: 10px;
            margin-top: 10px;
            color: var(--muted);
            font-size: 0.86rem;
        }}

        .commission-total {{
            color: var(--accent);
            font-size: 1.35rem;
            font-weight: 700;
        }}

        .legend {{
            display: flex;
            flex-wrap: wrap;
            gap: 8px 16px;
            padding: 12px 18px;
            border-bottom: 1px solid var(--border);
            font-size: 0.85rem;
        }}

        .legend-item {{
            display: inline-flex;
            align-items: center;
            gap: 6px;
        }}

        .legend-swatch {{
            width: 16px;
            height: 16px;
            border: 1px solid rgba(0, 0, 0, 0.14);
            border-radius: 3px;
        }}

        .swatch-green {{
            background: var(--age-green-bg);
        }}

        .swatch-yellow {{
            background: var(--age-yellow-bg);
        }}

        .swatch-orange {{
            background: var(--age-orange-bg);
        }}

        .swatch-red {{
            background: var(--age-red-bg);
        }}

        .table-wrap {{
            overflow-x: auto;
        }}

        table {{
            width: 100%;
            border-collapse: collapse;
        }}

        th {{
            text-align: left;
            color: #4b5563;
            background: #f7f8fa;
            border-bottom: 1px solid var(--border);
            padding: 10px 12px;
            font-size: 0.82rem;
            font-weight: 650;
            white-space: nowrap;
        }}

        td {{
            vertical-align: top;
            border-bottom: 1px solid #edf0f4;
            padding: 11px 12px;
            font-size: 0.91rem;
        }}

        tbody tr:last-child td {{
            border-bottom: 0;
        }}

        tbody tr:hover {{
            background: #fafbfd;
        }}

        .age-cell {{
            width: 95px;
            text-align: right;
        }}

        .date-cell {{
            width: 120px;
            white-space: nowrap;
        }}

         .document-cell {{
            width: 125px;
            white-space: nowrap;
         }}

         .document-link {{
            color: var(--accent);
            font-weight: 600;
            text-decoration: underline;
            text-underline-offset: 2px;
        }}

         .document-link:hover {{
            color: var(--focus);
        }}

         .document-link:focus-visible {{
            outline: 3px solid var(--focus);
            outline-offset: 2px;
            border-radius: 2px;
        }}

        .subject-cell {{
            min-width: 380px;
        }}

        .age-badge {{
            display: inline-block;
            min-width: 54px;
            border-radius: 999px;
            padding: 4px 8px;
            text-align: center;
            font-weight: 700;
        }}

        /*
         * Door gebruiker gewenste presentatie:
         *
         * 0-30  -> groen
         * 31-60 -> lichtgeel
         * 61-90 -> oranje
         * 91+   -> rood
         */
        .age-0_30_dagen {{
            color: var(--age-green-text);
            background: var(--age-green-bg);
        }}

        .age-31_60_dagen {{
            color: var(--age-yellow-text);
            background: var(--age-yellow-bg);
        }}

        .age-61_90_dagen {{
            color: var(--age-orange-text);
            background: var(--age-orange-bg);
        }}

        .age-91_plus_dagen {{
            color: var(--age-red-text);
            background: var(--age-red-bg);
        }}

        .age-datum_onbekend {{
            color: var(--age-unknown-text);
            background: var(--age-unknown-bg);
        }}

        .empty-state {{
            padding: 32px 18px;
            color: var(--muted);
            text-align: center;
        }}

        footer {{
            padding: 16px 0 32px;
            color: var(--muted);
            font-size: 0.82rem;
        }}

        @media (max-width: 900px) {{
            .summary {{
                grid-template-columns:
                    repeat(2, minmax(140px, 1fr));
            }}

            .filters {{
                grid-template-columns: 1fr;
            }}
        }}

        @media (max-width: 520px) {{
            .container {{
                width: min(100% - 20px, 1400px);
            }}

            header {{
                padding: 20px 0;
            }}

            main {{
                padding-top: 14px;
            }}

            .summary {{
                grid-template-columns: 1fr 1fr;
                gap: 8px;
            }}

            .summary-card {{
                padding: 12px;
            }}

            .summary-card .value {{
                font-size: 1.35rem;
            }}

            .commission-grid {{
                grid-template-columns: 1fr;
            }}
        }}
    </style>
</head>

<body>
    <header>
        <div class="container">
            <h1>Monitor schriftelijke overleggen</h1>

            <p>
                Overzicht van openstaande schriftelijke overleggen
                van vaste Kamercommissies. De kleur geeft aan hoe
                lang de inbreng openstaat.
            </p>

            <div class="updated">
                Data bijgewerkt: {escape(bijgewerkt_label)}
            </div>
        </div>
    </header>

    <main class="container">

        <section
            class="summary"
            aria-label="Kerncijfers"
        >
            <div class="summary-card">
                <div class="label">
                    Openstaande SO's
                </div>
                <div
                    class="value"
                    id="summary-total"
                >
                    {escape(openstaand)}
                </div>
            </div>

            <div class="summary-card green">
                <div class="label">
                    0–30 dagen
                </div>
                <div
                    class="value"
                    id="summary-green"
                >
                    {escape(samenvatting.get("0_30_dagen", 0))}
                </div>
            </div>

            <div class="summary-card yellow">
                <div class="label">
                    31–60 dagen
                </div>
                <div
                    class="value"
                    id="summary-yellow"
                >
                    {escape(samenvatting.get("31_60_dagen", 0))}
                </div>
            </div>

            <div class="summary-card orange">
                <div class="label">
                    61–90 dagen
                </div>
                <div
                    class="value"
                    id="summary-orange"
                >
                    {escape(samenvatting.get("61_90_dagen", 0))}
                </div>
            </div>

            <div class="summary-card red">
                <div class="label">
                    91+ dagen
                </div>
                <div
                    class="value"
                    id="summary-red"
                >
                    {escape(samenvatting.get("91_plus_dagen", 0))}
                </div>
            </div>
        </section>

        <section class="panel">
            <div class="panel-header">
                <h2>Filter</h2>
                <p>
                    Selecteer een commissie of ouderdomscategorie,
                    of zoek op documentnummer of onderwerp.
                </p>
            </div>

            <div class="filters">
                <div class="field">
                    <label for="commission-filter">
                        Commissie
                    </label>

                    <select id="commission-filter">
                        <option value="">
                            Alle commissies
                        </option>
                    </select>
                </div>

                <div class="field">
                    <label for="age-filter">
                        Ouderdom
                    </label>

                    <select id="age-filter">
                        <option value="">
                            Alle categorieën
                        </option>

                        <option value="0_30_dagen">
                            0–30 dagen
                        </option>

                        <option value="31_60_dagen">
                            31–60 dagen
                        </option>

                        <option value="61_90_dagen">
                            61–90 dagen
                        </option>

                        <option value="91_plus_dagen">
                            91 dagen of langer
                        </option>
                    </select>
                </div>

                <div class="field">
                    <label for="search-filter">
                        Zoeken
                    </label>

                    <input
                        id="search-filter"
                        type="search"
                        placeholder="Zoek op document of onderwerp..."
                        autocomplete="off"
                    >
                </div>
            </div>

            <div class="filter-footer">
                <span id="filter-count">
                    {escape(openstaand)} resultaten
                </span>

                <button
                    class="reset-button"
                    id="reset-filters"
                    type="button"
                >
                    Filters wissen
                </button>
            </div>
        </section>

        <section class="panel">
            <div class="panel-header">
                <h2>Per commissie</h2>
                <p>
                    Klik op een commissie om de lijst te filteren.
                </p>
            </div>

            <div
                class="commission-grid"
                id="commission-grid"
            ></div>
        </section>

        <section class="panel">
            <div class="panel-header">
                <h2>Openstaande schriftelijke overleggen</h2>

                <p>
                    Standaard gesorteerd met de langst openstaande
                    inbreng bovenaan.
                </p>
            </div>

            <div
                class="legend"
                aria-label="Ouderdomslegenda"
            >
                <span class="legend-item">
                    <span
                        class="legend-swatch swatch-green"
                        aria-hidden="true"
                    ></span>
                    0–30 dagen
                </span>

                <span class="legend-item">
                    <span
                        class="legend-swatch swatch-yellow"
                        aria-hidden="true"
                    ></span>
                    31–60 dagen
                </span>

                <span class="legend-item">
                    <span
                        class="legend-swatch swatch-orange"
                        aria-hidden="true"
                    ></span>
                    61–90 dagen
                </span>

                <span class="legend-item">
                    <span
                        class="legend-swatch swatch-red"
                        aria-hidden="true"
                    ></span>
                    91 dagen of langer
                </span>
            </div>

            <div class="table-wrap">
                <table>
                    <thead>
                        <tr>
                            <th scope="col">
                                Dagen
                            </th>
                            <th scope="col">
                                Commissie
                            </th>
                            <th scope="col">
                                Datum inbreng
                            </th>
                            <th scope="col">
                                Document
                            </th>
                            <th scope="col">
                                Onderwerp
                            </th>
                        </tr>
                    </thead>

                    <tbody id="table-body">
                        {eerste_tabel}
                    </tbody>
                </table>
            </div>

            <div
                class="empty-state"
                id="empty-state"
                hidden
            >
                Geen openstaande schriftelijke overleggen
                voldoen aan de geselecteerde filters.
            </div>
        </section>

    </main>

    <footer>
        <div class="container">
            De monitor geeft de technische koppelstatus van
            schriftelijke overleggen weer. De ouderdomskleur is
            uitsluitend gebaseerd op het aantal dagen sinds de
            inbreng.
        </div>
    </footer>

    <script>
        const DASHBOARD_DATA = {embedded_data};

        (() => {{
            "use strict";

            const overleggen =
                Array.isArray(DASHBOARD_DATA.overleggen)
                    ? DASHBOARD_DATA.overleggen
                    : [];

            const commissies =
                Array.isArray(DASHBOARD_DATA.commissies)
                    ? DASHBOARD_DATA.commissies
                    : [];

            const commissionFilter =
                document.getElementById(
                    "commission-filter"
                );

            const ageFilter =
                document.getElementById(
                    "age-filter"
                );

            const searchFilter =
                document.getElementById(
                    "search-filter"
                );

            const resetButton =
                document.getElementById(
                    "reset-filters"
                );

            const tableBody =
                document.getElementById(
                    "table-body"
                );

            const filterCount =
                document.getElementById(
                    "filter-count"
                );

            const emptyState =
                document.getElementById(
                    "empty-state"
                );

            const commissionGrid =
                document.getElementById(
                    "commission-grid"
                );

            function text(value) {{
                return value == null
                    ? ""
                    : String(value);
            }}

            function commissionKey(commissie) {{
                return (
                    commissie.commissie_id ||
                    commissie.afkorting ||
                    commissie.naam ||
                    ""
                );
            }}

            function overlegCommissionKeys(overleg) {{
                const values =
                    Array.isArray(overleg.commissies)
                        ? overleg.commissies
                        : [];

                return values
                    .map(commissionKey)
                    .filter(Boolean);
            }}

            function overlegCommissionLabel(overleg) {{
                const values =
                    Array.isArray(overleg.commissies)
                        ? overleg.commissies
                        : [];

                const labels = values
                    .map((commissie) =>
                        commissie.afkorting ||
                        commissie.naam ||
                        ""
                    )
                    .filter(Boolean);

                return labels.length
                    ? labels.join(", ")
                    : "Onbekend";
            }}

            function formatDate(value) {{
                if (!value) {{
                    return "";
                }}

                const match = String(value).match(
                    /^(\\d{{4}})-(\\d{{2}})-(\\d{{2}})/
                );

                if (!match) {{
                    return String(value);
                }}

                return (
                    match[3] +
                    "-" +
                    match[2] +
                    "-" +
                    match[1]
                );
            }}

            function createCell(value, className) {{
                const td =
                    document.createElement("td");

                if (className) {{
                    td.className = className;
                }}

                td.textContent = text(value);

                return td;
            }}

            function createDocumentCell(documentnummer) {{
                const td =
                    document.createElement("td");

                td.className = "document-cell";

                const nummer =
                    text(documentnummer).trim();

                if (!nummer) {{
                    td.textContent = "–";
                    return td;
                }}

                const link =
                    document.createElement("a");

                link.className = "document-link";
                link.textContent = nummer;
                link.href =
                    "https://www.tweedekamer.nl/" +
                    "kamerstukken/detail?id=" +
                    encodeURIComponent(nummer) +
                    "&did=" +
                    encodeURIComponent(nummer);

                td.appendChild(link);

                return td;
            }}

            function createTableRow(overleg) {{
                const tr =
                    document.createElement("tr");

                const ageCell =
                    document.createElement("td");

                ageCell.className = "age-cell";

                const badge =
                    document.createElement("span");

                const categorie =
                    overleg.ouderdomscategorie ||
                    "datum_onbekend";

                badge.className =
                    "age-badge age-" + categorie;

                badge.textContent =
                    Number.isInteger(
                        overleg.dagen_open
                    )
                        ? String(
                            overleg.dagen_open
                        )
                        : "?";

                badge.title =
                    overleg.ouderdomslabel || "";

                ageCell.appendChild(badge);

                tr.appendChild(ageCell);

                tr.appendChild(
                    createCell(
                        overlegCommissionLabel(
                            overleg
                        )
                    )
                );

                tr.appendChild(
                    createCell(
                        formatDate(
                            overleg.datum
                        ),
                        "date-cell"
                    )
                );

                tr.appendChild(
                    createDocumentCell(
                        overleg.documentnummer
                    )
                );

                tr.appendChild(
                    createCell(
                        overleg.onderwerp ||
                        overleg.titel ||
                        "",
                        "subject-cell"
                    )
                );

                return tr;
            }}

            function renderCommissionOptions() {{
                const sorted = [...commissies]
                    .sort((a, b) => {{
                        const aLabel =
                            a.afkorting ||
                            a.naam ||
                            "";

                        const bLabel =
                            b.afkorting ||
                            b.naam ||
                            "";

                        return aLabel.localeCompare(
                            bLabel,
                            "nl"
                        );
                    }});

                for (const commissie of sorted) {{
                    const key =
                        commissionKey(
                            commissie
                        );

                    if (!key) {{
                        continue;
                    }}

                    const option =
                        document.createElement(
                            "option"
                        );

                    option.value = key;

                    const label =
                        commissie.afkorting &&
                        commissie.naam
                            ? (
                                commissie.afkorting +
                                " – " +
                                commissie.naam
                            )
                            : (
                                commissie.afkorting ||
                                commissie.naam ||
                                key
                            );

                    option.textContent = label;

                    commissionFilter.appendChild(
                        option
                    );
                }}
            }}

            function renderCommissionCards() {{
                commissionGrid.replaceChildren();

                for (const commissie of commissies) {{
                    const key =
                        commissionKey(
                            commissie
                        );

                    if (!key) {{
                        continue;
                    }}

                    const button =
                        document.createElement(
                            "button"
                        );

                    button.type = "button";

                    button.className =
                        "commission-card";

                    button.dataset.key = key;

                    const title =
                        document.createElement(
                            "div"
                        );

                    title.className =
                        "commission-name";

                    title.textContent =
                        commissie.afkorting &&
                        commissie.naam
                            ? (
                                commissie.afkorting +
                                " – " +
                                commissie.naam
                            )
                            : (
                                commissie.afkorting ||
                                commissie.naam ||
                                "Onbekende commissie"
                            );

                    const stats =
                        document.createElement(
                            "div"
                        );

                    stats.className =
                        "commission-stats";

                    const total =
                        document.createElement(
                            "span"
                        );

                    total.className =
                        "commission-total";

                    total.textContent =
                        String(
                            commissie.openstaand ||
                            0
                        );

                    const detail =
                        document.createElement(
                            "span"
                        );

                    const oldest =
                        Number.isInteger(
                            commissie.oudste_dagen
                        )
                            ? (
                                commissie.oudste_dagen +
                                " d."
                            )
                            : "–";

                    detail.textContent =
                        "oudste " + oldest;

                    stats.append(
                        total,
                        detail
                    );

                    button.append(
                        title,
                        stats
                    );

                    button.addEventListener(
                        "click",
                        () => {{
                            const current =
                                commissionFilter.value;

                            commissionFilter.value =
                                current === key
                                    ? ""
                                    : key;

                            applyFilters();
                        }}
                    );

                    commissionGrid.appendChild(
                        button
                    );
                }}
            }}

            function filteredOverleggen() {{
                const selectedCommission =
                    commissionFilter.value;

                const selectedAge =
                    ageFilter.value;

                const search =
                    searchFilter.value
                        .trim()
                        .toLocaleLowerCase(
                            "nl"
                        );

                return overleggen.filter(
                    (overleg) => {{
                        if (selectedCommission) {{
                            const keys =
                                overlegCommissionKeys(
                                    overleg
                                );

                            if (
                                !keys.includes(
                                    selectedCommission
                                )
                            ) {{
                                return false;
                            }}
                        }}

                        if (
                            selectedAge &&
                            overleg
                                .ouderdomscategorie
                                !== selectedAge
                        ) {{
                            return false;
                        }}

                        if (search) {{
                            const haystack = [
                                overleg.documentnummer,
                                overleg.onderwerp,
                                overleg.titel,
                                overlegCommissionLabel(
                                    overleg
                                ),
                            ]
                                .filter(Boolean)
                                .join(" ")
                                .toLocaleLowerCase(
                                    "nl"
                                );

                            if (
                                !haystack.includes(
                                    search
                                )
                            ) {{
                                return false;
                            }}
                        }}

                        return true;
                    }}
                );
            }}

            function updateCommissionCards() {{
                const selected =
                    commissionFilter.value;

                for (
                    const card
                    of commissionGrid.querySelectorAll(
                        ".commission-card"
                    )
                ) {{
                    card.classList.toggle(
                        "active",
                        card.dataset.key ===
                            selected
                    );
                }}
            }}

            function renderTable(records) {{
                tableBody.replaceChildren();

                for (const overleg of records) {{
                    tableBody.appendChild(
                        createTableRow(
                            overleg
                        )
                    );
                }}

                emptyState.hidden =
                    records.length !== 0;

                filterCount.textContent =
                    records.length === 1
                        ? "1 resultaat"
                        : (
                            records.length +
                            " resultaten"
                        );
            }}

            function applyFilters() {{
                const records =
                    filteredOverleggen();

                renderTable(records);
                updateCommissionCards();
            }}

            function resetFilters() {{
                commissionFilter.value = "";
                ageFilter.value = "";
                searchFilter.value = "";
                applyFilters();
            }}

            commissionFilter.addEventListener(
                "change",
                applyFilters
            );

            ageFilter.addEventListener(
                "change",
                applyFilters
            );

            searchFilter.addEventListener(
                "input",
                applyFilters
            );

            resetButton.addEventListener(
                "click",
                resetFilters
            );

            renderCommissionOptions();
            renderCommissionCards();
            applyFilters();
        }})();
    </script>
</body>
</html>
"""


# ============================================================
# Main
# ============================================================

def main():
    print("=" * 80)
    print("DASHBOARD GENEREREN")
    print("=" * 80)

    print(
        f"Input           : {INPUT_PATH}"
    )

    print(
        f"HTML-output     : {OUTPUT_HTML_PATH}"
    )

    print(
        f"Data-output     : {OUTPUT_DATA_PATH}"
    )

    print()

    data = load_json(
        INPUT_PATH
    )

    if not isinstance(
        data,
        dict,
    ):
        raise TypeError(
            f"{INPUT_PATH} moet een JSON-object bevatten."
        )

    overleggen = data.get(
        "overleggen",
        [],
    )

    commissies = data.get(
        "commissies",
        [],
    )

    if not isinstance(
        overleggen,
        list,
    ):
        raise TypeError(
            "dashboard-data.json: "
            "'overleggen' moet een lijst zijn."
        )

    if not isinstance(
        commissies,
        list,
    ):
        raise TypeError(
            "dashboard-data.json: "
            "'commissies' moet een lijst zijn."
        )

    aangegeven_totaal = (
        data.get(
            "samenvatting",
            {},
        ).get(
            "openstaand"
        )
    )

    if (
        isinstance(
            aangegeven_totaal,
            int,
        )
        and aangegeven_totaal
        != len(
            overleggen
        )
    ):
        raise ValueError(
            "Aantal openstaande SO's in de samenvatting "
            "komt niet overeen met de overleggenlijst."
        )

    DOCS_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    dashboard_html = maak_html(
        data
    )

    OUTPUT_HTML_PATH.write_text(
        dashboard_html,
        encoding="utf-8",
    )

    # Bewaar dezelfde brondata ook naast index.html.
    # Deze kan later eventueel als zelfstandige openbare
    # databron worden gebruikt.
    shutil.copyfile(
        INPUT_PATH,
        OUTPUT_DATA_PATH,
    )

    if not OUTPUT_HTML_PATH.exists():
        raise RuntimeError(
            "Dashboard-HTML is niet aangemaakt."
        )

    if not OUTPUT_DATA_PATH.exists():
        raise RuntimeError(
            "Dashboarddata zijn niet naar docs/ gekopieerd."
        )

    print(
        f"Openstaande SO's : {len(overleggen)}"
    )

    print(
        f"Commissies       : {len(commissies)}"
    )

    print()

    print(
        f"Dashboard gereed : {OUTPUT_HTML_PATH}"
    )

    print(
        f"Publieke data    : {OUTPUT_DATA_PATH}"
    )


if __name__ == "__main__":
    main()
