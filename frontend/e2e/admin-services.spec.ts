import { expect, test } from "@playwright/test";

const initialService = {
  code: "quick-check",
  name_vi: "Kiểm tra nhanh",
  name_en: "Quick check",
  minutes: 30,
  price_vnd: 150000,
  assessment: false,
  active: true,
  revision: 1,
};

const updatedService = {
  ...initialService,
  name_vi: "Kiểm tra nhanh bản mới",
  price_vnd: 200000,
  revision: 2,
};

test("staff cannot see or access admin services screen", async ({ page, baseURL }) => {
  const serviceRequests: string[] = [];
  await page.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== baseURL) return route.abort();
    if (url.pathname === "/api/me") {
      return route.fulfill({ json: { email: "staff@example.test", role: "staff" } });
    }
    if (url.pathname.startsWith("/api/admin/services")) {
      serviceRequests.push(url.pathname);
      return route.fulfill({ status: 403, json: { detail: "Forbidden" } });
    }
    if (url.pathname === "/api/admin/orders") return route.fulfill({ json: [] });
    return route.continue();
  });

  await page.goto("/admin");
  await expect(page.getByRole("link", { name: "Dịch vụ xưởng" })).toHaveCount(0);
  await page.goto("/admin/services");
  await expect(
    page.getByRole("heading", { name: "Bạn không có quyền truy cập" }),
  ).toBeVisible();
  await expect(page.getByRole("heading", { name: "Thêm dịch vụ mới" })).toHaveCount(0);
  expect(serviceRequests).toEqual([]);
});

test("admin can create and deactivate a repair service", async ({ page, baseURL }) => {
  let services = [initialService];
  await page.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== baseURL) return route.abort();
    if (url.pathname === "/api/me") {
      return route.fulfill({ json: { email: "admin@example.test", role: "admin" } });
    }
    if (url.pathname === "/api/admin/services" && route.request().method() === "GET") {
      return route.fulfill({ json: services });
    }
    if (
      url.pathname.startsWith("/api/admin/services/") &&
      route.request().method() === "PUT"
    ) {
      const code = decodeURIComponent(url.pathname.split("/").pop() ?? "");
      const body = route.request().postDataJSON();
      const saved = { ...body, code, revision: body.revision + 1 };
      services = services.some((s) => s.code === code)
        ? services.map((s) => (s.code === code ? saved : s))
        : [...services, saved];
      return route.fulfill({ json: saved });
    }
    return route.continue();
  });

  await page.goto("/admin/services");
  await page.getByRole("button", { name: "Thêm dịch vụ", exact: true }).click();
  const createForm = page.locator("form.admin-panel").first();
  await createForm.getByLabel("Mã dịch vụ").fill("brake-tune");
  await createForm.getByLabel("Tên tiếng Việt").fill("Căn chỉnh phanh");
  await createForm.getByLabel("Tên tiếng Anh").fill("Brake tune");
  await createForm.getByLabel("Giá (VND)").fill("180000");
  await createForm.getByLabel("Thời lượng (phút)").fill("45");
  await createForm.getByRole("button", { name: "Tạo dịch vụ" }).click();

  await expect(page.getByText('Đã tạo dịch vụ "brake-tune".')).toBeVisible();
  const brakeRow = page.locator('tr[data-service-row="brake-tune"]');
  await expect(brakeRow).toBeVisible();

  await brakeRow.getByRole("button", { name: "Tắt dịch vụ" }).click();
  await expect(brakeRow.getByText("Đã tắt", { exact: true })).toBeVisible();
  await expect(
    brakeRow.getByRole("button", { name: "Bật lại dịch vụ" }),
  ).toBeVisible();
});

test("stale revision conflict shows warning and reloads latest service", async ({
  page,
  baseURL,
}) => {
  let getCount = 0;
  await page.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== baseURL) return route.abort();
    if (url.pathname === "/api/me") {
      return route.fulfill({ json: { email: "admin@example.test", role: "admin" } });
    }
    if (url.pathname === "/api/admin/services" && route.request().method() === "GET") {
      getCount += 1;
      return route.fulfill({
        json: [getCount === 1 ? initialService : updatedService],
      });
    }
    if (
      url.pathname === "/api/admin/services/quick-check" &&
      route.request().method() === "PUT"
    ) {
      return route.fulfill({
        status: 409,
        json: { detail: { code: "service_changed", revision: 2 } },
      });
    }
    return route.continue();
  });

  await page.goto("/admin/services");
  const row = page.locator('tr[data-service-row="quick-check"]');
  await row.getByRole("button", { name: "Sửa" }).click();

  const editRow = page.locator('tr[data-service-edit="quick-check"]');
  await editRow.getByLabel("Giá (VND)").fill("300000");
  await editRow.getByRole("button", { name: "Lưu thay đổi" }).click();

  await expect(editRow.getByRole("alert")).toContainText("Đã tải lại bản mới nhất");
  await expect(editRow.getByLabel("Tên tiếng Việt")).toHaveValue(
    "Kiểm tra nhanh bản mới",
  );
  await expect(editRow.getByLabel("Giá (VND)")).toHaveValue("200000");
});

test("invalid minutes not divisible by 15 is rejected without sending PUT", async ({
  page,
  baseURL,
}) => {
  let putCalls = 0;
  await page.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== baseURL) return route.abort();
    if (url.pathname === "/api/me") {
      return route.fulfill({ json: { email: "admin@example.test", role: "admin" } });
    }
    if (url.pathname === "/api/admin/services" && route.request().method() === "GET") {
      return route.fulfill({ json: [initialService] });
    }
    if (route.request().method() === "PUT") {
      putCalls += 1;
      return route.fulfill({ status: 422, json: {} });
    }
    return route.continue();
  });

  await page.goto("/admin/services");
  await page.getByRole("button", { name: "Thêm dịch vụ", exact: true }).click();
  const createForm = page.locator("form.admin-panel").first();
  await createForm.getByLabel("Mã dịch vụ").fill("bad-minutes");
  await createForm.getByLabel("Tên tiếng Việt").fill("Dịch vụ lỗi");
  await createForm.getByLabel("Tên tiếng Anh").fill("Bad service");
  await createForm.getByLabel("Giá (VND)").fill("100000");
  await createForm.getByLabel("Thời lượng (phút)").fill("20");
  await createForm.getByRole("button", { name: "Tạo dịch vụ" }).click();

  const words = createForm.getByText("bội số của 15 phút");
  await expect(words).toBeVisible();
  // The focused field reads it: an alert as well would say it twice.
  await expect(createForm.getByRole("alert")).toHaveCount(0);
  const minutes = createForm.getByLabel("Thời lượng (phút)");
  await expect(minutes).toBeFocused();
  await expect(minutes).toHaveAttribute("aria-invalid", "true");
  await expect(minutes).toHaveAccessibleDescription(/bội số của 15 phút/);
  await createForm.getByLabel("Tên tiếng Anh").fill("Still wrong minutes");
  await expect(words).toBeVisible();
  await minutes.fill("30");
  await expect(words).toHaveCount(0);
  await expect(minutes).not.toHaveAttribute("aria-invalid");

  await page.getByRole("button", { name: "Sửa" }).first().click();
  const edit = page.locator("[data-service-edit]");
  const name = edit.getByLabel("Tên tiếng Việt");
  await name.fill("");
  await name.press("Enter");
  await expect(name).toBeFocused();
  await expect(name).toHaveAccessibleDescription(/./);
  await expect(edit.getByRole("alert")).toHaveCount(0);
  await name.fill("Sửa phanh");
  await expect(name).toHaveAccessibleDescription("");
  await expect(edit.locator(".notice")).toHaveCount(0);
  expect(putCalls).toBe(0);
});

test("audit log renders service.edit entries without crashing", async ({
  page,
  baseURL,
}) => {
  await page.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== baseURL) return route.abort();
    if (url.pathname === "/api/me") {
      return route.fulfill({ json: { email: "admin@example.test", role: "admin" } });
    }
    if (url.pathname === "/api/admin/audit") {
      return route.fulfill({
        json: {
          next_before: null,
          entries: [
            {
              id: 1,
              action: "service.edit",
              actor_id: "fc9aa5b0-6da9-4daf-8a83-56dace17bf45",
              actor_email: "admin@example.test",
              occurred_at: "2026-12-24T06:00:00Z",
              subject_id: "quick-check",
              store_id: null,
            },
          ],
        },
      });
    }
    return route.continue();
  });

  await page.goto("/admin/audit");
  await expect(page.getByRole("heading", { name: "Nhật ký thay đổi" })).toBeVisible();
  await expect(
    page.getByRole("listitem").getByText("Sửa dịch vụ xưởng", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText("Mã đối tượng: quick-check")).toBeVisible();
});