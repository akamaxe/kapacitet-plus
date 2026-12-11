import { expect, test } from "@playwright/test";

// The network drawn two ways (View > Network as): where it is, on the map, and by how it is connected,
// as a single-line diagram. The diagram is the map's twin: the same houses, the same selection, the
// same card under the pointer, and the person's choice of view is kept from screen to screen.
test("the neighbourhood draws the network as a single-line diagram, with the map's selection", async ({ page, request }) => {
  const errors: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  const net = await (await request.get("/api/v1/network")).json();
  const houses = net.features.filter((f: any) => f.properties.layer === "house").length;

  await page.goto("/#/twin");
  const views = page.getByRole("group", { name: "Network as" });
  await expect(views).toBeVisible({ timeout: 60_000 });
  await expect(views.getByRole("button", { name: "Map" })).toHaveAttribute("aria-pressed", "true");
  await views.getByRole("button", { name: "Diagram" }).click();

  const diagram = page.getByRole("application", { name: /Single-line diagram/ });
  await expect(diagram).toBeVisible();
  await expect(diagram.locator(".sld-house")).toHaveCount(houses);
  await expect(diagram.locator(".sld-bar.is-root")).toHaveCount(1);
  // a feeder's tag; its head fuse's rating is written after it once the view is near (and is in the text before)
  await expect(diagram.locator(".sld-tag").filter({ hasText: /^F1\b/ }).first()).toBeVisible();

  // a house picked in the diagram is the one the panel describes, and the address says it
  // (its own way across is what the pointer meets, over the mark)
  await diagram.locator(".sld-house").nth(30).locator(".sld-area").click();
  await expect(page.locator(".inspector-title")).toBeVisible();
  await expect(page).toHaveURL(/cid=\d+/);
  await expect(diagram.locator(".sld-house.is-selected")).toHaveCount(1);

  // a cable under the pointer shows its card, as on the map
  // (a cable is a line: its box has no width, so the pointer is put on it without the usual check)
  await diagram.locator(".sld-cable").nth(12).locator(".sld-hit").hover({ force: true });
  await expect(page.locator(".map-tooltip")).toContainText("Loading");

  // the request screen draws the same view, and the key V goes back to the map on both
  await page.keyboard.press("4");
  await expect(page.getByRole("application", { name: /Single-line diagram/ })).toBeVisible();
  await page.keyboard.press("v");
  await expect(page.locator(".maplibregl-canvas")).toBeVisible();
  await expect(page.getByRole("application", { name: /Single-line diagram/ })).toHaveCount(0);
  expect(errors).toEqual([]);
});
