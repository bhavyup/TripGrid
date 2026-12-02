import type { KeyboardEvent } from "react";

export interface TablistKeyOptions {
  /** Currently active (roving) index. */
  index: number;
  /** Number of tabs/options in the list. */
  count: number;
  /** Called with the newly selected index. */
  onSelect: (index: number) => void;
  /** Optional: move DOM focus to the newly active element. */
  onFocus?: (index: number) => void;
}

/**
 * ARIA APG roving-tabindex keyboard for `role=tablist` / `role=listbox`.
 * Handles Left/Right, Up/Down, Home/End. Returns whether it handled the key.
 */
export function onTablistKeyDown(e: KeyboardEvent, opts: TablistKeyOptions): boolean {
  const { index, count, onSelect, onFocus } = opts;
  if (count <= 0) return false;
  let next = index;
  switch (e.key) {
    case "ArrowLeft":
    case "ArrowUp":
      next = (index - 1 + count) % count;
      break;
    case "ArrowRight":
    case "ArrowDown":
      next = (index + 1) % count;
      break;
    case "Home":
      next = 0;
      break;
    case "End":
      next = count - 1;
      break;
    default:
      return false;
  }
  e.preventDefault();
  e.stopPropagation();
  onSelect(next);
  onFocus?.(next);
  return true;
}
