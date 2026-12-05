/** Shared draft-save contracts. Types only, safe for client bundles. */

export type SaveState = {
  status: "idle" | "error";
  message?: string;
};

export type SaveAction = (state: SaveState, formData: FormData) => Promise<SaveState>;

export type BoundSaveAction = (
  id: string,
  state: SaveState,
  formData: FormData,
) => Promise<SaveState>;

export const INITIAL_SAVE_STATE: SaveState = { status: "idle" };

export type FlagState = SaveState;

export type BoundFlagAction = (
  key: string,
  enabled: boolean,
  state: FlagState,
  formData: FormData,
) => Promise<FlagState>;

export const INITIAL_FLAG_STATE: FlagState = { status: "idle" };
