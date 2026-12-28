import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { OWNER_EMAIL, OWNER_PASSWORD } from "./global-setup";
import { seed, watchConsole } from "./helpers";

// These tests change shared server state; the "stateful" project runs them last and in order.
test.describe.configure({ mode: "serial" });

test("Ideas → calendar on the real API: add an idea, shortlist and schedule it, see it on the calendar", async ({
  page,
}) => {
  const problems = watchConsole(page);
  const title = `Free AI tools I kept ${String(Date.now())}`;
  await page.goto(`/channels/${seed().channelId}/ideas`);
  await page.getByRole("button", { name: "New idea" }).click();
  const dialog = page.getByTestId("new-idea-dialog");
  await dialog.getByLabel("Title").fill(title);
  await dialog.getByLabel(/Angle/).fill("My own month of testing free AI tools.");
  await dialog.getByRole("button", { name: "Add idea" }).click();
  const card = page.locator("li", { hasText: title }).first();
  await card.getByRole("button", { name: "Shortlist (decide later)" }).click();
  const today = new Date().toISOString().slice(0, 10);
  await card.getByLabel("Date").fill(today);
  await card.getByRole("button", { name: "Schedule" }).click();
  await expect(card).toContainText("Scheduled");
  await page.goto("/calendar");
  await expect(page.getByRole("link", { name: title })).toBeVisible();
  expect(problems).toEqual([]);
});

test("Emergency Stop: two clicks to stop, broadcast to other tabs, clearing asks for the password", async ({
  page,
  context,
}) => {
  // 403 = the API asking for step-up re-authentication before clearing (expected).
  const problems = watchConsole(page, [403]);
  const other = await context.newPage();
  await other.goto("/");
  await expect(other.getByTestId("state-success")).toBeVisible();

  await page.goto("/approvals");
  const stop = page.getByTestId("emergency-stop");
  await stop.click();
  const dialog = page.getByTestId("estop-dialog");
  await dialog.getByLabel("Reason (optional)").fill("e2e");
  await dialog.getByRole("button", { name: "Stop everything" }).click();
  await expect(stop).toHaveText(/STOPPED/);
  await expect(
    page.getByText("Emergency Stop is active — all automation is paused. Reason: e2e"),
  ).toBeVisible();
  // The other tab learns about it through the SSE stream, without reloading.
  await expect(other.getByText(/all automation is paused/)).toBeVisible();

  await stop.click();
  await page.getByTestId("estop-clear-dialog").getByRole("button", { name: "Resume" }).click();
  const reauth = page.getByTestId("reauth-modal");
  await reauth.getByLabel("Password").fill("not the password");
  await reauth.getByRole("button", { name: "Confirm" }).click();
  await expect(reauth.getByRole("alert")).toBeVisible();
  await reauth.getByLabel("Password").fill(OWNER_PASSWORD);
  await reauth.getByRole("button", { name: "Confirm" }).click();
  await expect(stop).toHaveText(/Emergency Stop/);
  await expect(page.getByText(/all automation is paused/)).toHaveCount(0);
  await expect(other.getByText(/all automation is paused/)).toHaveCount(0);
  expect(problems.filter((p) => !p.includes("status of 401"))).toEqual([]);
});

test("Audit & Security Center lists the actions and verifies the chain", async ({ page }) => {
  await page.goto("/security");
  await expect(page.getByTestId("state-success")).toBeVisible();
  await expect(page.getByText("system.emergency_stop_clear").first()).toBeVisible();
  await page.getByTestId("verify-chain").click();
  await expect(page.getByTestId("chain-result")).toContainText("rows intact");
  // Security posture: the reports appear once A30/A31 have run; Run checks now queues them.
  await page.getByTestId("section-tab-posture").click();
  await expect(page.getByTestId("posture")).toBeVisible();
  await page.getByTestId("posture-run").click();
  await expect(page.getByText(/Checks started/)).toBeVisible();
});

test("channel setup: add a channel, follow the steps, save the OAuth client, Connect with Google", async ({
  page,
}) => {
  // 400 = the forged callback below (expected).
  const problems = watchConsole(page, [400]);
  await page.goto("/channels");
  await expect(page.getByTestId("state-success")).toBeVisible();
  await page.getByRole("button", { name: "Add channel" }).click();
  const dialog = page.getByTestId("add-channel-dialog");
  await dialog.getByLabel(/Channel name/).fill("E2E Lab");
  await dialog.getByRole("button", { name: "Create and start setup" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Channel Onboarding" })).toBeVisible();
  await page.getByRole("button", { name: "Start setup" }).click();
  await expect(page.getByTestId(/^step-/)).toHaveCount(11);
  await expect(page.getByText("0 of 11 steps done")).toBeVisible();

  const phone = page.getByTestId("step-VERIFY_PHONE");
  await phone.getByRole("button", { name: "Mark step done" }).click();
  await expect(phone.getByRole("button", { name: "Undo" })).toBeVisible();

  const form = page.getByTestId("oauth-client-form");
  await form.getByLabel("Client ID").fill("123456789-e2etest.apps.googleusercontent.com");
  await form.getByLabel(/Client secret/).fill("e2e-not-a-real-secret");
  await form.getByRole("button", { name: "Save OAuth client" }).click();
  await expect(page.getByTestId("oauth-client-registered")).toBeVisible();

  // Google's consent page is not contacted: answer it here and check what TubeForge asked for.
  await page.route("https://accounts.google.com/**", (route) =>
    route.fulfill({ status: 200, contentType: "text/html", body: "<title>Google</title><h1>consent</h1>" }),
  );
  await page.getByTestId("connect-google").click();
  await page.waitForURL(/accounts\.google\.com/);
  const url = new URL(page.url());
  expect(url.searchParams.get("code_challenge_method")).toBe("S256");
  expect(url.searchParams.get("redirect_uri")).toBe("http://127.0.0.1:8765/oauth/callback");
  expect(url.searchParams.get("scope")?.split(" ").sort()).toEqual([
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube.upload",
  ]);
  expect(url.searchParams.get("state")).toHaveLength(43);

  // A forged redirect (unknown state) is refused and nothing is connected.
  await page.goto(`/oauth/callback?state=${"x".repeat(43)}&code=forged`);
  await expect(page.getByRole("heading", { name: "Not connected" })).toBeVisible();
  expect(problems).toEqual([]);
});

test("the bell shows real notifications and clears when read", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("bell-count")).toBeVisible();
  await page.getByTestId("notification-bell").click();
  await expect(page.getByRole("heading", { level: 1, name: "Notification Center" })).toBeVisible();
  await expect(page.getByTestId("notification").first()).toContainText("Upload stopped by a safety check");
  await page.getByRole("button", { name: "Mark all read" }).click();
  await expect(page.getByTestId("bell-count")).toHaveCount(0);
});

test("Agent Control Center and Cost & Usage on the real backend", async ({ page }) => {
  // 403 = the API asking for the password again before paid step 1 (expected).
  const problems = watchConsole(page, [403]);
  await page.goto("/agents");
  const hello = page.getByTestId("agent-T00_HELLO");
  await expect(hello).toContainText("Hello test agent");
  await hello.getByRole("button", { name: "Settings" }).click();
  const dialog = page.getByTestId("agent-config-dialog");
  await dialog.getByLabel("Runs per day").fill("2");
  await dialog.getByRole("button", { name: "Save config" }).click();
  await expect(dialog).toBeHidden();
  await expect(hello.getByRole("cell", { name: "2", exact: true })).toBeVisible();
  await hello.getByRole("button", { name: "Test run" }).click();
  const run = page.getByTestId("agent-run-dialog");
  await run.getByLabel("Name to greet").fill("Ayesha");
  await run.getByRole("button", { name: "Run" }).click();
  await expect(page.getByText("Test run queued")).toBeVisible();

  await page.goto("/usage");
  await expect(page.getByTestId("cost-banner")).toContainText("0 paid providers enabled");
  const form = page.getByTestId("key-form-gemini");
  await form.getByLabel("gemini API key (write-only)").fill("e2e-fake-key-not-real");
  await form.getByRole("button", { name: "Save key" }).click();
  await expect(page.getByTestId("key-set-gemini")).toBeVisible();
  await page.getByTestId("section-tab-paid").click();
  const paid = page.getByTestId("paid-gemini:gemini-3.1-pro-preview");
  await paid.getByRole("checkbox").check();
  await paid.getByRole("button", { name: "Step 1: confirm" }).click();
  // Step 1 needs the password from the last 5 minutes. An earlier test in this session may already
  // have given it (the server keeps the step-up window per session), so answer the prompt only if shown.
  const reauth = page.getByTestId("reauth-modal");
  const step2 = paid.getByTestId("paid-step2");
  await expect(reauth.getByLabel("Password").or(step2)).toBeVisible();
  if (await reauth.getByLabel("Password").isVisible()) {
    await reauth.getByLabel("Password").fill(OWNER_PASSWORD);
    await reauth.getByRole("button", { name: "Confirm" }).click();
  }
  await expect(paid.getByTestId("paid-step2")).toContainText("ENABLE PAID gemini:gemini-3.1-pro-preview");
  await expect(paid.getByRole("button", { name: /Wait \d+ s/ })).toBeDisabled();
  expect(problems).toEqual([]);
});

test.describe("signed out", () => {
  // Reduced motion: axe must measure the finished page, not the sign-in card halfway through its
  // 0.4 s fade-in (a mid-fade colour reads as low contrast, as in a11y.spec.ts).
  test.use({ storageState: { cookies: [], origins: [] }, reducedMotion: "reduce" });

  test("sign-in screen: wrong password, then sign in and out", async ({ page }) => {
    // 401 = the wrong-password attempt and the initial "not signed in" check (expected).
    const problems = watchConsole(page, [401]);
    await page.goto("/");
    const form = page.getByTestId("login-form");
    await expect(form).toBeVisible();
    const a11y = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(a11y.violations.filter((v) => v.impact === "serious" || v.impact === "critical")).toEqual([]);

    await form.getByLabel("E-mail").fill(OWNER_EMAIL);
    await form.getByLabel("Password").fill("definitely wrong");
    await form.getByRole("button", { name: "Sign in" }).click();
    await expect(form.getByRole("alert")).toContainText("not correct");
    await form.getByLabel("Password").fill(OWNER_PASSWORD);
    await form.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Overview Dashboard" })).toBeVisible();

    await page.getByTestId("sign-out").click();
    await expect(page.getByTestId("login-form")).toBeVisible();
    expect(problems).toEqual([]);
  });
});

test("Channel Discovery, research sources and Competitor Research on the real backend", async ({ page }) => {
  // 409 = a lookup before any channel is connected (expected: Google is never called).
  const problems = watchConsole(page, [409]);
  await page.goto("/discovery");
  await expect(page.getByTestId("state-success")).toBeVisible();
  await expect(page.getByTestId("report-detail")).toBeVisible();
  await page.getByRole("button", { name: "Run discovery" }).click();
  const dialog = page.getByTestId("discovery-dialog");
  await dialog.getByLabel("Niches to avoid (comma-separated)").fill("gambling, crypto");
  await dialog.getByRole("button", { name: "Start discovery" }).click();
  await expect(page.getByText(/Discovery queued/)).toBeVisible();
  await expect(page.getByTestId("report-detail")).toContainText("Queued");

  const wiki = page.getByTestId("source-WIKIPEDIA_PAGEVIEWS");
  await expect(wiki).toContainText("wikimedia.org");
  const checked = wiki.getByRole("button", { name: "I checked the terms" });
  if (await checked.isVisible()) await checked.click();
  await expect(wiki).toContainText("Terms checked");
  await expect(page.getByTestId("source-TRENDS_API_ALPHA")).toContainText("Needs your approval");

  await page.goto("/research/lookup");
  await expect(page.getByTestId("policy-banner")).toContainText("never combined");
  await page.getByLabel("Channel link, @handle or ID").fill("@somechannel");
  await page.getByRole("button", { name: "Look up", exact: true }).click();
  await expect(page.getByText(/connected channel's read-only access/)).toBeVisible();
  expect(problems).toEqual([]);
});
