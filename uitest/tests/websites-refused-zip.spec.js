// Copyright ⓒ 2026 Bithead LLC. All rights reserved.

/**
 * A zip the service refuses, uploaded from a site that is already published.
 *
 * The document shows the route's message. The published time and the files
 * already at the public URL stay.
 */

import { test, expect } from "@playwright/test";
import { signInAsAdmin, action, named } from "../lib/boss.js";
import { adminRow, claimDirectory, createWebsite, finishWebsites,
         isolateWebsites, openListedWebsite, openWebsites, siteZip,
         uploadWebsite, watchPageErrors, zipWithoutIndex } from "../lib/websites.js";

const SHORT = "spec-harbor";
const MARKER = "websites-marker-harbor";

test.describe("a refused zip", () => {
  test.afterEach(async ({ page }) => {
    await finishWebsites(page);
  });

  test("a zip with no index leaves the published site", async ({ page }) => {
    claimDirectory(SHORT);
    const errors = watchPageErrors(page);
    await signInAsAdmin(page);
    await isolateWebsites(page);
    const site = await createWebsite(page, "Harbor", SHORT);
    await uploadWebsite(page, site.id, siteZip(MARKER));

    const list = await openWebsites(page);
    const email = await page.evaluate(() => os.user.email);
    const doc = await openListedWebsite(
      page, list, adminRow("Harbor", SHORT, true, email), "Harbor"
    );
    await expect(named(doc, "span", "published")).not.toHaveText("Not published");
    const published = await named(doc, "span", "published").innerText();
    const before = await (await page.request.get(`/s/${SHORT}/`)).text();
    expect(before).toContain(MARKER);

    await named(doc, "input", "zip").setInputFiles({
      name: "missing.zip",
      mimeType: "application/zip",
      buffer: zipWithoutIndex()
    });
    await action(doc, "upload").click();

    await expect(doc.locator(".ui-window-message span")).toHaveText(
      "The site needs an index.html."
    );
    await expect(named(doc, "span", "published")).toHaveText(published);
    const after = await (await page.request.get(`/s/${SHORT}/?kept=1`)).text();
    expect(after).toBe(before);
    await expect(list.locator(".ui-list-box .option", {
      hasText: adminRow("Harbor", SHORT, true, email)
    })).toHaveCount(1);
    expect(errors, errors.join("\n")).toEqual([]);
  });
});
