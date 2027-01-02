import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

const record = (page: Page, code: string) => page.getByRole("row").filter({
  has: page.getByRole("rowheader", { name: code, exact: true }),
});

async function edit(page: Page, code: string) {
  await page.getByRole("button", { name: `Sửa ${code}` }).click();
  return page.locator("section.admin-panel", { has: page.getByRole("heading", { name: `Sửa mã ${code}` }) });
}

const initialCode = {
  code: "TORI10",
  kind: "percent",
  value: 1000,
  revision: 1,
  stackable: false,
  active: true,
  starts_at: "2030-01-01T00:00:00+07:00",
  ends_at: "2030-02-01T00:00:00+07:00",
};

const updatedCode = {
  ...initialCode,
  value: 2500,
  revision: 2,
};

test("staff cannot see or access admin discounts screen", async ({ page, baseURL }) => {
  const discountRequests: string[] = [];
  await page.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== baseURL) return route.abort();
    if (url.pathname === "/api/me") return route.fulfill({ json: { email: "staff@example.test", role: "staff" } });
    if (url.pathname.startsWith("/api/admin/discount-")) {
      discountRequests.push(url.pathname);
      return route.fulfill({ status: 403, json: { detail: "Forbidden" } });
    }
    if (url.pathname === "/api/admin/orders") return route.fulfill({ json: [] });
    return route.continue();
  });

  await page.goto("/admin");
  await expect(page.getByRole("link", { name: "Mã giảm giá" })).toHaveCount(0);
  await page.goto("/admin/discounts");
  await expect(page.getByRole("heading", { name: "Bạn không có quyền truy cập" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Tạo mã giảm giá mới" })).toHaveCount(0);
  expect(discountRequests).toEqual([]);
});

test("stale revision conflict shows warning and reloads latest discount code", async ({ page }) => {
  let getCount = 0;
  await page.route("**/api/me", (route) =>
    route.fulfill({ json: { email: "admin@example.test", role: "admin" } }),
  );
  await page.route("**/api/admin/discount-policy", (route) =>
    route.fulfill({ json: { cap_bps: 5000, revision: 1 } }),
  );
  await page.route("**/api/admin/discount-codes", (route) => {
    getCount += 1;
    return route.fulfill({ json: [getCount === 1 ? initialCode : updatedCode] });
  });
  await page.route("**/api/admin/discount-codes/TORI10", (route) =>
    route.fulfill({
      status: 409,
      json: { detail: { code: "discount_code_changed", revision: 2 } },
    }),
  );

  await page.goto("/admin/discounts");
  const row = await edit(page, "TORI10");
  await row.getByRole("button", { name: "Lưu thay đổi" }).click();

  await expect(row.getByRole("alert")).toContainText("đã bị thay đổi bởi phiên khác");
  await expect(row.getByRole("alert")).toContainText("Đã tải lại bản mới nhất");
  await expect(row.getByRole("alert")).toContainText("Bạn đã nhập: 10%");
  await expect(row.locator('input[name="value"]')).toHaveValue("25");
  await row.getByRole("button", { name: "Đóng" }).click();
  await expect(record(page, "TORI10")).toContainText("25%");
  expect(getCount).toBe(2);
});

test("end date before or equal to start date is rejected without sending PUT", async ({ page }) => {
  const putRequests: string[] = [];
  await page.route("**/api/me", (route) =>
    route.fulfill({ json: { email: "admin@example.test", role: "admin" } }),
  );
  await page.route("**/api/admin/discount-policy", (route) =>
    route.fulfill({ json: { cap_bps: 5000, revision: 1 } }),
  );
  await page.route("**/api/admin/discount-codes", (route) =>
    route.fulfill({ json: [initialCode] }),
  );
  await page.route("**/api/admin/discount-codes/*", async (route) => {
    if (route.request().method() === "PUT") putRequests.push(route.request().url());
    await route.fulfill({ status: 500, json: { detail: "Should not be called" } });
  });

  await page.goto("/admin/discounts");
  await page.getByRole("button", { name: "Tạo mã", exact: true }).click();
  const createSection = page.locator("section.admin-panel", {
    has: page.getByRole("heading", { name: "Tạo mã giảm giá mới" }),
  });

  await createSection.locator('input[name="code"]').fill("BADWIN");
  await createSection.locator('input[name="value"]').fill("10");
  await createSection.locator('input[name="starts_at"]').fill("2030-05-10T10:00");
  await createSection.locator('input[name="ends_at"]').fill("2030-05-10T09:00");
  await createSection.getByRole("button", { name: "Tạo mã" }).click();

  await expect(createSection.getByRole("alert")).toHaveText("Ngày kết thúc phải sau ngày bắt đầu.");

  await createSection.locator('input[name="ends_at"]').fill("2030-05-10T10:00");
  await createSection.getByRole("button", { name: "Tạo mã" }).click();

  await expect(createSection.getByRole("alert")).toHaveText("Ngày kết thúc phải sau ngày bắt đầu.");
  expect(putRequests).toEqual([]);
});

test("editing a discount value preserves the exact scheduled window", async ({ page }) => {
  const scheduledCode = {
    ...initialCode,
    starts_at: "2027-01-02T12:00:05.123456Z",
    ends_at: "2027-01-02T12:00:55.654321Z",
  };
  await page.route("**/api/me", (route) =>
    route.fulfill({ json: { email: "admin@example.test", role: "admin" } }),
  );
  await page.route("**/api/admin/discount-policy", (route) =>
    route.fulfill({ json: { cap_bps: 5000, revision: 1 } }),
  );
  await page.route("**/api/admin/discount-codes", (route) =>
    route.fulfill({ json: [scheduledCode] }),
  );
  await page.route("**/api/admin/discount-codes/TORI10", async (route) => {
    expect(route.request().postDataJSON()).toEqual({
      kind: "percent",
      value: 2500,
      revision: 1,
      stackable: false,
      active: true,
      starts_at: scheduledCode.starts_at,
      ends_at: scheduledCode.ends_at,
    });
    await route.fulfill({ json: { ...scheduledCode, value: 2500, revision: 2 } });
  });

  await page.goto("/admin/discounts");
  const row = await edit(page, "TORI10");
  await row.locator('input[name="value"]').fill("25");
  await row.getByRole("button", { name: "Lưu thay đổi" }).click();
  await expect(row.getByRole("status")).toHaveText("Đã lưu thay đổi.");
  await row.getByRole("button", { name: "Đóng" }).click();
  await expect(record(page, "TORI10")).toContainText("25%", { timeout: 4000 });
});

for (const [label, endFraction, valid] of [["equal", "000000", false], ["one microsecond later", "000001", true]] as const) {
  test(`editing a discount start with an end that is ${label}`, async ({ page }) => {
    const scheduledCode = {
      ...initialCode,
      starts_at: "2030-01-02T11:55:00Z",
      ends_at: `2030-01-02T12:00:00.${endFraction}Z`,
    };
    await page.route("**/api/me", (route) =>
      route.fulfill({ json: { email: "admin@example.test", role: "admin" } }),
    );
    await page.route("**/api/admin/discount-policy", (route) =>
      route.fulfill({ json: { cap_bps: 5000, revision: 1 } }),
    );
    await page.route("**/api/admin/discount-codes", (route) =>
      route.fulfill({ json: [scheduledCode] }),
    );
    const writes: unknown[] = [];
    await page.route("**/api/admin/discount-codes/TORI10", (route) => {
      const payload = route.request().postDataJSON();
      writes.push(payload);
      return route.fulfill({ json: { ...scheduledCode, ...payload, revision: 2 } });
    });

    await page.goto("/admin/discounts");
    const row = await edit(page, "TORI10");
    await row.locator('input[name="starts_at"]').fill("2030-01-02T19:00");
    await row.getByRole("button", { name: "Lưu thay đổi" }).click();
    if (valid) {
      await expect(row.getByRole("status")).toHaveText("Đã lưu thay đổi.");
      expect(writes).toEqual([expect.objectContaining({ starts_at: "2030-01-02T19:00:00+07:00", ends_at: scheduledCode.ends_at })]);
    } else {
      await expect(row.getByRole("alert")).toHaveText("Ngày kết thúc phải sau ngày bắt đầu.");
      expect(writes).toEqual([]);
    }
  });
}

test("a discount save locks other writes until its response arrives", async ({ page }) => {
  await page.route("**/api/me", (route) =>
    route.fulfill({ json: { email: "admin@example.test", role: "admin" } }),
  );
  await page.route("**/api/admin/discount-policy", (route) =>
    route.fulfill({ json: { cap_bps: 5000, revision: 1 } }),
  );
  await page.route("**/api/admin/discount-codes", (route) =>
    route.fulfill({ json: [initialCode, { ...initialCode, code: "TORI20" }] }),
  );
  const save = Promise.withResolvers<void>();
  await page.route("**/api/admin/discount-codes/TORI10", async (route) => {
    await save.promise;
    await route.fulfill({ json: updatedCode });
  });

  await page.goto("/admin/discounts");
  await page.getByRole("button", { name: "Sửa mức trần" }).click();
  const row = await edit(page, "TORI10");
  // On narrow screens the editor covers the list. Check the actual disabled controls there too.
  const otherEdit = page.getByLabel("Sửa TORI20", { exact: true });
  const otherToggle = page.getByLabel("Tắt mã TORI20", { exact: true });
  const policySave = page.getByRole("button", { name: "Lưu trần giảm giá" });
  const create = page.getByRole("button", { name: "Tạo mã", exact: true });
  await row.locator('input[name="value"]').fill("25");
  await row.getByRole("button", { name: "Lưu thay đổi" }).click();
  try {
    for (const button of [otherEdit, otherToggle, policySave, create]) {
      await expect(button).toBeDisabled({ timeout: 4000 });
    }
  } finally {
    save.resolve();
  }
  await expect(row.getByRole("status")).toHaveText("Đã lưu thay đổi.");
  await row.getByRole("button", { name: "Đóng" }).click();
  await expect(record(page, "TORI10")).toContainText("25%");
  for (const button of [otherEdit, otherToggle, policySave, create]) {
    await expect(button).toBeEnabled();
  }
});


test("shows effective status for scheduled and expired enabled codes", async ({ page }) => {
  await page.clock.setFixedTime(new Date("2030-01-05T00:00:00+07:00"));
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route("**/api/admin/discount-policy", (route) => route.fulfill({ json: { cap_bps: 5000, revision: 1 } }));
  await page.route("**/api/admin/discount-codes", (route) => route.fulfill({ json: [
    { ...initialCode, code: "OLD", ends_at: "2030-01-05T00:00:00+07:00" },
    { ...initialCode, code: "LATER", starts_at: "2030-01-10T00:00:00+07:00" },
  ] }));
  await page.goto("/admin/discounts");
  await expect(record(page, "OLD")).toContainText("Đã hết hạn");
  await expect(record(page, "LATER")).toContainText("Chưa bắt đầu");
});
