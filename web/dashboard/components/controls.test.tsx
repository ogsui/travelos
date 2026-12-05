import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ControlsScreen } from "@/components/controls";
import type { FlagItem } from "@/lib/flags";
import type { BoundFlagAction, FlagState } from "@/lib/save";

const ACTION: BoundFlagAction = vi.fn();

function flags(): FlagItem[] {
  return [
    {
      key: "email",
      enabled: false,
      editable: true,
      note: "No owner decision recorded: this capability stays off.",
    },
    {
      key: "whatsapp",
      enabled: true,
      editable: true,
      note: "Owner decision stored in the database.",
    },
    {
      key: "sms",
      enabled: false,
      editable: false,
      note: "Held off by the deployment's operator switch; it cannot be enabled here.",
    },
  ];
}

describe("ControlsScreen", () => {
  it("offers turn-on/off controls to the owner and explains locked switches", () => {
    render(<ControlsScreen action={ACTION} canEdit flags={flags()} />);

    expect(screen.getByRole("heading", { name: "Kill switches", level: 1 })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Turn on" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Turn off" })).toBeInTheDocument();
    expect(screen.getAllByRole("button")).toHaveLength(2);
    expect(screen.getByText(/operator switch/)).toBeInTheDocument();
    expect(screen.queryByText(/only the owner can change them/)).not.toBeInTheDocument();
  });

  it("shows read-only switches to a role that cannot change them", () => {
    render(<ControlsScreen action={ACTION} canEdit={false} flags={flags()} />);

    expect(screen.getByText(/only the owner can change them/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Turn on" })).not.toBeInTheDocument();
  });

  it("has an honest empty state", () => {
    render(<ControlsScreen action={ACTION} canEdit flags={[]} />);
    expect(screen.getByText("No kill switches were returned by the API.")).toBeInTheDocument();
  });
});

describe("FlagToggle", () => {
  it("shows a refusal and keeps offering the retry", async () => {
    const user = userEvent.setup();
    const action: BoundFlagAction = vi.fn(
      async (
        _key: string,
        _enabled: boolean,
        _previous: FlagState,
      ): Promise<FlagState> => ({ status: "error", message: "Your role cannot change kill switches." }),
    );
    render(<ControlsScreen action={action} canEdit flags={[flags()[0]]} />);

    await user.click(screen.getByRole("button", { name: "Turn on" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Your role cannot change kill switches.");
    expect(screen.getByRole("button", { name: "Turn on" })).toBeInTheDocument();
    expect(action).toHaveBeenCalledWith(
      "email",
      true,
      expect.anything(),
      expect.anything(),
    );
  });
});
