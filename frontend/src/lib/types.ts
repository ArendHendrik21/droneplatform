// Mirrors backend/app/*/schemas.py. Keep in sync by hand for now; if this
// drifts often enough to hurt, generate it from the FastAPI OpenAPI schema
// instead of maintaining it manually (not needed yet for this first slice).

export type JobStatus = "open" | "completed";

export interface Job {
  id: string;
  reference: string;
  customer_id: string | null;
  property_id: string | null;
  status: JobStatus;
}

export type ProcessingRunStatus = "pending" | "running" | "succeeded" | "failed" | "retrying";

export type FlightProcessingStage =
  | "uploaded"
  | "validating"
  | "identified"
  | "parsing"
  | "normalizing"
  | "validating_data"
  | "analyzing"
  | "ready"
  | "validation_failed"
  | "parse_failed"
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

export type SourceFormat = "dji_kml" | "dji_kmz" | "xag_kml" | "xag_kmz" | "unknown";

export interface FlightDetail {
  id: string;
  job_id: string;
  source_file_id: string;
  source_format: SourceFormat;
  parser_version: string;
  result_dataset_version: number;

  aircraft_manufacturer: string | null;
  aircraft_model: string | null;
  aircraft_identifier: string | null;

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

export interface JobFlightSourceSummary {
  source_file_id: string;
  original_filename: string;
  source_format: SourceFormat;
  created_at: string;
  latest_processing_run_id: string | null;
  latest_processing_run_status: ProcessingRunStatus | null;
  flight_id: string | null;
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
