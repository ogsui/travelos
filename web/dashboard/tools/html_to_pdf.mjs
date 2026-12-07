// Minimal HTML -> PDF adapter for the synthetic replay demo on hosts without
// WeasyPrint's native GTK libraries. Uses the Chromium Playwright already
// installed for the dashboard tests. Prints local HTML only; sends nothing.

import { chromium } from "playwright-core";

const [htmlPath, pdfPath] = process.argv.slice(2);
if (!htmlPath || !pdfPath) {
  console.error("usage: node html_to_pdf.mjs <html-file> <pdf-file>");
  process.exit(2);
}

const browser = await chromium.launch({ headless: true });
try {
  const page = await browser.newPage();
  await page.goto(`file://${htmlPath}`);
  await page.pdf({ path: pdfPath, format: "A4", printBackground: true });
} finally {
  await browser.close();
}
