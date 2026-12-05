import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { DraftEditor } from "@/components/draft-editor";
import type { BoundSaveAction, SaveState } from "@/lib/save";

describe("DraftEditor", () => {
  it("offers a save button and explains that saving does not send", () => {
    render(<DraftEditor action={vi.fn()} body="Original text" id="draft-1" />);

    expect(screen.getByLabelText("Edit message")).toHaveValue("Original text");
    expect(screen.getByRole("button", { name: "Save draft" })).toBeInTheDocument();
    expect(screen.getByText(/Saving does not send a message/)).toBeInTheDocument();
  });

  it("keeps the edited text after a refused save so it can be retried", async () => {
    const user = userEvent.setup();
    const action: BoundSaveAction = vi.fn(
      async (_id: string, _previous: SaveState): Promise<SaveState> => ({
        status: "error",
        message: "This draft can no longer be edited.",
      }),
    );

    render(<DraftEditor action={action} body="Original text" id="draft-1" />);
    const field = screen.getByLabelText("Edit message");
    await user.clear(field);
    await user.type(field, "Revised text");
    await user.click(screen.getByRole("button", { name: "Save draft" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("This draft can no longer be edited.");
    expect(field).toHaveValue("Revised text");
    expect(action).toHaveBeenCalledWith("draft-1", expect.anything(), expect.anything());
  });
});
