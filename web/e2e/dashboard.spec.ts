import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

// Created by scripts/seed_demo.py, which also prints these tokens.
const ADMIN = process.env.ENVPROOF_ADMIN_TOKEN ?? "";
const VIEWER = process.env.ENVPROOF_VIEWER_TOKEN ?? "";

async function signIn(page: Page, token: string) {
  await page.goto("/login");
  await page.getByLabel("Access token").fill(token);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Runs", level: 1 })).toBeVisible();
}

async function accessible(page: Page) {
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(result.violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
}

test("signing in is required", async ({ page }) => {
  await page.goto("/runs/00000000-0000-4000-8000-000000000000");
  await expect(page).toHaveURL(/\/login/);
  await accessible(page);
});

test("a wrong token is explained", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Access token").fill("hello");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Tokens start with epf_")).toBeVisible();
  await page.getByLabel("Access token").fill(`epf_${"x".repeat(43)}`);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("unknown or was revoked")).toBeVisible();
});

test("the token is out of reach of scripts", async ({ page, context }) => {
  await signIn(page, VIEWER);
  expect(await page.evaluate(() => document.cookie)).toBe("");
  const cookie = (await context.cookies()).find((c) => c.name === "envproof_session");
  expect(cookie).toMatchObject({ httpOnly: true, sameSite: "Strict" });
  expect(await page.content()).not.toContain(VIEWER);
});

test("a failed run shows the gap in each layer and the proven fix", async ({ page }) => {
  const errors: string[] = [];
  page.on("console", (message) => message.type() === "error" && errors.push(message.text()));
  await signIn(page, VIEWER);
  await page.getByLabel("Result").selectOption("failed");
  await page.getByRole("button", { name: "Filter" }).click();
  await expect(page).toHaveURL(/verdict=failed/);
  await page.getByRole("link", { name: "demo/py-gaps" }).first().click();
  await expect(page.getByRole("status")).toContainText("Failed");
  const gap = page.getByRole("listitem").filter({ hasText: "yaml is needed but not declared" }).first();
  for (const layer of ["Declared", "Observed", "Clean room"]) await expect(gap.getByText(layer, { exact: true })).toBeVisible();
  await expect(gap.getByText("Proven: the tests pass with it")).toBeVisible();
  await accessible(page);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
  expect(errors).toEqual([]);
});

test("reports download", async ({ page }) => {
  await signIn(page, VIEWER);
  await page.getByRole("link", { name: "demo/py-gaps" }).first().click();
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("link", { name: "Download report (HTML)" }).click(),
  ]);
  expect(download.suggestedFilename()).toMatch(/^envproof-.*\.html$/);
});

test("viewers cannot start checks", async ({ page }) => {
  await signIn(page, VIEWER);
  await expect(page.getByRole("button", { name: "Check repository" })).toHaveCount(0);
  await page.getByRole("link", { name: "demo/py-gaps" }).first().click();
  await expect(page.getByRole("button", { name: "Check again" })).toHaveCount(0);
});

test("admins can start a check", async ({ page }) => {
  await signIn(page, ADMIN);
  await accessible(page);
  await page.getByLabel("GitHub repository").fill("nonsense");
  await page.getByRole("button", { name: "Check repository" }).click();
  await expect(page.getByText("Enter a repository as owner/name.")).toBeVisible();
  await page.getByLabel("GitHub repository").fill("https://github.com/envproof-demo/does-not-exist");
  await page.getByRole("button", { name: "Check repository" }).click();
  await expect(page).toHaveURL(/\/runs\/[0-9a-f-]{36}$/);
  await expect(page.getByText("envproof-demo/does-not-exist")).toBeVisible();
});

test("repositories, paging, empty results and sign-out", async ({ page }) => {
  await signIn(page, VIEWER);
  await page.goto("/?repository=demo/none");
  await expect(page.getByText("No runs match.")).toBeVisible();
  await page.getByRole("link", { name: "Repositories" }).click();
  await expect(page.getByRole("link", { name: "demo/node-ok" })).toBeVisible();
  await accessible(page);
  await page.goto("/runs/not-a-run");
  await expect(page.getByText("There is nothing here")).toBeVisible();
  await page.goto("/");
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login/);
  await page.goto("/");
  await expect(page).toHaveURL(/\/login/);
});

test("dark mode keeps its contrast", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "dark" });
  await signIn(page, VIEWER);
  await page.getByRole("link", { name: "demo/py-gaps" }).first().click();
  await expect(page.getByRole("heading", { name: "What to fix" })).toBeVisible();
  await accessible(page);
});

test("pages forbid foreign scripts", async ({ page }) => {
  const response = await page.goto("/login");
  const policy = response?.headers()["content-security-policy"] ?? "";
  expect(policy).toContain("'strict-dynamic'");
  expect(policy).not.toContain("unsafe-inline");
  expect(policy).toContain("frame-ancestors 'none'");
});
