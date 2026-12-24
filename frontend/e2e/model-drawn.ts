import { expect, test, type Locator } from "@playwright/test";

/**
 * The model is on the screen: the graphics library drew its triangles, and the page looks different without its canvas.
 * Returns the outermost points of the drawing, in pixels of the page.
 */
export async function expectDrawn(model: Locator) {
  await expect.poll(async () => Number(await model.getAttribute("data-triangles"))).toBeGreaterThan(1000);
  const page = model.page();
  const bare = ".model-hotspots { visibility: hidden } ";
  const shown = await page.screenshot({ animations: "disabled", style: bare });
  await test.info().attach("model", { body: shown, contentType: "image/png" });
  const hidden = await page.screenshot({ animations: "disabled", style: bare + ".model-canvas canvas { visibility: hidden }" });
  const { changed, left, right } = await page.evaluate(async (images) => {
    const [a, b] = await Promise.all(images.map(async (image) => {
      const bitmap = await createImageBitmap(new Blob([Uint8Array.from(atob(image), (letter) => letter.charCodeAt(0))]));
      const context = new OffscreenCanvas(bitmap.width, bitmap.height).getContext("2d")!;
      context.drawImage(bitmap, 0, 0);
      return context.getImageData(0, 0, bitmap.width, bitmap.height);
    }));
    const columns: number[][] = Array.from({ length: a.width }, () => []);
    for (let i = 0; i < a.data.length; i += 4) {
      if (Math.abs(a.data[i] - b.data[i]) + Math.abs(a.data[i + 1] - b.data[i + 1]) + Math.abs(a.data[i + 2] - b.data[i + 2]) > 60) columns[i / 4 % a.width].push(Math.floor(i / 4 / a.width));
    }
    // A column of the drawing has more than a few loose pixels.
    const end = (x: number) => ({ x, y: columns[x]?.reduce((sum, y) => sum + y, 0) / columns[x]?.length });
    const drawn = (rows: number[]) => rows.length > 3;
    return { changed: columns.flat().length / (a.width * a.height), left: end(columns.findIndex(drawn)), right: end(columns.findLastIndex(drawn)) };
  }, [shown, hidden].map((image) => image.toString("base64")));
  expect(changed, "part of the screen the model covers").toBeGreaterThan(.01);
  return { left, right };
}
