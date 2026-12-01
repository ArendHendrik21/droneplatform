"""Languages of the customer report (docs/adr/0020-report-languages.md).

The report is written in Dutch in the code; T() returns the text in the
report's language from CATALOG, keyed by the Dutch text. The language is
set for the duration of one snapshot build or PDF render (use_language).
Only fixed wording is translated: names, descriptions and notes the
operator wrote stay as written.

A Dutch text without an entry in CATALOG is a bug, not a fallback: T()
raises, and tests/unit/test_report_i18n.py checks that every T() call in the
report code has all languages.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime

LANGUAGES = ("nl", "en", "it", "de")
LANGUAGE_NAMES = {"nl": "Nederlands", "en": "English", "it": "Italiano", "de": "Deutsch"}
DEFAULT_LANGUAGE = "nl"

_language: ContextVar[str] = ContextVar("report_language", default=DEFAULT_LANGUAGE)


@contextmanager
def use_language(language: str | None) -> Iterator[str]:
    language = language if language in LANGUAGES else DEFAULT_LANGUAGE
    token = _language.set(language)
    try:
        yield language
    finally:
        _language.reset(token)


def current() -> str:
    return _language.get()


# Keys that are not themselves the Dutch text: two different words that are
# the same in Dutch ("Middel": product, and medium severity).
_DUTCH = {"Middel_severity": "Middel"}


def T(text: str, **values: object) -> str:  # noqa: N802 - reads as a marker in the code
    language = current()
    if language == "nl":
        text = _DUTCH.get(text, text)
    else:
        entry = CATALOG.get(text)
        if entry is None:
            raise KeyError(f"No translation for report text: {text!r}")
        text = entry[LANGUAGES.index(language) - 1]
    return text.format(**values) if values else text


def decimal_separator() -> str:
    return "." if current() == "en" else ","


def thousands_separator() -> str:
    return "," if current() == "en" else "."


def fmt_date(iso: str | None) -> str | None:
    """2026-06-14 -> 14-06-2026 (nl), 14/06/2026 (en, it), 14.06.2026 (de)."""
    if not iso:
        return None
    year, month, day = iso[:10].split("-")
    separator = {"nl": "-", "de": "."}.get(current(), "/")
    return f"{day}{separator}{month}{separator}{year}"


def fmt_datetime(value: datetime) -> str:
    return f"{fmt_date(value.date().isoformat())} {value.strftime('%H:%M')}"


# Dutch text -> (English, Italian, German). Plural forms are separate keys.
CATALOG: dict[str, tuple[str, str, str]] = {
    # --- general ---
    "niet beschikbaar": ("not available", "non disponibile", "nicht verfügbar"),
    "niet ingevuld": ("not filled in", "non compilato", "nicht ausgefüllt"),
    # --- section titles ---
    "Waarnemingen": ("Observations", "Osservazioni", "Beobachtungen"),
    "Vluchten": ("Flights", "Voli", "Flüge"),
    "Perceel": ("Field", "Appezzamento", "Parzelle"),
    "Dekking": ("Coverage", "Copertura", "Abdeckung"),
    "Registratie gewasbescherming": (
        "Plant protection record",
        "Registro dei trattamenti fitosanitari",
        "Pflanzenschutz-Aufzeichnung",
    ),
    "Datakwaliteit en beperkingen": (
        "Data quality and limitations",
        "Qualità dei dati e limiti",
        "Datenqualität und Einschränkungen",
    ),
    # --- disclaimer and method ---
    "Dit rapport geeft vastgelegde en uit vluchtgegevens berekende waarden weer. "
    "Het is geen verklaring dat de behandeling aan wet- en regelgeving voldoet.": (
        "This report shows recorded values and values calculated from flight data. "
        "It is not a statement that the treatment complies with laws and regulations.",
        "Questo rapporto riporta valori registrati e valori calcolati dai dati di volo. "
        "Non è una dichiarazione che il trattamento sia conforme a leggi e regolamenti.",
        "Dieser Bericht gibt erfasste und aus Flugdaten berechnete Werte wieder. "
        "Er ist keine Erklärung, dass die Behandlung Gesetzen und Vorschriften entspricht.",
    ),
    "Dekking is berekend uit de vliegroute en de werkbreedte uit het bronbestand van de drone, "
    "niet gemeten op het perceel.": (
        "Coverage is calculated from the flight route and the working width in the drone's source file, "
        "not measured in the field.",
        "La copertura è calcolata dal percorso di volo e dalla larghezza di lavoro "
        "nel file sorgente del drone, non misurata sull'appezzamento.",
        "Die Abdeckung ist aus der Flugroute und der Arbeitsbreite in der Quelldatei der Drohne berechnet, "
        "nicht auf der Parzelle gemessen.",
    ),
    # --- coverage status and warnings ---
    "Er is geen perceel aan deze opdracht gekoppeld; de dekking is niet berekend.": (
        "No field is linked to this job; coverage has not been calculated.",
        "Nessun appezzamento è collegato a questo incarico; la copertura non è stata calcolata.",
        "Diesem Auftrag ist keine Parzelle zugeordnet; die Abdeckung wurde nicht berechnet.",
    ),
    "Het perceel heeft geen vastgelegde grens; de dekking is niet berekend.": (
        "The field has no recorded boundary; coverage has not been calculated.",
        "L'appezzamento non ha un confine registrato; la copertura non è stata calcolata.",
        "Für die Parzelle ist keine Grenze erfasst; die Abdeckung wurde nicht berechnet.",
    ),
    "Er zijn geen toepassingsvluchten; de dekking is niet berekend.": (
        "There are no application flights; coverage has not been calculated.",
        "Non ci sono voli di applicazione; la copertura non è stata calcolata.",
        "Es gibt keine Ausbringungsflüge; die Abdeckung wurde nicht berechnet.",
    ),
    "Bij minstens één vlucht was de dekking in het bronbestand al tot de eigen veldgrens van de drone "
    "beperkt. Spuiten buiten het perceel is daardoor mogelijk niet volledig zichtbaar.": (
        "For at least one flight the coverage in the source file was already limited to the drone's own "
        "field boundary. Spraying outside the field may therefore not be fully visible.",
        "Per almeno un volo la copertura nel file sorgente era già limitata al confine del campo del drone. "
        "L'irrorazione fuori dall'appezzamento potrebbe quindi non essere del tutto visibile.",
        "Bei mindestens einem Flug war die Abdeckung in der Quelldatei bereits auf die eigene Feldgrenze der "
        "Drohne beschränkt. Ausbringung außerhalb der Parzelle ist daher möglicherweise nicht vollständig "
        "sichtbar.",
    ),
    "Geen enkele toepassingsvlucht heeft een berekende dekking.": (
        "No application flight has a calculated coverage.",
        "Nessun volo di applicazione ha una copertura calcolata.",
        "Kein Ausbringungsflug hat eine berechnete Abdeckung.",
    ),
    "{n} toepassingsvlucht zonder berekende dekking; deze telt niet mee in de dekking.": (
        "{n} application flight without calculated coverage; it does not count towards the coverage.",
        "{n} volo di applicazione senza copertura calcolata; non è conteggiato nella copertura.",
        "{n} Ausbringungsflug ohne berechnete Abdeckung; er zählt nicht zur Abdeckung.",
    ),
    "{n} toepassingsvluchten zonder berekende dekking; deze tellen niet mee in de dekking.": (
        "{n} application flights without calculated coverage; they do not count towards the coverage.",
        "{n} voli di applicazione senza copertura calcolata; non sono conteggiati nella copertura.",
        "{n} Ausbringungsflüge ohne berechnete Abdeckung; sie zählen nicht zur Abdeckung.",
    ),
    "Melding bij de dekking: {code}.": (
        "Note on coverage: {code}.",
        "Avviso sulla copertura: {code}.",
        "Hinweis zur Abdeckung: {code}.",
    ),
    # --- flight warnings ---
    "De vliegroute ontbreekt in het bronbestand.": (
        "The flight route is missing from the source file.",
        "Il percorso di volo manca nel file sorgente.",
        "Die Flugroute fehlt in der Quelldatei.",
    ),
    "Het bronbestand bevat geen veldgrens van de drone.": (
        "The source file contains no field boundary from the drone.",
        "Il file sorgente non contiene un confine del campo del drone.",
        "Die Quelldatei enthält keine Feldgrenze der Drohne.",
    ),
    "Tijdstippen ontbreken in het bronbestand.": (
        "Times are missing from the source file.",
        "Gli orari mancano nel file sorgente.",
        "Zeitangaben fehlen in der Quelldatei.",
    ),
    "Het tijdstip van de vlucht ontbreekt in het bronbestand.": (
        "The time of the flight is missing from the source file.",
        "L'orario del volo manca nel file sorgente.",
        "Der Zeitpunkt des Flugs fehlt in der Quelldatei.",
    ),
    "De starttijd in het bronbestand heeft geen tijdzone.": (
        "The start time in the source file has no time zone.",
        "L'ora di inizio nel file sorgente non ha un fuso orario.",
        "Die Startzeit in der Quelldatei hat keine Zeitzone.",
    ),
    "Het tijdstip komt uit de bestandsnaam; de tijdzone daarvan is niet bevestigd.": (
        "The time comes from the file name; its time zone is not confirmed.",
        "L'orario proviene dal nome del file; il suo fuso orario non è confermato.",
        "Die Zeit stammt aus dem Dateinamen; deren Zeitzone ist nicht bestätigt.",
    ),
    "De vluchttijd loopt over middernacht; de datum is niet eenduidig.": (
        "The flight time runs past midnight; the date is ambiguous.",
        "L'orario del volo supera la mezzanotte; la data non è univoca.",
        "Die Flugzeit reicht über Mitternacht; das Datum ist nicht eindeutig.",
    ),
    "Het middel staat niet in het bronbestand.": (
        "The product is not in the source file.",
        "Il prodotto non è nel file sorgente.",
        "Das Mittel steht nicht in der Quelldatei.",
    ),
    "Toepassingsgegevens ontbreken in het bronbestand.": (
        "Application data are missing from the source file.",
        "I dati di applicazione mancano nel file sorgente.",
        "Ausbringungsdaten fehlen in der Quelldatei.",
    ),
    "De vluchtduur in het bronbestand kon niet worden gelezen.": (
        "The flight duration in the source file could not be read.",
        "Non è stato possibile leggere la durata del volo nel file sorgente.",
        "Die Flugdauer in der Quelldatei konnte nicht gelesen werden.",
    ),
    "Het tijdstip in de bestandsnaam kon niet worden gelezen.": (
        "The time in the file name could not be read.",
        "Non è stato possibile leggere l'orario nel nome del file.",
        "Die Zeit im Dateinamen konnte nicht gelesen werden.",
    ),
    "De vluchttijd in het bronbestand kon niet worden gelezen.": (
        "The flight time in the source file could not be read.",
        "Non è stato possibile leggere l'orario del volo nel file sorgente.",
        "Die Flugzeit in der Quelldatei konnte nicht gelesen werden.",
    ),
    "De vluchtduur is niet beschikbaar: start- of eindtijd ontbreekt.": (
        "The flight duration is not available: start or end time is missing.",
        "La durata del volo non è disponibile: manca l'ora di inizio o di fine.",
        "Die Flugdauer ist nicht verfügbar: Start- oder Endzeit fehlt.",
    ),
    "Een waarde in het bronbestand kon niet worden gelezen ({code}).": (
        "A value in the source file could not be read ({code}).",
        "Non è stato possibile leggere un valore nel file sorgente ({code}).",
        "Ein Wert in der Quelldatei konnte nicht gelesen werden ({code}).",
    ),
    "Melding uit het takenrapport ({code}).": (
        "Note from the task report ({code}).",
        "Avviso dal rapporto delle attività ({code}).",
        "Hinweis aus dem Aufgabenbericht ({code}).",
    ),
    "Overige melding in de vluchtgegevens ({code}).": (
        "Other note in the flight data ({code}).",
        "Altro avviso nei dati di volo ({code}).",
        "Sonstiger Hinweis in den Flugdaten ({code}).",
    ),
    "Er zijn geen vluchten aan deze opdracht gekoppeld.": (
        "No flights are linked to this job.",
        "Nessun volo è collegato a questo incarico.",
        "Diesem Auftrag sind keine Flüge zugeordnet.",
    ),
    "onbekend tijdstip": ("unknown time", "orario sconosciuto", "unbekannter Zeitpunkt"),
    "Vlucht {when}": ("Flight {when}", "Volo {when}", "Flug {when}"),
    "Alle vluchten": ("All flights", "Tutti i voli", "Alle Flüge"),
    "Beide vluchten": ("Both flights", "Entrambi i voli", "Beide Flüge"),
    "{n} van {total} vluchten": ("{n} of {total} flights", "{n} di {total} voli", "{n} von {total} Flügen"),
    # --- labels ---
    "Toepassing": ("Application", "Applicazione", "Ausbringung"),
    "Verkenning": ("Reconnaissance", "Ricognizione", "Erkundung"),
    "Uit vluchtgegevens": ("From flight data", "Dai dati di volo", "Aus Flugdaten"),
    "Berekend uit vluchtgegevens": (
        "Calculated from flight data",
        "Calcolato dai dati di volo",
        "Aus Flugdaten berechnet",
    ),
    "Afgeleid": ("Derived", "Derivato", "Abgeleitet"),
    "Ingevoerd door uitvoerder": (
        "Entered by the operator",
        "Inserito dall'operatore",
        "Vom Ausführenden eingegeben",
    ),
    "Externe bron": ("External source", "Fonte esterna", "Externe Quelle"),
    "Soort gebruik": ("Type of use", "Tipo di impiego", "Art der Verwendung"),
    "Middel": ("Product", "Prodotto", "Mittel"),
    "Toelatingsnummer": ("Authorisation number", "Numero di registrazione", "Zulassungsnummer"),
    "Datum": ("Date", "Data", "Datum"),
    "Starttijd": ("Start time", "Ora di inizio", "Startzeit"),
    "Dosering": ("Dose", "Dose", "Aufwandmenge"),
    "Eenheid dosering": ("Dose unit", "Unità della dose", "Einheit der Aufwandmenge"),
    "Perceelreferentie": ("Field reference", "Riferimento appezzamento", "Parzellenreferenz"),
    "Behandelde oppervlakte (ha)": (
        "Treated area (ha)",
        "Superficie trattata (ha)",
        "Behandelte Fläche (ha)",
    ),
    "Behandelde oppervlakte": ("Treated area", "Superficie trattata", "Behandelte Fläche"),
    "Gewas": ("Crop", "Coltura", "Kultur"),
    "EPPO-code gewas": ("Crop EPPO code", "Codice EPPO della coltura", "EPPO-Code der Kultur"),
    "Groeistadium (BBCH)": ("Growth stage (BBCH)", "Stadio di crescita (BBCH)", "Entwicklungsstadium (BBCH)"),
    "Apparatuur": ("Equipment", "Attrezzatura", "Gerät"),
    "Toegepaste hoeveelheid": ("Quantity applied", "Quantità applicata", "Ausgebrachte Menge"),
    "Eenheid hoeveelheid": ("Quantity unit", "Unità della quantità", "Einheit der Menge"),
    "Gewasstand": ("Crop condition", "Stato della coltura", "Bestandszustand"),
    "Schade": ("Damage", "Danno", "Schaden"),
    "Onkruid": ("Weeds", "Infestanti", "Unkraut"),
    "Water": ("Water", "Acqua", "Wasser"),
    "Obstakel": ("Obstacle", "Ostacolo", "Hindernis"),
    "Overig": ("Other", "Altro", "Sonstiges"),
    "Laag": ("Low", "Bassa", "Gering"),
    "Middel_severity": ("Medium", "Media", "Mittel"),
    "Hoog": ("High", "Alta", "Hoch"),
    "Ingetekend door uitvoerder": (
        "Drawn by the operator",
        "Disegnato dall'operatore",
        "Vom Ausführenden gezeichnet",
    ),
    "Geïmporteerd": ("Imported", "Importato", "Importiert"),
    "Overgenomen uit vluchtgegevens": (
        "Taken from flight data",
        "Ripreso dai dati di volo",
        "Aus Flugdaten übernommen",
    ),
    # --- application record ---
    "Registratie gewasbescherming niet volledig ingevuld: {fields}.": (
        "Plant protection record not completely filled in: {fields}.",
        "Registro dei trattamenti fitosanitari non compilato completamente: {fields}.",
        "Pflanzenschutz-Aufzeichnung nicht vollständig ausgefüllt: {fields}.",
    ),
    "Afschrift van de registratie (artikel 4 van Uitvoeringsverordening (EU) 2023/564). "
    "Herkomst per waarde: uit vluchtgegevens, berekend, of ingevoerd door de uitvoerder.": (
        "Copy of the record (Article 4 of Implementing Regulation (EU) 2023/564). "
        "Origin per value: from flight data, calculated, or entered by the operator.",
        "Copia del registro (articolo 4 del regolamento di esecuzione (UE) 2023/564). "
        "Origine di ogni valore: dai dati di volo, calcolato o inserito dall'operatore.",
        "Abschrift der Aufzeichnung (Artikel 4 der Durchführungsverordnung (EU) 2023/564). "
        "Herkunft je Wert: aus Flugdaten, berechnet oder vom Ausführenden eingegeben.",
    ),
    "Behandeling van oppervlakten (bijlage, deel A)": (
        "Treatment of areas (Annex, Part A)",
        "Trattamento di superfici (allegato, parte A)",
        "Behandlung von Flächen (Anhang, Teil A)",
    ),
    "Voor deze opdracht is geen registratie vastgelegd.": (
        "No record has been made for this job.",
        "Per questo incarico non è stato registrato alcun trattamento.",
        "Für diesen Auftrag ist keine Aufzeichnung erfasst.",
    ),
    "Registratie {index}": ("Record {index}", "Registrazione {index}", "Aufzeichnung {index}"),
    "Gegeven": ("Item", "Voce", "Angabe"),
    "Waarde": ("Value", "Valore", "Wert"),
    "Herkomst": ("Origin", "Origine", "Herkunft"),
    # --- observations ---
    "Waarnemingen die de uitvoerder heeft vastgesteld en ondertekend. "
    "Voorstellen die niet zijn beoordeeld, staan er niet in.": (
        "Observations the operator has confirmed and signed. "
        "Suggestions that were not reviewed are not included.",
        "Osservazioni accertate e firmate dall'operatore. Le proposte non esaminate non sono incluse.",
        "Beobachtungen, die der Ausführende festgestellt und unterzeichnet hat. "
        "Nicht geprüfte Vorschläge sind nicht enthalten.",
    ),
    "Bij deze opdracht zijn geen waarnemingen vastgelegd.": (
        "No observations have been recorded for this job.",
        "Per questo incarico non sono state registrate osservazioni.",
        "Für diesen Auftrag sind keine Beobachtungen erfasst.",
    ),
    "Nr.": ("No.", "N.", "Nr."),
    "Gezien op": ("Seen on", "Rilevato il", "Gesehen am"),
    "Soort": ("Type", "Tipo", "Art"),
    "Ernst": ("Severity", "Gravità", "Schwere"),
    "Omschrijving": ("Description", "Descrizione", "Beschreibung"),
    "Foto's bij de waarnemingen": (
        "Photos of the observations",
        "Foto delle osservazioni",
        "Fotos zu den Beobachtungen",
    ),
    "Nr. {number}": ("No. {number}", "N. {number}", "Nr. {number}"),
    "gemaakt {when}": ("taken {when}", "scattata il {when}", "aufgenommen {when}"),
    "{distance} m van de vastgelegde plek": (
        "{distance} m from the recorded spot",
        "a {distance} m dal punto registrato",
        "{distance} m von der erfassten Stelle",
    ),
    "{caption}: foto niet beschikbaar (controlegetal {checksum}…).": (
        "{caption}: photo not available (checksum {checksum}…).",
        "{caption}: foto non disponibile (codice di controllo {checksum}…).",
        "{caption}: Foto nicht verfügbar (Prüfsumme {checksum}…).",
    ),
    # --- header ---
    "Behandelrapport": ("Treatment report", "Rapporto di trattamento", "Behandlungsbericht"),
    "Opdracht {reference}": ("Job {reference}", "Incarico {reference}", "Auftrag {reference}"),
    "Opdrachtgever": ("Client", "Committente", "Auftraggeber"),
    "Dienst": ("Service", "Servizio", "Leistung"),
    "Geplande datum": ("Planned date", "Data prevista", "Geplantes Datum"),
    "Uitgevoerd op": ("Carried out on", "Eseguito il", "Durchgeführt am"),
    "Uitvoerder": ("Operator", "Operatore", "Ausführender"),
    "Rapport": ("Report", "Rapporto", "Bericht"),
    "versie {version}, opgesteld {when}": (
        "version {version}, prepared {when}",
        "versione {version}, redatto il {when}",
        "Version {version}, erstellt am {when}",
    ),
    "{first} t/m {last}": ("{first} to {last}", "dal {first} al {last}", "{first} bis {last}"),
    " (volgens bestandsnaam van de drone)": (
        " (according to the drone's file name)",
        " (secondo il nome del file del drone)",
        " (laut Dateiname der Drohne)",
    ),
    # --- map ---
    "Niet behandeld binnen perceel": (
        "Not treated within the field",
        "Non trattato all'interno dell'appezzamento",
        "Nicht behandelt innerhalb der Parzelle",
    ),
    "Behandeld binnen perceel": (
        "Treated within the field",
        "Trattato all'interno dell'appezzamento",
        "Behandelt innerhalb der Parzelle",
    ),
    "Behandeld buiten perceel": (
        "Treated outside the field",
        "Trattato fuori dall'appezzamento",
        "Behandelt außerhalb der Parzelle",
    ),
    "Perceelgrens": ("Field boundary", "Confine dell'appezzamento", "Parzellengrenze"),
    "Waarneming": ("Observation", "Osservazione", "Beobachtung"),
    # --- coverage section ---
    "De dekking is niet berekend.": (
        "Coverage has not been calculated.",
        "La copertura non è stata calcolata.",
        "Die Abdeckung wurde nicht berechnet.",
    ),
    "Perceeloppervlak": ("Field area", "Superficie dell'appezzamento", "Fläche der Parzelle"),
    "{covered} ({percent} van het perceel)": (
        "{covered} ({percent} of the field)",
        "{covered} ({percent} dell'appezzamento)",
        "{covered} ({percent} der Parzelle)",
    ),
    "Meer dan eens behandeld": ("Treated more than once", "Trattato più di una volta", "Mehrfach behandelt"),
    "Toepassingsvluchten": ("Application flights", "Voli di applicazione", "Ausbringungsflüge"),
    "{method} Rekenstelsel {crs}, methode versie {algorithm}, perceelgrens versie {boundary}.": (
        "{method} Coordinate system {crs}, method version {algorithm}, field boundary version {boundary}.",
        "{method} Sistema di riferimento {crs}, versione del metodo {algorithm}, "
        "versione del confine {boundary}.",
        "{method} Koordinatensystem {crs}, Methodenversion {algorithm}, "
        "Version der Parzellengrenze {boundary}.",
    ),
    # --- field section ---
    "Naam": ("Name", "Nome", "Name"),
    "Oppervlakte volgens perceelgrens": (
        "Area according to the field boundary",
        "Superficie secondo il confine",
        "Fläche laut Parzellengrenze",
    ),
    "Herkomst perceelgrens": (
        "Origin of the field boundary",
        "Origine del confine",
        "Herkunft der Parzellengrenze",
    ),
    ", versie {version}": (", version {version}", ", versione {version}", ", Version {version}"),
    # --- flights section ---
    "Tijd": ("Time", "Ora", "Zeit"),
    "Toestel": ("Aircraft", "Aeromobile", "Luftfahrzeug"),
    "Duur": ("Duration", "Durata", "Dauer"),
    "Oppervlak": ("Area", "Superficie", "Fläche"),
    "Volume": ("Volume", "Volume", "Volumen"),
    "{n} vlucht": ("{n} flight", "{n} volo", "{n} Flug"),
    "{n} vluchten": ("{n} flights", "{n} voli", "{n} Flüge"),
    "totale duur {duration}": (
        "total duration {duration}",
        "durata totale {duration}",
        "Gesamtdauer {duration}",
    ),
    " ({known} van {total} vluchten met bekende duur)": (
        " ({known} of {total} flights with known duration)",
        " ({known} di {total} voli con durata nota)",
        " ({known} von {total} Flügen mit bekannter Dauer)",
    ),
    "totaal volume {volume}": ("total volume {volume}", "volume totale {volume}", "Gesamtvolumen {volume}"),
    " ({known} van {total} toepassingsvluchten met bekend volume)": (
        " ({known} of {total} application flights with known volume)",
        " ({known} di {total} voli di applicazione con volume noto)",
        " ({known} von {total} Ausbringungsflügen mit bekanntem Volumen)",
    ),
    ". Oppervlak per vlucht is berekend uit de vliegroute.": (
        ". Area per flight is calculated from the flight route.",
        ". La superficie per volo è calcolata dal percorso di volo.",
        ". Die Fläche je Flug ist aus der Flugroute berechnet.",
    ),
    " * Tijd uit de bestandsnaam van de drone; de tijdzone daarvan is niet bevestigd.": (
        " * Time from the drone's file name; its time zone is not confirmed.",
        " * Orario dal nome del file del drone; il suo fuso orario non è confermato.",
        " * Zeit aus dem Dateinamen der Drohne; deren Zeitzone ist nicht bestätigt.",
    ),
    "{hours} u {minutes} min": (
        "{hours} h {minutes} min",
        "{hours} h {minutes} min",
        "{hours} Std. {minutes} Min.",
    ),
    "{minutes} min {seconds} s": (
        "{minutes} min {seconds} s",
        "{minutes} min {seconds} s",
        "{minutes} Min. {seconds} s",
    ),
    # --- operator note and data quality ---
    "Opmerking van de uitvoerder": (
        "Note from the operator",
        "Nota dell'operatore",
        "Anmerkung des Ausführenden",
    ),
    "Deze tekst is door de uitvoerder zelf geschreven.": (
        "This text was written by the operator.",
        "Questo testo è stato scritto dall'operatore.",
        "Dieser Text wurde vom Ausführenden selbst geschrieben.",
    ),
    "Geen meldingen bij de gegevens van deze opdracht.": (
        "No notes on the data of this job.",
        "Nessun avviso sui dati di questo incarico.",
        "Keine Hinweise zu den Daten dieses Auftrags.",
    ),
    "Op verzoek van de uitvoerder niet in dit rapport opgenomen: {titles}.": (
        "Left out of this report at the operator's request: {titles}.",
        "Non incluso in questo rapporto su richiesta dell'operatore: {titles}.",
        "Auf Wunsch des Ausführenden nicht in diesen Bericht aufgenommen: {titles}.",
    ),
    # --- footer and document title ---
    "opdracht {reference}": ("job {reference}", "incarico {reference}", "Auftrag {reference}"),
    "Behandelrapport versie {version}": (
        "Treatment report version {version}",
        "Rapporto di trattamento versione {version}",
        "Behandlungsbericht Version {version}",
    ),
    "pagina {page} van {total}": (
        "page {page} of {total}",
        "pagina {page} di {total}",
        "Seite {page} von {total}",
    ),
    "Behandelrapport {reference} versie {version}": (
        "Treatment report {reference} version {version}",
        "Rapporto di trattamento {reference} versione {version}",
        "Behandlungsbericht {reference} Version {version}",
    ),
}
