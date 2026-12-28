// Two people in two browser sessions, against a server with freshly seeded data. README.md says how to start it.
//   node walkthrough.js http://localhost:8000 FOLDER_FOR_PICTURES [website-first]
// Both press at once, unless the last word is there: then Backroom comes second, with a form that was opened before.
// Needs Playwright and its Chromium. It stops with an error at the first thing that isn't as expected.
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require("playwright");

const [site = "http://localhost:8000", folder = ".", order] = process.argv.slice(2);

(async () => {
  const browser = await chromium.launch();
  const problems = [];
  let count = 0;
  const say = (text) => console.log(`${++count}. ${text}`);
  const picture = (page, name) => page.screenshot({ path: path.join(folder, `${name}.png`), fullPage: true });

  async function logIn(name, next) {
    const context = await browser.newContext({ deviceScaleFactor: 2, viewport: { width: 1100, height: 800 } });
    const page = await context.newPage();
    page.on("pageerror", (error) => problems.push(`${name}: ${error}`));
    page.on("response", (answer) => answer.status() >= 500 && problems.push(`${name}: ${answer.status()} ${answer.url()}`));
    await page.goto(`${site}/cms/login/?next=${next}`);
    await page.fill("[name=username]", name);
    await page.fill("[name=password]", "demo");
    await Promise.all([page.waitForURL(`${site}${next}`), page.click("button[type=submit]")]);
    return page;
  }

  const visitor = await (await browser.newContext()).newPage();
  await visitor.goto(site);
  const seen = await visitor.textContent("main");
  assert.match(seen, /Laser cutter.*Open/s);
  assert.doesNotMatch(seen, /\b(ada|ben)\b/);
  say("A visitor sees the openings, no names, and no form.");

  const staff = await logIn("north-manager", "/data/bookings/slot/");
  await staff.getByRole("link", { name: /03 June 2030/ }).click();
  await staff.waitForURL(/\/slot\/\d+\/change\//);
  await staff.getByRole("heading", { name: /03 June 2030/ }).waitFor();
  await staff.getByRole("button", { name: "Reserve for a member" }).click();
  await staff.waitForSelector("form[data-reserve]");
  const contested = await staff.locator("form[data-reserve] [name=slot] option:checked").textContent();
  await staff.selectOption("form[data-reserve] [name=member]", { label: "ada" });
  await staff.fill("form[data-reserve] [name=note]", "Typed in Backroom");
  say(`The manager opens the form in Backroom. It has this slot: ${contested}`);

  const member = await logIn("ben", "/");
  await member.selectOption("form.panel [name=slot]", { label: contested });
  await member.fill("form.panel [name=note]", "Typed on the website");
  say("ben opens the page of the website and chooses the same slot.");
  await picture(staff, "1-backroom-before");
  await picture(member, "1-website-before");

  const answer = (page, address) => page.waitForResponse((r) => r.request().method() === "POST" && r.url().includes(address));
  const press = async (page, address, button) =>
    (await Promise.all([answer(page, address), page.click(button)]))[0];
  const pressMember = () => press(member, `${site}/`, "form.panel button");
  const pressStaff = () => press(staff, "/reserve_for_member/", "form[data-reserve] button");
  let byStaff, byMember;
  if (order === "website-first") {
    byMember = await pressMember();
    byStaff = await pressStaff();
  } else {
    [byStaff, byMember] = await Promise.all([pressStaff(), pressMember()]);
  }
  assert.deepEqual([byStaff.status(), byMember.status()].sort(), [302, 422]);
  const staffWon = byStaff.status() === 302;
  say(`Both press Reserve, ${order ? "the website first" : "at once"}. ${staffWon ? "Backroom" : "The website"} got it: ${byStaff.status()} in Backroom, ${byMember.status()} on the website.`);

  const [loser, form, note] = staffWon
    ? [member, "form.panel", "Typed on the website"] : [staff, "form[data-reserve]", "Typed in Backroom"];
  await loser.getByText("This slot has just been taken").waitFor();
  assert.equal(await loser.inputValue(`${form} [name=note]`), note);
  await loser.waitForTimeout(300); // For the pictures only: Backroom changes the page in place.
  await picture(staff, "2-backroom-after");
  await picture(member, "2-website-after");
  say("The other one is told that it's taken, and their note is still there.");

  const other = await loser.locator(`${form} [name=slot] option`, { hasText: "04 June 2030" }).getAttribute("value");
  await loser.selectOption(`${form} [name=slot]`, other);
  const [second] = await Promise.all([
    loser.waitForResponse((r) => r.request().method() === "POST"), loser.click(`${form} button`),
  ]);
  assert.equal(second.status(), 302);
  say("They choose the other slot in the same form, and get it.");

  await visitor.reload();
  assert.equal((await visitor.locator("[data-live] li", { hasText: "Laser cutter" }).allTextContents())
    .filter((line) => line.endsWith("Taken")).length, 2);
  await member.goto(site);
  await member.fill("form.panel [name=note]", "Half a sentence");
  await member.locator("form.panel [name=note]").focus();
  await staff.goto(`${site}/data/bookings/reservation/`);
  staff.on("dialog", (dialog) => dialog.accept());
  await staff.getByRole("row", { name: /ada/ }).getByRole("button", { name: "Cancel it" }).click();
  const sure = staff.locator("dialog[open]").getByRole("button", { name: /Cancel it|Yes|Continue|OK/ });
  await sure.click({ timeout: 2000 }).catch(() => {});
  await staff.getByText("(cancelled)").waitFor();
  await picture(staff, "3-backroom-cancelled");
  await member.locator("[data-live] li", { hasText: "Laser cutter" }).filter({ hasText: "Open" }).waitFor({ timeout: 25000 });
  assert.equal(await member.inputValue("form.panel [name=note]"), "Half a sentence");
  await picture(member, "3-website-updated");
  say("The manager cancels ada's. ben's list shows the slot as open by itself, and what ben is typing stays.");

  assert.deepEqual(problems, []);
  say(`No script errors and no server errors. Chromium ${browser.version()}.`);
  await browser.close();
})().catch((error) => {
  console.error(error);
  process.exit(1);
});
