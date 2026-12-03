// Copyright ⓒ 2026 Bithead LLC. All rights reserved.

/**
 * Deleting a published site from its document.
 *
 * Delete asks first. Confirming removes the row from the list and the
 * directory under public/s. The public URL no longer serves the page.
 */

import { test, expect } from "@playwright/test";
import { signInAsAdmin, docAction, windowByTitle } from "../lib/boss.js";
import { adminRow, claimDirectory, createWebsite, finishWebsites,
         isolateWebsites, openListedWebsite, openWebsites, siteExists, siteZip,
         uploadWebsite, watchPageErrors } from "../lib/websites.js";

const SHORT = "spec-meadow";
const MARKER = "websites-marker-meadow";

test.describe("delete a website", () => {
  test.afterEach(async ({ page }) => {
    await finishWebsites(page);
  });

  test("confirming delete removes the site and its files", async ({ page }) => {
    claimDirectory(SHORT);
    const errors = watchPageErrors(page);
    await signInAsAdmin(page);
    await isolateWebsites(page);
    const site = await createWebsite(page, "Meadow", SHORT);
    await uploadWebsite(page, site.id, siteZip(MARKER));
    expect(siteExists(SHORT), "the zip never reached public/s").toBe(true);

    const list = await openWebsites(page);
    const email = await page.evaluate(() => os.user.email);
    const doc = await openListedWebsite(
      page, list, adminRow("Meadow", SHORT, true, email), "Meadow"
    );
    await expect(docAction(doc, "delete")).toBeVisible();
    await docAction(doc, "delete").click();

    const modal = page.locator(".ui-modal", {
      hasText: "Permanently delete this website and its files?"
    });
    await expect(modal).toBeVisible();
    await modal.locator("button.primary").click();

    await expect(windowByTitle(page, "Meadow")).toHaveCount(0);
    await expect(list.locator(".ui-list-box .option")).toHaveCount(0);
    await expect.poll(() => siteExists(SHORT)).toBe(false);
    const gone = await (await page.request.get(`/s/${SHORT}/?gone=1`)).text();
    expect(gone).not.toContain(MARKER);
    expect(errors, errors.join("\n")).toEqual([]);
  });
});