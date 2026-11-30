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
  created_at: string;
}

export interface Customer {
  id: string;
  name: string;
  contact_email: string | null;
  contact_phone: string | null;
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
}
