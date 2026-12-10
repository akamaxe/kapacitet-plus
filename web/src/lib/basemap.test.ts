import { describe, expect, it } from "vitest";
import { resolveBasemap } from "./basemap";

const OFM = { basemap: "openfreemap" as const, styles: { light: "https://tiles.openfreemap.org/styles/positron",
  dark: "https://tiles.openfreemap.org/styles/dark" }, attribution: null };

describe("the maps' background", () => {
  it("draws nothing from anyone before the installation has said where it comes from", () => {
    expect(resolveBasemap(undefined, false, false)).toMatchObject({ known: false, styles: null });
  });

  it("follows the installation, and the person may turn it off for themselves", () => {
    expect(resolveBasemap(OFM, true, false).styles).toEqual(OFM.styles);
    expect(resolveBasemap(OFM, true, true)).toMatchObject({ styles: null, offered: "openfreemap", userOff: true });
    const own = { basemap: "custom" as const, styles: { light: "/tiles/light.json", dark: "/tiles/dark.json" }, attribution: "© Elnät AB" };
    expect(resolveBasemap(own, true, false)).toMatchObject({ styles: own.styles, attribution: "© Elnät AB", offered: "custom" });
  });

  it("stays off where the installation turned it off, whatever the person asks", () => {
    expect(resolveBasemap({ basemap: "off", styles: null, attribution: null }, true, false)).toMatchObject({ styles: null, offered: "off" });
  });

  it("stays off where /meta could not be read", () => {
    expect(resolveBasemap(undefined, true, false)).toMatchObject({ styles: null, offered: "off" });
  });
});
