import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { useReducedMotion } from "./DelightProvider";
import { WOKU } from "./wokuArt";
import { useWokuAllowed, useWokuTheme } from "./useWoku";
import "./woku.css";

/**
 * Woku standing beside a section's copy: the section's one bold moment (docs/brand/README.md,
 * "Woku, the mascot"). Decorative only (aria-hidden, no pointer events). It trots on the spot twice
 * the first time it scrolls into view, then stands still; under reduced motion it is a still frame
 * from the start. Uses the shipped light or dark walk sheet as supplied: never recoloured or flipped.
 * The sheet loads only once Woku is near the viewport (these sit below the first screen).
 * Never place it inside or beside the box symbol (so never over the tiled-symbol backgrounds).
 */
export function WokuMoment({ facing = "right", className = "" }: { facing?: "left" | "right"; className?: string }) {
  const { pathname } = useLocation();
  const allowed = useWokuAllowed(pathname);
  const theme = useWokuTheme();
  const reduced = useReducedMotion();
  const node = useRef<HTMLSpanElement>(null);
  const [trot, setTrot] = useState(false);
  const [near, setNear] = useState(false);
  useEffect(() => {
    const target = node.current;
    if (!allowed || reduced || !target || typeof window.IntersectionObserver !== "function") return;
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) { setTrot(true); observer.disconnect(); }
    }, { threshold: 0.6 });
    observer.observe(target);
    return () => observer.disconnect();
  }, [allowed, reduced]);
  // Lazy sheet: set the background only once Woku comes within 200 px of the viewport.
  const lazy = allowed && !reduced && typeof window.IntersectionObserver === "function";
  useEffect(() => {
    const target = node.current;
    if (!lazy || near || !target) return;
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) { setNear(true); observer.disconnect(); }
    }, { rootMargin: "200px", threshold: 0 });
    observer.observe(target);
    return () => observer.disconnect();
  }, [lazy, near]);
  if (!allowed) return null;
  const sheet = (facing === "left" ? WOKU.walkLeft : WOKU.walkRight)[theme];
  return <span ref={node} aria-hidden="true" data-woku="moment" data-trot={trot && !reduced ? "" : undefined}
    className={`sw-woku-moment ${className}`} style={{ backgroundImage: near || !lazy ? `url(${sheet})` : undefined }} />;
}
