# Schriftelijke-overleggenmonitor

Deze repository bevat een monitor voor **openstaande schriftelijke overleggen van vaste commissies van de Tweede Kamer**.

De monitor zoekt openbare inbrengen voor schriftelijke overleggen, koppelt deze aan later gepubliceerde verslagen van schriftelijke overleggen en houdt bij welke inbrengen nog niet aan een antwoordverslag konden worden gekoppeld.

Het resultaat wordt gepubliceerd in een HTML-dashboard waarin openstaande schriftelijke overleggen inzichtelijk zijn naar commissie en ouderdom.

## Doel

Een schriftelijk overleg bestaat in de praktijk uit ten minste twee relevante documenten:

1. een **inbreng verslag schriftelijk overleg**, met de vragen vanuit de Kamer;
2. een later gepubliceerd **verslag van een schriftelijk overleg**, waarin deze vragen en de antwoorden zijn opgenomen.

Het doel van de monitor is niet om inhoudelijk te beoordelen of iedere afzonderlijke vraag afdoende is beantwoord.

De monitor probeert vast te stellen:

> **Hoort een later gepubliceerd verslag bij dezelfde schriftelijke inbreng?**

Zodra die koppeling voldoende betrouwbaar is vastgesteld, wordt de inbreng als beantwoord beschouwd en permanent in de matchhistorie opgeslagen.

## Architectuur

De verwerking bestaat globaal uit:

```text
Open Data Tweede Kamer
        │
        ├── inbrengen
        │      ↓
        │   verrijken
        │      ↓
        │   Kamerstuknummers
        │      ↓
        │   Zaakrelaties
        │
        └── verslagen
               ↓
            verrijken
               ↓
            Kamerstuknummers
               ↓
            Zaakrelaties
                    │
                    ▼
            exacte matching
                    │
              geen match?
                    ▼
            kandidaatselectie
                    │
                    ▼
             vragenextractie
                    │
                    ├── deterministische
                    │   vragenmatching
                    │
                    └── semantische
                        fallback
                    │
                    ▼
             final_matches.json
                    │
                    ▼
             match_history.json
                    │
                    ▼
          openstaande_overleggen.json
                    │
                    ▼
                dashboard
```

## Matchstrategie

De monitor gebruikt meerdere bewijsroutes. Een zwakkere route overschrijft nooit een sterkere route.

### 1. Exacte matching

Eerst wordt geprobeerd een inbreng en een verslag deterministisch te koppelen via hun gestructureerde Zaak- en Kamerstukrelaties.

Wanneer voldoende exacte overlap bestaat, krijgt de inbreng de status:

```text
beantwoord_exact
```

Deze route heeft de hoogste prioriteit.

### 2. Kandidaatselectie

Wanneer geen exacte koppeling bestaat, wordt gezocht naar een plausibel kandidaatverslag.

Daarvoor bestaan twee routes.

#### Gemeenschappelijk Kamerstukdossier

Een inbreng en verslag kunnen bij hetzelfde Kamerstukdossier horen zonder hetzelfde volledige Kamerstuknummer te hebben.

Bijvoorbeeld:

```text
inbreng:
36740-VII-0

verslag:
36740-VII-1
```

Beide horen bij:

```text
36740-VII
```

Een gemeenschappelijk dossier wordt daarom gebruikt als **sterke kandidaatroute**.

Dit is nadrukkelijk nog geen definitieve match. Het zorgt er alleen voor dat het documentpaar inhoudelijk via de vragen kan worden vergeleken.

#### Tekstuele kandidaatselectie

Als geen gemeenschappelijk Kamerstukdossier beschikbaar is, vergelijkt de monitor onder andere onderwerp en titel.

Alleen voldoende plausibele kandidaten gaan door naar de inhoudelijke vraagvergelijking.

De kandidaatselectie is dus een voorselectie en vormt op zichzelf nooit bewijs dat een inbreng is beantwoord.

## Vragenmatching

Als de exacte route geen antwoord oplevert, vergelijkt de monitor de vragen uit de inbreng met de vragen zoals die in het kandidaatverslag voorkomen.

Volgorde, fractie-indeling of thematische indeling hoeven daarbij niet gelijk te zijn.

### Deterministische vragenmatching

Vrijwel identieke vragen worden eerst lokaal gekoppeld.

Iedere inbrengvraag en verslagvraag kan maximaal één keer meetellen.

Voor grotere schriftelijke overleggen geldt standaard:

```text
minimaal 5 unieke vraagmatches
```

De drempel is dynamisch voor korte schriftelijke overleggen. Bij een inbreng met minder dan vijf vragen moeten alle gevonden inbrengvragen worden teruggevonden:

```text
1 vraag   → 1 match vereist
2 vragen  → 2 matches vereist
3 vragen  → 3 matches vereist
4 vragen  → 4 matches vereist
5+ vragen → 5 matches vereist
```

Hierdoor kan ook een kort schriftelijk overleg betrouwbaar worden gekoppeld zonder de bewijsdrempel voor grotere overleggen te verlagen.

Een positieve deterministische vragenmatch krijgt de status:

```text
beantwoord_vragenmatch
```

## Semantische fallback

Als de deterministische vragenmatching onvoldoende matches vindt, maar er wel voldoende vragen beschikbaar zijn voor een inhoudelijke vergelijking, kan een semantische fallback worden uitgevoerd.

Daarbij worden eerst lokaal de meest plausibele vraagparen geselecteerd. Alleen deze beperkte kandidaatset wordt aan het taalmodel aangeboden.

Het taalmodel beoordeelt niet:

> Is deze vraag goed beantwoord?

maar uitsluitend:

> Stellen deze twee passages inhoudelijk dezelfde concrete vraag of dezelfde set concrete vragen?

Deterministische en semantische vraagmatches kunnen vervolgens worden gecombineerd.

Als het totaal de effectieve matchdrempel bereikt, krijgt de inbreng:

```text
beantwoord_semantisch
```

De huidige semantische verwerking gebruikt **Groq** als provider.

Semantische matching heeft een lagere prioriteit dan `beantwoord_exact` en `beantwoord_vragenmatch`.

## Permanente matchhistorie

Een eenmaal betrouwbaar vastgestelde koppeling wordt permanent opgeslagen in:

```text
data/match_history.json
```

De permanente statussen zijn:

```text
beantwoord_exact
beantwoord_vragenmatch
beantwoord_semantisch
```

Hierdoor hoeven beantwoorde inbrengen in volgende runs niet opnieuw inhoudelijk beoordeeld te worden.

De matchhistorie bevat behalve de documentkoppeling ook het bewijs waarop de koppeling is gebaseerd, bijvoorbeeld:

- matchende Zaak-ID's;
- matchende Kamerstuknummers;
- vraagmatches;
- gehanteerde matchdrempel;
- aantallen deterministische en semantische matches;
- gebruikte semantische provider en model.

## Incrementele verwerking

De monitor is ingericht als een incrementele pipeline.

Persistente toestand wordt onder andere bijgehouden in:

```text
data/inbrengen_cache.json
data/verslagen_cache.json
data/match_history.json
```

Daardoor hoeven bij normale runs niet alle historische documenten opnieuw te worden opgehaald en verwerkt.

Een normale run verwerkt voornamelijk recente wijzigingen en nog openstaande inbrengen.

### Full refresh

Voor herstel of gewijzigde bronmetadata kan een volledige herbouw worden afgedwongen met:

```text
FORCE_FULL_REFRESH=true
```

Een full refresh is bijvoorbeeld zinvol wanneer de Tweede Kamer achteraf het documenttype van een ouder document corrigeert.

Dat is relevant omdat een oud verslag dat pas later correct als `Verslag van een schriftelijk overleg` wordt geclassificeerd, buiten het normale recente ophaalvenster kan vallen.

Een full refresh moet daarom alleen gericht worden gebruikt. Voor normale productieruns is de incrementele verwerking bedoeld.

## Dashboard

De monitor genereert:

```text
data/dashboard-data.json
docs/dashboard-data.json
docs/index.html
```

Het dashboard toont uitsluitend de nog openstaande schriftelijke overleggen.

Per openstaande inbreng worden weergegeven:

- aantal dagen open;
- voortouwcommissie;
- datum van de inbreng;
- documentnummer;
- onderwerp.

Het documentnummer is aanklikbaar en verwijst rechtstreeks naar het openbare document op de website van de Tweede Kamer.

Bijvoorbeeld:

```text
2025D44935
```

verwijst naar:

```text
https://www.tweedekamer.nl/kamerstukken/detail?id=2025D44935&did=2025D44935
```

De link wordt dynamisch opgebouwd uit het documentnummer.

### Ouderdomscategorieën

| Ouderdom | Weergave |
|---|---|
| 0–30 dagen | groen |
| 31–60 dagen | lichtgeel |
| 61–90 dagen | oranje |
| 91 dagen of langer | rood |

Het dashboard kan worden gefilterd op:

- commissie;
- ouderdomscategorie;
- documentnummer;
- onderwerp.

## Belangrijkste databestanden

### Inbrengen

```text
data/inbrengen.json
data/inbrengen_actief.json
data/inbrengen_met_tekstnummers.json
data/inbrengen_met_eerste_pagina.json
data/inbrengen_met_kandidaten.json
data/inbrengen_met_zaken.json
data/inbrengen_definitief.json
```

### Verslagen

```text
data/verslagen.json
data/verslagen_verwerkt.json
data/verslagen_met_zaken.json
```

### Matching

```text
data/matches.json
data/ai_candidates.json
data/ai_documents.json
data/question_sets.json
data/semantic_matches.json
data/final_matches.json
data/openstaande_overleggen.json
data/match_history.json
```

### Dashboard

```text
data/dashboard-data.json
docs/dashboard-data.json
docs/index.html
```

## Belangrijkste scripts

De pipeline bestaat onder andere uit:

```text
get_inbrengen.py
filter_active_inbrengen.py
update_inbrengen_cache.py
extract_kamerstuknummers.py
extract_eerste_pagina.py
combine_kamerstuknummers.py
resolve_kamerstuknummers.py
finalize_inbrengen.py

get_verslagen.py
process_verslagen.py
resolve_verslagen.py
update_verslagen_cache.py

match_overleggen.py
build_ai_candidates.py
prepare_ai_documents.py
build_question_sets.py
semantic_question_matcher.py
finalize_matches.py
update_match_history.py

generate_dashboard_data.py
generate_dashboard.py
```

## Workflow

De GitHub Actions-workflow voert in hoofdlijnen uit:

```text
1. repository ophalen
2. persistente matchhistorie controleren
3. Python en afhankelijkheden installeren

4. inbrengen ophalen en verwerken
5. inbrengcache bijwerken

6. verslagen ophalen en verwerken
7. verslagcache bijwerken

8. exacte matching uitvoeren

9. AI-kandidaten selecteren
10. documentteksten voorbereiden
11. vraagsets bouwen
12. semantische fallback uitvoeren

13. definitieve matches samenstellen
14. dashboarddata genereren
15. dashboard genereren
16. matchhistorie bijwerken

17. persistente toestand committen
```

De workflow kan handmatig via `workflow_dispatch` worden gestart.

## Ontwerpprincipes

### Openbare gegevens als bron

De monitor gebruikt openbare gegevens en documenten van de Tweede Kamer.

### Deterministisch waar mogelijk

Gestructureerde metadata en deterministische matching hebben voorrang boven semantische beoordeling.

### AI alleen als fallback

Een taalmodel wordt pas ingezet wanneer sterkere deterministische routes onvoldoende uitsluitsel geven.

### Matching is geen inhoudelijke beoordeling

De monitor beoordeelt niet of een bewindspersoon alle vragen volledig of voldoende heeft beantwoord.

De monitor beoordeelt uitsluitend of een verslag voldoende betrouwbaar kan worden gekoppeld aan dezelfde schriftelijke inbreng.

### Permanente matches

Een betrouwbaar vastgestelde match wordt bewaard en hoeft bij volgende runs niet opnieuw te worden vastgesteld.

### Geen hardcoded commissielijst

Commissiegegevens worden uit de actuele brongegevens gehaald. Het dashboard past zich daardoor aan de daadwerkelijk voorkomende commissies aan.

## Status van de monitor

De monitor ondersteunt momenteel drie definitieve matchroutes:

```text
beantwoord_exact
beantwoord_vragenmatch
beantwoord_semantisch
```

Alle overige actieve inbrengen krijgen:

```text
openstaand
```

en verschijnen in het dashboard totdat in een latere run alsnog een voldoende betrouwbare koppeling wordt gevonden.
# Schriftelijke-overleggenmonitor

Deze repository bevat een monitor voor **openstaande schriftelijke overleggen van vaste commissies van de Tweede Kamer**.

De monitor zoekt openbare inbrengen voor schriftelijke overleggen, koppelt deze aan later gepubliceerde verslagen van schriftelijke overleggen en houdt bij welke inbrengen nog niet aan een antwoordverslag konden worden gekoppeld.

Het resultaat wordt gepubliceerd in een HTML-dashboard waarin openstaande schriftelijke overleggen inzichtelijk zijn naar commissie en ouderdom.

## Doel

Een schriftelijk overleg bestaat in de praktijk uit ten minste twee relevante documenten:

1. een **inbreng verslag schriftelijk overleg**, met de vragen vanuit de Kamer;
2. een later gepubliceerd **verslag van een schriftelijk overleg**, waarin deze vragen en de antwoorden zijn opgenomen.

Het doel van de monitor is niet om inhoudelijk te beoordelen of iedere afzonderlijke vraag afdoende is beantwoord.

De monitor probeert vast te stellen:

> **Hoort een later gepubliceerd verslag bij dezelfde schriftelijke inbreng?**

Zodra die koppeling voldoende betrouwbaar is vastgesteld, wordt de inbreng als beantwoord beschouwd en permanent in de matchhistorie opgeslagen.

## Architectuur

De verwerking bestaat globaal uit:

```text
Open Data Tweede Kamer
        │
        ├── inbrengen
        │      ↓
        │   verrijken
        │      ↓
        │   Kamerstuknummers
        │      ↓
        │   Zaakrelaties
        │
        └── verslagen
               ↓
            verrijken
               ↓
            Kamerstuknummers
               ↓
            Zaakrelaties
                    │
                    ▼
            exacte matching
                    │
              geen match?
                    ▼
            kandidaatselectie
                    │
                    ▼
             vragenextractie
                    │
                    ├── deterministische
                    │   vragenmatching
                    │
                    └── semantische
                        fallback
                    │
                    ▼
             final_matches.json
                    │
                    ▼
             match_history.json
                    │
                    ▼
          openstaande_overleggen.json
                    │
                    ▼
                dashboard
```

## Matchstrategie

De monitor gebruikt meerdere bewijsroutes. Een zwakkere route overschrijft nooit een sterkere route.

### 1. Exacte matching

Eerst wordt geprobeerd een inbreng en een verslag deterministisch te koppelen via hun gestructureerde Zaak- en Kamerstukrelaties.

Wanneer voldoende exacte overlap bestaat, krijgt de inbreng de status:

```text
beantwoord_exact
```

Deze route heeft de hoogste prioriteit.

### 2. Kandidaatselectie

Wanneer geen exacte koppeling bestaat, wordt gezocht naar een plausibel kandidaatverslag.

Daarvoor bestaan twee routes.

#### Gemeenschappelijk Kamerstukdossier

Een inbreng en verslag kunnen bij hetzelfde Kamerstukdossier horen zonder hetzelfde volledige Kamerstuknummer te hebben.

Bijvoorbeeld:

```text
inbreng:
36740-VII-0

verslag:
36740-VII-1
```

Beide horen bij:

```text
36740-VII
```

Een gemeenschappelijk dossier wordt daarom gebruikt als **sterke kandidaatroute**.

Dit is nadrukkelijk nog geen definitieve match. Het zorgt er alleen voor dat het documentpaar inhoudelijk via de vragen kan worden vergeleken.

#### Tekstuele kandidaatselectie

Als geen gemeenschappelijk Kamerstukdossier beschikbaar is, vergelijkt de monitor onder andere onderwerp en titel.

Alleen voldoende plausibele kandidaten gaan door naar de inhoudelijke vraagvergelijking.

De kandidaatselectie is dus een voorselectie en vormt op zichzelf nooit bewijs dat een inbreng is beantwoord.

## Vragenmatching

Als de exacte route geen antwoord oplevert, vergelijkt de monitor de vragen uit de inbreng met de vragen zoals die in het kandidaatverslag voorkomen.

Volgorde, fractie-indeling of thematische indeling hoeven daarbij niet gelijk te zijn.

### Deterministische vragenmatching

Vrijwel identieke vragen worden eerst lokaal gekoppeld.

Iedere inbrengvraag en verslagvraag kan maximaal één keer meetellen.

Voor grotere schriftelijke overleggen geldt standaard:

```text
minimaal 5 unieke vraagmatches
```

De drempel is dynamisch voor korte schriftelijke overleggen. Bij een inbreng met minder dan vijf vragen moeten alle gevonden inbrengvragen worden teruggevonden:

```text
1 vraag   → 1 match vereist
2 vragen  → 2 matches vereist
3 vragen  → 3 matches vereist
4 vragen  → 4 matches vereist
5+ vragen → 5 matches vereist
```

Hierdoor kan ook een kort schriftelijk overleg betrouwbaar worden gekoppeld zonder de bewijsdrempel voor grotere overleggen te verlagen.

Een positieve deterministische vragenmatch krijgt de status:

```text
beantwoord_vragenmatch
```

## Semantische fallback

Als de deterministische vragenmatching onvoldoende matches vindt, maar er wel voldoende vragen beschikbaar zijn voor een inhoudelijke vergelijking, kan een semantische fallback worden uitgevoerd.

Daarbij worden eerst lokaal de meest plausibele vraagparen geselecteerd. Alleen deze beperkte kandidaatset wordt aan het taalmodel aangeboden.

Het taalmodel beoordeelt niet:

> Is deze vraag goed beantwoord?

maar uitsluitend:

> Stellen deze twee passages inhoudelijk dezelfde concrete vraag of dezelfde set concrete vragen?

Deterministische en semantische vraagmatches kunnen vervolgens worden gecombineerd.

Als het totaal de effectieve matchdrempel bereikt, krijgt de inbreng:

```text
beantwoord_semantisch
```

De huidige semantische verwerking gebruikt **Groq** als provider.

Semantische matching heeft een lagere prioriteit dan `beantwoord_exact` en `beantwoord_vragenmatch`.

## Permanente matchhistorie

Een eenmaal betrouwbaar vastgestelde koppeling wordt permanent opgeslagen in:

```text
data/match_history.json
```

De permanente statussen zijn:

```text
beantwoord_exact
beantwoord_vragenmatch
beantwoord_semantisch
```

Hierdoor hoeven beantwoorde inbrengen in volgende runs niet opnieuw inhoudelijk beoordeeld te worden.

De matchhistorie bevat behalve de documentkoppeling ook het bewijs waarop de koppeling is gebaseerd, bijvoorbeeld:

- matchende Zaak-ID's;
- matchende Kamerstuknummers;
- vraagmatches;
- gehanteerde matchdrempel;
- aantallen deterministische en semantische matches;
- gebruikte semantische provider en model.

## Incrementele verwerking

De monitor is ingericht als een incrementele pipeline.

Persistente toestand wordt onder andere bijgehouden in:

```text
data/inbrengen_cache.json
data/verslagen_cache.json
data/match_history.json
```

Daardoor hoeven bij normale runs niet alle historische documenten opnieuw te worden opgehaald en verwerkt.

Een normale run verwerkt voornamelijk recente wijzigingen en nog openstaande inbrengen.

### Full refresh

Voor herstel of gewijzigde bronmetadata kan een volledige herbouw worden afgedwongen met:

```text
FORCE_FULL_REFRESH=true
```

Een full refresh is bijvoorbeeld zinvol wanneer de Tweede Kamer achteraf het documenttype van een ouder document corrigeert.

Dat is relevant omdat een oud verslag dat pas later correct als `Verslag van een schriftelijk overleg` wordt geclassificeerd, buiten het normale recente ophaalvenster kan vallen.

Een full refresh moet daarom alleen gericht worden gebruikt. Voor normale productieruns is de incrementele verwerking bedoeld.

## Dashboard

De monitor genereert:

```text
data/dashboard-data.json
docs/dashboard-data.json
docs/index.html
```

Het dashboard toont uitsluitend de nog openstaande schriftelijke overleggen.

Per openstaande inbreng worden weergegeven:

- aantal dagen open;
- voortouwcommissie;
- datum van de inbreng;
- documentnummer;
- onderwerp.

Het documentnummer is aanklikbaar en verwijst rechtstreeks naar het openbare document op de website van de Tweede Kamer.

Bijvoorbeeld:

```text
2025D44935
```

verwijst naar:

```text
https://www.tweedekamer.nl/kamerstukken/detail?id=2025D44935&did=2025D44935
```

De link wordt dynamisch opgebouwd uit het documentnummer.

### Ouderdomscategorieën

| Ouderdom | Weergave |
|---|---|
| 0–30 dagen | groen |
| 31–60 dagen | lichtgeel |
| 61–90 dagen | oranje |
| 91 dagen of langer | rood |

Het dashboard kan worden gefilterd op:

- commissie;
- ouderdomscategorie;
- documentnummer;
- onderwerp.

## Belangrijkste databestanden

### Inbrengen

```text
data/inbrengen.json
data/inbrengen_actief.json
data/inbrengen_met_tekstnummers.json
data/inbrengen_met_eerste_pagina.json
data/inbrengen_met_kandidaten.json
data/inbrengen_met_zaken.json
data/inbrengen_definitief.json
```

### Verslagen

```text
data/verslagen.json
data/verslagen_verwerkt.json
data/verslagen_met_zaken.json
```

### Matching

```text
data/matches.json
data/ai_candidates.json
data/ai_documents.json
data/question_sets.json
data/semantic_matches.json
data/final_matches.json
data/openstaande_overleggen.json
data/match_history.json
```

### Dashboard

```text
data/dashboard-data.json
docs/dashboard-data.json
docs/index.html
```

## Belangrijkste scripts

De pipeline bestaat onder andere uit:

```text
get_inbrengen.py
filter_active_inbrengen.py
update_inbrengen_cache.py
extract_kamerstuknummers.py
extract_eerste_pagina.py
combine_kamerstuknummers.py
resolve_kamerstuknummers.py
finalize_inbrengen.py

get_verslagen.py
process_verslagen.py
resolve_verslagen.py
update_verslagen_cache.py

match_overleggen.py
build_ai_candidates.py
prepare_ai_documents.py
build_question_sets.py
semantic_question_matcher.py
finalize_matches.py
update_match_history.py

generate_dashboard_data.py
generate_dashboard.py
```

## Workflow

De GitHub Actions-workflow voert in hoofdlijnen uit:

```text
1. repository ophalen
2. persistente matchhistorie controleren
3. Python en afhankelijkheden installeren

4. inbrengen ophalen en verwerken
5. inbrengcache bijwerken

6. verslagen ophalen en verwerken
7. verslagcache bijwerken

8. exacte matching uitvoeren

9. AI-kandidaten selecteren
10. documentteksten voorbereiden
11. vraagsets bouwen
12. semantische fallback uitvoeren

13. definitieve matches samenstellen
14. dashboarddata genereren
15. dashboard genereren
16. matchhistorie bijwerken

17. persistente toestand committen
```

De workflow kan handmatig via `workflow_dispatch` worden gestart.

## Ontwerpprincipes

### Openbare gegevens als bron

De monitor gebruikt openbare gegevens en documenten van de Tweede Kamer.

### Deterministisch waar mogelijk

Gestructureerde metadata en deterministische matching hebben voorrang boven semantische beoordeling.

### AI alleen als fallback

Een taalmodel wordt pas ingezet wanneer sterkere deterministische routes onvoldoende uitsluitsel geven.

### Matching is geen inhoudelijke beoordeling

De monitor beoordeelt niet of een bewindspersoon alle vragen volledig of voldoende heeft beantwoord.

De monitor beoordeelt uitsluitend of een verslag voldoende betrouwbaar kan worden gekoppeld aan dezelfde schriftelijke inbreng.

### Permanente matches

Een betrouwbaar vastgestelde match wordt bewaard en hoeft bij volgende runs niet opnieuw te worden vastgesteld.

### Geen hardcoded commissielijst

Commissiegegevens worden uit de actuele brongegevens gehaald. Het dashboard past zich daardoor aan de daadwerkelijk voorkomende commissies aan.

## Status van de monitor

De monitor ondersteunt momenteel drie definitieve matchroutes:

```text
beantwoord_exact
beantwoord_vragenmatch
beantwoord_semantisch
```

Alle overige actieve inbrengen krijgen:

```text
openstaand
```

en verschijnen in het dashboard totdat in een latere run alsnog een voldoende betrouwbare koppeling wordt gevonden.
