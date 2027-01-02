import { expect, test, type ConsoleMessage, type Page } from "@playwright/test";

const bikeSlug = "giant-escape-disc-2";
const bikeSku = "TORI-GIANT-ESCAPE-DISC-2-3";
const partSku = "TORI-JETT-ALLOY-REAR-RACK-1";

function trackErrors(page: Page) {
  const errors: string[] = [];
  const badResponses: string[] = [];
  page.on("console", (msg: ConsoleMessage) => {
    if (msg.type() === "error" && !msg.text().includes("status of 409")) {
      errors.push(msg.text());
    }
  });
  page.on("response", (response) => {
    if (response.status() === 401 || response.status() >= 500) {
      badResponses.push(`${response.status()} ${response.url()}`);
    }
  });
  return { errors, badResponses };
}

test("staff cannot see or access new admin catalogue and fit pages", async ({ page, baseURL }) => {
  const { errors, badResponses } = trackErrors(page);
  const blockedCalls: string[] = [];
  await page.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== baseURL) return route.abort();
    if (url.pathname === "/api/me") {
      return route.fulfill({ json: { email: "staff@example.test", role: "staff" } });
    }
    if (url.pathname === "/api/admin/orders" || url.pathname === "/api/admin/desk-stores" || url.pathname === "/api/admin/warranty-requests") {
      return route.fulfill({ json: [] });
    }
    if (url.pathname === "/api/admin/suggestions") {
      return route.fulfill({ json: { orders: 0, demo_orders: 0 } });
    }
    if (url.pathname === "/api/admin/payment-reviews") {
      return route.fulfill({ json: { count: 0 } });
    }
    if (/^\/api\/admin\/(brands|tags|size-rules|bikes\/|fit-rules)/.test(url.pathname)) {
      blockedCalls.push(url.pathname);
      return route.fulfill({ status: 403, json: { detail: "Forbidden" } });
    }
    return route.continue();
  });

  await page.goto("/admin");
  for (const label of ["Thương hiệu & nhãn", "Quy tắc chọn cỡ", "Điểm bấm 3D", "Bằng chứng tương thích"]) {
    await expect(page.getByRole("link", { name: label })).toHaveCount(0);
  }
  for (const path of ["/admin/brands", "/admin/size-rules", "/admin/hotspots", "/admin/fit-evidence"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { name: "Bạn không có quyền truy cập" })).toBeVisible();
  }
  expect(blockedCalls).toEqual([]);
  expect(errors).toEqual([]);
  expect(badResponses).toEqual([]);
});

test("admin manages brands and tags lifecycle and blocks deleting in-use items", async ({ page, baseURL }, info) => {
  const { errors, badResponses } = trackErrors(page);
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  let brands = [
    { code: "giant", name: "Giant", retired: false, revision: 1, product_count: 2 },
  ];
  let tags = [
    { code: "pho-bien", name_vi: "Phổ biến", name_en: "Popular", retired: false, revision: 1, product_count: 1 },
  ];
  await page.route("**/*", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.origin !== baseURL) return route.abort();
    if (url.pathname === "/api/me") {
      return route.fulfill({ json: { email: "admin@example.test", role: "admin" } });
    }
    if (url.pathname === "/api/admin/brands" && req.method() === "GET") {
      return route.fulfill({ json: brands });
    }
    if (url.pathname === "/api/admin/brands" && req.method() === "POST") {
      const body = req.postDataJSON();
      const created = { code: body.code, name: body.name, retired: false, revision: 1, product_count: 0 };
      brands = [...brands, created];
      return route.fulfill({ status: 201, json: created });
    }
    if (url.pathname.startsWith("/api/admin/brands/")) {
      const parts = url.pathname.split("/");
      const code = decodeURIComponent(parts[4]);
      const action = parts[5];
      const item = brands.find((b) => b.code === code);
      if (!item) return route.fulfill({ status: 404, json: { detail: { code: "brand_not_found" } } });
      if (req.method() === "PATCH") {
        const body = req.postDataJSON();
        item.name = body.name;
        item.revision += 1;
        return route.fulfill({ json: item });
      }
      if (action === "retire") {
        item.retired = true;
        item.revision += 1;
        return route.fulfill({ json: item });
      }
      if (action === "reactivate") {
        item.retired = false;
        item.revision += 1;
        return route.fulfill({ json: item });
      }
      if (req.method() === "DELETE") {
        if (item.product_count > 0) {
          return route.fulfill({
            status: 409,
            json: { detail: { code: "brand_in_use", product_count: item.product_count } },
          });
        }
        brands = brands.filter((b) => b.code !== code);
        return route.fulfill({ status: 204 });
      }
    }
    if (url.pathname === "/api/admin/tags" && req.method() === "GET") {
      return route.fulfill({ json: tags });
    }
    if (url.pathname === "/api/admin/tags" && req.method() === "POST") {
      const body = req.postDataJSON();
      const created = { ...body, retired: false, revision: 1, product_count: 0 };
      tags = [...tags, created];
      return route.fulfill({ status: 201, json: created });
    }
    if (url.pathname.startsWith("/api/admin/tags/")) {
      const parts = url.pathname.split("/");
      const code = decodeURIComponent(parts[4]);
      const action = parts[5];
      const item = tags.find((t) => t.code === code);
      if (!item) return route.fulfill({ status: 404, json: { detail: { code: "tag_not_found" } } });
      if (req.method() === "PATCH") {
        const body = req.postDataJSON();
        item.name_vi = body.name_vi;
        item.name_en = body.name_en;
        item.revision += 1;
        return route.fulfill({ json: item });
      }
      if (action === "retire") {
        item.retired = true;
        item.revision += 1;
        return route.fulfill({ json: item });
      }
      if (req.method() === "DELETE") {
        if (item.product_count > 0) {
          return route.fulfill({
            status: 409,
            json: { detail: { code: "tag_in_use", product_count: item.product_count } },
          });
        }
        tags = tags.filter((t) => t.code !== code);
        return route.fulfill({ status: 204 });
      }
    }
    return route.continue();
  });

  await page.goto("/admin/brands");
  await expect(page.getByRole("heading", { name: "Thương hiệu & nhãn" })).toBeVisible();

  // Retiring and deleting ask once more
  const confirm = (name: string) => page.getByRole("alertdialog").getByRole("button", { name }).click();
  // A brand in use says why it cannot be deleted
  await page.getByRole("button", { name: /^Giant/ }).click();
  const giantCard = page.locator('[data-brand-card="giant"]');
  await expect(giantCard.getByRole("button", { name: "Xóa" })).toBeDisabled();
  await expect(giantCard.getByText("2 sản phẩm đang dùng mục này. Không thể xóa.")).toBeVisible();

  // Create, edit, retire, reactivate, delete unused brand
  await page.getByRole("button", { name: "Thêm thương hiệu" }).click();
  const addBrand = page.locator("form.admin-panel").first();
  await addBrand.getByLabel("Mã thương hiệu (ví dụ: specialized)").fill("trek");
  await addBrand.getByLabel("Tên thương hiệu").fill("Trek");
  await addBrand.getByRole("button", { name: "Thêm thương hiệu" }).click();
  const trekCard = page.locator('[data-brand-card="trek"]');
  await expect(trekCard).toBeVisible();
  await trekCard.getByLabel("Tên thương hiệu").fill("Trek Bicycle");
  await trekCard.getByRole("button", { name: "Lưu tên" }).click();
  await expect(trekCard.getByRole("heading", { name: "Trek Bicycle" })).toBeVisible();
  await trekCard.getByRole("button", { name: "Ngừng dùng" }).click();
  await confirm("Ngừng dùng");
  await expect(trekCard.getByText("Đã ngừng dùng")).toBeVisible();
  await trekCard.getByRole("button", { name: "Dùng lại" }).click();
  await expect(trekCard.getByText("Đang dùng")).toBeVisible();
  await trekCard.getByRole("button", { name: "Xóa" }).click();
  await confirm("Xóa");
  await expect(trekCard).toHaveCount(0);

  // Switch to Tags tab
  await page.getByRole("tab", { name: "Nhãn sản phẩm" }).click();
  await expect(page.getByText("Nhãn chỉ dùng trong trang quản lý, khách không thấy.")).toBeVisible();
  await page.getByRole("button", { name: /pho-bien/ }).click();
  const popularCard = page.locator('[data-tag-card="pho-bien"]');
  await expect(popularCard.getByRole("button", { name: "Xóa" })).toBeDisabled();
  await expect(popularCard.getByText("1 sản phẩm đang dùng mục này. Không thể xóa.")).toBeVisible();

  await page.getByRole("button", { name: "Thêm nhãn" }).click();
  const addTag = page.locator("form.admin-panel").first();
  await addTag.getByLabel("Mã nhãn (ví dụ: moi-ve)").fill("moi-ve");
  await addTag.getByLabel("Tên tiếng Việt").fill("Mới về");
  await addTag.getByLabel("Tên tiếng Anh").fill("New arrival");
  await addTag.getByRole("button", { name: "Thêm nhãn" }).click();
  const newTag = page.locator('[data-tag-card="moi-ve"]');
  await expect(newTag).toBeVisible();
  await newTag.getByRole("button", { name: "Ngừng dùng" }).click();
  await confirm("Ngừng dùng");
  await expect(newTag.getByText("Đã ngừng dùng")).toBeVisible();
  await newTag.getByRole("button", { name: "Xóa" }).click();
  await confirm("Xóa");
  await expect(newTag).toHaveCount(0);

  for (const theme of ["light", "dark"]) {
    if (theme === "dark") {
      const account = page.getByRole("button", { name: /^(Tài khoản|Account)$/ });
      await account.click();
      await page.getByRole("button", { name: /Giao diện tối|Dark theme/ }).click();
      await page.keyboard.press("Escape");
    }
    await expect(page.locator(".admin-shell")).toHaveAttribute("data-admin-theme", theme);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  }
  if (info.project.name === "desktop") {
    await page.evaluate(() => localStorage.setItem("tori-locale", "en"));
    await page.reload();
    await expect(page.getByRole("heading", { name: "Brands & tags" })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  }
  expect(errors).toEqual([]);
  expect(badResponses).toEqual([]);
});

test("brands and tags are two tabs for the arrow keys, and a taken name or code is told at its field", async ({ page, baseURL }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  const login = await page.request.post("/api/auth/login", { headers: { origin: baseURL! }, data: { email: "delivery-admin@example.test", password: "aftercare-fixture" } });
  expect(login.ok()).toBe(true);
  await page.goto("/admin/brands");
  await page.getByRole("button", { name: "Add brand" }).click();
  const add = page.locator("form.admin-panel").first();
  const code = add.getByLabel(/^Brand code/);
  const name = add.getByLabel("Brand name");
  await code.fill("giant");
  await name.fill("Another name");
  await name.press("Enter");
  await expect(code).toBeFocused();
  await expect(code).toHaveAccessibleDescription("Brand code already exists.");
  await code.fill("giant-two");
  await name.fill("Giant");
  await name.press("Enter");
  await expect(name).toBeFocused();
  await expect(name).toHaveAccessibleDescription("Brand name already exists.");
  await expect(code).not.toHaveAttribute("aria-invalid");
  await page.getByRole("button", { name: /bell/ }).click();
  await page.getByRole("alertdialog", { name: "Discard what is not saved?" }).getByRole("button", { name: "Discard", exact: true }).click();
  const bell = page.locator("[data-brand-card=bell]");
  await bell.getByLabel("Brand name").fill("Giant");
  await bell.getByLabel("Brand name").press("Enter");
  await expect(bell.getByLabel("Brand name")).toHaveAccessibleDescription("This brand name already exists.");
  await expect(bell.getByRole("button", { name: "Delete" })).toBeDisabled();
  await expect(bell.getByText("1 product uses this entry. It cannot be deleted.")).toBeVisible();

  await page.getByRole("tab", { name: "Brands" }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Product tags" })).toBeFocused();
  await page.keyboard.press("Enter");
  await page.getByRole("alertdialog", { name: "Discard what is not saved?" }).getByRole("button", { name: "Discard", exact: true }).click();
  await expect(page.getByRole("tabpanel", { name: "Product tags" }).getByText("Tags are for the staff pages only; customers do not see them.")).toBeVisible();
});

test("admin validates bike size rules against overlaps and gaps before saving", async ({ page, baseURL }) => {
  const { errors, badResponses } = trackErrors(page);
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  let rules = [
    {
      size: "S",
      min_cm: 160,
      max_cm: 170,
      source_url: "https://www.giant-bicycles.com/us/escape-disc-2",
      chart_version: "2026-v1",
      region: "US",
      model_year: 2026,
      verified_on: "2026-12-25",
    },
    {
      size: "M",
      min_cm: 170,
      max_cm: 180,
      source_url: "https://www.giant-bicycles.com/us/escape-disc-2",
      chart_version: "2026-v1",
      region: "US",
      model_year: 2026,
      verified_on: "2026-12-25",
    },
  ];
  await page.route("**/*", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.origin !== baseURL) return route.abort();
    if (url.pathname === "/api/me") {
      return route.fulfill({ json: { email: "admin@example.test", role: "admin" } });
    }
    if (url.pathname === "/api/admin/size-rules") {
      return route.fulfill({
        json: [
          {
            slug: bikeSlug,
            name_vi: "Giant Escape Disc 2",
            name_en: "Giant Escape Disc 2",
            category: "city",
            lifecycle: "active",
            variant_sizes: ["L", "M", "S"],
            rule_count: rules.length,
          },
        ],
      });
    }
    if (url.pathname === `/api/admin/bikes/${bikeSlug}/size-rules`) {
      if (req.method() === "PUT") {
        rules = req.postDataJSON().rules;
      }
      return route.fulfill({
        json: {
          slug: bikeSlug,
          name_vi: "Giant Escape Disc 2",
          name_en: "Giant Escape Disc 2",
          variant_sizes: ["L", "M", "S"],
          rules,
        },
      });
    }
    return route.continue();
  });

  await page.goto("/admin/size-rules");
  await expect(page.getByRole("heading", { name: "Quy tắc chọn cỡ xe" })).toBeVisible();
  const row1 = page.locator('[data-size-rule-row="1"]');

  // Overlap blocked
  await row1.getByLabel("Từ (cm)").fill("168");
  await expect(page.getByRole("alert")).toContainText("chồng chéo");
  await expect(row1.getByLabel("Từ (cm)")).toHaveAccessibleDescription(/chồng chéo/);
  await expect(page.getByRole("button", { name: "Lưu bảng chọn cỡ" })).toBeDisabled();

  // Gap blocked
  await row1.getByLabel("Từ (cm)").fill("172");
  await expect(page.getByRole("alert")).toContainText("bị hở");
  await expect(page.getByRole("button", { name: "Lưu bảng chọn cỡ" })).toBeDisabled();

  // Contiguous range saves cleanly
  await row1.getByLabel("Từ (cm)").fill("170");
  await row1.getByLabel("Đến (cm)").fill("182");
  await page.getByRole("button", { name: "Lưu bảng chọn cỡ" }).click();
  await expect.poll(() => rules[1].max_cm).toBe(182);

  // A bike without rules starts without a source: it is typed in, never guessed
  rules = [];
  await page.reload();
  const source = page.getByLabel("URL nguồn");
  await expect(source).toHaveValue("");
  // Nor is the day: today would claim a check that nobody made
  await expect(page.getByLabel("Ngày xác minh")).toHaveValue("");
  await page.getByRole("button", { name: "Lấy từ cỡ phiên bản" }).click();
  await expect(page.getByRole("alert")).toContainText("URL nguồn");
  await expect(page.getByRole("button", { name: "Lưu bảng chọn cỡ" })).toBeDisabled();
  await source.fill("https://www.trekbikes.com/size-chart");
  await page.getByLabel("Ngày xác minh").fill("2026-12-20");
  await page.getByRole("button", { name: "Áp dụng nguồn này cho mọi dòng" }).click();
  // So are the heights; the sizes stand from small to large, whatever order the server sends
  const sizes = page.locator("[data-size-rule-row]").getByRole("combobox");
  const from = page.getByLabel("Từ (cm)");
  const to = page.getByLabel("Đến (cm)");
  await expect(sizes).toHaveCount(3);
  for (const [index, size] of ["S", "M", "L"].entries()) {
    await expect(sizes.nth(index)).toHaveValue(size);
    await expect(from.nth(index)).toHaveValue("");
    await expect(to.nth(index)).toHaveValue("");
  }
  await expect(page.getByRole("alert")).toContainText("Khoảng chiều cao của cỡ S không hợp lệ");
  await expect(page.getByRole("button", { name: "Lưu bảng chọn cỡ" })).toBeDisabled();
  // A row added by hand starts empty too, also after a row with heights
  await page.getByRole("button", { name: "Xóa dòng L" }).click();
  for (const [index, [min, max]] of [["160", "170"], ["170", "180"]].entries()) {
    await from.nth(index).fill(min);
    await to.nth(index).fill(max);
  }
  await page.getByRole("button", { name: "Thêm cỡ" }).click();
  await expect(sizes.nth(2)).toHaveValue("L");
  await expect(from.nth(2)).toHaveValue("");
  await expect(to.nth(2)).toHaveValue("");
  await expect(page.getByRole("button", { name: "Lưu bảng chọn cỡ" })).toBeDisabled();
  await from.nth(2).fill("180");
  await to.nth(2).fill("190");
  await page.getByRole("button", { name: "Lưu bảng chọn cỡ" }).click();
  await expect.poll(() => rules.map((rule) => rule.source_url)).toEqual(Array(3).fill("https://www.trekbikes.com/size-chart"));
  expect(rules.map((rule) => rule.verified_on)).toEqual(Array(3).fill("2026-12-20"));
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect(errors).toEqual([]);
  expect(badResponses).toEqual([]);
});

test("admin manages 3D hotspots, fit evidence withdrawal, and sees audit entries", async ({ page, baseURL }) => {
  const { errors, badResponses } = trackErrors(page);
  await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
  const glbPath = `/models/${bikeSlug}.glb`;
  let hotspots = [
    {
      id: 1,
      variant_id: 10,
      variant_sku: bikeSku,
      variant_size: "M",
      variant_finish: "Black",
      variant_revision: 1,
      revision: 1,
      media_id: 5,
      glb_path: glbPath,
      reviewed: true,
      reviewed_at: "2026-12-25T00:00:00Z",
      vi: "Baga sau",
      en: "Rear rack",
      interface: "rack_mount",
      position: [0.4, 0.7, 0.0],
      dimension: "40 mm",
      skus: [partSku],
      services: ["quick-check"],
    },
  ];
  let evidenceList = [
    {
      id: 42,
      interface: "handlebar_clamp",
      host_variant_id: 10,
      host_sku: bikeSku,
      host_product_slug: bikeSlug,
      host_name: "Giant Escape Disc 2",
      host_revision: 1,
      host_current_revision: 1,
      host_lot: "LOT-A",
      attachment_variant_id: 20,
      attachment_sku: partSku,
      attachment_product_slug: "jett-alloy-rear-rack",
      attachment_name: "Jett Alloy Rear Rack",
      attachment_revision: 1,
      attachment_current_revision: 1,
      attachment_lot: "LOT-B",
      verdict: "fits",
      verdict_reason: "interface_and_installation_verified",
      evidence: { dimensions: { kind: "inspected" } },
      withdrawn_at: null as string | null,
      withdrawal_reason: null as string | null,
      affected_order_count: 1,
    },
  ];

  await page.route("**/*", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.origin !== baseURL) return route.abort();
    if (url.pathname === "/api/me") {
      return route.fulfill({ json: { email: "admin@example.test", role: "admin" } });
    }
    if (url.pathname === "/api/admin/size-rules") {
      return route.fulfill({
        json: [
          {
            slug: bikeSlug,
            name_vi: "Giant Escape Disc 2",
            name_en: "Giant Escape Disc 2",
            category: "city",
            lifecycle: "active",
            variant_sizes: ["S", "M"],
            rule_count: 0,
          },
        ],
      });
    }
    if (url.pathname === `/api/admin/bikes/${bikeSlug}/hotspots` && req.method() === "GET") {
      return route.fulfill({
        json: {
          slug: bikeSlug,
          name_vi: "Giant Escape Disc 2",
          name_en: "Giant Escape Disc 2",
          variants: [{ id: 10, sku: bikeSku, size: "M", finish: "Black", revision: 1, archived: false }],
          media: [{ id: 5, version: "v1", finish_name: null, glb_path: glbPath, poster_path: "/cutouts/giant-escape-disc-2.webp", photo_reviewed: true, model_reviewed: true }],
          hotspots,
          part_options: [{ sku: partSku, product_slug: "jett-alloy-rear-rack", name_vi: "Baga sau Jett", name_en: "Jett Rear Rack", category: "rear-rack" }],
          service_options: [{ code: "quick-check", name_vi: "Kiểm tra nhanh", name_en: "Quick check", active: true }],
        },
      });
    }
    if (url.pathname === `/api/admin/bikes/${bikeSlug}/hotspots` && req.method() === "POST") {
      const body = req.postDataJSON();
      const created = {
        ...body,
        id: 2,
        variant_sku: bikeSku,
        variant_size: "M",
        variant_finish: "Black",
        variant_revision: 1,
        revision: 1,
        media_id: 5,
        reviewed_at: "2026-12-25T00:00:00Z",
      };
      hotspots = [...hotspots, created];
      return route.fulfill({ status: 201, json: created });
    }
    if (url.pathname.startsWith(`/api/admin/bikes/${bikeSlug}/hotspots/`) && req.method() === "DELETE") {
      const id = Number(url.pathname.split("/").pop());
      hotspots = hotspots.filter((spot) => spot.id !== id);
      return route.fulfill({ status: 204 });
    }
    if (url.pathname === "/api/admin/fit-rules" && req.method() === "GET") {
      return route.fulfill({ json: evidenceList });
    }
    if (url.pathname === "/api/admin/fit-rules/42/withdraw" && req.method() === "POST") {
      const body = req.postDataJSON();
      evidenceList = evidenceList.map((row) =>
        row.id === 42
          ? { ...row, withdrawn_at: "2026-12-25T10:00:00Z", withdrawal_reason: body.reason, verdict: "unknown" }
          : row,
      );
      return route.fulfill({ json: { withdrawn_at: "2026-12-25T10:00:00Z" } });
    }
    if (url.pathname === "/api/admin/audit") {
      return route.fulfill({
        json: {
          next_before: null,
          entries: [
            {
              id: 100,
              action: "brand.create",
              actor_id: "fc9aa5b0-6da9-4daf-8a83-56dace17bf45",
              actor_email: "admin@example.test",
              occurred_at: "2026-12-25T06:00:00Z",
              subject_id: "trek",
              store_id: null,
            },
            {
              id: 99,
              action: "size_rule.save",
              actor_id: "fc9aa5b0-6da9-4daf-8a83-56dace17bf45",
              actor_email: "admin@example.test",
              occurred_at: "2026-12-25T05:59:00Z",
              subject_id: bikeSlug,
              store_id: null,
            },
          ],
        },
      });
    }
    return route.continue();
  });

  // Hotspots CRUD
  await page.goto("/admin/hotspots");
  await expect(page.getByRole("heading", { name: "Điểm bấm trên xe 3D" })).toBeVisible();
  const list = page.getByRole("heading", { name: /Danh sách điểm bấm/ });
  const editor = page.getByRole("heading", { name: "Thêm điểm bấm 3D" });
  expect(await list.evaluate((heading) => Boolean(heading.compareDocumentPosition(document.querySelector("#hotspot-editor")!) & Node.DOCUMENT_POSITION_FOLLOWING))).toBe(true);
  await expect(editor).toBeVisible();
  const rackRow = page.getByRole("button", { name: "Sửa Baga sau", exact: true });
  await rackRow.press("Enter");
  await expect(page.getByRole("heading", { name: "Sửa điểm bấm #1" })).toBeFocused();
  await page.getByRole("button", { name: "Hủy sửa" }).press("Enter");
  await page.getByRole("button", { name: "Xem trước mô hình 3D" }).press("Enter");
  await page.getByRole("button", { name: "Baga sau", exact: true }).press("Enter");
  await expect(page.getByRole("heading", { name: "Sửa điểm bấm #1" })).toBeFocused();
  await expect(rackRow).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByLabel("Chú thích tiếng Anh")).toHaveValue("Rear rack");
  await page.getByRole("button", { name: "Hủy sửa" }).press("Enter");
  await expect(rackRow).toBeFocused();
  await page.getByRole("button", { name: "Ẩn mô hình 3D" }).press("Enter");
  await page.getByLabel("Chú thích tiếng Việt").fill("Ghi đông");
  await page.getByLabel("Chú thích tiếng Anh").fill("Handlebar");
  const part = page.getByRole("button", { name: /Baga sau Jett/ });
  await expect(part).toHaveCount(0);
  await page.getByText("Phụ tùng liên kết (0)", { exact: true }).press("Enter");
  await page.getByRole("searchbox", { name: /Tìm & thêm phụ tùng/ }).fill(partSku);
  await page.getByRole("button", { name: /Baga sau Jett/ }).click();
  await page.getByRole("button", { name: "Thêm điểm bấm" }).click();
  await expect(page.locator('[data-hotspot-id="2"]')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);

  // An edit moves focus to the form, and cancel returns to the same record.
  const edit = page.getByRole("button", { name: "Sửa Ghi đông", exact: true });
  await edit.press("Enter");
  await expect(page.getByRole("heading", { name: "Sửa điểm bấm #2" })).toBeFocused();
  await page.getByRole("button", { name: "Hủy sửa" }).press("Enter");
  await expect(edit).toBeFocused();
  await expect(page.locator('[data-hotspot-id="1"]')).toContainText("Dịch vụ: Kiểm tra nhanh");

  await page.locator('[data-hotspot-id="2"]').getByRole("button", { name: "Xóa" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Xóa" }).click();
  await expect(page.locator('[data-hotspot-id="2"]')).toHaveCount(0);

  const viewport = page.viewportSize()!;
  await page.addStyleTag({ content: "html { font-size: 200% !important; }" });
  for (const width of [390, 768, 1440]) {
    await page.setViewportSize({ width, height: viewport.height });
    const layout = await page.locator(".hotspots-page").evaluate((screen) => ({
      overflow: screen.scrollWidth - screen.clientWidth,
      right: screen.getBoundingClientRect().right,
    }));
    expect(layout.overflow, `content overflow at ${width}px`).toBeLessThanOrEqual(1);
    expect(layout.right).toBeLessThanOrEqual(width);
  }
  await page.setViewportSize(viewport);

  // Fit evidence withdrawal
  await page.goto("/admin/fit-evidence");
  await page.getByText("Cách thêm bằng chứng").click();
  await expect(page.getByText(/gửi kết quả kiểm tra lắp ráp, mã hàng và lô phụ kiện/i)).toBeVisible();
  const card = page.locator('[data-evidence-id="42"]');
  await expect(card).toBeVisible();
  await expect(card).toContainText("Vừa (Cửa hàng đã đo và lắp thử cặp này.)");
  await card.getByText("Xem bằng chứng").click();
  // No sources were recorded with it, so it stands as it is.
  await expect(card.getByText('"kind": "inspected"')).toBeVisible();
  await expect(card.getByText(/^1 đơn đang xử lý liên quan\. Thu hồi sẽ/)).toBeVisible();
  await card.getByRole("button", { name: "Xác nhận thu hồi" }).click();
  await expect(card.getByRole("alert")).toHaveText("Vui lòng nhập lý do thu hồi.");
  await card.getByLabel("Lý do thu hồi").fill("Lô phụ kiện thay đổi dung sai");
  await card.getByRole("button", { name: "Xác nhận thu hồi" }).click();
  await expect(card.getByText("Đã thu hồi", { exact: true })).toBeVisible();
  await expect(card).toContainText("Lô phụ kiện thay đổi dung sai");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);

  // Audit entries render with localized names
  await page.goto("/admin/audit");
  await expect(page.getByRole("listitem").getByText("Thêm thương hiệu", { exact: true })).toBeVisible();
  await expect(page.getByRole("listitem").getByText("Lưu quy tắc chọn cỡ", { exact: true })).toBeVisible();
  expect(errors).toEqual([]);
  expect(badResponses).toEqual([]);
});

test("brand names/logos match across cards and detail, and hotspots require existing media", async ({ page, baseURL }) => {
  const { errors, badResponses } = trackErrors(page);
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });

  let publicBrand: string | null = "Giant";
  const makeCard = (slug: string, name: string, brand: string | null) => ({
    kind: "bike",
    slug,
    category: "city",
    category_name: "Thành phố",
    name,
    brand,
    demo: false,
    poster_path: "/cutouts/giant-escape-disc-2.webp",
    from_price_vnd: 14_790_000,
    from_price_usd_minor: null,
    price_converted: false,
    sizes: ["S", "M"],
    usd_rate: null,
    available: 4,
  });
  const makeDetail = (slug: string, name: string, brand: string | null) => ({
    provenance: { brand: "Giant", price: { converted: false } },
    slug,
    name,
    brand,
    description: "",
    category: "city",
    category_name: "Thành phố",
    photos: [],
    specs: {},
    media: null,
    demo: false,
    usd_rate: null,
    card_limit_vnd: 50_000_000,
    variants: [
      {
        sku: bikeSku,
        options: { size: "M", finish: "Black" },
        size: "M",
        finish: "Black",
        paint_hex: "#111111",
        media: null,
        price_vnd: 14_790_000,
        purchasable: true,
        price_usd_minor: null,
        available: 4,
        pickup_only: true,
      },
    ],
  });

  await page.route("**/*", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.origin !== baseURL) return route.abort();
    if (url.pathname === "/api/me") {
      return route.fulfill({ json: { email: "admin@example.test", role: "admin" } });
    }
    if (url.pathname === "/api/catalogue/categories") {
      return route.fulfill({ json: [{ code: "city", name: "Thành phố" }] });
    }
    if (url.pathname === "/api/bikes") {
      return route.fulfill({ json: [makeCard(bikeSlug, "Escape Disc 2", publicBrand)] });
    }
    if (url.pathname === `/api/bikes/${bikeSlug}`) {
      return route.fulfill({ json: makeDetail(bikeSlug, "Escape Disc 2", publicBrand) });
    }
    if (url.pathname === `/api/products/${bikeSlug}/parts`) {
      return route.fulfill({ json: [] });
    }
    if (url.pathname === `/api/bikes/${bikeSlug}/size-rules`) {
      return route.fulfill({ json: [] });
    }
    if (url.pathname === `/api/products/${bikeSlug}/warranty`) {
      return route.fulfill({ json: [] });
    }
    if (url.pathname === `/api/chat/questions/${bikeSlug}`) {
      return route.fulfill({ json: [] });
    }
    if (url.pathname === `/api/products/${bikeSlug}/reviews`) {
      return route.fulfill({ json: { real: { count: 0, average: null }, samples: 0, items: [] } });
    }
    if (url.pathname === "/api/stock") {
      return route.fulfill({ json: [] });
    }
    if (url.pathname === "/api/admin/size-rules") {
      return route.fulfill({
        json: [
          {
            slug: bikeSlug,
            name_vi: "Giant Escape Disc 2",
            name_en: "Giant Escape Disc 2",
            category: "city",
            lifecycle: "active",
            variant_sizes: ["S", "M"],
            rule_count: 0,
          },
        ],
      });
    }
    if (url.pathname === `/api/admin/bikes/${bikeSlug}/hotspots` && req.method() === "GET") {
      return route.fulfill({
        json: {
          slug: bikeSlug,
          name_vi: "Giant Escape Disc 2",
          name_en: "Giant Escape Disc 2",
          variants: [{ id: 10, sku: bikeSku, size: "M", finish: "Black", revision: 1, archived: false }],
          media: [],
          hotspots: [],
          part_options: [],
          service_options: [],
        },
      });
    }
    return route.continue();
  });

  const model = page.locator(".bike-list-card .shop-tile h2");
  // Case 1: The catalogue combines brand and model. The detail still shows the logo.
  await page.goto("/bikes");
  await expect(model).toHaveText("Giant Escape Disc 2");
  await page.goto(`/bikes/${bikeSlug}`);
  await expect(page.locator(".product-maker .brand-mark img")).toHaveAttribute("src", "/brands/giant.svg");

  // Case 2: Case-only rename keeps logo
  publicBrand = "GIANT";
  await page.goto("/bikes");
  await expect(model).toHaveText("GIANT Escape Disc 2");
  await page.goto(`/bikes/${bikeSlug}`);
  await expect(page.locator(".product-maker .brand-mark img")).toHaveAttribute("src", "/brands/giant.svg");

  // Case 3: Actual rename shows new brand text on both card and detail (no stale logo)
  publicBrand = "Giant Vietnam";
  await page.goto("/bikes");
  await expect(model).toHaveText("Giant Vietnam Escape Disc 2");
  await page.goto(`/bikes/${bikeSlug}`);
  await expect(page.locator(".product-maker .brand-mark")).toHaveText("Giant Vietnam");
  await expect(page.locator(".product-maker .brand-mark img")).toHaveCount(0);

  // Case 4: Retired brand (null) stays hidden despite stale provenance.brand
  publicBrand = null;
  await page.goto("/bikes");
  await expect(model).toHaveText("Escape Disc 2");
  await page.goto(`/bikes/${bikeSlug}`);
  await expect(page.locator(".product-maker .brand-mark")).toBeEmpty();

  // Case 5: Hotspots screen disables submit and explains missing media when bike has no media
  await page.goto("/admin/hotspots");
  const blocker = page.getByText(/Gửi tệp GLB và mã hàng hoặc màu xe cho người quản lý triển khai/);
  await expect(blocker).toBeVisible();
  expect(await blocker.evaluate((notice) => Boolean(notice.compareDocumentPosition(document.querySelector("#hotspot-editor")!) & Node.DOCUMENT_POSITION_FOLLOWING))).toBe(true);
  await expect(page.getByRole("button", { name: "Xem trước mô hình 3D" })).toBeEnabled();
  await expect(page.getByRole("button", { name: "Thêm điểm bấm" })).toBeDisabled();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect(errors).toEqual([]);
  expect(badResponses).toEqual([]);
});

test("admin reaches every fit evidence record past the first 50", async ({ page }) => {
  let rows = Array.from({ length: 101 }, (_, index) => ({
    id: 200 - index,
    interface: "handlebar_clamp",
    host_variant_id: 10,
    host_sku: bikeSku,
    host_product_slug: bikeSlug,
    host_name: "Giant Escape Disc 2",
    host_revision: 1,
    host_current_revision: 1,
    host_lot: "LOT-B1",
    attachment_variant_id: 20,
    attachment_sku: partSku,
    attachment_product_slug: "jett-alloy-rear-rack",
    attachment_name: "Baga sau Jett",
    attachment_revision: 1,
    attachment_current_revision: 1,
    attachment_lot: "LOT-P1",
    verdict: "fits",
    verdict_reason: "measured",
    evidence: {},
    withdrawn_at: null as string | null,
    withdrawal_reason: null as string | null,
    affected_order_count: 0,
  }));
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route("**/api/admin/fit-rules?*", (route) => {
    const params = new URL(route.request().url()).searchParams;
    const offset = Number(params.get("offset") ?? 0);
    const found = params.get("status") === "withdrawn" ? rows.filter((row) => row.withdrawn_at) : rows;
    return route.fulfill({ json: found.slice(offset, offset + Number(params.get("limit") ?? 50)) });
  });
  await page.route("**/api/admin/fit-rules/150/withdraw", (route) => {
    const row = rows.find(({ id }) => id === 150)!;
    rows = [...rows.filter(({ id }) => id !== 150), { ...row, withdrawn_at: "2026-12-25T10:00:00Z", withdrawal_reason: "Sai lô" }];
    return route.fulfill({ json: { withdrawn_at: "2026-12-25T10:00:00Z" } });
  });

  await page.goto("/admin/fit-evidence");
  const cards = page.locator("[data-evidence-id]");
  const more = page.getByRole("button", { name: "Xem thêm" });
  await expect(cards).toHaveCount(50);
  await more.click();
  await expect(cards).toHaveCount(100);

  // Withdrawn from the second page, the record moves to the end and no other one is lost.
  const card = page.locator('[data-evidence-id="150"]');
  await card.getByText("Xem bằng chứng").click();
  await card.getByLabel("Lý do thu hồi").fill("Sai lô");
  await card.getByRole("button", { name: "Xác nhận thu hồi" }).click();
  await expect(card).toHaveCount(0);
  await more.click();
  await expect(cards).toHaveCount(101);
  await expect(more).toHaveCount(0);
  await expect(card.getByText("Đã thu hồi", { exact: true })).toBeVisible();

  await page.getByLabel("Trạng thái").selectOption("withdrawn");
  await expect(cards).toHaveCount(1);
  await expect(more).toHaveCount(0);
});


test("shows the default out-of-stock bike size range and wraps a long title", async ({ page }, info) => {
  const slug = "long-title-walk";
  const name = "Xe đạp " + "Đ".repeat(173);
  await page.route(`**/api/bikes/${slug}?*`, (route) => route.fulfill({ json: {
    slug, name, description: "", category: "city", category_name: "Thành phố",
    photos: [], specs: {}, media: null, provenance: {}, usd_rate: null,
    variants: [{ sku: "WALK-SIZE-M", options: { size: "m" }, size: "m", finish: null,
      media: null, price_vnd: 125000, price_usd_minor: null, available: 0 }],
  } }));
  await page.route(`**/api/bikes/${slug}/size-rules`, (route) => route.fulfill({ json: [{ size: "M", min_cm: 150, max_cm: 170 }] }));
  await page.goto(`/bikes/${slug}`);
  const title = page.getByRole("heading", { name, level: 1 });
  await expect(title).toBeVisible();
  await expect(title).toHaveCSS("overflow-wrap", "anywhere");
  await expect(page.locator(".product-buy")).toHaveCount(0);
  await expect(page.locator(".size-hint")).toContainText(/150.*170 cm/);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
  await page.screenshot({ path: info.outputPath("long-bike-title.png"), animations: "disabled" });
});
