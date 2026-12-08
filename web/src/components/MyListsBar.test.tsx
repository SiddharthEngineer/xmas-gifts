import { describe, expect, it } from "vitest";
import { ideasLevel } from "./MyListsBar";

describe("ideasLevel", () => {
  it("is red at 0, yellow at 1-3, black at 4-6 and green from 7", () => {
    expect([0, 1, 3, 4, 6, 7, 20].map(ideasLevel)).toEqual(["none", "few", "few", "some", "some", "many", "many"]);
  });
});
