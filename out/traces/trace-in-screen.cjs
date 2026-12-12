// One real trace in the existing screen (T033): load a map, confirm its grid, choose a
// model, start the trace, wait for its ending, and download the file the screen offers.
//
//   FRONTEND=<repo>/frontend node trace-in-screen.cjs <map file> <columns> <model name> <out folder>
//
// Nothing of the screen is changed; this presses what a user presses. It writes into the out
// folder: the downloaded file, status.txt (the status area at the end), feed.txt (the feed)
// and end.png (the screen at the end).
const { chromium } = require(process.env.FRONTEND + "/node_modules/playwright");
const fs = require("fs"), path = require("path");
const [map, columns, modelName, out] = process.argv.slice(2);
const flat = (text) => (text ?? "").replace(/\s+/g, " ").trim();
(async () => {
  fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport: { width: 1280, height: 800 }, acceptDownloads: true });
  const page = await context.newPage();
  await page.goto(process.env.SCREEN ?? "http://localhost:8080");
  await page.getByRole("list", { name: "Provider keys" }).waitFor();
  if (await page.getByRole("banner").getByText("Simulated", { exact: true }).count()) throw new Error("the backend is the stand-in");
  const panel = page.getByRole("complementary", { name: "Steps" });
  const grid = panel.getByRole("region", { name: "Grid" });
  const model = panel.getByRole("region", { name: "Model", exact: true });
  const exportStep = panel.getByRole("region", { name: "Export" });
  const status = page.getByRole("region", { name: "Trace status" });

  const chooser = page.waitForEvent("filechooser");
  await page.getByTestId("drop-zone").getByRole("button", { name: "Choose an image" }).click();
  await (await chooser).setFiles(map);
  await page.getByRole("region", { name: "Map details" }).waitFor();
  await grid.getByText("Looking for a grid in the image").waitFor({ state: "detached", timeout: 120000 }).catch(() => {});
  const field = grid.getByRole("textbox", { name: "Columns" });
  await field.waitFor();
  console.log("grid proposed:", flat(await grid.innerText()).slice(0, 120));
  if (columns !== "proposed") await field.fill(columns);
  const consent = grid.getByRole("checkbox");
  if (process.env.CONSENT_CROP === "1" && (await consent.count())) await consent.check();
  await grid.getByRole("button", { name: "Confirm grid" }).click();
  await model.getByRole("button", { name: "Start trace" }).waitFor();
  console.log("map:", flat(await page.getByRole("region", { name: "Map details" }).innerText()).slice(0, 140));
  await model.getByRole("radio", { name: new RegExp("^" + modelName) }).check();
  const started = Date.now();
  await model.getByRole("button", { name: "Start trace" }).click();
  const cancel = model.getByRole("button", { name: "Cancel trace" });
  await cancel.waitFor({ timeout: 30000 });
  console.log("started");
  let last = "";
  while (await cancel.count()) {
    const now = flat(await status.innerText().catch(() => "")).slice(0, 200);
    if (now !== last && Date.now() - started > 0) { last = now; if (process.env.VERBOSE) console.log(Math.round((Date.now() - started) / 1000) + "s", now); }
    if (Date.now() - started > 15 * 60 * 1000) throw new Error("the trace did not end within 15 minutes");
    await page.waitForTimeout(1000);
  }
  await page.waitForTimeout(1500);
  const ended = flat(await status.innerText());
  console.log("ended after", Math.round((Date.now() - started) / 1000), "s:", ended);
  fs.writeFileSync(path.join(out, "status.txt"), ended + "\n");
  const lines = await page.getByRole("region", { name: "Model thinking" }).getByRole("listitem").allInnerTexts();
  fs.writeFileSync(path.join(out, "feed.txt"), lines.map(flat).join("\n") + "\n");
  await page.screenshot({ path: path.join(out, "end.png") });

  const header = panel.getByRole("button", { name: /Export/ }).first();
  if ((await header.getAttribute("aria-expanded")) !== "true") await header.click();
  await page.waitForTimeout(500);
  console.log("export step:", flat(await exportStep.innerText()).slice(0, 300));
  const button = exportStep.getByRole("button", { name: "Download Universal VTT file" });
  if ((await button.count()) && (await button.getAttribute("aria-disabled")) !== "true") {
    const saving = page.waitForEvent("download");
    const answered = page.waitForResponse((r) => new URL(r.url()).pathname.endsWith("/export"));
    await button.click();
    const saved = await saving;
    const response = await answered;
    const target = path.join(out, saved.suggestedFilename());
    await saved.saveAs(target);
    console.log("downloaded:", target, "| completeness:", response.headers()["lightmaps-export-completeness"]);
  } else console.log("no download is offered");
  await page.screenshot({ path: path.join(out, "export.png") });
  await browser.close();
})().catch((error) => { console.error("FAILED", String(error).split("\n").slice(0, 6).join("\n")); process.exit(1); });
