// Copyright ⓒ 2026 Bithead LLC. All rights reserved.

/**
 * The site list for a signed-in account that owns nothing.
 *
 * Opening Websites loads that account's sites. With none stored, the list
 * is empty and Open stays disabled.
 */

import { test, expect } from "@playwright/test";
import { signInAsAdmin, named } from "../lib/boss.js";
import { finishWebsites, isolateWebsites, openWebsites,
         watchPageErrors } from "../lib/websites.js";

test.describe("websites list", () => {
  test.afterEach(async ({ page }) => {
    await finishWebsites(page);
  });

  test("a signed-in account with no sites sees an empty list", async ({ page }) => {
    const errors = watchPageErrors(page);
    await signInAsAdmin(page);
    await isolateWebsites(page);

    const list = await openWebsites(page);
    await expect(list.locator(".ui-list-box .option")).toHaveCount(0);
    await expect(named(list, "button", "open")).toBeDisabled();
    await expect(page.locator(".ui-modal")).toHaveCount(0);

    const sites = await page.request.get(
      "/api/io.bithead.websites/user/1/website"
    );
    const body = await sites.text();
    expect(sites.ok(), body).toBe(true);
    expect(JSON.parse(body)).toEqual([]);
    expect(errors, errors.join("\n")).toEqual([]);
  });
});
