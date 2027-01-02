import { expect, test } from "@playwright/test";
// @ts-expect-error The project has no Node types.
import { readFileSync } from "node:fs";

test("a sample ride shows its facts, its map and a GPX file of the same length", async ({ page }, info) => {
  const scripts: string[] = [];
  page.on("request", (request) => scripts.push(request.url()));
  await page.route("**/api/stock/stores?*", (route) => route.fulfill({ json: [{ code: "hcmc", name: "Thành phố Hồ Chí Minh", area: "Phường Bến Thành", days: [], workshop_path: "/workshop", pickup_path: "/checkout", place: [106.695, 10.774], bounds: [106.52, 10.62, 106.9, 10.96] }] }));
  await page.goto("/stores");
  await page.getByRole("link", { name: "Cung đường đạp thử" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Cung đường quanh TP.HCM" })).toBeVisible();
  await expect(page).toHaveTitle("Cung đường đạp thử | Tori");
  await expect(page.getByText("Các vòng này dài hơn buổi thử xe 30 phút.")).toBeVisible();
  const choices = page.getByRole("group", { name: "So sánh cung đường" });
  await expect(choices.getByRole("button", { name: "Xem bản đồ" })).toHaveCount(3);
  const card = choices.getByRole("article", { name: "Qua cầu Ba Son sang Thủ Thiêm" });
  const said = Number((await card.getByText(/^[\d,]+ km$/).innerText()).replace(" km", "").replace(",", "."));
  expect(scripts.filter((url) => /\/trip-map[.-]|\.pmtiles/.test(url))).toEqual([]);
  const view = card.getByRole("button", { name: "Xem bản đồ" });
  await view.press("Enter");
  const details = page.getByRole("region", { name: "Qua cầu Ba Son sang Thủ Thiêm", exact: true });
  await expect(details.locator(".trip-map[data-ready]")).toBeVisible({ timeout: 20_000 });
  await expect(details.getByLabel(/Bản đồ cung đường/).first()).toBeAttached();
  const choiceBox = (await card.boundingBox())!;
  const detailBox = (await details.boundingBox())!;
  if (info.project.name === "phone") expect(detailBox.y).toBeGreaterThanOrEqual(choiceBox.y + choiceBox.height);
  else expect(detailBox.x).toBeGreaterThanOrEqual(choiceBox.x + choiceBox.width);

  const [download] = await Promise.all([page.waitForEvent("download"), details.getByRole("link", { name: "Tải tệp GPX" }).click()]);
  expect(download.suggestedFilename()).toBe("tori-thu-thiem.gpx");
  const file = readFileSync((await download.path())!, "utf8") as string;
  const track = await page.evaluate((text) => {
    const xml = new DOMParser().parseFromString(text, "application/xml");
    const root = xml.documentElement;
    return {
      broken: xml.getElementsByTagName("parsererror").length, version: root.getAttribute("version"), creator: root.getAttribute("creator"), space: root.namespaceURI,
      name: xml.querySelector("metadata > name")?.textContent,
      points: [...xml.querySelectorAll("trk > trkseg > trkpt")].map((point) => [Number(point.getAttribute("lat")), Number(point.getAttribute("lon"))]),
    };
  }, file);
  expect(track).toMatchObject({ broken: 0, version: "1.1", creator: "Tori", space: "http://www.topografix.com/GPX/1/1", name: "Qua cầu Ba Son sang Thủ Thiêm" });
  const metres = track.points.slice(1).reduce((sum, [lat, lng], index) => {
    const [before, west] = track.points[index];
    return sum + Math.hypot((lng - west) * Math.cos(before * Math.PI / 180), lat - before) * 111_195;
  }, 0);
  expect(Math.abs(metres / 1000 - said)).toBeLessThanOrEqual(.05);

  await choices.getByRole("article", { name: "Xuống Phú Mỹ Hưng" }).getByRole("button", { name: "Xem bản đồ" }).click();
  await expect(details).toHaveCount(0);
  await expect(page.locator(".trip-map")).toHaveCount(1);
  await expect(page.locator(".trip-map[data-ready]")).toBeVisible({ timeout: 20_000 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: info.outputPath("page.png"), fullPage: true });

  const booking = page.getByRole("link", { name: "Đặt lịch thử xe tại đây" });
  await expect(booking).toHaveCount(1);
  await booking.click();
  await expect(page).toHaveURL(/\/test-ride\?store=hcmc$/);
});

test("without the map the facts and the download stay", async ({ page }) => {
  await page.route(/\.pmtiles$/, (route) => route.abort());
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.goto("/routes");
  const card = page.getByRole("article", { name: "Around central Saigon" });
  await expect(page.getByRole("heading", { name: "Ho Chi Minh City loops" })).toBeVisible();
  await card.getByRole("button", { name: "View map" }).click();
  const details = page.getByRole("region", { name: "Around central Saigon", exact: true });
  await expect(details.getByRole("alert")).toHaveText("Map unavailable. You can still download the GPX.", { timeout: 20_000 });
  await expect(card.getByText(/^\d+\.\d km$/)).toBeVisible();
  await expect(details.getByRole("link", { name: "Download GPX" })).toBeVisible();
});
