import { WOKU_POSES, WOKU_POSE_PX, type WokuPoseName } from "./wokuArt";
import { useWokuAllowed, useWokuTheme } from "./useWoku";
import "./woku.css";

/**
 * Woku standing still in the pose for the moment: the screen's one bold moment. Decorative (empty
 * alt inside an aria-hidden block) beside real words, which must work without him, and still by
 * nature, so reduced motion changes nothing. Only the current theme's file is set, loaded lazily,
 * with width and height so nothing shifts. Clear space is a quarter of his height on every side.
 * Never place it inside or beside the box symbol.
 */
export function WokuPose({ pose, size = 136 }: { pose: WokuPoseName; size?: number }) {
  const allowed = useWokuAllowed();
  const theme = useWokuTheme();
  if (!allowed) return null;
  const px = Math.min(size, WOKU_POSE_PX);
  return <div aria-hidden="true" data-woku={pose} className="pointer-events-none flex justify-center" style={{ padding: px / 4 }}>
    <img alt="" src={WOKU_POSES[pose][theme]} width={px} height={px} loading="lazy" decoding="async" draggable={false} />
  </div>;
}
