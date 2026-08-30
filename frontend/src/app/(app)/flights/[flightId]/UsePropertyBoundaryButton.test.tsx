import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import UsePropertyBoundaryButton from "./UsePropertyBoundaryButton";

const applyMock = vi.fn();
vi.mock("./actions", () => ({
  applyFlightBoundaryToProperty: (...args: unknown[]) => applyMock(...args),
}));

describe("UsePropertyBoundaryButton", () => {
  beforeEach(() => {
    applyMock.mockReset();
  });

  it("shows the property name in the idle label", () => {
    render(<UsePropertyBoundaryButton flightId="f-1" propertyId="p-1" propertyName="Field 12" />);
    expect(
      screen.getByRole("button", { name: "Use this flight's boundary for Field 12" })
    ).toBeEnabled();
  });

  it("calls the action and shows a confirmation once done", async () => {
    applyMock.mockResolvedValue(undefined);
    const user = userEvent.setup();
    render(<UsePropertyBoundaryButton flightId="f-1" propertyId="p-1" propertyName="Field 12" />);

    await user.click(screen.getByRole("button"));

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Property boundary updated" })).toBeDisabled();
    });
    expect(applyMock).toHaveBeenCalledWith("f-1", "p-1");
  });

  it("shows an error message and stays clickable if the action fails", async () => {
    applyMock.mockRejectedValue(new Error("boom"));
    const user = userEvent.setup();
    render(<UsePropertyBoundaryButton flightId="f-1" propertyId="p-1" propertyName={null} />);

    await user.click(screen.getByRole("button"));

    await waitFor(() => {
      expect(screen.getByText("Could not update the property boundary.")).toBeInTheDocument();
    });
    expect(screen.getByRole("button")).toBeEnabled();
  });
});
