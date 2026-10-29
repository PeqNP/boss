// Copyright ⓒ 2026 Bithead LLC. All rights reserved.

/**
 * The capacity report.
 *
 * Dashboards opens the report on the previous complete week. From and To
 * label that week by its number and Sunday, and list it first. Choosing
 * the Sunday before that lengthens the
 * span. The pillar section is bars,
 * the track names the feature sitting on it, and the two change tables
 * each receive a row. Export downloads an HTML file titled Capacity
 * report that names the selected week. The file charts work units by
 * operator and in total. A pillar opens a list titled with that pillar,
 * columns Key, Description, and Operator. Unassigned opens four
 * fieldsets, and the file contains those four labels. Counts, percents,
 * and which
 * log line falls in the span stay in the private suite. Recent weeks
 * already hold snapshot lines, so the empty sentence is not required.
 *
 * The live board is put back when the test ends.
 */

import { test, expect } from "@playwright/test";
import { signInAsAdmin, signInAs, bootBOSS, openApplication, windowByTitle,
         clickMenuItem, account, ensureAccount, closeAll, component,
         selectPopupOption } from "../lib/boss.js";

const BUNDLE = "io.bithead.lean-visualizer";
const API = `/api/${BUNDLE}`;
const EMPLOYEE = account("lean-employee");
const PILLARS = [
  "Growth / Acquisition",
  "New Features / Retention",
  "Tech Debt / Stability",
  "Process Efficiency / Cost Savings",
  "Unassigned"
];

const FEATURE = {
  kind: "feature",
  id: "feat-door",
  issueKey: "FR-9001",
  name: "Paint the door",
  units: 3,
  completedUnits: 1,
  manualEstWeeks: 0,
  done: false,
  color: "#336699",
  pinnedTrackId: null,
  jiraIssueType: "Epic"
};

const FIXTURE = {
  operators: [{ id: "op-ada", name: "Ada Lane", trackId: "tr-platform" }],
  tracks: [{ id: "tr-platform", name: "Platform", enabled: true, feature: FEATURE }],
  backlog: [],
  releases: [],
  weeklyNotes: {}
};

/** The board as it was before this file replaced it. */
let original = null;

/**
 * @param {import('@playwright/test').Page} page
 * @param {string|number} userId
 */
async function grantEmployee(page, userId) {
  const tree = await (await page.request.get("/account/acl-tree")).json();
  const app = tree.tree.apps.find((item) => item.name === BUNDLE);
  expect(app, "Lean Visualizer is not in the ACL tree").toBeTruthy();
  const employee = app.roles.find((role) => role.name === "Employee");
  const admin = app.roles.find((role) => role.name === "Admin");
  expect(employee, "the Employee role was not registered").toBeTruthy();
  const granted = await page.request.post("/account/assign-acl", {
    data: {
      userId: parseInt(userId, 10),
      bundleId: BUNDLE,
      issueLicense: true,
      addRoles: [employee.id],
      removeRoles: admin ? [admin.id] : []
    }
  });
  expect(granted.ok(), await granted.text()).toBe(true);
}

/**
 * @param {import('@playwright/test').APIResponse} response
 * @param {string} what
 * @returns {Promise<object>}
 */
async function body(response, what) {
  const text = await response.text();
  expect(response.ok(), `${what}: HTTP ${response.status()} — ${text}`).toBe(true);
  return JSON.parse(text);
}

/** @param {import('@playwright/test').Page} page */
async function readModel(page) {
  return body(await page.request.get(`${API}/model`), "GET /model");
}

/**
 * @param {import('@playwright/test').Page} page
 * @param {number} revision
 * @param {object} state
 */
async function writeModel(page, revision, state) {
  return body(await page.request.put(`${API}/model`, { data: { revision, state } }),
              "PUT /model");
}

/**
 * A local calendar day, as `YYYY-MM-DD`.
 *
 * @param {Date} value
 * @returns {string}
 */
function isoDate(value) {
  const month = String(value.getMonth() + 1).padStart(2, "0");
  const day = String(value.getDate()).padStart(2, "0");
  return `${value.getFullYear()}-${month}-${day}`;
}

/**
 * @param {Date} day
 * @param {number} count
 * @returns {Date}
 */
function addDays(day, count) {
  const next = new Date(day);
  next.setDate(day.getDate() + count);
  return next;
}

/**
 * The Sunday that starts the previous complete week, at local midnight.
 *
 * @returns {Date}
 */
function previousCompleteSunday() {
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const sunday = new Date(today);
  sunday.setDate(today.getDate() - today.getDay() - 7);
  return sunday;
}

/**
 * Sunday week number, the same `%U` the stored metrics use.
 *
 * @param {Date} sunday
 * @returns {number}
 */
function weekNumber(sunday) {
  const yearStart = new Date(sunday.getFullYear(), 0, 1);
  const yday = Math.round((sunday - yearStart) / 86400000);
  return Math.floor((yday + 7 - sunday.getDay()) / 7);
}

/**
 * The menu label for a Sunday week.
 *
 * @param {Date} sunday
 * @returns {string}
 */
function weekLabel(sunday) {
  const month = String(sunday.getMonth() + 1).padStart(2, "0");
  const day = String(sunday.getDate()).padStart(2, "0");
  return `Week ${weekNumber(sunday)}: ${month}/${day}/${sunday.getFullYear()}`;
}

/**
 * @param {import('@playwright/test').Download} download
 * @returns {Promise<string>}
 */
async function downloadedText(download) {
  const stream = await download.createReadStream();
  const chunks = [];
  for await (const chunk of stream) {
    chunks.push(chunk);
  }
  return Buffer.concat(chunks).toString("utf8");
}

test.describe("the capacity report @window", () => {
  test.beforeEach(async ({ page }) => {
    await signInAsAdmin(page);
    const model = await readModel(page);
    original = model.state;
    await writeModel(page, model.revision, FIXTURE);
  });

  test.afterEach(async ({ page }) => {
    await closeAll(page, [BUNDLE]);
    await signInAsAdmin(page);
    if (original === null) {
      return;
    }
    const current = await readModel(page);
    await writeModel(page, current.revision, original);
    original = null;
  });

  test("the report opens on the previous complete week", async ({ page }) => {
    const sunday = previousCompleteSunday();
    const label = weekLabel(sunday);
    await bootBOSS(page);
    await openApplication(page, BUNDLE);
    await expect(windowByTitle(page, "Board")).toBeVisible();
    await clickMenuItem(page, "go-menu", "Capacity report");

    const report = windowByTitle(page, "Capacity report");
    await expect(report.locator("legend", { hasText: "Planned vs Unplanned" })).toHaveText("Planned vs Unplanned");
    await expect(component(report, "ui-popup-menu", "from").locator(".ui-popup-label")).toHaveText(label);
    await expect(component(report, "ui-popup-menu", "to").locator(".ui-popup-label")).toHaveText(label);
    await expect(component(report, "ui-popup-menu", "from").locator(".ui-popup-choice").nth(0)).toHaveText(label);
    await expect(component(report, "ui-popup-menu", "from").locator(".ui-popup-choice").nth(1)).toHaveText(weekLabel(addDays(sunday, -7)));

    await expect(report.locator("table[name='rates'] th")).toHaveText([
      "Operator", "Planned", "Rate", "Unplanned", "Rate", "Total Rate", "Weeks"
    ]);
    const ada = report.locator("table[name='rates'] tbody tr", { hasText: "Ada Lane" });
    await expect(ada.locator("td")).toHaveText([
      "Ada Lane", "0", "0.00", "0", "0.00", "0.00", "1"
    ]);

    await expect(report.locator("div[name='pillars'] .pillar-name")).toHaveText(PILLARS);
    await expect(report.locator("div[name='pillars'] .pillar-row")).toHaveCount(PILLARS.length);
    await expect(report.locator("div[name='pillars'] .pillar-count")).toHaveCount(PILLARS.length);
    await expect(report.locator("div[name='pillars'] .pillar-percent")).toHaveCount(PILLARS.length);
    await expect(report.locator("div[name='pillars'] .pillar-value")).toHaveCount(0);
    const pillarCounts = await report.locator("div[name='pillars'] .pillar-count").allTextContents();
    const pillarPercents = await report.locator("div[name='pillars'] .pillar-percent").allTextContents();
    for (const text of pillarCounts) {
      expect(text.trim()).toMatch(/^\d+$/);
    }
    for (const text of pillarPercents) {
      expect(text.trim()).toMatch(/^\d+(\.\d+)?%$/);
    }
    await expect(report.locator("table[name='open-pillars']")).toHaveCount(0);

    const track = report.locator("table[name='tracks'] tbody tr", { hasText: "Ada Lane" });
    await expect(track).toContainText("FR-9001");
    await expect(track).toContainText("Paint the door");

    await expect(report.locator("table[name='order'] tbody tr")).not.toHaveCount(0);
    await expect(report.locator("table[name='waiting'] tbody tr")).not.toHaveCount(0);

    await expect(report.locator("button[name='checkpoint']")).toHaveCount(0);
    await expect(report.locator("button[name='snapshot']")).toBeVisible();

    const [download] = await Promise.all([
      page.waitForEvent("download"),
      report.locator("button[name='export']").click()
    ]);
    expect(download.suggestedFilename()).toBe(
      `capacity-report-${isoDate(sunday)}-${isoDate(sunday)}.html`
    );
    const html = await downloadedText(download);
    expect(html).toContain("<!DOCTYPE html>");
    expect(html).toContain("<title>Capacity report</title>");
    expect(html).toContain(label);
    expect(html).toContain("Planned vs Unplanned");
    expect(html).toContain("Finished work by pillar");
    expect(html).toContain("In progress now");
    expect(html).toContain("This list is today's board.");
    expect(html).toContain("Reprioritization");
    expect(html).toContain("Waiting (Blocked)");
    const operatorChart = html.split("<h2>Work units by operator</h2>")[1].split("<h2>Work units in total</h2>")[0];
    const totalChart = html.split("<h2>Work units in total</h2>")[1].split("<h2>Finished work by pillar</h2>")[0];
    expect(operatorChart).toContain("<circle");
    expect(totalChart).toContain("<circle");
    expect(html).toContain("<legend>SD Task</legend>");
    expect(html).toContain("<legend>SD Bug</legend>");
    expect(html).toContain("<legend>SO</legend>");
    expect(html).toContain("<legend>Uncategorized</legend>");

    await report.locator("button.pillar-row", { hasText: "Growth / Acquisition" }).click();
    const growth = windowByTitle(page, "Growth / Acquisition");
    await expect(growth).toBeVisible();
    await expect(growth.locator("th")).toHaveText(["Key", "Description", "Operator"]);
    await expect(growth.locator("fieldset")).toHaveCount(0);
    await growth.locator("button", { hasText: "Close" }).click();
    await expect(growth).toBeHidden();

    await report.locator("button.pillar-row", { hasText: "Unassigned" }).click();
    const unassigned = windowByTitle(page, "Unassigned");
    await expect(unassigned.locator("legend")).toHaveText([
      "SD Task", "SD Bug", "SO", "Uncategorized"
    ]);
    await unassigned.locator("button", { hasText: "Close" }).click();
    await expect(unassigned).toBeHidden();

    const earlier = addDays(sunday, -7);
    await selectPopupOption(report, "from", weekLabel(earlier));
    await expect(ada.locator("td")).toHaveText([
      "Ada Lane", "0", "0.00", "0", "0.00", "0.00", "2"
    ]);
    await expect(component(report, "ui-popup-menu", "to").locator(".ui-popup-choice").nth(0)).toHaveText(label);
    await expect(component(report, "ui-popup-menu", "to").locator(".ui-popup-choice").nth(1)).toHaveText(weekLabel(earlier));
  });

  test("an employee opens the report without Save Snapshot", async ({ page }) => {
    await ensureAccount(page, EMPLOYEE);
    const users = await (await page.request.get("/account/users")).json();
    const user = users.users.find((item) => item.name === EMPLOYEE.email);
    expect(user, "the employee account was not created").toBeTruthy();
    await grantEmployee(page, user.id);
    await signInAs(page, EMPLOYEE);
    await bootBOSS(page);
    await openApplication(page, BUNDLE);
    const report = windowByTitle(page, "Capacity report");
    await expect(report).toBeVisible();
    await expect(report.locator("button[name='snapshot']")).toBeHidden();
    await expect(report.locator("button[name='export']")).toBeVisible();
    await expect(report.locator("legend", { hasText: "Planned vs Unplanned" })).toHaveText("Planned vs Unplanned");
    await expect(component(report, "ui-popup-menu", "from").locator(".ui-popup-label")).toHaveText(weekLabel(previousCompleteSunday()));
  });
});
