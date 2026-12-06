// Mirrors backend/app/*/schemas.py. Keep in sync by hand for now; if this
// drifts often enough to hurt, generate it from the FastAPI OpenAPI schema
// instead of maintaining it manually (not needed yet for this first slice).

export type JobStatus = "open" | "completed";

export interface Job {
  id: string;
  reference: string;
  customer_id: string | null;
  property_id: string | null;
  // Denormalized display names - see JobResponse's docstring in
  // backend/app/jobs/schemas.py for why this isn't a nested Customer/Property.
  customer_name: string | null;
  property_name: string | null;
  status: JobStatus;
  planned_date: string | null;
  notes: string | null;
  service_requested: string | null;
  // Decides which compliance rules apply (docs/adr/0013-compliance-checklist.md).
  work_type?: WorkType | null;
  created_at: string;
}

export interface Customer {
  id: string;
  name: string;
  contact_email: string | null;
  contact_phone: string | null;
  billing_address_line?: string | null;
  billing_postal_code?: string | null;
  billing_city?: string | null;
  billing_country_code?: string | null;
  vat_number?: string | null;
}

export type PropertyBoundarySource = "drawn" | "imported" | "derived_from_flight";

export interface PropertyBoundarySummary {
  id: string;
  version: number;
  area_m2: number;
  source_type: PropertyBoundarySource;
  created_at: string;
}

export interface Property {
  id: string;
  name: string;
  // Annex A item 4 (EU 2023/564), inherited by new Application records.
  parcel_reference: string | null;
  // ISO 3166-1/-2 code of where the land is ("IT", "IT-52").
  location_code?: string | null;
  current_boundary: PropertyBoundarySummary | null;
}

export interface PropertyBoundary {
  id: string;
  property_id: string;
  version: number;
  source_type: PropertyBoundarySource;
  source_flight_id: string | null;
  // External register and edition for an imported boundary, e.g.
  // "BRP Gewaspercelen 2025 (definitief), Tarwe, winter- (233), id ...".
  source_reference: string | null;
  area_m2: number;
  calculation_method: string;
  calculation_version: number;
  calculation_crs: string;
  created_by_user_id: string | null;
  created_at: string;
  superseded_at: string | null;
}

export type ProcessingRunStatus = "pending" | "running" | "succeeded" | "failed" | "retrying";

export type FlightProcessingStage =
  | "uploaded"
  | "validating"
  | "identified"
  | "parsing"
  | "matching"
  | "normalizing"
  | "validating_data"
  | "analyzing"
  | "ready"
  | "validation_failed"
  | "parse_failed"
  | "matching_failed"
  | "normalization_failed"
  | "analysis_failed";

export interface ProcessingRun {
  id: string;
  task_type: string;
  status: ProcessingRunStatus;
  stage: FlightProcessingStage | null;
  attempt: number;
  max_attempts: number;
  error: Record<string, unknown> | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface UploadWarning {
  code: string;
  message: string;
  other_job_ids: string[];
}

export interface FlightUploadResponse {
  source_file_id: string;
  processing_run: ProcessingRun;
  warnings: UploadWarning[];
}

export interface FlightReprocessResponse {
  flight_id: string;
  source_file_id: string;
  processing_run: ProcessingRun;
}

export type SourceFormat = "dji_kml" | "dji_kmz" | "xag_kml" | "xag_kmz" | "dji_xlsx" | "unknown";

// PROJECT_SPEC.md §3, §9, §11. Every real upload today is "application"
// (the MVP fallback PROJECT_SPEC.md §24 permits) - "reconnaissance" is a
// real value the schema/API already support, not a placeholder.
export type FlightType = "reconnaissance" | "application";

export type FlightSourceRole = "primary" | "enrichment";
export type FlightSourceMatchStatus = "matched" | "ambiguous" | "unmatched";

export interface FlightSourceSummary {
  source_file_id: string;
  original_filename: string;
  role: FlightSourceRole;
  source_row_index: number;
  match_status: FlightSourceMatchStatus;
  match_method: string | null;
}

export interface FlightDetail {
  id: string;
  job_id: string;
  flight_type: FlightType;
  source_format: SourceFormat;
  parser_version: string;
  result_dataset_version: number;
  source_files: FlightSourceSummary[];

  aircraft_manufacturer: string | null;
  aircraft_model: string | null;
  aircraft_identifier: string | null;
  // Source-reported pilot identity - personal data (SECURITY.md §22).
  // Internal/operator view only; never present in the customer-facing export.
  pilot_name: string | null;

  started_at: string | null;
  ended_at: string | null;
  duration_seconds: number | null;

  task_type: string | null;

  application_product: string | null;
  application_dosage_value: number | null;
  application_dosage_unit: string | null;
  application_volume_liters: number | null;

  field_area_m2: number | null;
  covered_area_m2: number | null;
  coverage_percentage: number | null;
  uncovered_area_m2: number | null;
  calculation_crs: string | null;

  has_route: boolean;
  has_field_boundary: boolean;
  has_coverage: boolean;

  quality_warnings: string[];
  filename_timestamp?: string | null;
}

// One flight_source_links row - the full detail behind a FlightSourceSummary,
// including the raw enrichment-row data and (when ambiguous) which flights
// were candidates. Used by the "resolve unmatched rows" flow.
export interface FlightSourceLink {
  id: string;
  source_file_id: string;
  flight_id: string | null;
  role: FlightSourceRole;
  source_row_index: number;
  match_status: FlightSourceMatchStatus;
  match_method: string | null;
  match_candidate_flight_ids: string[] | null;
  raw_row_data: Record<string, string> | null;
}

// GET /jobs/{job_id}/flights - the aggregate Job-page endpoint. Deliberately
// narrower than FlightDetail (only what the Job page renders); source_files
// reuses the same FlightSourceSummary shape as FlightDetail.source_files.
export interface JobFlightSummary {
  id: string;
  flight_type: FlightType;
  aircraft_manufacturer: string | null;
  aircraft_model: string | null;
  // Which drone flew it (ADR 0018): serial groups, nickname labels.
  aircraft_identifier: string | null;
  aircraft_nickname: string | null;
  started_at: string | null;
  result_dataset_version: number;
  source_files: FlightSourceSummary[];
  duration_seconds: number | null;
  application_volume_liters: number | null;
  covered_area_m2: number | null;
  // From a DJI file name; time zone not established - never a start time.
  filename_timestamp: string | null;
}

export interface JobFlightSourceSummary {
  source_file_id: string;
  original_filename: string;
  source_format: SourceFormat;
  created_at: string;
  latest_processing_run_id: string | null;
  latest_processing_run_status: ProcessingRunStatus | null;
  // The flight this file is the PRIMARY source for, if any - an enrichment
  // (XLSX) file may instead resolve to several flights, one per row.
  flight_id: string | null;
  enrichment_row_count: number;
  unresolved_row_count: number;
}

export type DerivationType = "source" | "calculated" | "inferred" | "user_entered" | "external_reference";

export interface ProvenanceEntry {
  field_name: string;
  derivation_type: DerivationType;
  source_format: string | null;
  source_field: string | null;
  source_value: string | null;
  source_unit: string | null;
  normalized_value: string | null;
  normalized_unit: string | null;
  calculation_method: string | null;
  calculation_version: number | null;
  calculation_crs: string | null;
  parser_version: string | null;
  created_at: string;
}

export interface Me {
  user_id: string;
  email: string;
  organization_id: string;
  organization_name: string;
  role: string;
}

// --- Application records (EU 2023/564) - mirrors
// backend/app/application_records/schemas.py ---

export type TypeOfUse = "surface_area" | "closed_space" | "seed_treatment";
export type DoseUnit = "L/ha" | "kg/ha";
export type QuantityUnit = "L" | "kg";

export interface ApplicationFieldProvenance {
  field_name: string;
  derivation_type: DerivationType;
  source_format: string | null;
  source_field: string | null;
  source_value: string | null;
  source_unit: string | null;
  normalized_value: string | null;
  normalized_unit: string | null;
  calculation_method: string | null;
  calculation_version: number | null;
  created_at: string;
}

export interface ApplicationRecord {
  id: string;
  job_id: string;
  type_of_use: TypeOfUse;
  product_name: string | null;
  authorisation_number: string | null;
  application_date: string | null;
  started_at: string | null;
  // IANA zone application_date and the local start hour are in.
  time_zone: string;
  dose_value: number | null;
  dose_unit: DoseUnit | null;
  parcel_reference: string | null;
  area_treated_m2: number | null;
  crop_name: string | null;
  crop_eppo_code: string | null;
  growth_stage_bbch: string | null;
  applicator_name: string | null;
  equipment: string | null;
  quantity_applied_value: number | null;
  quantity_applied_unit: QuantityUnit | null;
  created_by_user_id: string | null;
  created_at: string;
  updated_at: string;
  voided_at: string | null;
  void_reason: string | null;
  missing_fields: string[];
  check_label_fields: string[];
  provenance: Record<string, ApplicationFieldProvenance>;
  prefill_notes: string[];
}

// GET /api/v1/jobs/{job_id}/parcel-coverage (docs/adr/0006-parcel-coverage.md).
export type ParcelCoverageStatus = "ok" | "no_property" | "no_boundary" | "no_application_flights";

export interface ParcelCoverageFlight {
  flight_id: string;
  inside_m2: number;
  outside_m2: number;
}

export interface ParcelCoverage {
  status: ParcelCoverageStatus;
  property_id: string | null;
  boundary_id: string | null;
  boundary_version: number | null;
  boundary_source: PropertyBoundarySource | null;
  application_flight_count: number;
  other_flight_count: number;
  parcel_area_m2: number | null;
  covered_m2: number | null;
  coverage_percentage: number | null;
  uncovered_m2: number | null;
  sprayed_outside_m2: number | null;
  overlap_m2: number | null;
  calculation_crs: string | null;
  algorithm_version: number | null;
  per_flight: ParcelCoverageFlight[];
  flights_without_coverage: string[];
  warnings: string[];
  map: import("geojson").FeatureCollection | Record<string, never>;
}

// GET/PATCH /api/v1/organization (backend/app/api/v1/organization.py).
export interface Organization {
  id: string;
  name: string;
  time_zone: string;
  can_edit_settings: boolean;
  // Billing details on quotes and invoices (docs/adr/0010-quotes-invoices.md).
  legal_name?: string | null;
  address_line?: string | null;
  postal_code?: string | null;
  city?: string | null;
  country_code?: string | null;
  kvk_number?: string | null;
  vat_number?: string | null;
  iban?: string | null;
  payment_term_days?: number;
  // Country of UAS operator registration (Reg. 2019/947 art. 14).
  uas_registration_country?: string | null;
}

// --- customer reports (docs/adr/0007-customer-report.md) ---

export type ReportSection = "observations" | "flights" | "field" | "coverage" | "application" | "data_quality";
export type CustomerReportStatus = "generating" | "ready" | "failed";

export interface ExcludedSection {
  section: ReportSection;
  reason: string | null;
}

export interface CustomerReportSummary {
  id: string;
  job_id: string;
  version: number;
  status: CustomerReportStatus;
  excluded_sections: ExcludedSection[];
  operator_note: string | null;
  created_at: string;
  created_by_user_id: string | null;
  generated_at: string | null;
  pdf_sha256: string | null;
  pdf_size_bytes: number | null;
  processing_run_id: string | null;
  error: { message?: string } | null;
}

export interface ReportFlightItem {
  flight_id: string;
  flight_type: FlightType;
  flight_type_label: string;
  local_date: string | null;
  local_start: string | null;
  local_end: string | null;
  time_source: "flight_data" | "file_name_unverified" | null;
  aircraft: string | null;
  duration_seconds: number | null;
  covered_area_m2: number | null;
  application_volume_liters: number | null;
}

export interface ReportFlightTotals {
  flight_count: number;
  application_flight_count: number;
  total_duration_seconds: number | null;
  duration_known_count: number;
  total_application_volume_liters: number | null;
  volume_known_count: number;
}

// One drone in the customer report (ADR 0018). No pilot names, no summed
// area: both stay in the internal view.
export interface ReportFlightAircraft {
  label: string | null;
  make_model: string | null;
  identifier: string;
  flight_count: number;
  application_flight_count: number;
  duration_seconds: number | null;
  duration_known_count: number;
  application_volume_liters: number | null;
  volume_known_count: number;
}

export interface ReportRecordRow {
  field: string;
  label: string;
  value: string | number | null;
  origin: string | null;
  origin_label: string | null;
}

export interface ReportSnapshot {
  schema_version: number;
  version: number;
  generated_at_local: string;
  time_zone: string;
  organization: { name: string };
  job: {
    reference: string;
    customer_name: string | null;
    property_name: string | null;
    service_requested: string | null;
    planned_date: string | null;
    first_flight_date: string | null;
    last_flight_date: string | null;
    flight_dates_from_file_name?: boolean;
  };
  sections: {
    flights: {
      included: boolean;
      items?: ReportFlightItem[];
      totals?: ReportFlightTotals;
      // Schema 4 and later (ADR 0018); older snapshots have neither.
      aircraft?: ReportFlightAircraft[];
      unidentified_aircraft_flight_count?: number;
    };
    field: {
      included: boolean;
      property_name?: string | null;
      parcel_reference?: string | null;
      boundary?: {
        version: number;
        source_label: string;
        source_reference: string | null;
        area_m2: number | null;
        feature: unknown;
      } | null;
    };
    coverage: {
      included: boolean;
      status?: ParcelCoverageStatus;
      status_text?: string | null;
      method?: string;
      application_flight_count?: number;
      boundary_version?: number | null;
      parcel_area_m2?: number;
      covered_m2?: number;
      coverage_percentage?: number;
      uncovered_m2?: number;
      sprayed_outside_m2?: number;
      overlap_m2?: number;
      calculation_crs?: string;
      algorithm_version?: number;
      map?: unknown;
    };
    application: {
      included: boolean;
      note?: string;
      records?: {
        record_id: string;
        rows: ReportRecordRow[];
        start_time_local: string | null;
        time_zone: string;
      }[];
    };
    data_quality: { included: boolean; items?: { code: string; text: string }[] };
    // Absent in snapshots made before observations existed (schema version 1).
    observations?: {
      included: boolean;
      note?: string;
      items?: {
        number: number;
        local_date: string;
        local_time: string;
        category_label: string;
        severity_label: string | null;
        description: string;
        feature: unknown;
        // Schema version 3 and later (docs/adr/0016-observation-photos.md).
        photos?: {
          photo_id: string;
          sha256: string;
          caption: string | null;
          taken_local: string | null;
          distance_m: number | null;
        }[];
      }[];
    };
  };
  excluded_sections: { section: ReportSection; title: string }[];
  operator_note: string | null;
  disclaimer: string;
}

export interface CustomerReportDetail extends CustomerReportSummary {
  snapshot: ReportSnapshot | null;
}

export type ReportDeliveryChannel = "share_link" | "pdf_sent_by_operator" | "handed_over";

export interface ReportDelivery {
  id: string;
  report_id: string;
  job_id: string;
  report_version: number;
  pdf_sha256: string;
  channel: ReportDeliveryChannel;
  recipient: string;
  note: string | null;
  sent_at: string;
  link_expires_at: string | null;
  link_status: "active" | "expired" | "revoked" | null;
  opened_at: string | null;
  last_opened_at: string | null;
  open_count: number;
  revoked_at: string | null;
  created_by_user_id: string | null;
  created_at: string;
}

export interface ReportDeliveryCreated extends ReportDelivery {
  link_url: string | null;
}

// --- observations (docs/adr/0009-observations.md) ---

export type ObservationCategory = "crop_condition" | "damage" | "weeds" | "water" | "obstacle" | "other";
export type ObservationSeverity = "low" | "medium" | "high";
export type ObservationStatus = "proposed" | "accepted" | "amended" | "rejected";
export type ObservationOrigin = "system_proposed" | "operator_manual" | "derived_from_analysis";

export interface Observation {
  id: string;
  property_id: string;
  job_id: string | null;
  geometry: { type: string; coordinates: unknown };
  observed_at: string;
  category: ObservationCategory;
  description: string;
  severity: ObservationSeverity | null;
  origin: ObservationOrigin;
  status: ObservationStatus;
  signed_by_user_id: string | null;
  signed_at: string | null;
  review_note: string | null;
  follow_up_flight_id: string | null;
  follow_up_application_record_id: string | null;
  created_at: string;
  updated_at: string;
}

// --- quotes and invoices (docs/adr/0010-quotes-invoices.md) ---

export type LineUnit = "area" | "volume" | "mass" | "hour" | "piece" | "km";

export interface LineItem {
  description: string;
  unit: LineUnit;
  quantity: string; // decimal; area in m2
  unit_price_cents: number;
  vat_rate: string;
}

export interface CommercialDocument {
  id: string;
  job_id: string;
  kind: "quote" | "invoice";
  status: string;
  number: string | null;
  issue_date: string | null;
  valid_until: string | null;
  due_date: string | null;
  terms: string | null;
  notes: string | null;
  lines: LineItem[];
  parties: Record<string, unknown> | null;
  subtotal_cents: number;
  vat_cents: number;
  total_cents: number;
  vat_by_rate: Record<string, { base_cents: number; vat_cents: number }>;
  area_m2: number | null;
  area_basis: string | null;
  quote_id: string | null;
  pdf_ready: boolean;
  decided_at: string | null;
  paid_at: string | null;
  created_at: string;
  // A credit invoice: the invoice it corrects. An invoice: how much has been credited.
  credits_invoice_id: string | null;
  credits_invoice_number: string | null;
  credited_cents: number;
}

export interface AreaLeg {
  area_m2: number | null;
  source: string;
  document_ids: string[];
}

export interface CommercialSummary {
  quotes: CommercialDocument[];
  invoices: CommercialDocument[];
  quoted: AreaLeg;
  executed: AreaLeg;
  invoiced: AreaLeg;
  warnings: { code: string; text: string }[];
  quote_skipped: boolean;
  quote_skip_reason: string | null;
  missing_billing_details: string[];
}

// Job completion (PROJECT_SPEC.md §18; docs/adr/0011-job-completion.md).
export type CompletionCheckState = "done" | "skipped" | "open" | "not_applicable";

export interface CompletionCheck {
  code: string;
  label: string;
  state: CompletionCheckState;
  text: string;
}

export interface JobCompletionRecord {
  id: string;
  completed_at: string;
  completed_by_user_id: string | null;
  note: string | null;
  open_items: { code: string; text: string }[];
  reopened_at: string | null;
  reopened_by_user_id: string | null;
  reopen_reason: string | null;
}

export interface JobCompletion {
  job_id: string;
  status: "open" | "completed";
  checks: CompletionCheck[];
  current: JobCompletionRecord | null;
  history: JobCompletionRecord[];
}

// Documents (PROJECT_SPEC.md §16; docs/adr/0012-documents.md).
export type DocumentKind =
  | "authorization"
  | "operator_registration"
  | "certificate"
  | "insurance"
  | "notification"
  | "subsidy"
  | "product_label"
  | "customer_provided"
  | "other";

export interface StoredDocument {
  id: string;
  scope: "organization" | "customer" | "job";
  customer_id: string | null;
  job_id: string | null;
  kind: DocumentKind;
  title: string;
  reference: string | null;
  issued_by: string | null;
  valid_from: string | null;
  valid_until: string | null;
  notes: string | null;
  original_filename: string;
  mime_type: string;
  size_bytes: number;
  sha256_checksum: string;
  uploaded_by_user_id: string | null;
  created_at: string;
  supersedes_id: string | null;
  superseded_by_id: string | null;
  withdrawn_at: string | null;
  withdrawn_reason: string | null;
  is_current: boolean;
}

// Compliance checklist (docs/adr/0013-compliance-checklist.md).
export type WorkType = "reconnaissance" | "spreading" | "spraying_ppp" | "spraying_other";
export type ComplianceItemState = "open" | "verified" | "not_applicable" | "source_changed";

export interface EvidenceDocument {
  id: string;
  title: string;
  kind: DocumentKind;
  valid_until: string | null;
  is_current: boolean;
}

export interface ComplianceStatement {
  outcome: "verified" | "not_applicable" | "reopened";
  note: string | null;
  document: EvidenceDocument | null;
  created_at: string;
  verified_by_user_id: string | null;
  rule_changed_since: boolean;
}

export interface ComplianceItem {
  rule_id: string;
  jurisdiction: string;
  track: string;
  title: string;
  requires: string;
  source: string;
  source_url: string;
  rule_status: "in_force" | "awaiting_implementation";
  last_checked: string;
  certainty: string;
  note: string | null;
  evidence_kinds: DocumentKind[];
  state: ComplianceItemState;
  statement: ComplianceStatement | null;
  candidate_documents: EvidenceDocument[];
}

export interface ComplianceChecklist {
  job_id: string;
  location_code: string | null;
  location_label: string | null;
  work_type: WorkType | null;
  registration_country: string | null;
  missing: string[];
  country_covered: boolean;
  open_count: number;
  items: ComplianceItem[];
  locations: Record<string, string>;
  work_types: WorkType[];
}

// What an upload produced (docs/adr/0014-intake-summary.md).
export interface IntakeSummary {
  job_id: string;
  since: string;
  done: boolean;
  files: { id: string; original_filename: string; status: string; message: string | null }[];
  flights: {
    count: number;
    application: number;
    reconnaissance: number;
    other: number;
    first_day: string | null;
    last_day: string | null;
    days_from_file_names: boolean;
    aircraft: string[];
    products: string[];
    volume_liters: number | null;
    flights_without_volume: number;
    flight_ids: string[];
  };
  coverage: {
    status: string;
    parcel_area_m2: number | null;
    covered_m2: number | null;
    coverage_percentage: number | null;
  };
  open_points: { code: string; label: string; text: string }[];
}

// Photos on an observation (docs/adr/0016-observation-photos.md).
export interface ObservationPhoto {
  id: string;
  observation_id: string;
  original_filename: string;
  mime_type: string;
  size_bytes: number;
  sha256_checksum: string;
  width_px: number | null;
  height_px: number | null;
  taken_at: string | null; // EXIF local time, no zone
  exif_latitude: number | null;
  exif_longitude: number | null;
  distance_to_observation_m: number | null;
  far_from_spot: boolean;
  caption: string | null;
  uploaded_by_user_id: string | null;
  created_at: string;
  withdrawn_at: string | null;
  withdrawn_reason: string | null;
}

// What needs attention across the organization (docs/adr/0015-attention.md).
export interface AttentionResponse {
  today: string;
  documents: { id: string; title: string; kind: DocumentKind; valid_until: string; expired: boolean }[];
  overdue_invoices: {
    id: string;
    number: string | null;
    job_id: string;
    job_reference: string;
    total_cents: number;
    due_date: string;
    days_overdue: number;
  }[];
  jobs: { job_id: string; open_count: number; open_labels: string[] }[];
  jobs_not_evaluated: number;
}

// --- calendar subscription link (docs/adr/0017-expiry-calendar.md) ---

export interface CalendarFeedStatus {
  active: boolean;
  created_at: string | null;
  last_fetched_at: string | null;
  fetch_count: number;
}

export interface CalendarFeedCreated {
  url: string;
  created_at: string;
}

// GET /jobs/{job_id}/aircraft (docs/adr/0018-multi-aircraft-jobs.md). Sums
// cover only flights carrying the value; *_unknown_flight_count says how
// many do not. covered_area_m2 sums per-flight areas (overlap counted twice).
export interface JobAircraft {
  key: string;
  manufacturer: string | null;
  model: string | null;
  identifier: string;
  nicknames: string[];
  pilot_names: string[];
  flight_ids: string[];
  application_flight_count: number;
  reconnaissance_flight_count: number;
  duration_seconds: number | null;
  duration_unknown_flight_count: number;
  application_volume_liters: number | null;
  volume_unknown_flight_count: number;
  covered_area_m2: number | null;
  area_unknown_flight_count: number;
}

export type AircraftTimeBasis = "recorded" | "file_name" | "local_clock";

export interface JobConcurrentFlights {
  flight_a_id: string;
  flight_b_id: string;
  aircraft_a_key: string;
  aircraft_b_key: string;
  time_basis: AircraftTimeBasis;
  overlap_seconds: number;
  shared_pilot_name: string | null;
}

export type AircraftSignal =
  | "same_pilot_concurrent_aircraft"
  | "unidentified_aircraft"
  | "concurrency_partly_unknown";

export interface JobAircraftOverview {
  aircraft: JobAircraft[];
  unidentified_flight_ids: string[];
  concurrent_flights: JobConcurrentFlights[];
  incomparable_pair_count: number;
  signals: AircraftSignal[];
}
