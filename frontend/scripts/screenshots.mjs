// Walks the customer and adjuster journey in a real browser and saves a screenshot per screen.
//   node scripts/screenshots.mjs [baseUrl] [outDir]
// Uses the locally installed Chrome (playwright-core downloads no browsers).
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "playwright-core";

const BASE = process.argv[2] ?? "http://localhost:5173";
const OUT = process.argv[3] ?? "../.dev/screenshots";
const CHROME = process.env.CHROME_PATH ?? "C:/Program Files/Google/Chrome/Application/chrome.exe";
mkdirSync(OUT, { recursive: true });

const run = Math.floor(Math.random() * 90000) + 10000;
const email = `demo${run}@example.com`;
const reg = `MH14DM${String(run % 10000).padStart(4, "0")}`;
const now = new Date();
const pad = (n) => String(n).padStart(2, "0");
const iso = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;

function makePdf(text) {
  const stream = `BT /F1 10 Tf 20 800 Td (${text.replace(/[()]/g, "\\$&")}) Tj ET`;
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`,
  ];
  let out = "%PDF-1.4\n";
  const offsets = [];
  objects.forEach((body, i) => { offsets.push(out.length); out += `${i + 1} 0 obj\n${body}\nendobj\n`; });
  const xref = out.length;
  out += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  out += offsets.map((o) => `${String(o).padStart(10, "0")} 00000 n \n`).join("");
  out += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  return Buffer.from(out);
}

const browser = await chromium.launch({ executablePath: CHROME, headless: true });
const context = await browser.newContext({ viewport: { width: 1360, height: 900 }, colorScheme: "light" });
const page = await context.newPage();
let shot = 0;
const snap = async (name) => {
  await page.waitForTimeout(300);
  const file = join(OUT, `${String(++shot).padStart(2, "0")}-${name}.png`);
  await page.screenshot({ path: file, fullPage: true });
  console.log("saved", file);
};
const fill = (label, value) => page.getByLabel(label, { exact: typeof label === "string" }).fill(value);

try {
  await page.goto(`${BASE}/login`);
  await snap("login");

  await page.getByRole("link", { name: "Create an account" }).click();
  await fill("Full name", "Asha Rao");
  await fill(/Date of birth/, "1990-04-15");
  await fill(/Mobile number/, "9876543210");
  await fill(/Driving licence/, "MH12 2015 0012345");
  await fill("Address line 1", "12 MG Road");
  await fill("City", "Pune");
  await fill("State", "Maharashtra");
  await fill("PIN code", "411001");
  await fill("Email", email);
  await fill(/^Password/, "Secret123");
  await snap("register");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByText(/Account created/).waitFor();
  await fill("Email", email);
  await fill("Password", "Secret123");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("heading", { name: "Hello, Asha" }).waitFor();
  await snap("customer-overview-empty");

  await page.getByRole("link", { name: "Buy a policy" }).first().click();
  await fill(/Registration number/, reg);
  await fill("Make", "Maruti");
  await fill("Model", "Baleno");
  await fill("Year of manufacture", String(now.getFullYear() - 2));
  await fill(/Ex-showroom price/, "700000");
  await fill("Claim-free years", "1");
  await page.getByRole("button", { name: "Get quote" }).click();
  await page.getByText("Total premium").waitFor();
  await snap("quote");
  await page.getByRole("button", { name: "Buy this policy" }).click();
  await page.getByText(/Your policy is active/).waitFor();
  await snap("policy-detail");

  await page.getByRole("link", { name: "File a claim" }).click();
  await page.getByRole("heading", { name: "File a claim" }).waitFor();
  await fill(/Amount you're claiming/, "80000");
  await fill("Date of incident", iso);
  await fill("Time (optional)", "23:30");
  await fill("Location", "FC Road, Pune");
  await fill(/Describe the incident/, "Hit a divider late at night; front bumper and headlamp broken.");
  await fill("Witnesses (optional)", "0");
  await fill(/^FIR number/, "MH/PUN/2026/991");
  await snap("new-claim");
  await page.getByRole("button", { name: "Submit claim" }).click();
  const heading = page.getByRole("heading", { name: /^Claim CLM-/ });
  await heading.waitFor();
  const claimNumber = (await heading.textContent()).replace("Claim ", "");

  const fir = makePdf(`FIRST INFORMATION REPORT P.S. Shivajinagar. FIR No. 991/2026 Date ${pad(now.getDate())}/${pad(now.getMonth() + 1)}/${now.getFullYear()}. Complainant: Asha Rao. Vehicle ${reg} damaged.`);
  await page.getByLabel("File", { exact: true }).setInputFiles({ name: "fir.pdf", mimeType: "application/pdf", buffer: fir });
  await page.getByRole("button", { name: "Upload" }).click();
  await page.getByText("Valid", { exact: true }).waitFor({ timeout: 20000 });
  await snap("customer-claim-with-document");

  await page.getByRole("button", { name: "Sign out" }).click();
  await fill("Email", "adjuster@insurer.example");
  await fill("Password", "Adjuster123");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("heading", { name: "Claims queue" }).waitFor();
  await page.getByRole("link", { name: claimNumber }).waitFor({ timeout: 20000 });
  await snap("adjuster-queue");

  await page.getByRole("link", { name: claimNumber }).click();
  await page.getByText("High risk").waitFor({ timeout: 20000 });
  await snap("adjuster-claim-fraud");
  await page.getByRole("button", { name: "Start review" }).click();
  await page.getByText("Claim moved to in review.").waitFor();
  await page.getByRole("button", { name: "Approve" }).click();
  await page.getByText("A fraud review must be cleared before approval").waitFor();
  await snap("adjuster-approval-blocked");
  await fill(/Review notes/, "Police FIR and garage estimate verified.");
  await page.getByRole("button", { name: "Clear review" }).click();
  await page.getByText("Fraud review cleared.").waitFor();
  await page.getByRole("button", { name: "Approve" }).click();
  await page.getByText("Claim moved to approved.").waitFor();
  await snap("adjuster-approved");

  await page.getByRole("link", { name: /Fraud alerts/ }).click();
  await page.getByText(`Fraud review required: ${claimNumber}`).waitFor({ timeout: 20000 });
  await snap("adjuster-fraud-alerts");

  await page.getByRole("button", { name: "Sign out" }).click();
  await fill("Email", email);
  await fill("Password", "Secret123");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("link", { name: /Notifications/ }).click();
  await page.getByText(`Claim ${claimNumber} approved`).waitFor({ timeout: 20000 });
  await snap("customer-notifications");
  await page.getByRole("link", { name: "Overview" }).click();
  await page.getByRole("heading", { name: "Hello, Asha" }).waitFor();
  await snap("customer-overview");

  await page.setViewportSize({ width: 390, height: 844 });
  await snap("mobile-overview");
  await context.close();

  const dark = await browser.newContext({ viewport: { width: 1360, height: 900 }, colorScheme: "dark" });
  const darkPage = await dark.newPage();
  await darkPage.goto(`${BASE}/login`);
  await darkPage.waitForTimeout(300);
  await darkPage.screenshot({ path: join(OUT, `${String(++shot).padStart(2, "0")}-dark-login.png`) });
  console.log("saved dark-login");
  writeFileSync(join(OUT, "account.txt"), `${email} / Secret123\n${claimNumber}\n`);
} catch (error) {
  await page.screenshot({ path: join(OUT, "failure.png"), fullPage: true }).catch(() => {});
  console.error("FAILED:", error.message);
  process.exitCode = 1;
} finally {
  await browser.close();
}
