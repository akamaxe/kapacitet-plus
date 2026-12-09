import { describe, expect, it } from "vitest";
import { tFor } from "./i18n";
import { fmtFor } from "./format";
import { describeRequest, fuseUpgradeText, requestBody, sameRequest, type RequestForm } from "./reasons";

const t = tFor("en");
const f = fmtFor("en");
const form: RequestForm = { pv: 10, inverter: null, pvPhases: 0, ev: 11, evPhases: 3, hp: false, bat: 0, fuse: null };

describe("the request the form sends", () => {
  it("keeps the house's own fuse out of the question, and sends another one", () => {
    expect(requestBody(form, 7, 16, "static").fuse_a).toBe(0);
    expect(requestBody({ ...form, fuse: 16 }, 7, 16, "static").fuse_a).toBe(0);
    expect(requestBody({ ...form, fuse: 25 }, 7, 16, "static").fuse_a).toBe(25);
  });

  it("sends the inverter and the phases only with the device they belong to", () => {
    const none = requestBody({ ...form, pv: 0, inverter: 8, pvPhases: 3, ev: 0, evPhases: 1, bat: 5 }, 7, 16, "static");
    expect([none.pv_kw_ac, none.pv_phases, none.ev_phases, none.bat_kwh]).toEqual([0, 0, 0, 0]);
    const some = requestBody({ ...form, inverter: 8, pvPhases: 3 }, 7, 16, "queue");
    expect([some.pv_kwp, some.pv_kw_ac, some.pv_phases, some.ev_kw, some.ev_phases, some.baseline]).toEqual([10, 8, 3, 11, 3, "queue"]);
  });

  it("knows an answer to this question from an answer to another", () => {
    const body = requestBody({ ...form, fuse: 25 }, 7, 16, "static");
    expect(sameRequest({ ...body }, body)).toBe(true);
    // an answer saved before the form had these fields says nothing of them: that is none of each
    expect(sameRequest({ cid: 7, baseline: "static", pv_kwp: 10, ev_kw: 11, ev_phases: 3, hp: false, bat_kwh: 0 },
      requestBody(form, 7, 16, "static"))).toBe(true);
    expect(sameRequest({ ...body, fuse_a: 0 }, body)).toBe(false);
    expect(sameRequest({ ...body, pv_kw_ac: 8 }, body)).toBe(false);
  });

  it("is said in a line with its fuse and its inverter", () => {
    expect(describeRequest(t, f, { fuse_a: 25, pv_kwp: 12, pv_kw_ac: 8, ev_kw: 7.4 })).toBe("25 A main fuse · 12 kWp (8 kW) · 7.4 kW charger");
  });
});

describe("a fuse upgrade set against the room at the connection point", () => {
  const up = { from_a: 16, to_a: 25, added_kva: 6.21, added_kw: 6.02, room_hourly_kw: 20, room_static_kw: 5,
    entitlement_fits_hourly: true, entitlement_fits_static: false };

  it("says which study the whole entitlement fits by", () => {
    expect(fuseUpgradeText(t, f, up)).toContain("fits by the hourly study");
    expect(fuseUpgradeText(t, f, { ...up, entitlement_fits_static: true })).toContain("fits by both studies");
    expect(fuseUpgradeText(t, f, { ...up, entitlement_fits_hourly: false })).toMatch(/more than the 20\.0\skW/);
  });

  it("guesses nothing before the consumption study, and adds nothing for a smaller fuse", () => {
    expect(fuseUpgradeText(t, f, { ...up, room_hourly_kw: null, room_static_kw: null, entitlement_fits_hourly: null }))
      .toContain("not computed for this project yet");
    expect(fuseUpgradeText(t, f, { ...up, from_a: 25, to_a: 16, added_kva: -6.21 })).toContain("Nothing is added");
  });
});
