/**
 * Decision 1123: the frontend edit-flow coverage registry (the UI counterpart of the backend FLOW-GUARD
 * `backend/tests/flows/matrix_<module>.py`). One file per area in this folder exports `registry`; the guard
 * (`editFlowCoverage.test.ts`) finds every source file with a `useMutation(` call, and fails unless the area that
 * owns it maps each object state to the vitest tests that prove the screen's behaviour in that state.
 *
 * A test reference is `"<path under src>.test.tsx > <exact it() title>"`; the guard checks the file exists and the
 * title is in it, so a renamed or deleted test fails here instead of silently dropping coverage.
 */
export type TestRef = `${string}.test.${"ts" | "tsx"} > ${string}`;

/** The tests that prove one state, or why the state does not apply to this flow (a reviewed reason). */
export type StateProof = readonly TestRef[] | { readonly na: string };

export type EditFlow = {
  /** What the user edits here, in one line. */
  readonly flow: string;
  /** Object state (or condition: role, gate, conflict) -> its proof. At least one state. */
  readonly states: Readonly<Record<string, StateProof>>;
};

/** A known gap: registered so it cannot be forgotten, counted by `pendingCeiling` so the list can only shrink. */
export type PendingFlow = {
  readonly pending: string;
  /** Tests that already exist for the file, without a state mapping yet. */
  readonly tests?: readonly TestRef[];
};

export type AreaRegistry = {
  readonly area: string;
  /** The lane that owns the area (decisions 1121-1123). */
  readonly owner: string;
  /** Paths under `src/`: a prefix ending in `/` owns a folder, anything else owns exactly that file. */
  readonly owns: readonly string[];
  /** Must equal the number of pending entries: lowering it is the ratchet, raising it is a visible decision. */
  readonly pendingCeiling: number;
  /** Source file (path under `src/`) -> its edit flow. */
  readonly flows: Readonly<Record<string, EditFlow | PendingFlow>>;
};
