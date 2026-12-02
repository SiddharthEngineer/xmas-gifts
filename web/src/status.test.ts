import { describe, expect, it } from "vitest";
import { cascade, STATUS_CLASS, STATUS_LABEL, STATUSES, type Stages } from "./status";

const NONE: Stages = { purchased: false, shipped: false, delivered: false };
const ALL: Stages = { purchased: true, shipped: true, delivered: true };

describe("status labels", () => {
  it("names every status", () => {
    expect(STATUSES.map((s) => STATUS_LABEL[s])).toEqual(["Not started", "Claimed", "Purchased", "Delivered"]);
  });

  it("gives every status its pill class", () => {
    for (const s of STATUSES) expect(STATUS_CLASS[s]).toBe(`pill pill-${s}`);
  });
});

describe("cascade", () => {
  it("ticking purchased ticks only purchased", () => {
    expect(cascade(NONE, "purchased", true)).toEqual({ purchased: true, shipped: false, delivered: false });
  });

  it("ticking shipped ticks purchased too", () => {
    expect(cascade(NONE, "shipped", true)).toEqual({ purchased: true, shipped: true, delivered: false });
  });

  it("ticking delivered ticks the earlier boxes", () => {
    expect(cascade(NONE, "delivered", true)).toEqual(ALL);
  });

  it("unticking purchased clears the later boxes", () => {
    expect(cascade(ALL, "purchased", false)).toEqual(NONE);
  });

  it("unticking shipped clears delivered but keeps purchased", () => {
    expect(cascade(ALL, "shipped", false)).toEqual({ purchased: true, shipped: false, delivered: false });
  });

  it("unticking delivered clears only delivered", () => {
    expect(cascade(ALL, "delivered", false)).toEqual({ purchased: true, shipped: true, delivered: false });
  });

  it("keeps other fields and doesn't mutate its input", () => {
    const claim = { id: 4, ...NONE };
    expect(cascade(claim, "shipped", true)).toEqual({ id: 4, purchased: true, shipped: true, delivered: false });
    expect(claim).toEqual({ id: 4, ...NONE });
  });
});
