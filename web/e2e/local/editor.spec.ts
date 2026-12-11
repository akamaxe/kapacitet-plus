import { expect, test } from "@playwright/test";

// The save below is one check on the server, and a client gets ten computations a minute (api/guard.py):
// the flows after this file are given a fresh window, as after new-project.spec.ts.
test.afterAll(async () => {
  await new Promise((done) => setTimeout(done, 61_000));
});

// The network editor (File > Edit network…): the open project's network on its single-line diagram,
// changed from the bus that is picked, undone, kept while another screen is on show, and handed to the
// new-project steps as their network. The open project is never changed: nothing here writes to it.
test("the network editor changes the network on its diagram and saves it as a project of its own", async ({ page, request }) => {
  const errors: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(String(e)));
  const before = await (await request.get("/api/v1/network/tables")).json();
  const customers = before.tables.customers.rows.length;
  const buses = before.tables.buses.rows.length;

  await page.goto("/#/twin");
  await expect(page.getByRole("group", { name: "Network as" })).toBeVisible({ timeout: 60_000 });
  const menubar = page.getByRole("menubar");
  await menubar.getByRole("menuitem", { name: "File" }).click();
  await page.getByRole("menuitem", { name: "Edit network…" }).click();
  await expect(page).toHaveURL(/#\/edit/);
  await expect(page).toHaveTitle(/Network editor/);

  const diagram = page.getByRole("application", { name: /being edited/ });
  await expect(diagram.locator(".sld-house")).toHaveCount(customers);
  const tools = page.getByRole("toolbar", { name: "Change the network" });
  await expect(tools.getByRole("button", { name: "Undo" })).toBeDisabled();
  await expect(tools.getByRole("button", { name: "Remove" })).toBeDisabled();

  // a bar is picked along its length (its hit line is a line: the pointer is put on it without the usual check)
  await diagram.locator("line.sld-hit[data-pick='bus']").nth(3).click({ force: true });
  await expect(diagram.locator(".is-picked")).toHaveCount(1);
  await expect(page.locator(".panel .inspector-title").first()).toContainText(/Cabinet|Service point|Busbar/);
  await tools.getByRole("button", { name: "Add cabinet" }).click();
  await expect(page.locator(".panel .inspector-title").first()).toContainText("Cabinet");
  await tools.getByRole("button", { name: "Add customer" }).click();
  await tools.getByRole("button", { name: "Add customer" }).click();
  await expect(diagram.locator(".sld-house")).toHaveCount(customers + 2);
  await expect(page.getByText(`Buses ${buses + 3} ·`)).toBeVisible();
  // what was started is in the output window's last line
  await expect(page.locator(".statusbar")).toContainText("added on a service cable");

  // undo by the keyboard, and the drawing is kept while another screen is on show
  await page.keyboard.press("Control+z");
  await expect(diagram.locator(".sld-house")).toHaveCount(customers + 1);
  await page.getByRole("button", { name: "Close the editor" }).click();
  await expect(page).not.toHaveURL(/#\/edit/);
  await menubar.getByRole("menuitem", { name: "File" }).click();
  await page.getByRole("menuitem", { name: "Edit network…" }).click();
  await expect(page.getByRole("application", { name: /being edited/ }).locator(".sld-house")).toHaveCount(customers + 1);

  // the open project is as it was
  const after = await (await request.get("/api/v1/network/tables")).json();
  expect(after.tables.customers.rows.length).toBe(customers);

  // saved: the new-project steps open on its check, as on any export's
  await page.getByRole("button", { name: "Save as a new project…" }).click();
  await expect(page).toHaveURL(/#\/start/);
  await expect(page.getByRole("heading", { name: "What the check says" })).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText(/A network drawn in the editor/)).toBeVisible();
  await expect(page.getByText(`customers: ${customers + 1}`)).toBeVisible();
  expect(errors).toEqual([]);
});

test("a new network is drawn from its transformer", async ({ page }) => {
  await page.goto("/#/start");
  const menubar = page.getByRole("menubar");
  await expect(menubar).toBeVisible({ timeout: 60_000 });
  await menubar.getByRole("menuitem", { name: "File" }).click();
  await page.getByRole("menuitem", { name: "Draw a new network…" }).click();
  await expect(page).toHaveURL(/#\/edit/);
  const diagram = page.getByRole("application", { name: /being edited/ });
  await expect(diagram.locator(".sld-bar.is-root")).toHaveCount(1);
  await expect(diagram.locator(".sld-house")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Save as a new project…" })).toBeDisabled();
  const tools = page.getByRole("toolbar", { name: "Change the network" });
  await tools.getByRole("button", { name: "Add feeder" }).click();
  await tools.getByRole("button", { name: "Add customer" }).click();
  await expect(diagram.locator(".sld-house")).toHaveCount(1);
  await expect(page.getByRole("button", { name: "Save as a new project…" })).toBeEnabled();
  // the transformer is picked like any mark, and its data are set beside the diagram
  await diagram.locator(".sld-trafo .sld-area").click({ force: true });
  await expect(page.locator(".panel .inspector-title").first()).toHaveText("Transformer");
  await expect(page.getByLabel("Rated power")).toHaveValue("0.4");
});
