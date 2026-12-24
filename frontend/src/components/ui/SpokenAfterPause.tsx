import { useEffect, useState } from "react";

import { LiveStatus } from "./LiveStatus";

/**
 * aud-a11y-r3 F3: a message built from what the person is typing ("Nothing matches 'abc'", a worked example of the
 * typed price) changes with every key, and a live region would speak each version. This speaks `text` once the
 * typing has paused for `delay` ms, through the page announcer; the visible copy stays a plain node that updates at
 * once. It mounts silent, so it can sit in the branch that shows the message.
 */
export function SpokenAfterPause({ text, delay = 700 }: { text: string; delay?: number }) {
  const [spoken, setSpoken] = useState("");
  useEffect(() => {
    const timer = window.setTimeout(() => setSpoken(text), delay);
    return () => window.clearTimeout(timer);
  }, [text, delay]);
  return <LiveStatus className="sr-only">{spoken === text ? spoken : ""}</LiveStatus>;
}
