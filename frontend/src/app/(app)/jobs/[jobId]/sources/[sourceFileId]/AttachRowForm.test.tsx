import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AttachRowForm from "./AttachRowForm";

const attachRowMock = vi.fn();
vi.mock("./actions", () => ({
  attachRow: (...args: unknown[]) => attachRowMock(...args),
}));

describe("AttachRowForm", () => {
  beforeEach(() => {
    attachRowMock.mockReset();
    attachRowMock.mockResolvedValue({ error: null });
  });

  it("shows a helpful message instead of a broken form when there are no candidate flights", () => {
    render(
      <AttachRowForm jobId="job-1" sourceFileId="file-1" rowIndex={0} options={[]} />
    );
    expect(screen.getByText(/no flights in this job/i)).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("lists every candidate flight as a selectable option", () => {
    render(
      <AttachRowForm
        jobId="job-1"
        sourceFileId="file-1"
        rowIndex={2}
        options={[
          { id: "flight-a", label: "DJI Agras T40 - 1/1/2026" },
          { id: "flight-b", label: "Unknown aircraft - 1/2/2026" },
        ]}
      />
    );
    expect(screen.getByRole("option", { name: "DJI Agras T40 - 1/1/2026" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Unknown aircraft - 1/2/2026" })).toBeInTheDocument();
  });

  it("submits the chosen flight for the correct row", async () => {
    const user = userEvent.setup();
    render(
      <AttachRowForm
        jobId="job-1"
        sourceFileId="file-1"
        rowIndex={3}
        options={[{ id: "flight-a", label: "DJI Agras T40 - 1/1/2026" }]}
      />
    );

    await user.selectOptions(screen.getByRole("combobox"), "flight-a");
    await user.click(screen.getByRole("button", { name: /attach/i }));

    expect(attachRowMock).toHaveBeenCalledWith(
      "job-1",
      "file-1",
      3,
      expect.anything(),
      expect.any(FormData)
    );
  });

  it("shows the error returned by the attach action", async () => {
    attachRowMock.mockResolvedValue({ error: "Could not attach this row." });
    const user = userEvent.setup();
    render(
      <AttachRowForm
        jobId="job-1"
        sourceFileId="file-1"
        rowIndex={0}
        options={[{ id: "flight-a", label: "DJI Agras T40 - 1/1/2026" }]}
      />
    );

    await user.selectOptions(screen.getByRole("combobox"), "flight-a");
    await user.click(screen.getByRole("button", { name: /attach/i }));

    expect(await screen.findByText("Could not attach this row.")).toBeInTheDocument();
  });
});
