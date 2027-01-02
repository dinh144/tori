import { expect, test } from "@playwright/test";

for (const initial of ["light", "dark"] as const) {
  test(`follows a ${initial} device and paints the visitor's choice on reload`, async ({ page, baseURL, isMobile }) => {
    const other = initial === "light" ? "dark" : "light";
    const background = initial === "dark" ? "rgb(23, 28, 32)" : "rgb(246, 248, 249)";
    let pauseBundle: Promise<void> | undefined;
    await page.route("**/*", async (route) => {
      if (new URL(route.request().url()).origin !== baseURL) return route.abort();
      if (route.request().resourceType() === "script" && new URL(route.request().url()).pathname.startsWith("/assets/")) {
        await pauseBundle;
      }
      if (route.request().resourceType() === "document") {
        const response = await route.fetch();
        return route.fulfill({ response, headers: {
          ...response.headers(),
          "content-security-policy": "default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'",
        } });
      }
      return route.continue();
    });

    for (const path of ["/", "/admin"]) {
      await page.emulateMedia({ colorScheme: initial });
      await page.goto(path);
      const toggle = page.getByRole(path === "/" ? "switch" : "button", { name: "Giao diện tối" });
      const open = async () => {
        if (path === "/admin") await page.getByRole("button", { name: "Tài khoản" }).click();
        else if (isMobile) await page.getByRole("button", { name: "Mở menu" }).click();
      };
      await open();
      const state = path === "/" ? "aria-checked" : "aria-pressed";
      await expect(toggle).toHaveAttribute(state, String(initial === "dark"));
      await page.emulateMedia({ colorScheme: other });
      await expect(toggle).toHaveAttribute(state, String(other === "dark"));
      await toggle.click();
      await expect(toggle).toHaveAttribute(state, String(initial === "dark"));
      await page.emulateMedia({ colorScheme: initial });
      await page.emulateMedia({ colorScheme: other });
      await expect(toggle).toHaveAttribute(state, String(initial === "dark"));

      const gate = Promise.withResolvers<void>();
      pauseBundle = gate.promise;
      try {
        await page.reload({ waitUntil: "commit" });
        await expect(page.locator("body")).toHaveCSS("background-color", background);
        await expect(toggle).toHaveCount(0);
      } finally {
        gate.resolve();
        pauseBundle = undefined;
      }
      await open();
      await expect(toggle).toHaveAttribute(state, String(initial === "dark"));
    }
  });
}
