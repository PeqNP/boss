// Copyright ⓒ 2026 Bithead LLC. All rights reserved.

/**
 * The capacity report.
 *
 * Dashboards opens the report, and the tables are the report response.
 * The eight-week arithmetic stays in the private suite. An operator with
 * no stored weeks is enough to prove the row is read: zeros, in the
 * column order the board's rate is built from.
 *
 * The live board is put back when the test ends.
 */

import { test, expect } from "@playwright/test";
import { signInAsAdmin, signInAs, bootBOSS, openApplication, windowByTitle,
         clickMenuItem, account, ensureAccount, closeAll } from "../lib/boss.js";

const BUNDLE = "io.bithead.lean-visualizer";
const API = `/api/${BUNDLE}`;
const DEBUG = "/api/debug/uitests";
const EMPLOYEE = account("lean-employee");

const PILLARS = [
  "Growth / Acquisition",
  "New Features / Retention",
  "Tech Debt / Stability",
  "Process Efficiency / Cost Savings",
  "Unassigned"
];

const FIXTURE = {
  operators: [{ id: "op-ada", name: "Ada Lane", trackId: "tr-platform" }],
  tracks: [{ id: "tr-platform", name: "Platform", enabled: true, feature: null }],
  backlog: [{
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
  }],
  releases: [],
  weeklyNotes: {}
};

/** The board as it was before this file replaced it. */
let original = null;

/** Snapshots taken after this id belong to the test. */
let snapshotMark = null;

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
 * Two snapshots with the door moved behind another feature, and a blockage.
 *
 * @param {import('@playwright/test').Page} page
 */
async function seedChange(page) {
  const model = await readModel(page);
  const state = structuredClone(model.state);
  const wall = {
    kind: "feature",
    id: "feat-wall",
    issueKey: "FR-9002",
    name: "Paint the wall",
    units: 4,
    completedUnits: 0,
    manualEstWeeks: 0,
    done: false,
    color: "#225522",
    pinnedTrackId: null,
    jiraIssueType: "Epic"
  };
  await body(await page.request.post(`${API}/snapshots`), "POST /snapshots");
  state.backlog = [wall, ...state.backlog];
  state.backlog[1].blockages = [{
    id: "b-door",
    beganOn: "2026-09-28",
    endedOn: "",
    note: "Waiting on the vendor beta."
  }];
  const written = await writeModel(page, model.revision, state);
  await body(await page.request.post(`${API}/snapshots`), "POST /snapshots");
  return written;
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

test.describe("the capacity report @window", () => {
  test.beforeEach(async ({ page }) => {
    await signInAsAdmin(page);
    const mark = await body(
      await page.request.get(`${DEBUG}/priority-snapshots/${BUNDLE}`),
      "snapshot mark"
    );
    snapshotMark = mark.afterId;
    const model = await readModel(page);
    original = model.state;
    await writeModel(page, model.revision, FIXTURE);
  });

  test.afterEach(async ({ page }) => {
    await closeAll(page, [BUNDLE]);
    await signInAsAdmin(page);
    if (snapshotMark !== null) {
      await body(await page.request.post(`${DEBUG}/priority-snapshots/${BUNDLE}/trim`, {
        data: { afterId: snapshotMark }
      }), "trim snapshots");
      snapshotMark = null;
    }
    if (original === null) {
      return;
    }
    const current = await readModel(page);
    await writeModel(page, current.revision, original);
    original = null;
  });

  test("the report shows the operator, the rates, and every pillar", async ({ page }) => {
    await bootBOSS(page);
    await openApplication(page, BUNDLE);
    await expect(windowByTitle(page, "Board")).toBeVisible();
    await clickMenuItem(page, "go-menu", "Capacity report");

    const report = windowByTitle(page, "Capacity report");
    await expect(report.locator("table[name='rates'] th")).toHaveText([
      "Operator", "Planned", "Rate", "Unplanned", "Rate", "Total Rate", "Weeks"
    ]);
    const ada = report.locator("table[name='rates'] tbody tr", { hasText: "Ada Lane" });
    await expect(ada.locator("td")).toHaveText([
      "Ada Lane", "0", "0.00", "0", "0.00", "0.00", "0"
    ]);

    const pillars = report.locator("table[name='open-pillars'] tbody tr");
    await expect(pillars).toHaveCount(PILLARS.length);
    for (let index = 0; index < PILLARS.length; index++) {
      const name = PILLARS[index];
      const count = name === "Unassigned" ? "1" : "0";
      const share = name === "Unassigned" ? "100%" : "0%";
      await expect(pillars.nth(index).locator("td")).toHaveText([name, count, share]);
    }

    await expect(report.locator("button[name='checkpoint']")).toHaveCount(0);
    await expect(report.locator("button[name='snapshot']")).toBeVisible();
  });

  test("a feature log opens from the material changes", async ({ page }) => {
    await seedChange(page);
    await bootBOSS(page);
    await openApplication(page, BUNDLE);
    await clickMenuItem(page, "go-menu", "Capacity report");
    const report = windowByTitle(page, "Capacity report");
    const door = report.locator("table[name='changes'] tr", { hasText: "FR-9001" });
    await door.getByRole("button", { name: "Log" }).click();
    const log = windowByTitle(page, "Log");
    await expect(log.locator("table[name='logs']")).toContainText("Reprioritized behind FR-9002: Paint the wall.");
    await expect(log.locator("table[name='logs']")).toContainText("Waiting on the vendor beta.");
    await expect(log.locator("table[name='logs']")).toContainText("TBD");
    await expect(log.locator("table[name='logs']")).toContainText("—");
    await log.getByRole("button", { name: "Close" }).click();
    await expect(log).toBeHidden();
  });

  test("an employee sees the log without Save Snapshot", async ({ page }) => {
    await seedChange(page);
    await ensureAccount(page, EMPLOYEE);
    const users = await (await page.request.get("/account/users")).json();
    const user = users.users.find((item) => item.name === EMPLOYEE.email);
    expect(user, "the employee account was not created").toBeTruthy();
    await grantEmployee(page, user.id);
    await signInAs(page, EMPLOYEE);
    await bootBOSS(page);
    await openApplication(page, BUNDLE);
    const report = windowByTitle(page, "Capacity report");
    await expect(report.locator("button[name='snapshot']")).toBeHidden();
    await report.locator("table[name='changes'] tr", { hasText: "FR-9001" })
      .getByRole("button", { name: "Log" }).click();
    await expect(windowByTitle(page, "Log")).toContainText("Reprioritized behind FR-9002: Paint the wall.");
  });
});
