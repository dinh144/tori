import { readFileSync } from "node:fs";
import { expect, test } from "vitest";

import { fields, happened, kinds, pieces } from "./change-log-words";

const server = (file) => readFileSync(new URL(`../../backend/tori/${file}`, import.meta.url), "utf8");
const names = (type) => [...server("admin_audit.py").match(new RegExp(`^${type} = Literal\\[([^\\]]*)\\]`, "m"))[1].matchAll(/^ +"([\w.]+)",/gm)].map(([, name]) => name);
const entry = { actor_email: "an@example.test", action: "stock.adjust", store_id: 1, target: { vi: "Xe A (A-1)", en: "Bike A (A-1)" }, changes: { on_hand: [17, 15], lot: ["L1"] }, reason: "Đếm lại" };
const plain = (text) => text.replace(/[\u00a0\u202f]/g, " ");
const say = (change, locale = "vi") => plain(happened({ ...entry, reason: null, ...change }, locale));

test("every kind of change has a name and a sentence in both languages", () => {
  const known = names("AuditAction");
  expect(known.length).toBeGreaterThan(60);
  expect(known.filter((kind) => ![0, 1].every((at) => kinds[kind]?.name[at] && kinds[kind].says[at]))).toEqual([]);
  expect(Object.keys(kinds).filter((kind) => !known.includes(kind))).toEqual([]);
});

test("every value the log keeps has words in both languages", () => {
  const known = names("AuditField");
  expect(known.length).toBeGreaterThan(60);
  expect(known.filter((field) => ![0, 1].every((at) => fields[field]?.words[at]))).toEqual([]);
  expect(Object.keys(fields).filter((field) => !known.includes(field))).toEqual([]);
});

test("every state of the log has its own words", () => {
  const states = ["draft", "published", "archived", "cancelled_by_shop", "cancelled_by_customer", "checked_in", "no_show", "corrected", "completed", "ready_to_collect",
    "accepted", "refused", "sent_to_brand", "repaired", "requested", "approved", "rejected", "received", "exchanged", "due", "blocked", "needs_review", "succeeded", "preparing", "shipped", "delivered", "returning", "returned", "in_transit", "arrived"];
  for (const locale of ["vi", "en"]) for (const state of states) {
    const text = say({ action: "booking.action", changes: { state: ["booked", state] } }, locale);
    expect(text).not.toMatch(/_/);
    if (locale === "vi") expect(text).not.toContain(`thành ${state}`);
  }
});

test("a change reads as a sentence with names, both values and the reason", () => {
  expect(plain(happened(entry, "vi"))).toBe("an@example.test đã điều chỉnh tồn kho của Xe A (A-1): số lượng từ 17 thành 15; lô L1. Lý do: Đếm lại");
  expect(plain(happened(entry, "en"))).toBe("an@example.test adjusted the stock of Bike A (A-1): quantity from 17 to 15; lot L1. Reason: Đếm lại");
});

test("values are written the way the shop writes them", () => {
  expect(say({ action: "price.accept", changes: { price_vnd: [6500000, 5200000] } })).toContain("đã áp dụng giá đề xuất cho Xe A (A-1): giá từ 6.500.000 ₫ thành 5.200.000 ₫.");
  expect(say({ action: "service.edit", changes: { price_vnd: [90000, 120000], active: [true, false] } })).toContain("giá từ 90.000 ₫ thành 120.000 ₫; trạng thái từ đang dùng thành ngừng dùng");
  expect(say({ action: "repair.work", changes: { finished: [false] } })).toContain("tình trạng sửa chữa tạm dừng");
  expect(say({ action: "stock.adjust", changes: { lot: ["unverified"] } })).toContain("không có số lô");
  expect(say({ action: "discount.policy", target: null, changes: { cap_bps: [1500, 2000] } }, "en")).toBe("an@example.test changed the discount limit: limit from 15% to 20%.");
  expect(say({ action: "assistant.setting", target: null, changes: { daily_nanodollars: [7e9, null] } }, "en")).toContain("daily limit from US$7 to no limit");
  expect(say({ action: "support.hours", target: null, changes: { monday: ["08:00–17:00", null], holidays: [{ "2027-01-01": null }, { "2027-01-01": null, "2027-02-06": "09:00–12:00" }] } }, "en"))
    .toBe("an@example.test changed the support hours: Monday from 08:00–17:00 to closed; hours on Feb 6, 2027 from as usual to 09:00–12:00.");
  expect(say({ action: "workshop.day", target: null, changes: { day: ["2027-02-03"], intervals: [["08:00–12:00"], []] } }, "en")).toContain("day Feb 3, 2027; hours from 08:00–12:00 to closed");
  expect(say({ action: "delivery.coverage", changes: { service_days: [[0, 2], [0, 2, 6]] } }, "vi")).toContain("ngày giao từ thứ Hai, thứ Tư thành thứ Hai, thứ Tư, Chủ nhật");
  expect(say({ action: "pickup.slot", target: null, changes: { starts_at: ["2027-02-03T02:00:00+00:00"] } }, "en")).toContain("9:00 AM");
  expect(say({ action: "role.change", target: null, person_email: "binh@example.test", changes: { role: ["customer", "staff"], store: [null, { vi: "Hà Nội", en: "Hanoi" }] } }, "en"))
    .toBe("an@example.test changed the role of binh@example.test: role from customer to staff; store from none to Hanoi.");
});

test("a deleted account is not named again, by its address or its reason", () => {
  const gone = "deleted-fc9aa5b0-6da9-4daf-8a83-56dace17bf45@deleted.invalid";
  const text = say({ action: "role.change", actor_email: gone, target: null, person_email: gone, changes: { role: ["staff", "customer"] }, reason: "[deleted]" }, "en");
  expect(text).toBe("a deleted account changed the role of a deleted account: role from staff to customer. The reason was removed with the account.");
});

test("an older entry stays a sentence and claims no values", () => {
  expect(say({ action: "discount.policy", target: null, changes: null })).toBe("an@example.test đã đổi giới hạn giảm giá.");
  expect(say({ action: "product.edit", target: null, changes: null }, "en")).toBe("an@example.test edited a product.");
  expect(say({ action: "future.action", target: null, changes: { odd: [1, 2] } }, "en")).toBe("an@example.test: future.action.");
});

test("a text in the other language says so, and the sentence stays whole", () => {
  const change = { ...entry, action: "launch.create", target: { vi: "Áo mưa", en: "Rain cape" }, changes: { name_en: ["Rain cape"], name_vi: ["Áo mưa"], intro_vi: ["Che cả người", "Che xe"] } };
  for (const [locale, foreign] of [["en", ["“Áo mưa”", "“Che cả người”", "“Che xe”"]], ["vi", ["“Rain cape”"]]]) {
    const parts = pieces(change, locale);
    expect(parts.map(({ text }) => text).join("")).toBe(happened(change, locale));
    expect(parts.filter(({ lang }) => lang).map(({ text }) => text)).toEqual(foreign);
    expect(parts.at(-1)).toEqual({ text: "Đếm lại" });
  }
});

test("a name without an English version is marked as Vietnamese on the English page", () => {
  const change = { ...entry, action: "knowledge.answer", target: { vi: "Mượn xe chụp ảnh", en: "Mượn xe chụp ảnh" }, changes: { question_count: [2, 1] } };
  const marked = (locale) => pieces(change, locale).filter(({ lang }) => lang);
  expect(marked("en")).toEqual([{ text: "Mượn xe chụp ảnh", lang: "vi" }]);
  expect(marked("vi")).toEqual([]);
  expect(pieces(change, "en").map(({ text }) => text).join("")).toBe(happened(change, "en"));
  expect(pieces({ ...change, target: { vi: "Trek Marlin 6", en: "Trek Marlin 6" } }, "en").filter(({ lang }) => lang)).toEqual([]);
});

const makerNote = { vi: "", en: "Fixture note", source_url: "https://maker.example.test/old", accessed_on: "2026-12-27" };

test("maker-note audit shows source and date corrections without unchanged copy", () => {
  const source = { action: "product.edit", changes: { assembly: [makerNote, { ...makerNote, source_url: "https://maker.example.test/new" }] } };
  expect(say(source, "en")).toContain("assembly notes — maker’s link from “https://maker.example.test/old” to “https://maker.example.test/new”");
  expect(say(source, "vi")).toContain("ghi chú lắp ráp — liên kết của hãng từ “https://maker.example.test/old” thành “https://maker.example.test/new”");
  expect(say(source, "en")).not.toContain(makerNote.en);
  const date = { ...source, changes: { assembly: [makerNote, { ...makerNote, accessed_on: "2026-12-28" }] } };
  expect(say(date, "en")).toContain("assembly notes — date checked from Dec 27, 2026 to Dec 28, 2026");
  expect(say(date, "en")).not.toContain(makerNote.source_url);
});

test("maker-note audit keeps an edit visible and language-tagged in the other locale", () => {
  for (const [key, locale, text, label] of [
    ["en", "vi", "Updated fixture", "đồ trong hộp — nội dung tiếng Anh"],
    ["vi", "en", "Nội dung đã sửa", "box contents — Vietnamese text"],
  ]) {
    const change = { ...entry, action: "product.edit", changes: { box_contents: [makerNote, { ...makerNote, [key]: text }] } };
    const parts = pieces(change, locale);
    expect(parts.map((part) => part.text).join("")).toBe(happened(change, locale));
    expect(parts.filter((part) => part.lang)).toContainEqual({ text: `“${text}”`, lang: key });
    expect(say(change, locale)).toContain(label);
    expect(say(change, locale)).not.toContain(makerNote.source_url);
  }
});

test("one day is not one days", () => {
  const days = (count, locale) => say({ action: "delivery.coverage", changes: { lead_days: [count] } }, locale);
  expect(days(1, "en")).toContain("lead time 1 day.");
  expect(days(2, "en")).toContain("lead time 2 days.");
  expect(days(1, "vi")).toContain("thời gian chuẩn bị 1 ngày.");
});

test("a staff two-step reset names the action and the account in both languages", () => {
  const change = { action: "staff.two_step_reset", person_email: "staff@example.test" };
  expect(say(change, "en")).toContain("reset two-step verification for staff@example.test");
  expect(say(change, "vi")).toContain("đã đặt lại xác minh hai bước cho staff@example.test");
});
