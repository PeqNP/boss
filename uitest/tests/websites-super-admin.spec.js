// Copyright ⓒ 2026 Bithead LLC. All rights reserved.

/**
 * A super admin managing a site created by another account.
 *
 * The list names that account. Rename, upload, visit, and delete go
 * through that account's routes. The super admin's own list stays empty.
 */

import { test, expect } from "@playwright/test";
import { account, action, docAction, ensureAccount, named, signInAs,
         signInAsAdmin, windowByTitle } from "../lib/boss.js";
import { adminRow, claimDirectory, createWebsiteFor, finishWebsites,
         isolateWebsites, openListedWebsite, openWebsites, siteExists,
         siteZip, watchPageErrors } from "../lib/websites.js";

const OWNER = account("websites-owner");
const SHORT = "spec-keeper";
const MARKER = "websites-marker-keeper";

test.describe("a super admin manages every website", () => {
  test.afterEach(async ({ page }) => {
    await finishWebsites(page);
  });

  test("renames, publishes, visits, and deletes another account's site", async ({ page }) => {
    claimDirectory(SHORT);
    const errors = watchPageErrors(page);
    await signInAsAdmin(page);
    await isolateWebsites(page);
    await ensureAccount(page, OWNER);
    await signInAs(page, OWNER);
    const me = await page.request.get("/account/user");
    const meBody = await me.text();
    expect(me.ok(), meBody).toBe(true);
    const userId = JSON.parse(meBody).user.id;
    const site = await createWebsiteFor(page, userId, "Keeper", SHORT);
    await signInAsAdmin(page);

    const list = await openWebsites(page);
    await expect(list.locator(".ui-list-box .option", {
      hasText: adminRow("Keeper", SHORT, false, OWNER.email)
    })).toHaveCount(1);
    const own = await page.request.get(
      "/api/io.bithead.websites/user/1/website"
    );
    const ownBody = await own.text();
    expect(own.ok(), ownBody).toBe(true);
    expect(JSON.parse(ownBody)).toEqual([]);

    const doc = await openListedWebsite(
      page, list, adminRow("Keeper", SHORT, false, OWNER.email), "Keeper"
    );
    await named(doc, "input", "name").fill("Keeper Two");
    const rename = page.waitForRequest((request) =>
      request.method() === "PUT"
      && request.url().includes(`/user/${userId}/website/${site.id}`)
    );
    await docAction(doc, "save").click();
    await rename;

    const renamed = windowByTitle(page, "Keeper Two");
    await expect(renamed).toBeVisible();
    await expect(list.locator(".ui-list-box .option", {
      hasText: adminRow("Keeper Two", SHORT, false, OWNER.email)
    })).toHaveCount(1);

    await named(renamed, "input", "zip").setInputFiles({
      name: "site.zip",
      mimeType: "application/zip",
      buffer: siteZip(MARKER)
    });
    const upload = page.waitForRequest((request) =>
      request.method() === "POST"
      && request.url().includes(`/user/${userId}/website/${site.id}/upload`)
    );
    await action(renamed, "upload").click();
    await upload;
    await expect(named(renamed, "span", "published")).not.toHaveText(
      "Not published"
    );
    await expect(list.locator(".ui-list-box .option", {
      hasText: adminRow("Keeper Two", SHORT, true, OWNER.email)
    })).toHaveCount(1);

    const origin = await page.evaluate(() => location.origin);
    const popupPromise = page.waitForEvent("popup");
    await action(renamed, "visit").click();
    const popup = await popupPromise;
    await expect(popup).toHaveURL(`${origin}/s/${SHORT}/`);
    await popup.close();
    const html = await (await page.request.get(`/s/${SHORT}/`)).text();
    expect(html).toContain(MARKER);

    const removed = page.waitForRequest((request) =>
      request.method() === "DELETE"
      && request.url().includes(`/user/${userId}/website/${site.id}`)
    );
    await docAction(renamed, "delete").click();
    const modal = page.locator(".ui-modal", {
      hasText: "Permanently delete this website and its files?"
    });
    await expect(modal).toBeVisible();
    await modal.locator("button.primary").click();
    await removed;

    await expect(windowByTitle(page, "Keeper Two")).toHaveCount(0);
    await expect(list.locator(".ui-list-box .option")).toHaveCount(0);
    await expect.poll(() => siteExists(SHORT)).toBe(false);
    expect(errors, errors.join("\n")).toEqual([]);
  });
});
