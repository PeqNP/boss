// Copyright ⓒ 2026 Bithead LLC. All rights reserved.

/**
 * A short name the document refuses before it asks the service.
 *
 * The message is the same one the service would return. The proof that the
 * screen stopped it is that no create was posted, and the list stays empty.
 */

import { test, expect } from "@playwright/test";
import { signInAsAdmin, action, docAction, named, settled,
         windowByTitle } from "../lib/boss.js";
import { finishWebsites, isolateWebsites, openWebsites,
         watchPageErrors } from "../lib/websites.js";

test.describe("a refused short name", () => {
  test.afterEach(async ({ page }) => {
    await finishWebsites(page);
  });

  test("a capital letter is refused on the document", async ({ page }) => {
    const errors = watchPageErrors(page);
    let posted = false;
    page.on("request", (request) => {
      if (request.method() === "POST"
          && request.url().includes("/api/io.bithead.websites/")) {
        posted = true;
      }
    });

    await signInAsAdmin(page);
    await isolateWebsites(page);
    const list = await openWebsites(page);
    await action(list, "add").click();
    const doc = windowByTitle(page, "Website");
    await expect(doc).toBeVisible();
    await settled(doc);
    await named(doc, "input", "name").fill("Notes");
    await named(doc, "input", "short-name").fill("Notes");
    await docAction(doc, "save").click();

    await expect(doc.locator(".ui-window-message span")).toHaveText(
      "Use lowercase letters and single hyphens, up to 40 characters."
    );
    expect(posted, "the document posted a short name it refuses").toBe(false);
    await expect(named(doc, "input", "short-name")).toBeVisible();
    await expect(list.locator(".ui-list-box .option")).toHaveCount(0);
    expect(errors, errors.join("\n")).toEqual([]);
  });
});
