// Copyright ⓒ 2026 Bithead LLC. All rights reserved.

/**
 * Setup for the Websites specs.
 *
 * The database is snapshotted, emptied, and put back, so a run starts from
 * nothing and leaves the account's sites as they were. Published files are
 * not in that database. A spec that writes under public/s claims the
 * directory and this module removes it.
 */

import { crc32 } from "node:zlib";
import fs from "node:fs";
import path from "node:path";
import { expect } from "@playwright/test";
import { bootBOSS, closeAll, named, openApplication, settled,
         windowByTitle } from "./boss.js";

export const BUNDLE = "io.bithead.websites";

const API = "/api/io.bithead.websites";
const DEBUG = "/api/debug/uitests";
const HOLD = "websites-uitest-hold";
const ROOT = repoRoot();

/**
 * The checkout that holds public/s. Playwright loads this file in a context
 * where import.meta is not a module, so the path is walked from the cwd.
 *
 * @returns {string}
 */
function repoRoot() {
  let dir = process.cwd();
  for (let i = 0; i < 4; i++) {
    if (fs.existsSync(path.join(dir, "public", "s", "index.html"))) {
      return dir;
    }
    dir = path.dirname(dir);
  }
  throw new Error(
    "public/s/index.html was not found from " + process.cwd()
  );
}

const claimed = new Set();

/**
 * @param {import('@playwright/test').APIResponse} response
 * @param {string} what
 */
async function expectOk(response, what) {
  if (!response.ok()) {
    throw new Error(`${what}: ${response.status()} ${await response.text()}`);
  }
}

/**
 * Empty this app's database, after keeping a copy to put back.
 *
 * The reset is limited to this bundle. Without that, every app's database
 * would go with it.
 *
 * @param {import('@playwright/test').Page} page
 */
export async function isolateWebsites(page) {
  const save = await page.request.put(
    `${DEBUG}/snapshot/${HOLD}?bundle=${BUNDLE}`
  );
  await expectOk(save, "snapshot websites");
  const reset = await page.request.get(`${DEBUG}/reset?bundle=${BUNDLE}`);
  await expectOk(reset, "reset websites");
}

/**
 * Put back the database from before the test.
 *
 * A snapshot that was never written — the database file was absent — is
 * left alone. The reset has already created an empty one.
 *
 * @param {import('@playwright/test').Page} page
 */
export async function restoreWebsites(page) {
  const load = await page.request.get(
    `${DEBUG}/snapshot/${HOLD}?bundle=${BUNDLE}`
  );
  if (load.status() === 404) {
    return;
  }
  await expectOk(load, "restore websites");
}

/**
 * @param {string} shortName
 * @returns {string}
 */
export function siteDirectory(shortName) {
  return path.join(ROOT, "public", "s", shortName);
}

/**
 * Reserve a published directory the spec is about to create.
 *
 * Refuses when the directory is already there, so a spec cannot replace
 * a site it did not create.
 *
 * @param {string} shortName
 */
export function claimDirectory(shortName) {
  const dir = siteDirectory(shortName);
  if (fs.existsSync(dir)) {
    throw new Error(`${dir} already exists; the spec will not replace it`);
  }
  claimed.add(shortName);
}

/**
 * Remove the directories claimed during this test.
 */
export function releaseDirectories() {
  for (const shortName of claimed) {
    fs.rmSync(siteDirectory(shortName), { recursive: true, force: true });
  }
  claimed.clear();
}

/**
 * @param {string} shortName
 * @returns {boolean}
 */
export function siteExists(shortName) {
  return fs.existsSync(siteDirectory(shortName));
}

/**
 * Close the app, remove directories this test claimed, and put the
 * database back. The database is restored even when closing fails.
 *
 * @param {import('@playwright/test').Page} page
 */
export async function finishWebsites(page) {
  try {
    await closeAll(page, [BUNDLE]);
    releaseDirectories();
  }
  finally {
    await restoreWebsites(page);
  }
}

/**
 * @param {import('@playwright/test').Page} page
 * @returns {string[]}
 */
export function watchPageErrors(page) {
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  return errors;
}

/**
 * @param {import('@playwright/test').Page} page
 * @param {string} name
 * @param {string} shortName
 */
export async function createWebsite(page, name, shortName) {
  return createWebsiteFor(page, 1, name, shortName);
}

/**
 * The list text a super admin sees for a site.
 *
 * @param {string} name
 * @param {string} shortName
 * @param {boolean} published
 * @param {string} email - The account that created the site
 * @returns {string}
 */
export function adminRow(name, shortName, published, email) {
  const state = published ? "published" : "not published";
  return `${name} (${shortName}) — ${state} — ${email}`;
}

/**
 * @param {import('@playwright/test').Page} page
 * @param {number} userId
 * @param {string} name
 * @param {string} shortName
 */
export async function createWebsiteFor(page, userId, name, shortName) {
  const response = await page.request.post(`${API}/user/${userId}/website`, {
    data: { name, shortName }
  });
  const body = await response.text();
  if (!response.ok()) {
    throw new Error(`create ${shortName}: ${response.status()} ${body}`);
  }
  return JSON.parse(body);
}

/**
 * @param {import('@playwright/test').Page} page
 * @param {number} id
 * @param {Buffer} buffer
 */
export async function uploadWebsite(page, id, buffer) {
  const response = await page.request.post(
    `${API}/user/1/website/${id}/upload`,
    {
      multipart: {
        file: {
          name: "site.zip",
          mimeType: "application/zip",
          buffer
        }
      }
    }
  );
  const body = await response.text();
  if (!response.ok()) {
    throw new Error(`upload ${id}: ${response.status()} ${body}`);
  }
  return JSON.parse(body);
}

/**
 * Boot Websites and wait until the list has loaded.
 *
 * @param {import('@playwright/test').Page} page
 */
export async function openWebsites(page) {
  await bootBOSS(page);
  await openApplication(page, BUNDLE);
  const list = windowByTitle(page, "Websites");
  await expect(list).toBeVisible();
  await settled(list);
  return list;
}

/**
 * Open a site from the list.
 *
 * The list sets the delegate when it opens the document. A document opened
 * on its own does not, and a later save leaves the row as it was.
 *
 * @param {import('@playwright/test').Page} page
 * @param {import('@playwright/test').Locator} list
 * @param {string} label - Text the row shows
 * @param {string} title - Display name the document should show
 */
export async function openListedWebsite(page, list, label, title) {
  const row = list.locator(".ui-list-box .option", { hasText: label });
  await row.click();
  const open = named(list, "button", "open");
  await expect(open).toBeEnabled();
  await open.click();
  const doc = windowByTitle(page, title);
  await expect(doc).toBeVisible();
  await settled(doc);
  return doc;
}

/**
 * A site zip whose root-relative URLs are quoted, so publishing rewrites them.
 *
 * @param {string} marker - Text the published page must contain
 * @returns {Buffer}
 */
export function siteZip(marker) {
  const html = [
    "<!DOCTYPE html>",
    "<html>",
    "<head>",
    "<link rel=\"stylesheet\" href=\"/site.css\">",
    "</head>",
    "<body>",
    "<img src=\"/pic.png\" alt=\"pic\">",
    `<p>${marker}</p>`,
    "</body>",
    "</html>",
    ""
  ].join("\n");
  const css = "body { background-image: url(\"/bg.png\"); }\n";
  return zipStored([
    { name: "index.html", data: html },
    { name: "site.css", data: css },
    { name: "pic.png", data: "png" },
    { name: "bg.png", data: "png" }
  ]);
}

/**
 * A zip the route refuses because it has no index.html.
 *
 * @returns {Buffer}
 */
export function zipWithoutIndex() {
  return zipStored([{ name: "readme.txt", data: "hello" }]);
}

/**
 * A stored zip. The service reads these with Python's zipfile.
 *
 * @param {{name: string, data: string}[]} entries
 * @returns {Buffer}
 */
function zipStored(entries) {
  const locals = [];
  const centrals = [];
  let offset = 0;
  for (const entry of entries) {
    const name = Buffer.from(entry.name);
    const data = Buffer.from(entry.data);
    const crc = crc32(data) >>> 0;
    const local = Buffer.alloc(30 + name.length);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(20, 4);
    local.writeUInt16LE(0, 8);
    local.writeUInt32LE(crc, 14);
    local.writeUInt32LE(data.length, 18);
    local.writeUInt32LE(data.length, 22);
    local.writeUInt16LE(name.length, 26);
    name.copy(local, 30);
    locals.push(local, data);

    const central = Buffer.alloc(46 + name.length);
    central.writeUInt32LE(0x02014b50, 0);
    central.writeUInt16LE(20, 4);
    central.writeUInt16LE(20, 6);
    central.writeUInt32LE(crc, 16);
    central.writeUInt32LE(data.length, 20);
    central.writeUInt32LE(data.length, 24);
    central.writeUInt16LE(name.length, 28);
    central.writeUInt32LE(offset, 42);
    name.copy(central, 46);
    centrals.push(central);
    offset += local.length + data.length;
  }
  const directory = Buffer.concat(centrals);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(entries.length, 8);
  end.writeUInt16LE(entries.length, 10);
  end.writeUInt32LE(directory.length, 12);
  end.writeUInt32LE(offset, 16);
  return Buffer.concat([...locals, directory, end]);
}
