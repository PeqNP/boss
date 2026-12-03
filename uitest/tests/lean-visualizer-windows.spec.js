// Copyright ⓒ 2026 Bithead LLC. All rights reserved.

/**
 * The windows the board opens.
 *
 * Releases and Released work take their lists from the board. Tasks shows
 * the week the board asked for. Finished work offers a year of 2026 or
 * later. Sync Task Metrics lists the years from 2025 and posts one sync
 * for each Sunday of the chosen year. That request is answered here.
 * A note and a virtual feature are written through the board and
 * are still there after it is opened again.
 *
 * Released work waits until a release is chosen. Choosing one shows the
 * indeterminate progress modal until the list arrives. The empty stand-in
 * answers that call, not Jira. The private suite proves which epic is a
 * row. The live board is put back when the test ends.
 */

import { test, expect } from "@playwright/test";
import { signInAsAdmin, bootBOSS, openApplication, windowByTitle,
         clickMenuItem, closeAll, selectPopupOption } from "../lib/boss.js";

const BUNDLE = "io.bithead.lean-visualizer";
const API = `/api/${BUNDLE}`;

/**
 * A local calendar day, as `YYYY-MM-DD`. Noon avoids a midnight crossing.
 *
 * @param {number} offset
 * @returns {string}
 */
function isoDaysFromToday(offset) {
  const value = new Date();
  value.setHours(12, 0, 0, 0);
  value.setDate(value.getDate() + offset);
  const month = String(value.getMonth() + 1).padStart(2, "0");
  const day = String(value.getDate()).padStart(2, "0");
  return `${value.getFullYear()}-${month}-${day}`;
}

const FIXTURE = {
  operators: [{ id: "op-ada", name: "Ada Lane", trackId: null }],
  tracks: [],
  backlog: [],
  releases: [
    { id: "rel-old", version: "9.9.0", date: isoDaysFromToday(-14) },
    { id: "rel-today", version: "9.9.2", date: isoDaysFromToday(0) },
    { id: "rel-soon", version: "9.9.1", date: isoDaysFromToday(14) }
  ],
  weeklyNotes: {}
};

/** The board as it was before this file replaced it. */
let original = null;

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

/** @param {import('@playwright/test').Page} page */
async function openBoard(page) {
  await bootBOSS(page);
  await openApplication(page, BUNDLE);
  const board = windowByTitle(page, "Board");
  await expect(board.locator("[data-role='operator-name']")).toHaveText("Ada Lane");
  return board;
}

test.describe("windows the board opens @window", () => {
  test.beforeEach(async ({ page }) => {
    await signInAsAdmin(page);
    const standIn = await page.request.put(`/api/debug/uitests/jira/${BUNDLE}`, {
      data: { fixture: "finished-work-empty" }
    });
    expect(standIn.ok(), await standIn.text()).toBe(true);
    const model = await readModel(page);
    original = model.state;
    await writeModel(page, model.revision, FIXTURE);
  });

  test.afterEach(async ({ page }) => {
    await page.request.delete(`/api/debug/uitests/jira/${BUNDLE}`);
    await closeAll(page, [BUNDLE]);
    if (original === null) {
      return;
    }
    const current = await readModel(page);
    await writeModel(page, current.revision, original);
    original = null;
  });

  test("releases, released work, tasks, finished work, a note, and a virtual feature", async ({ page }) => {
    test.setTimeout(120_000);
    const board = await openBoard(page);

    await clickMenuItem(page, "file-menu", "Releases");
    const releases = windowByTitle(page, "Manage Releases");
    const versions = releases.locator("input[data-role='version']");
    await expect(versions).toHaveCount(2);
    await expect(versions.nth(0)).toHaveValue("9.9.2");
    await expect(versions.nth(1)).toHaveValue("9.9.1");
    await releases.getByRole("button", { name: "Close" }).click();
    await expect(releases).toBeHidden();

    await clickMenuItem(page, "file-menu", "Released work");
    const released = windowByTitle(page, "Released Work");
    await expect(released.locator("span[name='completed-count']")).toHaveText("");
    await expect(released.locator("table[name='released'] tbody")).toHaveText("");
    await expect(released.locator("table[name='released'] th.operator")).toHaveText("Operator");
    await expect(released.locator("select[name='release'] option")).toHaveText([
      "Release",
      "Release",
      `9.9.2  ${isoDaysFromToday(0)}`,
      `9.9.0  ${isoDaysFromToday(-14)}`
    ]);
    let releaseFetch;
    const held = new Promise((resolve) => {
      releaseFetch = resolve;
    });
    await page.route("**/released-work**", async (route) => {
      await held;
      await route.continue();
    });
    try {
      await selectPopupOption(released, "release", "9.9.2");
      const progress = windowByTitle(page, "Loading released work...");
      await expect(progress.locator(".ui-progress-bar.indeterminate")).toBeVisible();
      releaseFetch();
      await expect(released.locator("table[name='released']")).toContainText("No released work for this release.");
      await expect(released.locator("span[name='completed-count']")).toHaveText("0");
      await expect(progress).toBeHidden();
    }
    finally {
      releaseFetch();
      await page.unroute("**/released-work**");
    }
    await selectPopupOption(released, "release", "Release");
    await expect(released.locator("span[name='completed-count']")).toHaveText("");
    await expect(released.locator("table[name='released'] tbody")).toHaveText("");
    await released.getByRole("button", { name: "Close" }).click();
    await expect(released).toBeHidden();

    const label = (await board.locator("span[name='week-label']").textContent() || "").trim();
    const shown = label.match(/^Week \d+: (\d{2})\/(\d{2})\/(\d{4})$/);
    expect(shown, label).not.toBeNull();
    const sunday = `${shown[3]}-${shown[1]}-${shown[2]}`;
    await page.route("**/metrics-tasks**", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          weekStart: sunday,
          weekEnd: sunday,
          jiraRootUrl: "",
          operators: [{
            operatorName: "Ada",
            tasks: [{
              issueKey: "SO-1",
              description: "A bug",
              planned: false,
              boardName: "Bugs"
            }]
          }]
        })
      });
    });
    try {
      await selectPopupOption(board, "actions", "View Tasks");
      const tasks = windowByTitle(page, "Tasks Included In Units / Week");
      await expect(tasks.locator("span[name='week']")).toContainText(sunday);
      await expect(tasks.locator("table[name='tasks']")).toContainText("Bugs");
      await tasks.getByRole("button", { name: "Close" }).click();
    }
    finally {
      await page.unroute("**/metrics-tasks**");
    }

    await clickMenuItem(page, "file-menu", "Finished work");
    const finished = windowByTitle(page, "Finished Work");
    await expect.poll(async () => Number(await finished.locator("select[name='year']").inputValue()))
      .toBeGreaterThanOrEqual(2026);
    await expect(finished.locator("table[name='finished']")).toContainText("No finished work for this year.");
    await finished.getByRole("button", { name: "Close" }).click();

    await board.getByRole("button", { name: "Add Notes" }).click();
    const notes = windowByTitle(page, "Notes");
    await notes.locator("textarea[name='note']").fill("Hold the portal review.");
    await notes.getByRole("button", { name: "Save" }).click();
    await expect(notes.locator(".ui-window-message")).toContainText("Saved");
    await notes.getByRole("button", { name: "Close" }).click();
    await expect(notes).toBeHidden();
    await expect.poll(async () => {
      const model = await readModel(page);
      return Object.values(model.state.weeklyNotes || {}).join("\n");
    }).toContain("Hold the portal review.");

    await closeAll(page, [BUNDLE]);
    const again = await openBoard(page);
    await again.getByRole("button", { name: "Add Notes" }).click();
    await expect(windowByTitle(page, "Notes").locator("textarea[name='note']"))
      .toHaveValue("Hold the portal review.");
    await windowByTitle(page, "Notes").getByRole("button", { name: "Close" }).click();

    await again.getByRole("button", { name: "Add virtual work unit" }).click();
    const virtual = windowByTitle(page, "Virtual work unit");
    await virtual.locator("input[name='name']").fill("Nightly queue");
    await virtual.locator("textarea[name='jql']").fill("project = SUP");
    await virtual.getByRole("button", { name: "Save" }).click();
    await expect(virtual).toBeHidden();
    await expect(again.locator("table[name='backlog']")).toContainText("Nightly queue");

    await closeAll(page, [BUNDLE]);
    const restored = await openBoard(page);
    await expect(restored.locator("table[name='backlog']")).toContainText("Nightly queue");
  });

  test("sync task metrics for a year", async ({ page }) => {
    const board = await openBoard(page);
    await clickMenuItem(page, "file-menu", "Sync Task Metrics");
    const modal = windowByTitle(page, "Sync Task Metrics");
    const now = new Date().getFullYear();
    const years = ["Year"];
    for (let value = now; value >= 2025; value -= 1) {
      years.push(String(value));
    }
    await expect(modal.locator("select[name='year'] option")).toHaveText(years);
    await expect(modal.locator("select[name='year']")).toHaveValue(String(now));

    const starts = [];
    await page.route("**/sync-task-metrics**", async (route) => {
      const url = new URL(route.request().url());
      starts.push(url.searchParams.get("week_start"));
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: "{}"
      });
    });
    try {
      await selectPopupOption(modal, "year", "2025");
      await modal.getByRole("button", { name: "Sync" }).click();
      await expect(modal.locator("span[name='status']")).toHaveText("Synced 2025.");
      expect(starts[0]).toBe("2025-01-05");
      expect(starts[starts.length - 1]).toBe("2025-12-28");
      expect(starts).toHaveLength(52);
      for (let index = 1; index < starts.length; index += 1) {
        expect(starts[index]).toBe(sevenDaysAfter(starts[index - 1]));
      }
      await expect(modal.locator(".ui-progress-bar .title")).toHaveText("Week 52: 12/28/2025");
    }
    finally {
      await page.unroute("**/sync-task-metrics**");
    }
    await modal.getByRole("button", { name: "Close" }).click();
    await expect(modal).toBeHidden();
    await expect(board).toBeVisible();
  });
});

/**
 * Returns the Sunday seven days after an ISO date.
 *
 * @param {string} iso
 * @returns {string}
 */
function sevenDaysAfter(iso) {
  const [year, month, day] = iso.split("-").map(Number);
  const value = new Date(year, month - 1, day);
  value.setDate(value.getDate() + 7);
  const nextMonth = String(value.getMonth() + 1).padStart(2, "0");
  const nextDay = String(value.getDate()).padStart(2, "0");
  return `${value.getFullYear()}-${nextMonth}-${nextDay}`;
}
