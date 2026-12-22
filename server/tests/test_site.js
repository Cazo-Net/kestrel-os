// Test the website in a real browser: demo, links, layout, headers.
//
//   node test_site.js http://127.0.0.1:8080
//
// Needs Playwright. The site must be running, with app.py and without a bucket.
"use strict";
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const base = process.argv[2];

(async () => {
  const browser = await chromium.launch();
  const problems = [];
  const open = async (options = {}, path = "/") => {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, ...options });
    page.on("pageerror", e => problems.push(e.message));
    page.on("console", m => m.type() === "error" && problems.push(m.text()));
    await page.goto(base + path);
    return page;
  };

  let page = await open();
  const input = page.getByLabel("Type a command");
  const type = async line => { await input.fill(line); await input.press("Enter"); };
  await type("valcon-info");
  assert.match(await page.locator(".term").innerText(), /Architecture: x86_64/);
  await type("valcon-desktop theme forest");
  assert.equal(await page.locator("#desktop").getAttribute("data-theme"), "forest");
  await page.getByRole("button", { name: "Violet" }).click();
  assert.equal(await page.locator("#desktop").getAttribute("data-theme"), "violet");
  await type("<img src=x onerror=alert(1)>");
  assert.equal(await page.locator(".term img").count(), 0);
  await type("valcon-desktop tiling on");
  const boxes = await Promise.all(["Terminal", "Customize"].map(n => page.locator(`section[aria-label="${n}"]`).boundingBox()));
  assert(boxes[0].x + boxes[0].width <= boxes[1].x, "tiled windows overlap");
  await type("valcon-desktop tiling off");
  const title = page.locator('section[aria-label="Terminal"] .win-title');
  const before = await title.boundingBox();
  await page.mouse.move(before.x + 60, before.y + 15); await page.mouse.down();
  await page.mouse.move(before.x + 160, before.y + 55, { steps: 4 }); await page.mouse.up();
  const after = await title.boundingBox();
  assert(Math.abs(after.x - before.x - 100) < 2, "window did not move with the mouse");
  await page.getByLabel("Close Terminal").click();
  assert(!await input.isVisible());
  await page.getByRole("toolbar").getByRole("button", { name: "Terminal" }).click();
  assert(await input.isVisible());
  console.log("PASS  demo desktop");

  for (const path of ["/", "/download/", "/docs/"]) {
    for (const width of [320, 390, 768, 1440, 1920]) {
      const p = await open({ viewport: { width, height: 800 } }, path);
      assert.equal(await p.evaluate(() => document.documentElement.scrollWidth - innerWidth), 0, `${path} scrolls sideways at ${width}`);
      await p.close();
    }
    const p = await open({}, path);
    for (const href of await p.$$eval("a[href^='/'], a[href^='#']", links => links.map(a => a.href))) {
      const reply = await p.request.get(href);
      assert.equal(reply.status(), 200, href);
      const id = new URL(href).hash.slice(1);
      if (id) assert((await reply.text()).includes(`id="${id}"`), `${href} has no target`);
    }
    await p.close();
  }
  console.log("PASS  layout and links on every page");

  page = await open({ reducedMotion: "reduce" });
  assert.equal(await page.evaluate(() => document.getAnimations().length), 0);
  console.log("PASS  no animation when the visitor asks for less motion");

  for (const path of ["/download/valcon.iso", "/apt/dists/trixie/InRelease", "/../app.py", "/.git/config", "/%2e%2e/app.py"])
    assert.equal((await page.request.get(base + path, { maxRedirects: 0 })).status(), 404, path);
  const headers = (await page.request.get(base + "/")).headers();
  assert.match(headers["content-security-policy"], /default-src 'none'/);
  console.log("PASS  downloads are closed and nothing outside the site is served");

  assert.deepEqual(problems, []);
  await browser.close();
})().catch(error => { console.error("FAIL ", error.message); process.exit(1); });
