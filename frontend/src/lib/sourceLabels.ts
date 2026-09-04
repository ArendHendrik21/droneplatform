import type { FlightSourceMatchStatus, FlightSourceRole, FlightType, SourceFormat } from "@/lib/types";

// The operator should not need to understand KML/XLSX/parser distinctions -
// only what a file is *for* (defines a flight vs. adds detail to one) and
// whether it succeeded. See the flight/job pages for where this is used.

export function describeSourceRole(role: FlightSourceRole): string {
  return role === "primary" ? "Flight log" : "Additional details";
}

export function describeMatchStatus(status: FlightSourceMatchStatus): string {
  switch (status) {
    case "matched":
      return "Added to flight";
    case "ambiguous":
      return "Needs review - multiple possible flights";
    case "unmatched":
      return "Needs review - no matching flight found";
  }
}

// PROJECT_SPEC.md §3, §9, §11 - what a flight was for, not a source/file
// distinction, so it gets its own label rather than reusing describeSourceFormat.
export function describeFlightType(type: FlightType): string {
  return type === "reconnaissance" ? "Reconnaissance" : "Application";
}

// Only used as a fallback label while a file is still being identified/parsed
// (source_format stays "unknown" until that succeeds) or if a future format
// isn't recognized here yet - never invents a manufacturer/type.
export function describeSourceFormat(format: SourceFormat): string {
  switch (format) {
    case "dji_kml":
    case "dji_kmz":
      return "DJI flight log";
    case "xag_kml":
    case "xag_kmz":
      return "XAG flight log";
    case "dji_xlsx":
      return "DJI flight report";
    case "unknown":
      return "Processing...";
  }
}
