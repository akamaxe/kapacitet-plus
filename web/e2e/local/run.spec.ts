import { expect, test } from "@playwright/test";

// Study > Run, the study's criteria and the cases kept (findings U10 and U11 of the review of
// 8-12-2026). Nothing is started here: a run would compute this machine's project again. What is
// checked is that the three dialogs open from their menus and say what the project has.
test("the run, the criteria and the cases open from their menus", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.addInitScript(() => localStorage.setItem("kap.tour", "1"));
  await page.goto("/#/compare");
  await expect(page.locator("main h1").first()).toBeVisible({ timeout: 60_000 });

  // the criteria are one press from the capacity screen's own header (where the envelopes are on,
  // the header is the envelope comparison's, and the criteria are in the Study menu alone)
  const link = page.locator('[data-stop="criteria"]');
  if (await link.count()) {
    await link.click();
  } else {
    await page.getByRole("menuitem", { name: "Study" }).click();
    await page.getByRole("menuitem", { name: "Study criteria…" }).click();
  }
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("heading", { name: "Study criteria" })).toBeVisible();
  await expect(dialog).toContainText("Static method");
  await expect(dialog).toContainText(/MV voltage/);
  await dialog.getByRole("button", { name: "Close" }).click();
  await expect(dialog).toBeHidden();

  await page.getByRole("menuitem", { name: "Study" }).click();
  await page.getByRole("menuitem", { name: "Run…" }).click();
  await expect(dialog.getByRole("heading", { name: "Run the study" })).toBeVisible();
  await expect(dialog.getByRole("radio", { name: /Every weather year/ })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Run", exact: true })).toBeEnabled();
  // from the run to the criteria and back is one dialog, not a stack of them
  await dialog.getByRole("button", { name: "Change…" }).click();
  await expect(dialog.getByRole("heading", { name: "Study criteria" })).toBeVisible();
  await dialog.getByRole("button", { name: "Close" }).click();

  await page.getByRole("menuitem", { name: "Results" }).click();
  await page.getByRole("menuitem", { name: "Study cases…" }).click();
  await expect(dialog.getByRole("heading", { name: "Study cases" })).toBeVisible();
  const state = await (await page.request.get("/api/v1/reports")).json();
  if (state.reports.length) {
    await expect(dialog.locator(".cases-table tbody tr")).toHaveCount(state.reports.length);
    await expect(dialog.locator(".cases-table")).toContainText(state.reports[0].number);
  } else {
    await expect(dialog).toContainText(/No case is kept/);
  }
  await dialog.getByRole("button", { name: "Close" }).click();
  expect(errors).toEqual([]);
});
