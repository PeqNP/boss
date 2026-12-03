// Copyright ⓒ 2026 Bithead LLC. All rights reserved.

/**
 * Creating a site from the list.
 *
 * Add opens a document. Save posts the name and the short name, then the
 * document shows the stored site and the list gains a row.
 */

import { test, expect } from "@playwright/test";
import { signInAsAdmin, action, docAction, named, settled,
         windowByTitle } from "../lib/boss.js";
import { adminRow, finishWebsites, isolateWebsites, openWebsites,
         watchPageErrors } from "../lib/websites.js";

const SHORT = "spec-notes";

test.describe("create a website", () => {
  test.afterEach(async ({ page }) => {
    await finishWebsites(page);
  });

  test("saving a name and a short name adds the site", async ({ page }) => {
    const errors = watchPageErrors(page);
    await signInAsAdmin(page);
    await isolateWebsites(page);
    const list = await openWebsites(page);

    await action(list, "add").click();
    const draft = windowByTitle(page, "Website");
    await expect(draft).toBeVisible();
    await settled(draft);
    await expect(docAction(draft, "delete")).toBeHidden();
    await expect(action(draft, "upload")).toBeHidden();
    await expect(action(draft, "visit")).toBeHidden();
    await expect(named(draft, "fieldset", "address")).toBeHidden();

    await named(draft, "input", "name").fill("Notes");
    await named(draft, "input", "short-name").fill(SHORT);
    await docAction(draft, "save").click();

    const doc = windowByTitle(page, "Notes");
    await expect(doc).toBeVisible();
    await expect(named(doc, "span", "short-name-text")).toHaveText(SHORT);
    await expect(named(doc, "input", "short-name")).toBeHidden();
    await expect(named(doc, "span", "published")).toHaveText("Not published");
    const origin = await page.evaluate(() => location.origin);
    await expect(named(doc, "span", "public-url")).toHaveText(
      `${origin}/s/${SHORT}/`
    );
    const popupPromise = page.waitForEvent("popup");
    await action(doc, "visit").click();
    const popup = await popupPromise;
    await expect(popup).toHaveURL(`${origin}/s/${SHORT}/`);
    await popup.close();
    await expect(docAction(doc, "delete")).toBeVisible();
    await expect(named(doc, "fieldset", "files").locator("button[name='upload-btn']"))
      .toBeVisible();
    await expect(doc.locator(".controls button[name='upload-btn']")).toHaveCount(0);
    const email = await page.evaluate(() => os.user.email);
    await expect(list.locator(".ui-list-box .option", {
      hasText: adminRow("Notes", SHORT, false, email)
    })).toHaveCount(1);

    expect(errors, errors.join("\n")).toEqual([]);
  });
});
