// Status pills and the shopping-list checkbox cascade (design §7, §12). The server computes every status; the client
// only renders it, and applies the cascade itself for the optimistic state of a checkbox change.
import type { Status } from "./api";

export const STATUSES: readonly Status[] = ["not_started", "claimed", "purchased", "delivered"];

export const STATUS_LABEL: Record<Status, string> = {
  not_started: "Not started",
  claimed: "Claimed",
  purchased: "Purchased",
  delivered: "Delivered",
};

export const STATUS_CLASS: Record<Status, string> = {
  not_started: "pill pill-not_started",
  claimed: "pill pill-claimed",
  purchased: "pill pill-purchased",
  delivered: "pill pill-delivered",
};

export const STAGES = ["purchased", "shipped", "delivered"] as const;
export type Stage = (typeof STAGES)[number];
export type Stages = Record<Stage, boolean>;

/** Set `field` to `value`: ticking a stage ticks the earlier ones, unticking one clears the later ones (§7). */
export function cascade<T extends Stages>(state: T, field: Stage, value: boolean): T {
  const i = STAGES.indexOf(field);
  const next = { ...state };
  for (const stage of value ? STAGES.slice(0, i + 1) : STAGES.slice(i)) next[stage] = value;
  return next;
}
