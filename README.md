# Monitor onbeantwoorde schriftelijke overleggen

Deze applicatie maakt op basis van openbare gegevens uit het Open Data Portaal van de Tweede Kamer een overzicht van schriftelijke overleggen die nog niet zijn beantwoord.

## Doel

De monitor brengt per vaste Kamercommissie in beeld welke schriftelijke overleggen nog onbeantwoord zijn en hoeveel dagen zijn verstreken sinds de inbreng.

Als uitgangspunt worden documenten gebruikt van het type:

- `Inbreng verslag schriftelijk overleg`

Een schriftelijk overleg wordt als beantwoord beschouwd wanneer een bijbehorend document van het type:

- `Verslag van een schriftelijk overleg`

kan worden gekoppeld aan de oorspronkelijke inbreng.

## Matching

De monitor probeert de geagendeerde zaken bij een inbreng langs drie routes vast te stellen:

1. via de zaakrelatie van het document;
2. via Kamerstuknummers in de titel van de inbreng;
3. via Kamerstuknummers op de eerste pagina van de inbreng.

Bij een `Verslag van een schriftelijk overleg` worden zaken vastgesteld via:

1. Kamerstuknummers in de titel;
2. Kamerstuknummers op de eerste pagina.

De gevonden Kamerstuknummers worden waar mogelijk teruggebracht tot zaken uit het Open Data Portaal.

Wanneer een zaak die bij een inbreng is gevonden ook voorkomt bij een later verslag van een schriftelijk overleg, wordt de inbreng als beantwoord beschouwd. Het is daarbij niet noodzakelijk dat alle gevonden zaken overeenkomen. Eén gemeenschappelijke zaak is voldoende.

Wanneer geen deterministische koppeling kan worden vastgesteld, kan in een latere fase een AI-model worden gebruikt om te beoordelen of een verslag inhoudelijk antwoord geeft op een nog onbeantwoorde inbreng van dezelfde voortouwcommissie.

## Status

De monitor onderscheidt intern:

- `beantwoord_exact`: beantwoord op basis van een gemeenschappelijke zaak;
- `beantwoord_ai`: beantwoord op basis van een voldoende zekere inhoudelijke AI-match;
- `geen_antwoord_gevonden`: geen antwoord vastgesteld.

De laatste categorie vormt uiteindelijk het overzicht van onbeantwoorde schriftelijke overleggen.

## Voortouwcommissie

De voortouwcommissie wordt afgeleid uit de zaak die aan de inbreng is gekoppeld.

Hiervoor wordt gebruikgemaakt van `ZaakActor` met de relatie:

`Voortouwcommissie`

De lijst met commissies wordt niet hard gecodeerd.

## Ouderdom

Voor ieder onbeantwoord schriftelijk overleg wordt het aantal dagen sinds de inbreng berekend op basis van de `Datum` van het document `Inbreng verslag schriftelijk overleg`.

## Datastructuur

De beoogde structuur van de repository is:

    schriftelijke-overleggen-monitor/
    ├── src/
    │   ├── get_inbrengen.py
    │   ├── get_verslagen.py
    │   ├── extract_kamerstuknummers.py
    │   ├── resolve_zaken.py
    │   ├── match_overleggen.py
    │   ├── build_ai_candidates.py
    │   ├── ai_matcher.py
    │   └── generate_dashboard.py
    │
    ├── data/
    │   ├── inbrengen.json
    │   ├── verslagen.json
    │   ├── matches.json
    │   └── openstaand.json
    │
    ├── public/
    │   └── index.html
    │
    ├── .github/
    │   └── workflows/
    │
    ├── requirements.txt
    └── README.md

Niet alle bovenstaande bestanden zijn al geïmplementeerd.

## Ontwikkelfasen

### Fase 1 — Inbrengen ophalen

- recente documenten van het type `Inbreng verslag schriftelijk overleg` ophalen;
- gekoppelde zaken ophalen;
- voortouwcommissie vaststellen;
- resultaten opslaan in `data/inbrengen.json`.

### Fase 2 — Kamerstuknummers herkennen

- Kamerstuknummers uit de titel halen;
- eerste pagina van het document uitlezen;
- Kamerstuknummers op de eerste pagina herkennen en normaliseren.

### Fase 3 — Zaken resolveren

- Kamerstuknummer koppelen aan een zaak;
- resultaten van de verschillende routes samenvoegen;
- dubbele zaken verwijderen.

### Fase 4 — Verslagen ophalen

- documenten van het type `Verslag van een schriftelijk overleg` ophalen;
- Kamerstuknummers herkennen;
- bijbehorende zaken vaststellen.

### Fase 5 — Exacte matching

- inbrengen en verslagen vergelijken;
- een inbreng als beantwoord markeren zodra minimaal één gemeenschappelijke zaak wordt gevonden.

### Fase 6 — Validatie

- niet-gematchte documenten analyseren;
- controleren of aanvullende deterministische matchmethoden nodig zijn.

### Fase 7 — AI-matching

Alleen voor gevallen zonder exacte match:

- kandidaat-verslagen van dezelfde voortouwcommissie selecteren;
- inhoud van inbreng en verslag vergelijken;
- alleen bij voldoende overtuigend bewijs de inbreng als beantwoord markeren.

### Fase 8 — Dashboard

Een publiek overzicht genereren met onder andere:

- voortouwcommissie;
- titel/onderwerp;
- datum van de inbreng;
- aantal dagen openstaand;
- links naar relevante documenten;
- sortering op ouderdom;
- filtering per commissie.

### Fase 9 — Automatisering

De volledige keten periodiek uitvoeren via GitHub Actions en het overzicht publiceren via GitHub Pages.

## Huidige ontwikkelstatus

De applicatie bevindt zich in fase 1.

In deze fase wordt eerst gecontroleerd of de relaties:

`Document → Zaak → ZaakActor → Voortouwcommissie`

in de praktijk betrouwbaar uit het Open Data Portaal kunnen worden opgehaald.

Pas na validatie daarvan wordt verdergegaan met Kamerstuknummers en documentinhoud.

## Installatie

Installeer de Python-afhankelijkheden:

    python -m pip install -r requirements.txt

Voer vervolgens de huidige test uit:

    python src/get_inbrengen.py

De resultaten worden opgeslagen in:

    data/inbrengen.json
