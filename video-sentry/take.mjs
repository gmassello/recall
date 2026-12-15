// node take.mjs --login              sign in to Sentry once in the take profile, then close the window
// node take.mjs --shots              cold-open screenshots into img/
// node take.mjs <ticket-id> <title>  the take; prints the beat marks for assemble.sh
import { chromium } from "playwright";

const PROFILE = `${process.env.HOME}/.cache/recall-take-profile`;
const APP = "https://d2n13wfb8jv9v.cloudfront.net/";
const ORG = "https://recall-s7.sentry.io";
const PROJECT = "4512597125103616";
const AGENTS = (period) => `${ORG}/explore/agents/?environment=production&project=${PROJECT}&statsPeriod=${period}`;
const TRACE = (id) => `${ORG}/explore/traces/trace/${id}/?environment=eval&statsPeriod=30d&tab=ai-spans`;
const BEFORE = TRACE("05abc1e2ffab410e865d76447a437978");

const ctx = await chromium.launchPersistentContext(PROFILE, {
  headless: false,
  viewport: { width: 1456, height: 819 },
  deviceScaleFactor: 2,
  colorScheme: "dark",
  ignoreDefaultArgs: ["--enable-automation"],
});
const page = ctx.pages()[0] ?? (await ctx.newPage());
const wait = (s) => page.waitForTimeout(s * 1000);
const t0 = Date.now();
const marks = [];
const mark = (name) => {
  const t = ((Date.now() - t0) / 1000).toFixed(1);
  marks.push(t);
  console.log(`mark ${name} ${t}`);
};

async function glide(locator) {
  await locator.evaluate((el) => el.scrollIntoView({ behavior: "smooth", block: "center" }));
  await wait(1.5);
}

async function tidy(collapseNav = false) {
  const nav = page.getByRole("button", { name: "Collapse" }).first();
  if (collapseNav && await page.getByText("Starred Queries").isVisible().catch(() => false)) await nav.click().catch(() => {});
  const seer = page.getByText("Seer Agent").first();
  if (await seer.isVisible().catch(() => false)) await seer.locator("xpath=preceding::button[1]").click().catch(() => {});
  await wait(1);
}

async function login() {
  await page.goto(ORG);
  console.log("sign in, then close the window");
  await new Promise((r) => { ctx.on("close", r); page.on("close", r); });
}

async function shots() {
  await page.goto(AGENTS("1h"));
  await page.getByText("Estimated Cost").first().waitFor({ timeout: 60000 });
  await tidy(true);
  await wait(6);
  await page.screenshot({ path: "img/agents.png" });
  console.log("wrote img/agents.png");
}

async function take(id, title) {
  await page.goto(APP);
  await page.getByText(title).first().waitFor({ timeout: 60000 });
  console.log(`window ready: start recording, the take begins in ${process.env.START_DELAY ?? 0} s`);
  await wait(Number(process.env.START_DELAY ?? 0));
  mark("app");
  await wait(3);
  await page.getByText(title).first().click();
  await page.getByRole("button", { name: "Diagnose" }).click();
  const relevant = page.getByText("Most relevant incident");
  await relevant.waitFor({ timeout: 120000 });
  await wait(3);
  await glide(relevant);
  await wait(5);

  mark("wait");
  const row = page.getByText(id.slice(0, 8)).first();
  await page.goto(AGENTS("15m"));
  for (let i = 0; i < 24 && !(await row.isVisible().catch(() => false)); i++) {
    await wait(10);
    if (!(await row.isVisible().catch(() => false))) await page.reload();
    await page.getByText("Estimated Cost").first().waitFor({ timeout: 60000 });
    await wait(3);
  }
  await row.waitFor({ timeout: 5000 });
  await tidy(true);
  mark("agents");
  await wait(6);
  await row.click();

  const timeline = page.getByRole("tab", { name: "Timeline" });
  await timeline.waitFor({ timeout: 60000 });
  mark("conversation");
  await wait(4);
  await timeline.click();
  await page.getByText("search_memory").nth(1).waitFor({ timeout: 30000 });
  await wait(4);
  await page.getByText("chat gemini-flash-latest").last().click();
  await wait(4);
  await page.getByText("search_memory").nth(1).click();
  await wait(4);
  await page.getByRole("tab", { name: "Output" }).click();
  await wait(5);

  await page.goto(BEFORE);
  const last = page.getByText("6.6K/$0.0106").first();
  await last.waitFor({ timeout: 90000 });
  await tidy();
  mark("before");
  await wait(5);
  await glide(last);
  await wait(2);
  await last.click();
  await wait(6);
  mark("end");
  console.log(`marks for assemble.sh: "${marks.filter((_, i) => i !== 1).slice(0, 4).join(",")}"  (subtract the recording offset)`);
}

try {
  if (process.argv[2] === "--login") await login();
  else if (process.argv[2] === "--shots") await shots();
  else await take(process.argv[2], process.argv[3]);
} finally {
  await ctx.close().catch(() => {});
}
