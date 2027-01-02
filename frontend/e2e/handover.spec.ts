import { test, expect } from "@playwright/test";
import type { Cart } from "../src/api";

const bike = "c72ab860-582c-44a0-a838-62ca74cc8fec";
const order = "e0af9251-d199-4575-b2ca-59a20ae39ab2";
const card = {
  bike_unit_id: bike, order_id: order, sku: "TORI-GIANT-ESCAPE-DISC-2-3", ordinal: 1, name: "Giant Escape Disc 2", active: true,
  size: "M", finish: "Asphalt Green", revision: 2, lot: "B12", received_at: "2026-12-01",
  media: null,
  events: [], notices: [],
  // A withdrawn request leaves the bike in use.
  returns: [{ status: "withdrawn", requested_at: "2026-12-02", unit_id: bike }],
};

for (const colorScheme of ["light", "dark"] as const) {
  test("bike history and keyboard part selection " + colorScheme, async ({page}) => {
    const vi = colorScheme === "dark";
    await page.addInitScript(v => localStorage.setItem("tori-locale", v ? "vi" : "en"), vi);
    await page.emulateMedia({colorScheme, reducedMotion:"reduce"});
    await page.route("**/api/me/bikes", r => r.fulfill({json:[card]}));
    await page.route("**/api/orders/*/handover", r => r.fulfill({json:[card]}));
    await page.route("**/api/me/bikes/*/parts?*", r => r.fulfill({json:[{
      id:1, vi:"Van", en:"Valve", interface:"valve", position:null, dimension:null,
      options:[{sku:"TORI-GIANT-CONTROL-MINI-ROAD-1", previews:[], available:true, result:"unknown", reason:"inspection_required", specification:"fits_by_specification"}], services:[],
    }]}));
    const cart: Cart = {checkout_id:order,revision:3,usd_rate:null,lines:[],services:[]};
    await page.route("**/api/cart", r => r.fulfill({json:cart}));
    await page.route("**/api/me/bikes/*/items", r => {
      expect(r.request().postDataJSON()).toEqual({checkout_id:order,revision:3,sku:"TORI-GIANT-CONTROL-MINI-ROAD-1",loose:true});
      cart.revision++;
      cart.lines.push({bike_unit_id:bike,sku:"TORI-GIANT-CONTROL-MINI-ROAD-1",product_slug:null,name_en:null,name_vi:null,options:{finish:"Black"},quantity:1,unit_vnd:399000,unit_usd_minor:null,includes_bike:false,stock:[{store_id:1,available:2}]});
      return r.fulfill({status:201,json:cart});
    });
    await page.route("**/api/cart/lines/TORI-GIANT-CONTROL-MINI-ROAD-1?*", r => {
      expect(r.request().method()).toBe("DELETE");
      const params = new URL(r.request().url()).searchParams;
      expect(params.get("checkout_id")).toBe(order);
      expect(params.get("revision")).toBe("4");
      cart.revision++;
      cart.lines = [];
      return r.fulfill({json:cart});
    });
    await page.goto("/me/bikes");
    await expect(page.getByText(`TORI-GIANT-ESCAPE-DISC-2-3 · #1 · ${vi ? "Cỡ M, Asphalt Green" : "Size M, Asphalt Green"}`, {exact:true})).toBeVisible();
    await page.getByRole("button",{name:vi?"Van":"Valve",exact:true}).press("Enter");
    await expect(page.getByText(vi?/loại van/:/valve type/)).toBeVisible();
    // Before inspection staff see only the specification line, no verdict and no store check.
    await expect(page.getByText(vi ? "Theo thông số: hợp" : "By specification: fits", {exact:true})).toBeVisible();
    await expect(page.getByText(vi ? /Cần kiểm tra|cần kiểm tra tại cửa hàng/ : /Check required|check at the store/)).toHaveCount(0);
    await page.getByRole("button",{name:vi?/Thêm vào giỏ/:/Add loose/}).first().press("Enter");
    await expect(page.getByText(vi?/Đã thêm sản phẩm/:/Item added/)).toBeVisible();
    await expect(page.locator(".cart-trigger")).toHaveAccessibleName(vi ? "Giỏ hàng (1)" : "Cart (1)");
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    await page.getByRole("link",{name:vi?"Phiếu bàn giao":"Handover Card"}).press("Enter");
    await expect(page.getByRole("heading",{name:"Giant Escape Disc 2"})).toBeVisible();
    await expect(page.getByText(vi ? "Chưa có xác nhận lắp đặt." : "Installation unconfirmed.")).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    await page.goto("/cart");
    await expect(page.getByRole("button",{name:vi?/Tăng số lượng: TORI-GIANT-CONTROL-MINI-ROAD-1/:/Increase quantity: TORI-GIANT-CONTROL-MINI-ROAD-1/})).toBeDisabled();
    await page.getByRole("button",{name:vi?/Xóa: TORI-GIANT-CONTROL-MINI-ROAD-1/:/Remove: TORI-GIANT-CONTROL-MINI-ROAD-1/}).click();
    await expect(page.locator(".cart-trigger")).toHaveAccessibleName(vi ? "Giỏ hàng (0)" : "Cart (0)");
  });
}

for (const colorScheme of ["light", "dark"] as const) {
  test("staff record a later part on its linked bike " + colorScheme, async ({page}) => {
    await page.emulateMedia({colorScheme, reducedMotion:"reduce"});
    await page.route("**/api/me", r => r.fulfill({json:{email:"staff@example.test",role:"staff"}}));
    await page.route("**/api/admin/orders/" + order, r => r.fulfill({json:{
      id:order, state:"kept", payment_reviews:[], operator_store_id:1, shipments:[], transfers:[], returns:[], pickup:null,
      units:[{id:"part-unit", sku:"TORI-SHIMANO-PD-R550-1", size:null, name:"Shimano PD-R550", disposition:"active",
        owned_bike:{id:bike, sku:"TORI-GIANT-ESCAPE-DISC-2-3", last_event_id:7}}],
    }}));
    await page.route("**/api/admin/orders/*/handover", r => {
      expect(r.request().postDataJSON()).toEqual({kind:"installed",bike_unit_id:bike,unit_id:"part-unit",previous:7,position:"pedal"});
      return r.fulfill({status:201,json:{id:8}});
    });
    await page.goto("/admin/orders/" + order);
    await expect(page.getByLabel("Vị trí lắp")).toHaveAccessibleDescription("Đừng ghi tên hay số điện thoại của khách.");
    await page.getByLabel("Vị trí lắp").fill("pedal");
    await page.getByRole("button",{name:"Ghi nhận lắp đặt"}).press("Enter");
    await expect(page.getByRole("region", { name: "Thông báo" }).getByText("Đã lưu thay đổi.")).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  });

  test("staff record a loose unit " + colorScheme, async ({page}) => {
    await page.emulateMedia({colorScheme, reducedMotion:"reduce"});
    await page.route("**/api/me", r => r.fulfill({json:{email:"staff@example.test",role:"staff"}}));
    await page.route("**/api/admin/orders/" + order, r => r.fulfill({json:{
      id:order, state:"kept", payment_reviews:[], operator_store_id:1, shipments:[], transfers:[], returns:[], pickup:null,
      units:[{id:bike, sku:"TORI-GIANT-ESCAPE-DISC-2-3", size:"M", name:"Giant Escape Disc 2", last_event_id:7, disposition:"active", can_hand_over:true},
        {id:"part-unit", sku:"TORI-WAHOO-RPM-CADENCE-SENSOR-1", size:null,name:"Wahoo RPM Cadence Sensor", disposition:"active", can_hand_over:true}],
    }}));
    await page.route("**/api/admin/orders/*/handover", r => {
      expect(r.request().postDataJSON()).toEqual({kind:"loose",bike_unit_id:bike,unit_id:"part-unit",previous:7});
      return r.fulfill({status:201,json:{id:8}});
    });
    await page.goto("/admin/orders/" + order);
    const bikeRow = page.getByRole("listitem").filter({ hasText: "Giant Escape Disc 2" });
    await expect(bikeRow.getByText("TORI-GIANT-ESCAPE-DISC-2-3 · Cỡ M", { exact: true })).toBeVisible();
    for (const [work, field] of [["installed", "Vị trí lắp"], ["replacement", "Mã xác nhận đồng ý"]]) {
      await page.getByLabel("Thực tế bàn giao").selectOption(work);
      await expect(page.getByLabel(field)).toHaveAccessibleDescription("Đừng ghi tên hay số điện thoại của khách.");
    }
    await page.getByLabel("Thực tế bàn giao").selectOption("loose");
    await page.getByRole("button",{name:"Ghi nhận bàn giao"}).press("Enter");
    await expect(page.getByRole("region", { name: "Thông báo" }).getByText("Đã lưu thay đổi.")).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  });
}

test("a bike without a lot shows no revision and lot line", async ({page}) => {
  await page.route("**/api/me/bikes", r => r.fulfill({json:[{...card, lot:"unverified"}, {...card, bike_unit_id:order, revision:null, lot:"B12"}]}));
  await page.route("**/api/me/bikes/*/parts?*", r => r.fulfill({json:[]}));
  await page.goto("/me/bikes");
  await expect(page.locator(".bike-record-facts p").filter({hasText: /Phiên bản|Lô/})).toHaveText(["Lô B12"]);
});

test("handover distinguishes inspection from installation and retries without revealing a refused record", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.emulateMedia({ reducedMotion: "reduce", colorScheme: "dark" });
  let status = 503;
  await page.route(/\/api\/orders\/[^/]+\/handover(?:\?v=\d+)?$/, (route) => status !== 200
    ? route.fulfill({ status })
    : route.fulfill({ json: [{ ...card, serial: "FRAME-25", events: [
      { id: 1, kind: "inspection", sku: "ESCAPE", lot: "unverified", recorded_at: "2026-12-02" },
    ] }] }));
  const path = "/orders/" + order;
  await page.goto(path + "/handover");
  const main = page.locator("main");
  await expect(main.getByRole("alert")).toHaveText("Could not load the handover record.");
  status = 200;
  await main.getByRole("button", { name: "Try again" }).press("Enter");
  await expect(main.getByText("FRAME-25")).toBeVisible();
  await expect(main.getByText("Installation unconfirmed.")).toBeVisible();
  await expect(main.getByText("Inspection", { exact: true })).toBeVisible();
  await expect(main.getByRole("link", { name: "View order" })).toHaveAttribute("href", path);
  await expect(main.getByRole("link", { name: "Claim a guest order" })).toHaveCount(0);
  status = 404;
  await page.reload();
  await expect(main.getByRole("alert")).toHaveText("You cannot view this record.");
  await expect(main.getByText("FRAME-25")).toHaveCount(0);
});

test("my bikes shows an open bike return before warranty and refuses parts while it is open", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  let requests = 0;
  await page.route("**/api/me/bikes", (route) => route.fulfill({ json: [{ ...card, returns: [
    { status: "requested", unit_id: bike, requested_at: "2026-12-02" },
  ] }] }));
  await page.route("**/api/me/bikes/*/parts?*", (route) => {
    requests += 1;
    return route.fulfill({ json: [] });
  });
  await page.goto("/me/bikes");
  const row = page.locator(".bike-record");
  const returned = row.getByText("Return · Requested");
  await expect(returned).toBeVisible();
  const warranty = row.getByRole("link", { name: "Warranty and warranty requests" });
  await expect(warranty).toHaveAttribute("href", "/orders/" + order);
  expect((await returned.boundingBox())!.y).toBeLessThan((await warranty.boundingBox())!.y);
  await expect(row.getByRole("button", { name: /Add loose/ })).toHaveCount(0);
  expect(requests).toBe(0);
});
