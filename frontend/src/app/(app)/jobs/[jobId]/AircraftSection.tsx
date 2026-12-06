import {
  aircraftDetail,
  aircraftFigures,
  aircraftLabel,
  describeAircraftSignals,
  describeFlightCount,
  overlapRestsOnUnconfirmedTime,
  showAircraftSection,
} from "@/lib/aircraft";
import type { JobAircraftOverview } from "@/lib/types";

// Which drones flew this job, what each did, and whether flights of
// different drones overlapped (docs/adr/0018-multi-aircraft-jobs.md).
// Internal view: pilot names are source-reported personal data.
export default function AircraftSection({ overview }: { overview: JobAircraftOverview }) {
  if (!showAircraftSection(overview)) return null;

  const notes = describeAircraftSignals(overview);
  const overlaps = overview.concurrent_flights.length;

  return (
    <section id="aircraft" className="scroll-mt-6">
      <h2 className="section-title">Aircraft</h2>
      <p className="fine mt-1">
        {overview.aircraft.length} aircraft flew this job
        {overlaps > 0 &&
          ` · flights of different aircraft overlapped ${overlaps} time${overlaps === 1 ? "" : "s"}`}
      </p>
      <table className="section-body numbers w-full text-left text-sm">
        <thead className="border-b border-rule text-xs text-muted">
          <tr>
            <th className="py-2 pr-4 font-normal">Aircraft</th>
            <th className="hidden py-2 pr-4 font-normal sm:table-cell">Pilot</th>
            <th className="py-2 pr-4 font-normal">Flights</th>
            <th className="py-2 font-normal">Figures</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-rule border-b border-rule">
          {overview.aircraft.map((aircraft) => (
            <tr key={aircraft.key}>
              <td className="py-2.5 pr-4 align-top">
                <p className="text-ink">{aircraftLabel(aircraft)}</p>
                <p className="text-xs text-muted">{aircraftDetail(aircraft)}</p>
              </td>
              <td className="hidden py-2.5 pr-4 align-top sm:table-cell">
                {aircraft.pilot_names.length > 0 ? aircraft.pilot_names.join(", ") : "Not in the file"}
              </td>
              <td className="py-2.5 pr-4 align-top">{describeFlightCount(aircraft)}</td>
              <td className="py-2.5 align-top text-muted">{aircraftFigures(aircraft).join(" · ")}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="fine mt-2">
        Area per aircraft adds up its flights, so overlap is counted twice; the job&apos;s area on the parcel is
        under Parcel coverage.
      </p>
      {notes.length > 0 && (
        <ul className="mt-3 space-y-1">
          {notes.map((note) => (
            <li key={note} className="note-warn">
              {note}
            </li>
          ))}
        </ul>
      )}
      {overlapRestsOnUnconfirmedTime(overview) && (
        <p className="fine mt-2">
          Overlap uses the times in the drones&apos; file names; their time zone is not confirmed and is assumed to
          be the same for every file.
        </p>
      )}
    </section>
  );
}
