// Copyright ⓒ 2026 Bithead LLC. All rights reserved.

/**
 * Renaming a site from its document.
 *
 * Save puts the new display name. The title and the list show it, and the
 * short name stays the one the site was created with.
 */

import { test, expect } from "@playwright/test";
import { signInAsAdmin, docAction, named, windowByTitle } from "../lib/boss.js";
import { adminRow, createWebsite, finishWebsites, isolateWebsites,
         openListedWebsite, openWebsites, watchPageErrors } from "../lib/websites.js";

const SHORT = "spec-ledger";

test.describe("rename a website", () => {
  test.afterEach(async ({ page }) => {
    await finishWebsites(page);
  });

  test("saving a new display name keeps the short name", async ({ page }) => {
    const errors = watchPageErrors(page);
    await signInAsAdmin(page);
    await isolateWebsites(page);
    const site = await createWebsite(page, "Ledger", SHORT);

    const list = await openWebsites(page);
    const email = await page.evaluate(() => os.user.email);
    const doc = await openListedWebsite(
      page, list, adminRow("Ledger", SHORT, false, email), "Ledger"
    );
    await expect(named(doc, "input", "name")).toHaveValue("Ledger");
    await named(doc, "input", "name").fill("Ledger Two");
    await docAction(doc, "save").click();

    const renamed = windowByTitle(page, "Ledger Two");
    await expect(renamed).toBeVisible();
    await expect(named(renamed, "input", "name")).toHaveValue("Ledger Two");
    await expect(named(renamed, "span", "short-name-text")).toHaveText(SHORT);
    await expect(windowByTitle(page, "Ledger")).toHaveCount(0);
    await expect(list.locator(".ui-list-box .option", {
      hasText: adminRow("Ledger Two", SHORT, false, email)
    })).toHaveCount(1);

    const record = await page.request.get(
      `/api/io.bithead.websites/user/1/website/${site.id}`
    );
    const body = await record.text();
    expect(record.ok(), body).toBe(true);
    const website = JSON.parse(body);
    expect(website.name).toBe("Ledger Two");
    expect(website.shortName).toBe(SHORT);
    expect(errors, errors.join("\n")).toEqual([]);
  });
});
