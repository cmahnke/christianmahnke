import { test, expect } from "@playwright/test";

const recordings = 500;
const canvasID = "game";

const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
// See https://stackoverflow.com/a/58296791
const waitFor = async (f) => {
  while (!f()) await delay(1000);
  return f();
};

test("test startup", async ({ page }) => {
  await page.goto(".");
  test.info().annotations.push({ type: "url", description: `URL '${page.url()}'` });
  // Expect a title "to contain" a substring.
  await expect(page).toHaveTitle(/Pong/);
});

test("start recording", async ({ page }) => {
  const timeout = 2 * 60 * 1000 * recordings;
  const iterationTimeout = 3 * 60 * 1000;
  test.setTimeout(timeout);
  test.slow();
  console.debug(`Set timeout to ${timeout}, ${iterationTimeout} for a single game`);
  const canvasHandle = await page.locator(`#${canvasID}`);
  expect(canvasHandle).toBeTruthy();
  let counter;

  const start = async () => {
    await page.click("#game-start");
    await page.click("#record");
    console.debug(`Started game and recording ${counter}`);
  };

  const stopAndDownload = async () => {
    await page.click("#game-stop");
    await page.click("#record");
    if (await page.locator("#download").isEnabled()) {
      await page.click("#download");
    }
    await page.click("#game-start");
    await page.click("#record");
    console.debug(`Downloaded and restarted`);
  };

  page.on("download", (download) => {
    let fileName = download.suggestedFilename();
    const nr = counter.toString().padStart(recordings.toString().length, "0");
    fileName = fileName.replace(/(.*)(\..*)/g, `$1-${nr}$2`);
    download.saveAs(fileName);
    console.debug(`3a)Download triggered, saving as '${fileName}'`);
    test.info().annotations.push({
      type: "download",
      description: `Downloaded to '${fileName}'`
    });
  });

  page.on("console", (msg) => {
    if (msg.type() === "log") {
      if (msg.text() == "(Re-)starting demo.") {
        if (counter > 0) {
          console.debug(`Restarted ${counter}`);
        }
        counter++;
      } else if (msg.text().match(/Player . won!/)) {
        console.debug("Finished round");
        stopAndDownload();
      } else {
        //console.debug(`Got ${msg.text()}`);
      }
    }
  });

  await page.goto(".");
  await page.click("#game-stop");
  start();
  counter = 0;
  console.debug("Started first round");

  await waitFor(() => {
    //console.debug(`${counter} > ${recordings}`);
    return counter > recordings;
  });
});
