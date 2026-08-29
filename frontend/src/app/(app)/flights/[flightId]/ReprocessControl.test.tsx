import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ReprocessControl from "./ReprocessControl";

const refreshMock = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ refresh: refreshMock }),
}));

const reprocessFlightMock = vi.fn();
vi.mock("./actions", () => ({
  reprocessFlight: (...args: unknown[]) => reprocessFlightMock(...args),
}));

describe("ReprocessControl", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    reprocessFlightMock.mockReset();
    refreshMock.mockReset();
  });

  it("shows an idle Reprocess button when no run is active", () => {
    render(<ReprocessControl flightId="flight-1" initialRunId={null} initialStatus={null} />);
    expect(screen.getByRole("button", { name: "Reprocess flight" })).toBeEnabled();
  });

  it("shows the run as active and disables the button when a run is already in progress on load", () => {
    render(<ReprocessControl flightId="flight-1" initialRunId="run-1" initialStatus="pending" />);
    expect(screen.getByRole("button", { name: "Reprocessing..." })).toBeDisabled();
    expect(screen.getByText("pending")).toBeInTheDocument();
  });

  it("does not disable the button once the initial run is already terminal", () => {
    render(<ReprocessControl flightId="flight-1" initialRunId="run-1" initialStatus="succeeded" />);
    expect(screen.getByRole("button", { name: "Reprocess flight" })).toBeEnabled();
    expect(screen.getByText("succeeded")).toBeInTheDocument();
  });

  it("triggers the reprocess action and shows the returned run", async () => {
    reprocessFlightMock.mockResolvedValue({ error: null, runId: "run-2", status: "pending" });
    const user = userEvent.setup();
    render(<ReprocessControl flightId="flight-1" initialRunId={null} initialStatus={null} />);

    await user.click(screen.getByRole("button", { name: "Reprocess flight" }));

    await waitFor(() => {
      expect(screen.getByText("pending")).toBeInTheDocument();
    });
    expect(reprocessFlightMock).toHaveBeenCalledWith("flight-1", expect.anything(), expect.anything());
  });

  it("shows a useful error and does not display a fake run when reprocessing fails outright", async () => {
    reprocessFlightMock.mockResolvedValue({ error: "Flight has no primary source file to reprocess", runId: null, status: null });
    const user = userEvent.setup();
    render(<ReprocessControl flightId="flight-1" initialRunId={null} initialStatus={null} />);

    await user.click(screen.getByRole("button", { name: "Reprocess flight" }));

    await waitFor(() => {
      expect(screen.getByText("Flight has no primary source file to reprocess")).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: "Reprocess flight" })).toBeEnabled();
  });

  it("treats a 409 (already in progress) response as tracking the existing run, not an error", async () => {
    reprocessFlightMock.mockResolvedValue({ error: null, runId: "existing-run", status: "running" });
    const user = userEvent.setup();
    render(<ReprocessControl flightId="flight-1" initialRunId={null} initialStatus={null} />);

    await user.click(screen.getByRole("button", { name: "Reprocess flight" }));

    await waitFor(() => {
      expect(screen.getByText("running")).toBeInTheDocument();
    });
    expect(screen.queryByText(/error/i)).not.toBeInTheDocument();
  });

  it("polls for status updates and refreshes the page once the run reaches a terminal state", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({ ok: true, json: async () => ({ status: "succeeded" }) })
    );
    vi.useFakeTimers({ shouldAdvanceTime: true });

    render(<ReprocessControl flightId="flight-1" initialRunId="run-1" initialStatus="running" />);

    await vi.advanceTimersByTimeAsync(3000);

    await waitFor(() => expect(refreshMock).toHaveBeenCalled());
    vi.useRealTimers();
  });
});
