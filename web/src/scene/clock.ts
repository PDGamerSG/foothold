/**
 * The frame delta handed to useFrame. With frameloop="demand" the first frame after an idle spell gets the whole
 * idle time as its delta, which would make every smoothed move jump to its end: a gap over 0.25 s counts as one
 * 60 Hz frame. Anything shorter is a real (if slow) frame and keeps its time, capped at 0.1 s, so animations keep
 * their duration below 30 fps instead of slowing down.
 */
export function steadyDelta(d: number): number {
  return d > 0.25 ? 1 / 60 : Math.min(d, 0.1);
}
