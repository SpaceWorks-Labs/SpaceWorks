/**
 * Narrow a generated wire type (`src/generated/api.ts`) where a serializer declares a choice or a JSON field as a
 * plain string or `unknown`. Each refined key must exist on the generated type and stay assignable to it, so a field
 * the schema renames or drops fails to compile instead of silently reaching a screen (P2-F18).
 */
export type Refine<T, U extends { [K in keyof U]: K extends keyof T ? T[K] : never }> = Omit<T, keyof U> & U;
