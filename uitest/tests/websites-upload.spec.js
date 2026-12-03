// Copyright ⓒ 2026 Bithead LLC. All rights reserved.

/**
 * Publishing a zip from the document.
 *
 * The site already exists. Choosing a zip and uploading it posts that file,
 * and the document shows the published time the route returned. The public
 * page is the rewritten site.
 */

import { test, expect } from "@playwright/test";
import { signInAsAdmin, action, named } from "../lib/boss.js";
import { adminRow, claimDirectory, createWebsite, finishWebsites,
         isolateWebsites, openListedWebsite, openWebsites, siteZip,
         watchPageErrors } from "../lib/websites.js";

const SHORT = "spec-garden";
const MARKER = "websites-marker-garden";

test.describe("upload a website", () => {
  test.afterEach(async ({ page }) => {
    await finishWebsites(page);
  });

  test("uploading a zip publishes the site", async ({ page }) => {
    claimDirectory(SHORT);
    const errors = watchPageErrors(page);
    await signInAsAdmin(page);
    await isolateWebsites(page);
    const site = await createWebsite(page, "Garden", SHORT);

    const list = await openWebsites(page);
    const email = await page.evaluate(() => os.user.email);
    const doc = await openListedWebsite(
      page, list, adminRow("Garden", SHORT, false, email), "Garden"
    );
    await expect(named(doc, "input", "name")).toHaveValue("Garden");
    await expect(named(doc, "span", "published")).toHaveText("Not published");

    await named(doc, "input", "zip").setInputFiles({
      name: "site.zip",
      mimeType: "application/zip",
      buffer: siteZip(MARKER)
    });
    await action(doc, "upload").click();

    await expect(named(doc, "span", "published")).not.toHaveText("Not published");
    const record = await page.request.get(
      `/api/io.bithead.websites/user/1/website/${site.id}`
    );
    const body = await record.text();
    expect(record.ok(), body).toBe(true);
    const website = JSON.parse(body);
    await expect(named(doc, "span", "published")).toHaveText(website.publishedAt);
    await expect(list.locator(".ui-list-box .option", {
      hasText: adminRow("Garden", SHORT, true, email)
    })).toHaveCount(1);

    const html = await (await page.request.get(`/s/${SHORT}/`)).text();
    expect(html).toContain(MARKER);
    expect(html).toContain(`/s/${SHORT}/site.css`);
    expect(html).toContain(`/s/${SHORT}/pic.png`);
    const css = await (await page.request.get(`/s/${SHORT}/site.css`)).text();
    expect(css).toContain(`/s/${SHORT}/bg.png`);
    expect(errors, errors.join("\n")).toEqual([]);
  });
});
