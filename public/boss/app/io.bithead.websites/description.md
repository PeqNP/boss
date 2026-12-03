# Websites

A signed-in BOSS account publishes a stand-alone website from a zip, and nginx serves it at `/s/<short-name>/` with no BOSS on the page.

Bundle ID: `io.bithead.websites`.

## Who

| Actor | What they do |
|---|---|
| Super admin | BOSS user id 1. Opens the app without a license row. Sees every website. Each row names the account that created the site, by that account's email. Changes the display name, replaces the files, deletes the site, and opens the public URL of any site. A site this account creates belongs to it. |
| Owner | A BOSS account that holds a license. Creates a site, changes its display name, replaces its files, and deletes it. Sees and changes only the sites that account created. The list does not name the owner. |
| Unlicensed account | A signed-in account with no license. The app does not open. They are told "You do not have a license to use Websites." |
| Visitor | Anyone who opens the public URL. Reads the static files. No account, and the page does not load BOSS. |

A site is not shared and not transferred. The super admin sees every site. Any other account sees the sites it created. Opening the app requires a license. The public URL does not.

## What happens

The owner holds a license, signs in with a BOSS account, and opens Websites. An account with no license is refused before the app opens. The app lists that account's sites by display name and short name, and whether a zip has been published. An account with no sites is shown an empty list and a way to create one.

The super admin opens the same list and sees every site. Each row adds the email of the account that created it. Opening a site uses the same document. Creating a site still stores it under the signed-in account.

Creating a site asks for a display name and a short name. The display name is required, up to 80 characters, and may repeat. The short name is the public address. It is 1 to 40 characters, lowercase `a-z` and hyphen, matching one or more letters separated by single hyphens (`arithmafish`, `my-site`). It is unique on the server. It is chosen at creation and stays fixed. The display name can change later. Changing it leaves the files and the public URL where they are.

The public address is `/s/<short-name>/` on this host, for example `https://bithead.io/s/arithmafish/`. A site's files are `public/s/<short-name>/`, in the tree nginx already serves. `public/s/index.html` is a blank page, and every other path under `public/s/` stays out of git. nginx serves a file there as a static file. `index.html` is the index. There is no directory listing. A path that is not in the published tree is a 404. Nothing in the page is executed on the server, and the response does not send the sandbox policy used for `/media`.

Opening a site shows its display name, its short name, its public URL, and the time of the last accepted upload when there is one. Until the first accepted upload, the record exists and the public URL is a 404. The site window says that nothing has been published.

The owner uploads one zip that is the entire site. The upload is refused when the zip is larger than 8 MB, when the unpacked tree would be larger than 256 MB, or when it would contain more than 10,000 files. Paths that would escape the site directory, absolute paths, and symbolic links are refused. `__MACOSX` and `.DS_Store` are ignored. When the zip contains a single top-level folder and nothing else besides those ignored names, that folder is the site root. Otherwise the root of the zip is the site root. The site root must contain `index.html`. A zip that fails any of these checks is refused.

An accepted zip replaces the published tree. Files that were published before and are absent from the new zip are removed. The previous tree stays in place until the new one is accepted, so a refused zip leaves the public URL as it was.

On the way in, a root-relative URL in HTML or CSS is prefixed with `/s/<short-name>`. Root-relative means the value starts with a single `/`. This covers links, images, style and script addresses, form actions, `srcset` entries, a `style` attribute, CSS `url(...)`, and CSS `@import`. A value that is only `/` becomes `/s/<short-name>/`. A query string or hash stays on the end. A value that already begins with `/s/` stays as written, so a link to another site under `/s/` survives. A value with a scheme (`https://…`, `http://…`) and a value that begins with `//` stay as written. Script files stay as they were in the zip.

Deleting a site removes its record and its directory. The public URL is then a 404. A site stays published until its owner deletes it.

## Out of scope

- A custom domain for a site
- Editing files in the app
- Uploading files one at a time
- Visit counts
- Changing the short name after creation
- Sharing a site with another account, or transferring it
- Merging a zip into files already published
- Running server-side code from the published directory
- Loading BOSS, or offering BOSS sign-in, on the published site
