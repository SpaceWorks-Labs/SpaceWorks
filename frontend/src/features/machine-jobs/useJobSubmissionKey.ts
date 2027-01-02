import { useRef } from "react";

/** Reuse the key while retrying the same submission, including after a lost response. */
export function useJobSubmissionKey() {
  const attempt = useRef<{ signature: string; key: string } | null>(null);

  return {
    keyFor(slug: string, body: unknown) {
      const signature = JSON.stringify([slug, body]);
      if (attempt.current?.signature !== signature) {
        attempt.current = { signature, key: crypto.randomUUID() };
      }
      return attempt.current.key;
    },
    reset() {
      attempt.current = null;
    },
  };
}
