// Aim for a 22.2 ms frame; judge both sustained load and recurring missed frames.
const FRAME_MS = 1000 / 45;
const WINDOW_MS = 600;

export function createFrameBudget(maxLevel) {
  let level = 0, ms = 0, frames = 0, late = 0, headroom = 0, retryMs = 8000;
  return {
    get level() { return level; },
    reset() { ms = frames = late = headroom = 0; },
    sample(elapsed) {
      if (!(elapsed > 0)) return false;
      // A suspended tab or machine can report a very long gap. Count it once;
      // unlike discarding long frames, this also lets an overloaded GPU recover.
      elapsed = Math.min(WINDOW_MS, elapsed);
      ms += elapsed;
      frames++;
      if (elapsed > FRAME_MS + 1) late++;
      if (ms < WINDOW_MS || frames < 3) return false;

      const old = level;
      if (ms / frames > FRAME_MS + 0.5 || late / frames > 0.12) {
        if (headroom < 0) retryMs = Math.min(32000, retryMs * 2);
        level = Math.min(maxLevel, level + 1);
        headroom = 0;
      } else if (level && ms / frames < 18 && late / frames < 0.03) {
        headroom = Math.max(headroom, 0) + ms;
        if (headroom >= retryMs) {
          level--;
          headroom = -1; // Back off if the new level immediately falls behind.
        }
      } else {
        headroom = 0;
      }
      ms = frames = late = 0;
      return level !== old;
    },
  };
}
