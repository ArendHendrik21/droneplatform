# E-facturatie in Italië (SdI / FatturaPA) — wat het platform moet weten

Vastgelegd op 1 december 2026 op basis van openbaar onderzoek, als voorwerk
voor facturen aan Italiaanse klanten (BACKLOG, docs/adr/0020). Geen fiscaal
advies: wie een factuur moet uitreiken en hoe, hangt af van de fiscale
positie van de operator, en die moet een Italiaanse commercialista bevestigen.

Zelfde markering als in compliance-italie-toscane-eu.md:
**[bewezen]** = direct uit een bron ·
**[afgeleid]** = door mij geconcludeerd, nog te verifiëren ·
**[open]** = niet gevonden of hangt af van gegevens die we nog niet hebben.

---

## 0. In vijf regels

1. In Italië gaat elke factuur tussen partijen die in Italië gevestigd zijn
   als XML-bestand (FatturaPA) via het Sistema di Interscambio (SdI) van de
   Agenzia delle Entrate. Een pdf alleen is daar geen factuur. [bewezen]
2. Of de operator dat moet, hangt af van **waar hij fiscaal gevestigd is**:
   wie in Italië gevestigd is, moet; wie buitenlands is en in Italië alleen
   een btw-identificatie heeft, hoeft niet. [bewezen]
3. Bij een buitenlandse operator zonder vestiging in Italië is het meestal de
   Italiaanse klant die de dienst via het SdI meldt (autofattura/integratie,
   type TD17). [bewezen voor de regel; [afgeleid] voor onze situatie]
4. Het XML-formaat verandert regelmatig: versie 1.9 sinds april 2025, versie
   1.9.1 verplicht sinds 15 mei 2026; bestanden in het oude formaat worden
   geweigerd. [bewezen]
5. Bouwen kan in twee stappen: eerst een geldige FatturaPA-XML exporteren uit
   de factuur die het platform al heeft; versturen via het SdI daarna via een
   geaccrediteerde aanbieder met API. Welke stap nodig is, hangt af van punt 2.
   [afgeleid]

---

## 1. Wie moet elektronisch factureren

- De verplichting geldt voor btw-plichtigen die in Italië **wonen of
  gevestigd zijn**; het bestand gaat naar het SdI. [bewezen]
  Bron: finom.co, "Obbligo fattura elettronica 2026".
- B2B en B2C tussen in Italië gevestigde partijen sinds 1 januari 2019; sinds
  1 januari 2024 ook alle forfettari, zonder omzetgrens. [bewezen]
  Bronnen: agendadigitale.eu; fattureincloud.it (forfettari).
- Een buitenlandse ondernemer die in Italië alleen **geïdentificeerd** is
  (rechtstreeks of via fiscaal vertegenwoordiger), blijft niet-gevestigd en is
  vrijgesteld van het uitreiken van e-facturen; hij hoeft zich ook niet bij het
  SdI aan te melden. [bewezen]
  Bronnen: Agenzia delle Entrate via dirittobancario.it; ecnews.it
  ("Identificati in Italia senza obbligo di fattura elettronica"); FAQ AdE 2019
  via ance.it.
- Heeft de buitenlandse ondernemer een **vaste inrichting** (stabile
  organizzazione) in Italië, dan is hij gevestigd en lopen zijn facturen wél
  via het SdI. [bewezen] Bron: ecnews.it ("Operazioni con la stabile
  organizzazione e fattura elettronica").
- Italië heeft van de EU toestemming om de verplichting voort te zetten tot
  31 december 2027, in afwachting van ViDA. [bewezen] Bron: pmi.it (april 2026).

## 2. Diensten van een buitenlandse operator aan een Italiaanse klant

- Koopt een Italiaanse ondernemer een dienst van een buitenlandse leverancier,
  dan vult hij de factuur aan of maakt hij een autofattura en meldt die via het
  SdI als **TD17**; de leverancier factureert zonder Italiaanse btw (verlegging).
  [bewezen] Bronnen: finom.co (TD17/18/19); fattureincloud.it (glossario);
  ecnews.it ("I codici TD17 e TD19").
- Voor ons betekent dat bij een buitenlandse operator zonder vestiging: zijn
  eigen factuur (pdf of zijn eigen e-factuur) volstaat voor hem; het SdI-werk
  ligt bij de klant. Of agrarische dronediensten onder de algemene B2B-regel
  vallen, moet een commercialista bevestigen. [afgeleid]
- Kleine boeren in de **vrijstellingsregeling** (art. 34 lid 6 DPR 633/1972,
  omzet tot € 7.000, minstens twee derde landbouwproducten) zijn vrijgesteld
  van facturatie- en btw-verplichtingen. [bewezen] Bronnen: fiscoetasse.com
  (art. 34); regione.vda.it. Hoe een dienst *aan* zo'n boer gefactureerd en
  gemeld wordt, heb ik niet gevonden. [open]

## 3. Het formaat

- FatturaPA-XML, voor B2B het schema FPR12. Specificaties versie 1.9 gelden
  sinds 1 april 2025 (o.a. nieuw documenttype TD29 en regime RF20 voor de
  grensoverschrijdende vrijstelling kleine ondernemers). [bewezen]
  Bronnen: pmi.it (1 april 2025); ipsoa.it; edicomgroup.com.
- Versie **1.9.1** is verplicht sinds 15 mei 2026; facturen in het oude
  tracé worden daarna door het SdI geweigerd. [bewezen] Bronnen: pmi.it
  ("Fatturazione elettronica: cosa cambia dal 15 maggio 2026");
  ntplusfisco.ilsole24ore.com.
- Dat betekent: het platform moet het formaat bijhouden, net als de
  compliance-regels. Een geëxporteerde XML die vandaag klopt, kan over een jaar
  geweigerd worden. [afgeleid]
- Wat een Italiaanse factuur minimaal nodig heeft en wat het platform nu
  niet vastlegt [afgeleid uit de specificaties, per veld te controleren]:
  - van de operator: partita IVA en codice fiscale, fiscaal regime (RF..);
  - van de klant: partita IVA of codice fiscale, en het adres waar het SdI
    de factuur aflevert: codice destinatario (7 tekens) of PEC-adres;
  - per regel zonder btw: de reden (Natura, bv. verlegging);
  - documenttype: TD01 factuur, TD04 creditnota (onze creditfacturen).

## 4. Versturen

- Het SdI controleert elk bestand voor het afgeleverd wordt; een factuur die
  rechtstreeks per PEC naar de klant gaat zonder het SdI, geldt als niet
  uitgereikt. [bewezen] Bron: FAQ Agenzia delle Entrate, 21 december 2018.
- Versturen kan via een intermediair; de Agenzia biedt zelf gratis een
  webprocedure, een app en pc-software. [bewezen] Bron: provvedimento AdE
  (testo coordinato). Of een elders gemaakte XML via die webprocedure kan
  worden geüpload, heb ik niet in een primaire bron gecontroleerd. [open]
- Aanbieders met een API voor eigen software bestaan, bijvoorbeeld Openapi
  (SDI-API met verzenden, ontvangen, notificaties en wettelijke bewaring) en
  Aruba (API met limieten per IP). Fatture in Cloud verstuurt via zijn API
  alleen facturen die in Fatture in Cloud zelf gemaakt zijn, geen losse XML.
  [bewezen] Bronnen: console.openapi.com; fatturazioneelettronica.aruba.it;
  developers.fattureincloud.it.

## 5. Wat dit voor het platform betekent

Geen keuze voordat de vragen in §6 beantwoord zijn. Wel de volgorde die dan
het minste werk weggooit [afgeleid]:

1. **Velden vastleggen** die een Italiaanse factuur nodig heeft (§3), los van
   hoe hij verstuurd wordt. Ontbreekt er een, dan zegt het platform dat, zoals
   bij de andere factuurgegevens.
2. **FatturaPA-XML exporteren** uit de factuur die het platform al bevroren
   heeft, gevalideerd tegen het officiële XSD van de geldende versie. De
   operator of zijn commercialista verstuurt hem met eigen software.
3. **Pas daarna** versturen en ontvangen van meldingen via een aanbieder met
   API, als operators dat willen. Dat maakt het platform deel van de fiscale
   keten (bewaring, foutmeldingen, termijnen) en vraagt een contract met die
   aanbieder.

Het platform berekent of kiest nooit zelf het fiscale regime, de Natura-code
of of verlegging geldt: de operator vult dat in, het platform controleert
alleen of het ingevuld is (SECURITY.md §21, §23).

## 6. Vragen voor januari (eerste operator)

1. Heeft hij een **Italiaanse partita IVA**, en zo ja, als in Italië
   gevestigde ondernemer (ditta individuale, società) of als buitenlandse
   ondernemer die alleen geïdentificeerd is? Of factureert hij met zijn
   Oostenrijkse btw-nummer?
2. Hoe factureert hij nu, met welke software, en werkt hij met een
   commercialista?
3. Zijn zijn klanten aziende agricole met partita IVA, of ook kleine boeren
   in de vrijstellingsregeling, of particulieren?
4. Factureert de partner in Zuid-Tirol apart, of factureert de operator ook
   voor diens werk?

Antwoord op 1 en 2 bepaalt of stap 2 of 3 uit §5 nodig is, of dat de huidige
pdf-factuur (in het Italiaans) voor hem volstaat.

## Bronnen

- https://finom.co/it-it/blog/obbligo-fattura-elettronica/
- https://www.agendadigitale.eu/documenti/fatturazione-elettronica/
- https://www.fattureincloud.it/guida-fatturazione-elettronica-forfettario/obbligo-fattura-elettronica/
- https://www.dirittobancario.it/art/fatturazione-nei-confronti-di-rappresentanti-fiscali-di-soggetti-non-stabiliti/
- https://www.ecnews.it/fiscale/fisco-e-patrimonio/iva/identificati-in-italia-senza-obbligo-di-fattura-elettronica/
- https://www.ecnews.it/fiscale/fisco-e-patrimonio/iva/operazioni-con-la-stabile-organizzazione-e-fattura-elettronica/
- https://reggiocalabria.ance.it/2019/03/07/fatturazione-elettronica-nuovi-chiarimenti-dallagenzia-delle-entrate/?print=pdf
- https://finom.co/it-it/blog/fattura-elettronica-estero/
- https://www.fattureincloud.it/glossario/fatturazione-elettronica/autofattura-td-17-18-19/
- https://www.ecnews.it/fiscale/fisco-e-patrimonio/iva/i-codici-td17-e-td19-per-il-reverse-charge-esterno/
- https://www.fiscoetasse.com/normativa-prassi/10774-art-34-dpr-633-1972-regime-speciale-per-i-produttori-agricoli.html
- https://www.regione.vda.it/allegato.aspx?pk=8253
- https://www.pmi.it/impresa/contabilita-e-fisco/462613/fatturazione-elettronica-il-1-aprile-entrano-in-vigore-nuove-specifiche-tecniche.html
- https://www.ipsoa.it/documents/quotidiano/2025/02/03/fatturazione-online-nuove-specifiche-tecniche-utilizzabili-aprile-2025
- https://www.pmi.it/tecnologia/software-e-web/492982/fatturazione-elettronica-novita-fatture-in-cloud.html
- https://ntplusfisco.ilsole24ore.com/art/gruppo-iva-ed-e-fattura-nuovo-controllo-tracciato-15-maggio-AILWxupC
- https://www.agenziaentrate.gov.it/portale/documents/20143/287582/FAQ+pubblicate+il+21+dicembre+2018.pdf/e14eeb26-13c5-4f81-a747-cf28aa9d9c03
- https://agenziaentrate.gov.it/portale/documents/20143/296703/Testo+coordinato_21122018_provvedimento300418testocoordinato290419.pdf/7daa20f4-a815-dbe3-cc39-05a7038321be
- https://console.openapi.com/it/apis/sdi/documentation
- https://fatturazioneelettronica.aruba.it/apidoc/docs_EN.html
- https://developers.fattureincloud.it/docs/guides/e-invoice-management/
