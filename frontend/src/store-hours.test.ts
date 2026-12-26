import { expect, test } from "vitest";
import { dayHours, openText, type StoreDay } from "./store-hours";

const days: StoreDay[] = [
  { day: "2026-12-25", intervals: [[480, 690], [780, 1020]] },
  { day: "2026-12-26", intervals: [] },
  { day: "2026-12-27", intervals: null },
  { day: "2026-12-28", intervals: [[540, 720]] },
];
const at = (time: string) => openText(days, new Date(`${time}:00+07:00`), "en");

test("a store is open inside its hours, on the clock of Vietnam", () => {
  expect(at("2026-12-25T08:00")).toBe("Open until 11:30");
  expect(at("2026-12-25T07:59")).toBe("Closed, opens 08:00 today");
  expect(at("2026-12-25T11:30")).toBe("Closed, opens 13:00 today");
});

test("a closed store names its next opening, over closed and unplanned days", () => {
  expect(at("2026-12-25T17:00")).toMatch(/^Closed, opens 09:00 Monday/);
  expect(at("2026-12-26T10:00")).toMatch(/^Closed, opens 09:00 Monday/);
  expect(at("2026-12-28T12:00")).toBe("No opening hours planned");
  expect(openText(days, new Date("2026-12-26T03:00:00Z"), "vi")).toMatch(/^Đang đóng cửa, mở lại 09:00 Thứ Hai/);
});

test("a day says its hours, that it is closed, or that nobody planned it", () => {
  expect(days.map((day) => dayHours(day, "vi"))).toEqual(["08:00–11:30, 13:00–17:00", "Đóng cửa", "Chưa có lịch", "09:00–12:00"]);
});
