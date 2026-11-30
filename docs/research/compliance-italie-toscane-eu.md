# Compliance — EU-kader, Italië/Toscane, en een Oostenrijkse operator

Bronnenregister voor de compliance-laag (PROJECT_SPEC.md §6, §7). Vastgelegd
op 30 november 2026 op basis van openbaar onderzoek. Doel: per regel weten
**wat** hij vraagt, **waar** hij staat, **sinds wanneer** en **in welke
status**, zodat het platform signaleert en de operator beslist. Het platform
zegt nooit dat een operatie mag (SECURITY.md §21, §23).

Per uitspraak staat erbij hoe hard hij is:
**[bewezen]** = direct uit een bron ·
**[afgeleid]** = door mij geconcludeerd, nog te verifiëren ·
**[open]** = niet gevonden of tegenstrijdig; moet bij de bevoegde instantie
worden nagevraagd.

Casus: operator met Oostenrijkse nationaliteit, huis in Toscane, opereert
vooral in Toscane. Volgens Arjen (30-11-2026, nog niet bevestigd door de
operator): waarschijnlijk in Italië geregistreerd, heeft een subsidie
gekregen, en werkt samen met iemand uit Zuid-Tirol. Het product moet
uiteindelijk EU-breed werken.

---

## 0. Het belangrijkste in vijf regels

1. Er zijn **twee losse sporen**: luchtvaart (mag deze vlucht?) en
   gewasbescherming (mag dit middel uit de lucht?). Toestemming in het ene
   spoor geeft niets in het andere. [bewezen]
2. **Italië, gewasbescherming:** de wet staat een driejarige proef met
   drone-spuiten toe, maar het uitvoeringsdecreet dat bepaalt welke gewassen,
   middelen en werkwijze, is op 30 november 2026 **nog niet verschenen**.
   Spuiten met gewasbeschermingsmiddelen is dus nog niet mogelijk. [bewezen]
3. **Italië, luchtvaart:** sinds 14 augustus 2026 is er een vereenvoudigde
   route voor grote landbouwdrones (AltMoC IT-UAS-2026-002). [bewezen]
4. **Oostenrijkse operator:** de registratie hoort in het land van
   woonplaats (natuurlijk persoon) of hoofdvestiging (rechtspersoon). Wie in
   Oostenrijk geregistreerd is, vraagt de vergunning in Oostenrijk aan en
   meldt de operatie daarna bij ENAC aan. [bewezen] Of de Italiaanse
   vereenvoudigde route dan ook geldt, is [open].
5. **Registratieplicht (2023/564):** geldt nu al voor elk professioneel
   gebruik van gewasbeschermingsmiddelen; in Italië is het elektronisch
   bijhouden verplicht vanaf 1 januari 2027. [bewezen] Dit is wat het platform
   nu al ondersteunt.

---

## 1. EU — gewasbescherming

| Regel | Wat | Status 30-11-2026 | Bron |
|---|---|---|---|
| Richtlijn 2009/128/EG, art. 9 | Algemeen verbod op spuiten vanuit de lucht; lidstaten kunnen per geval afwijken. Drones vallen hieronder. | Van kracht [bewezen] | eur-lex.europa.eu/eli/dir/2009/128 |
| Richtlijn 2009/128/EG, art. 5 | Lidstaten zorgen voor certificering van professionele gebruikers. De richtlijn regelt **geen** wederzijdse erkenning van gebruikerscertificaten (wel van keuringen van spuitapparatuur, art. 8). | Van kracht [bewezen] | legislation.gov.uk/eudr/2009/128/article/5 |
| Verordening 1107/2009 | Een middel moet zijn toegelaten voor het gebruik zoals het etiket het beschrijft. Toepassing per drone moet uitdrukkelijk zijn toegestaan. | Van kracht [bewezen] | eur-lex 2009/1107 |
| Uitvoeringsverordening 2023/564 | Inhoud en formaat van het register dat professionele gebruikers bijhouden; elektronisch, machineleesbaar. | Van toepassing vanaf 1-1-2026 [bewezen] | eur-lex.europa.eu/eli/reg_impl/2023/564 |
| Uitvoeringsverordening 2025/2203 | Lidstaten mogen het elektronisch overzetten van registers uitstellen tot gebruik vanaf 1-1-2027. | Van kracht [bewezen] | eur-lex.europa.eu/eli/reg_impl/2025/2203 |
| Omnibus X, COM(2025) 1021 | Nieuw art. 9a: lidstaten mogen bepaalde dronetypes vrijstellen van het verbod, als de risico's gelijk of lager zijn dan bij spuiten vanaf de grond. Welke types, bepaalt de Commissie in een gedelegeerde handeling; middelen moeten uitdrukkelijk voor drones zijn toegelaten. | **Voorstel.** Raad: standpunt 27-5-2026, houdt de dronevrijstelling. Parlement: stemming op 30-11-2026 uitgesteld naar januari 2027. Daarna trilogen. [bewezen] | eur-lex COM:2025:1021; consilium.europa.eu persbericht 27-5-2026 |

**Gevolg voor het product:** zolang art. 9a niet is aangenomen, en daarna
de gedelegeerde handeling en de etiketten er nog niet zijn, hangt spuiten
per drone volledig af van nationale uitzonderingen. [afgeleid]

## 2. EU — luchtvaart

| Regel | Wat | Status | Bron |
|---|---|---|---|
| Uitvoeringsverordening 2019/947 | Categorieën open, specific, certified. Iets loslaten tijdens de vlucht (zaad, mest, spuitvloeistof) valt buiten de open categorie, dus in specific. [bewezen] | Van kracht | eur-lex 2019/947 |
| 2019/947 art. 14 | Registratie als operator in het land van woonplaats (natuurlijk persoon) of hoofdvestiging (rechtspersoon); maar in één lidstaat tegelijk. | Van kracht [bewezen] | legislation.gov.uk/eur/2019/947/article/14 |
| 2019/947 art. 13 | Specific-operatie in een ander land: eerst vergunning in het registratieland, dan aanvraag bij de autoriteit van het land van operatie, die lokale voorwaarden kan toevoegen. | Van kracht [bewezen] | easa.europa.eu FAQ 131129 |
| SORA 2.5 (ED Decision 2025/018/R) | Methode voor de risicobeoordeling in specific. | Van kracht [bewezen, eerder vastgelegd] | easa.europa.eu |
| EASA NPA 2026-103 | Vereenvoudiging: meer standaardscenario's, nieuw STS voor landbouw (in de vakpers "STS-03", met nieuwe dronklasse). | **Ontwerp.** Opinion volgens de vakpers onderweg naar de Commissie (november 2026). [bewezen voor de NPA; afgeleid voor de stand van de Opinion] | easa.europa.eu NPA 2026-103 |

## 3. Italië — gewasbescherming

| Regel | Wat | Status | Bron |
|---|---|---|---|
| D.Lgs. 150/2012 | Omzetting van 2009/128; verbod op spuiten vanuit de lucht. | Van kracht [bewezen] | |
| Legge 182/2025, art. 6 → nieuw art. 13-bis D.Lgs. 150/2012 | Proef van drie jaar met spuiten per drone op landbouwgrond, in afwijking van het verbod. Door een professionele gebruiker. Vooraf een **SCIA** bij de regionale fytosanitaire dienst, met een **beëdigd agronomisch rapport**. Een SCIA kan meerdere behandelingen of de hele proefperiode dekken. | Wet van kracht sinds 18-11-2025 [bewezen] | omnitrattore.it, dronemaster.it, terraevita.edagricole.it |
| Uitvoeringsdecreet (interministerieel) | Moet gewassen, schadelijke organismen, bruikbare middelen en werkwijze vastleggen. Zonder dit decreet is de proef niet operationeel. | **Niet verschenen** op 15-11-2026 [bewezen] | terraevita.edagricole.it (15-11-2026) |
| Wijziging 4 november 2026 | Volgens de vakpers laat het Parlement de drie jaar pas lopen vanaf het decreet. | [open] — één bron, met een interne tegenstrijdigheid in het artikel; tekst van de wijziging zelf niet gevonden | terraevita.edagricole.it |
| Certificaat ("patentino") | Certificato di abilitazione all'acquisto e all'utilizzo: verplicht voor wie professioneel middelen koopt of gebruikt; uitgegeven door de regio's; los van luchtvaartbevoegdheden. | Van kracht [bewezen] | regionale sites; terraevita |
| Erkenning buitenlands certificaat | Of een Oostenrijkse Sachkundenachweis in Italië geldt, staat niet in de EU-richtlijn. | [open] — navragen bij de Servizio fitosanitario regionale Toscana | |
| Registro dei trattamenti / quaderno di campagna | Register van behandelingen. Italië gebruikt het uitstel van 2025/2203: elektronisch verplicht vanaf **1-1-2027**. | [bewezen] | agronotizie.imagelinenetwork.com (12-1-2026) |
| Middelen met droneetiket | Volgens de vakpers is (medio 2026) geen enkel middel in Italië specifiek voor drones geëtiketteerd. | [bewezen voor de bewering; actuele stand open] | omnitrattore.it |
| Beschermde gebieden | Daar is daarnaast toestemming van de bevoegde instantie nodig. | [bewezen] | terraevita.edagricole.it |

## 4. Italië — luchtvaart (ENAC)

| Regel | Wat | Status | Bron |
|---|---|---|---|
| Specific-categorie | Drie routes: verklaring onder een standaardscenario, operationele vergunning na risicobeoordeling, of LUC. | [bewezen] | terraevita.edagricole.it |
| AltMoC IT-UAS-2026-001 | Schrapt de parachuteplicht onder PDRA-S01 voor drones zonder C5-klasse; vluchtbeëindiging (FTS) blijft verplicht. | Van kracht [bewezen] | quadricottero.com |
| AltMoC IT-UAS-2026-002 | Vereenvoudigde route voor landbouw, tuinbouw en bosbouw in specific: vooraf ingevulde risicobeoordeling en operationeel handboek, zelfverklaring. Drones tot 5 m karakteristieke afmeting (was 3 m), maximaal 20 m hoogte, alleen boven het betreffende veld. Hogere trainingseis (o.a. CRM). | Gepubliceerd 13/14-8-2026 [bewezen] | agronews.com, tommasocodolo.substack.com |
| Grensoverschrijdend (art. 13) | Aanvraagformulier per e-mail bij ENAC, minstens **60 dagen** vooraf; voorschot € 353 + € 2 zegel (+ eventueel luchtruimreservering); lokale voorwaarden ENAC toepassen; BVLOS-vluchten plannen in d-flight (UAS-IT art. 23). Het d-flight-nummer is geen registratie in Italië. | [bewezen] (ENAC-pagina, opgehaald 30-11-2026; een oudere zoekweergave noemde 30 dagen) | enac.gov.it — "EU/EASA Operators" |
| Standaardscenario's voor buitenlandse operators | Verklaring via d-flight. | [bewezen] | idem |
| Verzekering | Operator moet een passende aansprakelijkheidsverzekering hebben. | [bewezen] | enac.gov.it |
| Luchtruim | Circolare ATM-09A; per vlucht zones controleren; zo nodig nulla osta van ENAC of de luchtmacht. | [bewezen] | enac.gov.it |
| Incidentmelding | Melden aan ENAC (Verordening 376/2014; UAS-IT art. 25). | [bewezen] | enac.gov.it SPL-21 |

## 5. Toscane

| Onderwerp | Wat | Status |
|---|---|---|
| Bevoegde dienst | Servizio Fitosanitario Regionale Toscana (Direzione Agricoltura e Sviluppo Rurale) ontvangt de SCIA zodra het decreet er is. | [afgeleid] uit art. 13-bis + regionale structuur |
| Eerdere proeven | Toscane deed tussen 2022 en 2025 mee aan door onderzoeksinstellingen geleide proeven (vite, olijf, rijst); project DRONE4AGRI met regionale financiering. | [bewezen] |
| Regionale regels (afstanden, Natura 2000, PAN-maatregelen) | Niet gevonden. | [open] |
| Regionale subsidies | Toscane financiert landbouwinvesteringen via o.a. CSR 2023-2027 en PNRR M2C1 2.3. Zulke regelingen hebben doorgaans verplichtingen voor de begunstigde, zoals een periode waarin het goed niet verkocht mag worden en een bestemmingsplicht. Welke regeling de operator heeft en wat die precies vraagt, is niet bekend. | [afgeleid] uit de opbouw van Toscaanse regelingen; [open] voor zijn subsidie |

## 5b. Zuid-Tirol (Autonome Provincie Bozen)

| Onderwerp | Wat | Status |
|---|---|---|
| Spuiten per drone | De provinciale Landespflanzenschutzdienst (Amt für Obst- und Weinbau) liet in februari 2026 weten dat het gebruik van drones voor gewasbescherming verboden blijft tot het nationale decreet er is, en dat wie zonder vergunning spuit, sancties riskeert. | [bewezen] (tageszeitung.it, unsertirol24.com, februari 2026) |
| Eigen toepassingsregels | De provincie heeft een eigen gewasbeschermingswet; de provinciale regering regelt de toepassing van middelen bij eigen besluiten. Wat dat voor drones betekent zodra het decreet er is, is onbekend. | [bewezen] voor de bevoegdheid (landtag-bz.org); [open] voor de inhoud |
| Bevoegde dienst | De SCIA zou daar naar de provinciale dienst gaan, niet naar een regionale. | [afgeleid] |

## 6. De operator zelf (Oostenrijk ↔ Italië)

Dit zijn geen conclusies maar vragen die de operator zelf moet beantwoorden:

- **Waar is hij geregistreerd?** Natuurlijk persoon: land van woonplaats.
  Bedrijf: land van hoofdvestiging. Maar in één land. [bewezen]
- **Geregistreerd in Italië (waarschijnlijk, volgens Arjen):** dan is ENAC
  de autoriteit, geldt de vereenvoudigde route AltMoC IT-UAS-2026-002
  rechtstreeks, en is geen art. 13-aanvraag nodig voor vluchten in Italië.
  Ook in Zuid-Tirol is het dan een binnenlandse operatie; de
  luchtvaartregels zijn landelijk. [afgeleid uit §2 en §4] Voor vluchten
  in Oostenrijk zou hij juist een art. 13-aanvraag bij Austro Control
  moeten doen. [afgeleid]
- **Geregistreerd in Oostenrijk:** vergunning bij Austro Control, daarna per
  operatie een art. 13-aanvraag bij ENAC (60 dagen, € 353). [bewezen] Of
  Austro Control de Italiaanse AltMoC IT-UAS-2026-002 kan toepassen, is
  [open].
- **Bedrijf in Italië:** dan ENAC als autoriteit en de Italiaanse
  vereenvoudigde route rechtstreeks. [afgeleid]
- **Patentino:** heeft hij een Italiaans certificaat, of wordt het
  Oostenrijkse erkend? [open] Voor de partner uit Zuid-Tirol geldt
  hetzelfde voor diens eigen certificaat.
- **Subsidie:** welke regeling, en welke verplichtingen horen erbij
  (bestemming van de drone, periode, rapportage, controles)? Dat zijn
  bewijsstukken die in het dossier horen. [open]
- **Wat er nu al kan in Toscane:** verkenning en kartering (afhankelijk van
  gewicht in open of specific) en strooien van zaad/meststof (specific,
  luchtvaartspoor). Spuiten van gewasbeschermingsmiddelen wacht op het
  decreet. [afgeleid uit §3–4]

---

## 7. Wat dit betekent voor de compliance-laag

Afgeleid ontwerp, nog niet gebouwd:

1. **Bronnenregister** (data, niet code): per regel jurisdictie (EU / IT /
   IT-52 Toscane / AT), spoor (luchtvaart / gewasbescherming / registratie),
   referentie, ingangsdatum, status (voorstel / van kracht / wacht op
   uitvoering / vervallen), bron-URL, datum laatst gecontroleerd. Dit
   document is de eerste inhoud.
2. **Checks per opdracht**, afgeleid uit het register en de opdracht (land,
   regio, soort werk: verkennen / strooien / spuiten, middel). Elke check is
   *te verifiëren door de operator*, met optioneel een document als bewijs
   (vergunning, SCIA, patentino). Het platform vinkt niets zelf af.
3. **Statussen die nooit "toegestaan" zeggen:** "bron vereist X",
   "geverifieerd door operator op <datum> met <document>", "geen bron
   beschikbaar", "regel wacht op uitvoering".
4. **Signalen bij wijziging:** als een bron van status verandert (decreet
   verschijnt, art. 9a aangenomen), worden opdrachten die erop leunen
   gemarkeerd.
5. **Afronding (ADR 0011):** de open checks komen als punten in de
   afrondingslijst.

Benodigd vóór bouw: de documentenmodule (PROJECT_SPEC §16), omdat bewijs
een document is.

## 8. Open vragen om na te vragen

- Operator: in welk land geregistreerd (operatornummer begint met de
  landcode, bijv. ITA of AUT), welke subsidieregeling, en hoe de
  samenwerking met de partner uit Zuid-Tirol is geregeld (wie is operator,
  wie is gebruiker van de middelen)?
- Landespflanzenschutzdienst Bozen: welke provinciale toepassingsregels
  gaan voor drones gelden zodra het decreet er is?
- Servizio Fitosanitario Regionale Toscana: wordt een Oostenrijks
  gebruikerscertificaat erkend? Regionale regels voor drones (afstanden,
  Natura 2000)?
- ENAC / Austro Control: geldt AltMoC IT-UAS-2026-002 voor een operator die
  in Oostenrijk geregistreerd is?
- Tekst van de wijziging van 4 november 2026 (start van de drie jaar).
- Wanneer verschijnt het uitvoeringsdecreet, en wat staat erin?
- Uitkomst van de Parlementsstemming over Omnibus X (januari 2027).

Volgende controle van dit register: bij elk van de bovenstaande gebeurtenissen,
en uiterlijk 1 maart 2027.
