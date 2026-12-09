import { describe, expect, it } from "vitest";
import { houseStatus, situationStatus, statusColor } from "./houses";

// A house shows how the envelope deployment connects it where the envelopes are on, and how the
// hourly study's deployment does where they are off.
describe("a house's status", () => {
  it("follows the envelope deployment where the envelopes are on", () => {
    expect(houseStatus({ pv_status: "firm", hourly_status: "hourly" }, true)).toBe("firm");
    expect(houseStatus({ pv_status: "nonfirm" }, true)).toBe("nonfirm");
    expect(houseStatus({ pv_status: "none", hourly_status: "static" }, true)).toBe("none");
  });

  it("follows the hourly study where they are off, and says no solar until it is computed", () => {
    expect(houseStatus({ pv_status: "firm", hourly_status: "static" }, false)).toBe("static");
    expect(houseStatus({ pv_status: "nonfirm", hourly_status: "hourly" }, false)).toBe("hourly");
    expect(houseStatus({ pv_status: "nonfirm", hourly_status: "none" }, false)).toBe("none");
    expect(houseStatus({ pv_status: "firm", hourly_status: null }, false)).toBe("none");
  });
});

describe("the grid situation a request meets", () => {
  const base = { firm_cids: [1, 2], nonfirm_cids: [3] };
  const queued = [{ cid: 4, decision: "firm" }, { cid: 5, decision: "nonfirm" }];

  it("is said in the capacity screen's words where the envelopes are off", () => {
    const m = situationStatus([1, 2, 3, 4, 5, 6], { firm_cids: [1, 2] }, [{ cid: 4, decision: "firm" }], false);
    expect([1, 2, 3, 4, 6].map((c) => m.get(c))).toEqual(["static", "static", "none", "hourly", "none"]);
  });

  it("is firm or on an envelope where they are on, the queue's approvals with it", () => {
    const m = situationStatus([1, 2, 3, 4, 5, 6], base, queued, true);
    expect([1, 3, 4, 5, 6].map((c) => m.get(c))).toEqual(["firm", "nonfirm", "firm", "nonfirm", "none"]);
  });

  it("has nothing to say before the situation is known", () => {
    expect(situationStatus([1], undefined, [], false).size).toBe(0);
  });
});

describe("a status's colour", () => {
  const tk = { dynamic: "d", goodFill: "g", warningFill: "w", neutralSeries: "n", houseNone: "b" };

  it("is one per meaning on every screen", () => {
    expect(["static", "hourly", "firm", "nonfirm", "static_only", "none", undefined].map((s) => statusColor(tk, s)))
      .toEqual(["n", "g", "d", "w", "w", "b", "b"]);
  });
});
