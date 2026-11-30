"""The compliance source register as data (PROJECT_SPEC.md §6, §7;
docs/research/compliance-italie-toscane-eu.md; docs/adr/0013-compliance-checklist.md).

Every rule says what a source requires, where it applies and how sure we
are of it. None says an operation is allowed (SECURITY.md §21, §23). A
rule's hash covers its content, so a verification made against an older
version of a rule is shown as made against a changed source.

Adding a country or region is adding rules here, not new code. Every rule
needs a source and a date it was last checked.
"""

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import date
from enum import StrEnum


class WorkType(StrEnum):
    RECONNAISSANCE = "reconnaissance"  # nothing released
    SPREADING = "spreading"  # seed, granular fertiliser
    SPRAYING_PPP = "spraying_ppp"  # plant protection products (pesticides)
    SPRAYING_OTHER = "spraying_other"  # liquid fertiliser, biostimulants, water


RELEASING = (WorkType.SPREADING, WorkType.SPRAYING_PPP, WorkType.SPRAYING_OTHER)


class Track(StrEnum):
    AVIATION = "aviation"
    PLANT_PROTECTION = "plant_protection"
    RECORDS = "records"
    GENERAL = "general"


class RuleStatus(StrEnum):
    IN_FORCE = "in_force"
    # The law exists but cannot be used until an implementing act appears.
    AWAITING_IMPLEMENTATION = "awaiting_implementation"


@dataclass(frozen=True, slots=True)
class Rule:
    id: str
    jurisdiction: str  # "EU", ISO 3166-1 ("IT") or ISO 3166-2 ("IT-52", "IT-BZ")
    track: Track
    title: str
    requires: str  # what the source requires, in plain words
    source: str
    source_url: str
    status: RuleStatus
    last_checked: date
    work_types: tuple[WorkType, ...]  # empty: every job
    evidence_kinds: tuple[str, ...] = ()  # document kinds that can serve as evidence
    # Only when the job is outside the country of UAS operator registration.
    cross_border_only: bool = False
    note: str | None = None
    certainty: str = "proven"  # proven | derived (docs/research legend)
    tags: tuple[str, ...] = field(default=())

    @property
    def content_hash(self) -> str:
        data = asdict(self)
        data["last_checked"] = None  # re-checking without change keeps verifications valid
        return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


CHECKED = date(2026, 11, 30)

RULES: tuple[Rule, ...] = (
    # --- EU, aviation -------------------------------------------------------
    Rule(
        id="eu.uas.operator-registration",
        jurisdiction="EU",
        track=Track.AVIATION,
        title="UAS operator registration",
        requires=(
            "The operator is registered in the Member State of residence (natural person) or principal "
            "place of business (legal person), in one Member State only."
        ),
        source="Implementing Regulation (EU) 2019/947, art. 14",
        source_url="https://eur-lex.europa.eu/eli/reg_impl/2019/947",
        status=RuleStatus.IN_FORCE,
        last_checked=CHECKED,
        work_types=(),
        evidence_kinds=("operator_registration",),
    ),
    Rule(
        id="eu.uas.specific-category",
        jurisdiction="EU",
        track=Track.AVIATION,
        title="Specific category for dropping material",
        requires=(
            "Dropping material (seed, fertiliser, spray liquid) is outside the open category: the operation "
            "needs a declaration under a standard scenario or an operational authorisation."
        ),
        source="Implementing Regulation (EU) 2019/947",
        source_url="https://eur-lex.europa.eu/eli/reg_impl/2019/947",
        status=RuleStatus.IN_FORCE,
        last_checked=CHECKED,
        work_types=RELEASING,
        evidence_kinds=("authorization",),
    ),
    Rule(
        id="eu.uas.cross-border",
        jurisdiction="EU",
        track=Track.AVIATION,
        title="Operation outside the country of registration",
        requires=(
            "For a specific-category operation in another Member State, the operator first holds the "
            "authorisation (or declaration) from the country of registration and then applies to the "
            "authority of the country of operation, which may add local conditions."
        ),
        source="Implementing Regulation (EU) 2019/947, art. 13",
        source_url="https://www.easa.europa.eu/en/faq/131129",
        status=RuleStatus.IN_FORCE,
        last_checked=CHECKED,
        work_types=RELEASING,
        evidence_kinds=("notification", "authorization"),
        cross_border_only=True,
    ),
    # --- EU, plant protection -------------------------------------------------
    Rule(
        id="eu.ppp.aerial-spraying-ban",
        jurisdiction="EU",
        track=Track.PLANT_PROTECTION,
        title="Aerial spraying of plant protection products",
        requires=(
            "Aerial spraying of plant protection products is prohibited, drones included, unless the Member "
            "State grants a derogation under its national rules."
        ),
        source="Directive 2009/128/EC, art. 9",
        source_url="https://eur-lex.europa.eu/eli/dir/2009/128",
        status=RuleStatus.IN_FORCE,
        last_checked=CHECKED,
        work_types=(WorkType.SPRAYING_PPP,),
        evidence_kinds=("authorization", "notification"),
        note=(
            "Proposal COM(2025) 1021 (Omnibus X) would add an art. 9a for certain drone types; "
            "not adopted on the date checked."
        ),
    ),
    Rule(
        id="eu.ppp.label",
        jurisdiction="EU",
        track=Track.PLANT_PROTECTION,
        title="Product authorised for this use",
        requires=(
            "The product is authorised for the use as described on its label; application by drone must "
            "be covered by that authorisation."
        ),
        source="Regulation (EC) No 1107/2009",
        source_url="https://eur-lex.europa.eu/eli/reg/2009/1107",
        status=RuleStatus.IN_FORCE,
        last_checked=CHECKED,
        work_types=(WorkType.SPRAYING_PPP,),
        evidence_kinds=("product_label",),
    ),
    Rule(
        id="eu.ppp.user-certificate",
        jurisdiction="EU",
        track=Track.PLANT_PROTECTION,
        title="Professional user certificate",
        requires=(
            "Professional users of plant protection products hold a certificate under the national "
            "certification system. The Directive does not provide for recognition of another Member "
            "State's certificate."
        ),
        source="Directive 2009/128/EC, art. 5",
        source_url="https://eur-lex.europa.eu/eli/dir/2009/128",
        status=RuleStatus.IN_FORCE,
        last_checked=CHECKED,
        work_types=(WorkType.SPRAYING_PPP,),
        evidence_kinds=("certificate",),
    ),
    Rule(
        id="eu.records.2023-564",
        jurisdiction="EU",
        track=Track.RECORDS,
        title="Record of plant protection product use",
        requires=(
            "Each use is recorded with the content of Regulation (EU) 2023/564 and held in a "
            "machine-readable electronic format; Member States may defer the electronic format for uses "
            "before 1 January 2027 (Regulation (EU) 2025/2203)."
        ),
        source="Implementing Regulations (EU) 2023/564 and 2025/2203",
        source_url="https://eur-lex.europa.eu/eli/reg_impl/2023/564",
        status=RuleStatus.IN_FORCE,
        last_checked=CHECKED,
        work_types=(WorkType.SPRAYING_PPP,),
        note="The application record on this job holds these fields.",
    ),
    # --- Italy ---------------------------------------------------------------
    Rule(
        id="it.enac.insurance",
        jurisdiction="IT",
        track=Track.AVIATION,
        title="Third-party liability insurance",
        requires="The UAS operator holds adequate third-party liability insurance before flying.",
        source="ENAC, obligations of the UAS operator",
        source_url="https://www.enac.gov.it/?p=47712",
        status=RuleStatus.IN_FORCE,
        last_checked=CHECKED,
        work_types=(),
        evidence_kinds=("insurance",),
    ),
    Rule(
        id="it.enac.cross-border",
        jurisdiction="IT",
        track=Track.AVIATION,
        title="ENAC cross-border application",
        requires=(
            "Operators registered in another EASA country apply to ENAC at least 60 days before the "
            "operation (deposit EUR 353 plus EUR 2 stamp duty, airspace reservation if needed), apply "
            "ENAC's local conditions and plan BVLOS flights in d-flight."
        ),
        source="ENAC, EU/EASA operators (art. 13 Reg. 2019/947; UAS-IT art. 23)",
        source_url=(
            "https://www.enac.gov.it/en/sicurezza-aerea/are-you-an-operator-holding-an-operational-"
            "authorization-in-the-specific-category-issued-from-another-eu-member-state-or-easa-country"
            "-i-a-w-eu-reg-2019-947/"
        ),
        status=RuleStatus.IN_FORCE,
        last_checked=CHECKED,
        work_types=RELEASING,
        evidence_kinds=("notification", "authorization"),
        cross_border_only=True,
    ),
    Rule(
        id="it.ppp.drone-derogation",
        jurisdiction="IT",
        track=Track.PLANT_PROTECTION,
        title="Italian drone spraying trial (art. 13-bis D.Lgs. 150/2012)",
        requires=(
            "Spraying plant protection products by drone is a three-year trial by derogation: before the "
            "treatments, a SCIA to the regional phytosanitary service with a sworn agronomic report. The "
            "crops, products and method are set by an interministerial decree."
        ),
        source="Legge 182/2025, art. 6 (art. 13-bis D.Lgs. 150/2012)",
        source_url="https://terraevita.edagricole.it/agrofarmaci-difesa/droni-in-agricoltura-il-punto-a-eima-tra-norme-e-sperimentazioni/",
        status=RuleStatus.AWAITING_IMPLEMENTATION,
        last_checked=CHECKED,
        work_types=(WorkType.SPRAYING_PPP,),
        evidence_kinds=("notification",),
        note="The implementing decree had not been published on the date checked.",
    ),
    Rule(
        id="it.ppp.patentino",
        jurisdiction="IT",
        track=Track.PLANT_PROTECTION,
        title="Certificato di abilitazione (patentino)",
        requires=(
            "Professional users buying or using plant protection products hold the regional certificate "
            "of qualification. Whether a certificate from another Member State is accepted was not found."
        ),
        source="D.Lgs. 150/2012; PAN (DM 22 January 2014)",
        source_url="https://regione.lazio.it/cittadini/agricoltura/servizio-fitosanitario-regionale/Piano-azione-nazionale-PAN-per-l-uso-sostenibile-prodotti-fitosanitari",
        status=RuleStatus.IN_FORCE,
        last_checked=CHECKED,
        work_types=(WorkType.SPRAYING_PPP,),
        evidence_kinds=("certificate",),
    ),
    Rule(
        id="it.records.digital-2027",
        jurisdiction="IT",
        track=Track.RECORDS,
        title="Digital treatment register from 2027",
        requires=(
            "Italy uses the deferral of Regulation (EU) 2025/2203: the electronic register of treatments "
            "is mandatory for uses from 1 January 2027."
        ),
        source="Italian application of Regulation (EU) 2025/2203",
        source_url="https://agronotizie.imagelinenetwork.com/agricoltura-economia-politica/2026/01/12/registro-trattamenti-il-completamento-della-transizione-al-digitale-slitta-al-2027/88707",
        status=RuleStatus.IN_FORCE,
        last_checked=CHECKED,
        work_types=(WorkType.SPRAYING_PPP,),
    ),
    # --- South Tyrol (Autonomous Province of Bolzano) ---------------------------
    Rule(
        id="it-bz.ppp.provincial-notice",
        jurisdiction="IT-BZ",
        track=Track.PLANT_PROTECTION,
        title="Provincial phytosanitary service on drone treatments",
        requires=(
            "The provincial phytosanitary service stated that drone treatments with plant protection "
            "products remain prohibited until the national decree is issued; the province regulates the "
            "application of products by its own resolutions."
        ),
        source="Landespflanzenschutzdienst Bozen, press release February 2026",
        source_url="https://www.unsertirol24.com/2026/02/17/einsatz-von-drohnen-fuer-pflanzenschutz-weiterhin-verboten/",
        status=RuleStatus.IN_FORCE,
        last_checked=CHECKED,
        work_types=(WorkType.SPRAYING_PPP,),
        evidence_kinds=("notification", "authorization"),
    ),
)

RULES_BY_ID = {rule.id: rule for rule in RULES}

# Places the register covers, for the location picker. A location outside
# this list gets the EU rules only, and the checklist says so.
LOCATIONS: dict[str, str] = {
    "IT": "Italy",
    "IT-52": "Italy · Toscana",
    "IT-BZ": "Italy · Alto Adige / Südtirol (Bolzano)",
    "AT": "Austria",
    "NL": "Netherlands",
    "BE": "Belgium",
    "DE": "Germany",
    "FR": "France",
    "ES": "Spain",
}

COVERED_COUNTRIES = {
    rule.jurisdiction for rule in RULES if rule.jurisdiction != "EU" and "-" not in rule.jurisdiction
}


def jurisdictions_for(location: str) -> list[str]:
    """'IT-52' -> ['EU', 'IT', 'IT-52']."""
    parts = ["EU"]
    country = location.split("-", 1)[0]
    parts.append(country)
    if "-" in location:
        parts.append(location)
    return parts


def applicable(*, location: str, work_type: WorkType, registration_country: str | None) -> list[Rule]:
    places = set(jurisdictions_for(location))
    country = location.split("-", 1)[0]
    cross_border = registration_country is not None and registration_country != country
    result = []
    for rule in RULES:
        if rule.jurisdiction not in places:
            continue
        if rule.work_types and work_type not in rule.work_types:
            continue
        if rule.cross_border_only and not cross_border:
            continue
        result.append(rule)
    return result
