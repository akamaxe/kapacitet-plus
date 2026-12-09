import { expect, test } from "@playwright/test";

// The request form follows an installer's notice (finding U13 of the review of 8-12-2026): the
// main fuse asked for, the panels with the inverter's own rating, a charger of any power. A house
// whose fuse is too small for what was asked is offered the same request with the fuse it needs.
test("a charger that needs a larger fuse is asked again with it, and the upgrade is set against the room there", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.addInitScript(() => localStorage.setItem("kap.tour", "1"));

  // a house on the smallest fuse, without a charger of its own: an 11 kW charger does not fit its fuse
  const net = await (await page.request.get("/api/v1/network")).json();
  const houses = (net.features as any[]).filter((f) => f.properties.layer === "house").map((f) => f.properties);
  const small = Math.min(...houses.map((h) => Number(h.fuse_a)));
  const house = houses.find((h) => Number(h.fuse_a) === small && !h.has_ev);
  test.skip(!house || small > 16, "no house on a 16 A fuse without a charger in this project");

  await page.goto(`/#/request?cid=${house.cid}`);
  await expect(page.getByRole("button", { name: "Evaluate connection" })).toBeVisible({ timeout: 60_000 });
  // the form's three parts, in the notice's order
  const legends = await page.locator("aside.panel legend").allInnerTexts();
  expect(legends.slice(0, 3)).toEqual(["Main fuse", "Production", "Consumption"]);
  await expect(page.getByLabel("Fuse asked for")).toHaveValue(String(small));

  await page.getByLabel("Panels").fill("0");
  await page.getByRole("group", { name: "EV charger" }).getByRole("button", { name: "11 kW" }).click();
  await expect(page.getByLabel("Charger power")).toHaveValue("11");
  await page.getByRole("button", { name: "Evaluate connection" }).click();

  const fuse = page.getByRole("main").locator(".verdict").filter({ hasText: "Main fuse" });
  await expect(fuse).toContainText("Too small", { timeout: 90_000 });
  const again = fuse.getByRole("button", { name: /Ask again with a \d+ A fuse/ });
  const needed = Number((await again.innerText()).match(/(\d+) A/)![1]);
  await again.click();

  // the form holds the fuse now, and the answer is the one to that question
  await expect(page.getByLabel("Fuse asked for")).toHaveValue(String(needed));
  const upgrade = page.getByRole("main").locator(".verdict").filter({ hasText: "Fuse upgrade" });
  await expect(upgrade).toBeVisible({ timeout: 90_000 });
  await expect(upgrade).toContainText(`${small} → ${needed} A`);
  await expect(upgrade).toContainText(/of entitlement/);
  await expect(page.getByRole("main").locator(".verdict").filter({ hasText: "Main fuse" }).first()).toContainText("Holds");
  expect(errors).toEqual([]);
});

test("the solar of a request is typed as the notice states it: the panels and the inverter's own rating", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("kap.tour", "1"));
  const meta = await (await page.request.get("/api/v1/meta")).json();
  await page.goto(`/#/request?cid=${Number(meta.grid.customers) - 1}`);
  await expect(page.getByRole("button", { name: "Evaluate connection" })).toBeVisible({ timeout: 60_000 });

  await page.getByLabel("Panels").fill("6.5");
  await page.getByLabel("Inverter rating").fill("5");
  await page.getByRole("button", { name: "Evaluate connection" }).click();
  const answer = page.locator(".stack.result");
  await expect(answer.locator(".verdict").first()).toBeVisible({ timeout: 90_000 });
  // the saved answer carries the question as it was asked
  const id = new URL(page.url().replace("/#/", "/")).searchParams.get("job");
  expect(id).toBeTruthy();
  const kept = await (await page.request.get(`/api/v1/requests/${id}`)).json();
  expect([kept.request.pv_kwp, kept.request.pv_kw_ac]).toEqual([6.5, 5]);
});

// Finding U8: where the network came with its equipment records, a request meets the grid as it is
// today, not a street filled to the static limit. The reference network has no such records, so
// this runs on a project that does.
test("a network with its equipment on record is met as it is today", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("kap.tour", "1"));
  const situations = (await (await page.request.get("/api/v1/baselines")).json()).data;
  test.skip(!situations.existing, "this project came without equipment records");
  const meta = await (await page.request.get("/api/v1/meta")).json();
  await page.goto(`/#/request?cid=${Number(meta.grid.customers) - 1}`);
  await expect(page.getByRole("button", { name: "Evaluate connection" })).toBeVisible({ timeout: 60_000 });
  const group = page.getByRole("group", { name: "Grid situation" });
  const queue = await (await page.request.get("/api/v1/queue")).json();
  if (queue.approved > 0) {
    // approvals stand on today's grid, and the next request meets the grid with them
    expect(queue.baseline).toBe("existing");
    await expect(group.getByRole("button", { name: /^Queue/ })).toHaveAttribute("aria-pressed", "true");
    await expect(page.locator("aside.panel")).toContainText("As connected today, with the");
  } else {
    await expect(group.getByRole("button", { name: "As connected today" })).toHaveAttribute("aria-pressed", "true");
    await expect(page.locator("aside.panel")).toContainText("The grid as the equipment records have it");
  }
  // asked against today's grid by name, the answer is the one to that situation
  await group.getByRole("button", { name: "As connected today" }).click();
  await page.getByRole("button", { name: "Evaluate connection" }).click();
  await expect(page.locator(".stack.result .verdict").first()).toBeVisible({ timeout: 90_000 });
  const id = new URL(page.url().replace("/#/", "/")).searchParams.get("job");
  const kept = await (await page.request.get(`/api/v1/requests/${id}`)).json();
  expect(kept.request.baseline).toBe("existing");
});
