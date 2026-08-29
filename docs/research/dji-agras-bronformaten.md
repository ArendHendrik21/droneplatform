# DJI Agras — bronformaten, veldvocabulaire en normalisatie

Referentiedocument voor de flight-ingest. Vastgelegd op basis van openbaar
onderzoek, augustus 2026. Bedoeld om te voorkomen dat de parser wordt
geoptimaliseerd voor een aanname in plaats van voor het echte formaat.

Per uitspraak staat erbij hoe hard hij is:
**[bewezen]** = direct uit een bron of echte capture ·
**[afgeleid]** = door mij berekend of geconcludeerd, nog te verifiëren ·
**[aanname]** = plausibel maar ongetoetst.

---

## 1. Wat een operator daadwerkelijk kan exporteren

Er zijn precies drie lagen. Er is **geen** downloadbaar telemetriebestand
met datapunten per seconde.

| Laag | Hoe verkregen | Bevat |
|---|---|---|
| **KML** | Agras Management Platform → flight records selecteren → *View Flight Route* → *Export KML File* | route + mission-level attributen |
| **Excel** | Zelfde platform, *Download as Excel* / *Team Task Data Report* | mission-level regels incl. batterij-SN |
| **Cloud API** | Account-koppeling (zoals AirData en DroneLogbook doen) | rijkste laag, maar geen bestand |

**[bewezen]** AirData, dat een directe SmartFarm-koppeling heeft, stelt dat
Agras-logs in KML binnenkomen en dat dit formaat de gedetailleerde telemetrie
mist die andere DJI-toestellen wel leveren — expliciet inclusief het
batterij-serienummer. Hun support noemt dit een DJI-beperking.

**[bewezen]** De "meer telemetrie"-update van AirData (juni 2026: batterijdata,
vliegsnelheid, sprayeractiviteit) loopt via de account-sync, niet via een
bestand.

**[bewezen]** Derden schrapen de replay-pagina van SmartFarm via de browser-DOM
om per seconde spray flow, route spacing en task speed te krijgen. De auteur
noteert erbij dat tankniveau, hoogte, nozzle-RPM, batterij en echte
GPS-timestamps langs die weg *niet* beschikbaar zijn.

> **Consequentie voor de architectuur:** één vlucht = meerdere bronbestanden.
> Ontwerp niet rond "de KML is het vluchtbestand".

---

## 2. De KML-laag

**[bewezen]** De KML's uit de AcreConnect-demoset zijn het native
AGMS-exportformaat. AcreConnect's eigen handleiding beschrijft de export
rechtstreeks bij DJI, hun FAQ zegt "no formatting is needed, just drop them in",
en ze accepteren uitsluitend `.kml` en `.zip`. Er zit geen normalisatielaag
tussen.

### 2.1 De bestandsnaam is data

**[bewezen]** Twee onafhankelijke bronnen:

- AcreConnect: *"Do not change the name of your flight log. DJI puts critical
  data in the file name."* Een hernoemd bestand levert bij hen de fout
  *"Date is required for the following files"*.
- DroneLogbook release notes: *"Flight Date/time is retrieved from the Agras
  KML filename."*

De parser moet de bestandsnaam dus behandelen als een veld, niet als metadata
die je mag weggooien. Bewaar de originele naam op het `SourceFile`-record en
leid daar de vluchtdatum uit af als de KML zelf geen bruikbare timestamp geeft.

### 2.2 Veldnamen in ExtendedData

**[bewezen]** Een onafhankelijke tool (AGMS2OC, zie §6) die echte AGMS-KML's via
GDAL inleest, adresseert de kolommen als:

```
Route_Spacing
Pilot_Name
Aircraft_Name
```

**[te verifiëren]** Underscores, geen spaties. Controleer in de eigen bestanden
of `<Data name="...">` underscores gebruikt en of "Route Spacing" met spatie
alleen in `<displayName>` staat. Parse altijd op `name`, nooit op `displayName`
— dat laatste is gelokaliseerd en kan per taalinstelling verschillen.

### 2.3 Bekende beperkingen

- **[bewezen]** Coördinaten zijn `lon,lat,0`. Geen echte hoogte, geen
  timestamps per punt. De `Height`-waarde in ExtendedData is de ingestelde
  werkhoogte, geen gemeten telemetrie.
- **[bewezen]** Geen batterij-serienummer.
- **[bewezen]** DroneLogbook moest een fix doen voor *"non-printable chars in
  DJI Log"* bij aircraft-detectie. Trim en saniteer stringvelden defensief.

---

## 3. De Excel-laag

**[bewezen]** Schema afgeleid uit een werkende converter die echte
SmartFarm-exports van een T50 inleest.

- Sheetnaam: **`flight record`** (kleine letters)
- Kolommen:

| Kolom | Voorbeeldwaarde | Opmerking |
|---|---|---|
| `Flight time` | `2026-05-14 09:12:33-09:19:54` | start én eind in één string, eind zonder datum |
| `Flight duration(min:sec)` | `07:21` | |
| `Task Type` | `Spraying` | |
| `Pliot Name` | `J. de Vries` | **DJI's eigen typefout** — niet corrigeren bij het lezen |
| `Aircraft name` | `T50-01` | de bijnaam, niet het serienummer |
| `Battery SN` | `BSN-...` | **zit niet in de KML** |

**[aanname]** De echte export bevat waarschijnlijk meer kolommen; dit is de
bewezen minimumset. Parse tolerant: match op kolomnaam, negeer onbekende
kolommen, faal niet op ontbrekende.

**Parseregel voor `Flight time`:** split op spatie → deel 1 is de datum, deel 2
split op `-` → eerste stuk is de starttijd. De eindtijd erft de datum van de
start, wat misgaat bij vluchten over middernacht.

---

## 4. De Cloud-API-laag

**[bewezen]** Endpoints en responseshapes, uit een echte capture van het
ag-backend. Basis: `https://kr-ag2-api.dji.com/api/web/v1/`

| Endpoint | Levert |
|---|---|
| `flight_records` (gepagineerd) | lijst per vlucht — zie veldenlijst hieronder |
| `flight_records/{id}` | detail, bevat **`hardware_id`** |
| `flight_records/aggr` | totalen over een periode |
| `flight_records/aggr_by_day` | dagtotalen |
| `flight_records/overview` | geclusterde centroïden per viewport |

GraphQL daarnaast met `?name=lands` en `?name=landsCluster` voor percelen.
Die levert signed URLs naar drie losse bestanden per perceel: `geometry`
(begrenzing), `waypoint` (geplande route) en `parameter` (spuitparameters).

### 4.1 Veldvocabulaire per vlucht

**[bewezen]**

```
id                      flyer_name              team_name
nickname                serial_number           location
district                city                    manual_mode
mode_name               usage_type              task_serial_number
mission_serial_number   plot_name               create_date
start_timestamp         end_timestamp           work_time_seconds
created_at              updated_at              work_speed
spray_width             radar_height            spray_usage
sow_usage               new_work_area           lng
lat                     delivery_weight         delivery_net_weight
delivery_work_lap       delivery_group_weight   delivery_group_net_weight
delivery_group_laps
```

### 4.2 Drie valkuilen

**[bewezen] `serial_number` is géén chassisnummer.** Op een flight record is het
een per-vlucht sessie-ID: hetzelfde toestel dat honderd keer vliegt levert
honderd verschillende waarden. Het echte chassisnummer heet `hardware_id` en
zit uitsluitend op het detail-endpoint. Groepeer per toestel op `nickname`, niet
op `serial_number`. Dit is precies het soort veld waarop een parser stilzwijgend
verkeerde aggregaties bouwt.

**[bewezen] `plot_name` is in de praktijk altijd leeg.** Perceelkoppeling vergt
een aparte lands-query plus een ruimtelijke join op de vluchtgeometrie.

**[bewezen] Gemengde eenheden.** Zie §5.

---

## 5. Eenheden

| Veld | Eenheid | Hardheid |
|---|---|---|
| `spray_usage`, `sow_usage` | mL | bewezen |
| `new_work_area` (per vlucht) | m² | bewezen |
| `work_area`, `sum_area` (aggregaten) | m² | bewezen |
| `work_time_seconds` (per vlucht) | seconden | bewezen |
| `work_time`, `sum_time` (aggregaten) | **milliseconden** | afgeleid |
| `work_speed` | m/s | bewezen |
| `spray_width` | m | bewezen |
| `radar_height` | m | bewezen |
| `totalArea`, `workArea` (percelen) | **MU** (≈666,67 m²) | bewezen |

**Onderbouwing van de ms-afleiding:** in de echte aggregaten geeft
`sum_time / count` = 283.568 en `work_time / work_times` = 295.200. Als
milliseconden zijn dat sorties van 284 en 295 seconden — consistent met de
`work_time_seconds` van 381, 441 en 482 op individuele vluchten. Als seconden
zouden het sorties van 79 uur zijn.

**MU is een Chinese oppervlaktemaat** (市亩), 1/15 hectare. Percelen komen in MU
binnen, vluchten in m². Bewaar de bronwaarde plus de omrekening; converteer niet
stilzwijgend.

**Dosis** = `spray_usage / new_work_area`, oftewel `(mL / 1000) / (m² / 10000)`
= L/ha. Bereken dit **per vlucht**, niet uit dagtotalen: in de echte data
varieert de dosis tussen ~19 L/ha gemiddeld en >100 L/ha op individuele dagen.
Een gemiddelde over een dag verbergt dat.

---

## 6. Bronnen

Geraadpleegd augustus 2026. Kolom **niveau**: `volledig` = hele pagina of
bestand gelezen · `fragment` = alleen via zoekresultaat gezien, nog niet
integraal geverifieerd.

### 6.1 Platformleveranciers

| URL | Bewijst | Niveau |
|---|---|---|
| https://app.airdata.com/wiki/Help/DJI+AGRAS | KML is het formaat; telemetrie ontbreekt incl. batterij-SN; juni-2026-update loopt via account-sync; lijst compatibele toestellen (T10 t/m T100) | volledig |
| https://help.acreconnect.io/en/articles/10186084-downloading-dji-kml-flight-logs | de exportworkflow bij DJI, stap voor stap, met screenshots | volledig |
| https://help.acreconnect.io/en/articles/10592608-flight-log-faq | "no formatting is needed, just drop them in"; alleen `.kml`/`.zip`; **"DJI puts critical data in the file name"**; DJI limiteert downloads op 100 records | volledig |
| https://blog.dronelogbook.com/?page_id=134 | release notes: *"Flight Date/time is retrieved from the Agras KML filename"*, spray amount opslaan, fix voor non-printable chars | fragment |
| https://dronelogbook.freshdesk.com/en/support/solutions/articles/151000202015-dji-smartfarm-log-sync | de Agras-sync is een cloud-importer op serienummer, geen bestandsdownload | fragment |
| https://airdata.com/blog/2024/airdata-introduces-automated-flight-log-syncing-for-dji-agras-agricultural-drones | aankondiging van de account-koppeling | fragment |
| https://dronespraypro.com/blogs/news/dji-agras-flight-logs-sync-automatically | context: DJI schakelde cloudsync voor VS-gebruikers uit medio 2024 | fragment |

### 6.2 Toegangspunt bij DJI

| URL | Wat |
|---|---|
| https://account.dji.com/login?appId=dji_ag2_kr&backUrl=https%3A%2F%2Fagms-us.dji.com | Agras Management Platform, VS-instantie. Inloggen met de accountgegevens van de remote controller. Voor EU vermoedelijk een andere host — **nog uit te zoeken**. |
| https://www.dji.com/ag-platform | DJI SmartFarm, productpagina |

### 6.3 GitHub

| URL | Bewijst |
|---|---|
| https://github.com/Nes-Curly13/aeroadmin-afm | API-endpoints, veldvocabulaire per vlucht, eenheden, de `serial_number`-valkuil. Productiesysteem voor een Colombiaanse fumigatie-operator. |
| https://github.com/MaccaDroneMate/flyfreely-uploader | Excel-schema: sheetnaam `flight record`, kolommen incl. `Pliot Name` en `Battery SN` |
| https://github.com/sergiosanlunTK4/DJI_Agras_KML-2-JD_WORKS | KML-veldnamen in echte AGMS-bestanden: `Route_Spacing`, `Pilot_Name`, `Aircraft_Name` |
| https://github.com/SethNC/DJI_Agras_Application_Capture | dat er geen export is; wat de replay-DOM wél toont en wat niet |

Specifieke bestanden in `aeroadmin-afm` die de conclusies dragen (via
`raw.githubusercontent.com/Nes-Curly13/aeroadmin-afm/HEAD/<pad>`):

```
tests/fixtures/djiag-live/perflight-records-sample.json   veldvocabulaire per vlucht
tests/fixtures/djiag-live/flight-response-00-aggr.json    aggregaat-shape + endpoint-URL
tests/fixtures/djiag-live/flight-response-04-aggr_by_day-p1.json
tests/fixtures/djiag-live/flight-response-02-overview.json
docs/DJI_SCRAPER.md                                       de serial_number-valkuil
docs/DJI_AREA_UNITS.md                                    MU / m² / mL
docs/DJI_CLOUD_API.md                                     endpointoverzicht
lib/djiag-graphql-queries.js                              lands-query met signed URLs
```

> **Licentie:** `aeroadmin-afm` heeft geen licentiebestand, dus standaard alle
> rechten voorbehouden. Er is niets uit die repo overgenomen — alleen feiten en
> veldnamen, opnieuw opgeschreven. De fixtures in `fixtures/` zijn gegenereerd
> met verzonnen waarden. Wil je er iets uit hergebruiken, vraag het de auteur.
>
> De andere drie repo's zijn evenmin op licentie gecontroleerd. Ze zijn hier
> gebruikt als *bewijs dat een formaat bestaat*, niet als codebron.

### 6.4 Nog niet uitgezocht

- De EU-host van het Agras Management Platform.
- Of de Excel-export meer kolommen heeft dan de bewezen zes (§3).
- https://help.acreconnect.io/en/articles/10186007-downloading-xag-kml-flight-logs
  — de XAG-tegenhanger, relevant zodra je het XAG-pad uitwerkt.

De laatste is een productiesysteem voor een Colombiaanse fumigatie-operator op
exact dit probleem. Geen licentiebestand, dus niets uit die repo is hier
overgenomen — alleen feiten en veldnamen, opnieuw opgeschreven. De fixtures in
`fixtures/` zijn door mij gegenereerd met neutrale waarden.

---

## 7. Voorgestelde volgorde

1. Verifieer §2.2 tegen de eigen 19 KML's: underscores of spaties, en waar
   "Route Spacing" precies staat.
2. Voeg de bestandsnaam toe als veld op het `SourceFile`-record.
3. Maak het model multi-bron per vlucht, met de KML als verplichte bron en
   Excel als optionele verrijking.
4. Pas dán de zes parserverbeteringen toe — met de eenheden uit §5 expliciet
   in de code, niet impliciet.
5. Vraag een operator om 3–5 KML's plus de Excel-export van dezelfde vluchten,
   bij voorkeur van een T50 of T70. Dat is de enige manier om §3 te
   verifiëren; publiek downloadbare echte Agras-bestanden bestaan niet.
