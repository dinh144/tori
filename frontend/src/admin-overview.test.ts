import { expect, test } from "vitest";
import { pagesFor, pageName } from "./admin-nav";
import { pickupsToday } from "./admin-overview";

test("daily links and the page search share the role boundary", () => {
  const admin = pagesFor("admin");
  const staff = pagesFor("staff").flatMap(group => group.items.map(([path]) => path));
  expect(admin[0].items).toHaveLength(8);
  expect(admin.flatMap(group => group.items)).toHaveLength(41);
  expect(staff).toHaveLength(18);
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
