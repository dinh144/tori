import { expect, test } from "vitest";
import { pagesFor, pageName } from "./admin-nav";
import { lowStock, pickupsToday } from "./admin-overview";

test("daily links and the page search share the role boundary", () => {
  const admin = pagesFor("admin");
  const staff = pagesFor("staff").flatMap(group => group.items.map(([path]) => path));
  expect(admin[0].items).toHaveLength(8);
  expect(admin.flatMap(group => group.items)).toHaveLength(41);
  expect(staff).toHaveLength(17);
  expect(staff).not.toContain("");
  expect(staff).toContain("orders");
  expect(staff).not.toContain("revenue");
  expect(staff).not.toContain("users");
  expect(pagesFor("customer")).toEqual([]);
  expect(pagesFor()).toEqual([]);
  expect(pageName("/admin", "vi")).toBe("Tổng quan");
  expect(pageName("/admin/pickup-queue?store=2", "en")).toBe("Pickup queue");
});

test("today counts each collection once, excluding earlier pickups and transfers", () => {
  const item = { order_id: "a", step: "collect", due_at: "2027-01-01T17:00:00Z" };
  expect(pickupsToday({ day: "2027-01-02", items: [
    item, item, { ...item, order_id: "b", due_at: "2027-01-01T16:59:59Z" },
    { ...item, order_id: "c", step: "dispatch" }, { ...item, order_id: "d", due_at: null },
  ] })).toBe(1);
});

test("low stock counts sold-out goods and says when the low level is off", () => {
  const stock = (count: number, low_threshold: number) => ({ items: Array(count).fill({}), low_threshold });
  expect(lowStock(stock(2, 3), stock(1, 3), false)).toEqual({ name: "Low or sold out", level: "low", n: 3, more: false });
  expect(lowStock(stock(0, 0), stock(50, 0), false)).toEqual({ name: "Sold out · Low level: Off", level: "zero", n: 50, more: true });
  expect(lowStock(stock(0, 0), stock(1, 0), true).name).toContain("Chưa bật");
  expect(lowStock(stock(2, 3), undefined, false).n).toBeUndefined();
});
