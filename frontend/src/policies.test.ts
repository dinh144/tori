import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { expect, test } from "vitest";

import { policyCopy } from "./policies";
import { policyLinks } from "./policy-links";
import { Privacy, privacyText } from "./privacy";

test("policyLinks exposes all four routes with bilingual labels", () => {
  expect(policyLinks.map(([path]) => path)).toEqual(["terms", "shipping", "returns", "privacy"]);
  for (const [, label] of policyLinks) {
    expect(label.vi.trim().length).toBeGreaterThan(0);
    expect(label.en.trim().length).toBeGreaterThan(0);
  }
});

test("terms, shipping, and returns copy match between Vietnamese and English", () => {
  for (const slug of ["terms", "shipping", "returns"] as const) {
    const { vi, en } = policyCopy[slug];
    expect(vi.title.trim().length).toBeGreaterThan(0);
    expect(en.title.trim().length).toBeGreaterThan(0);
    expect(vi.intro.trim().length).toBeGreaterThan(0);
    expect(en.intro.trim().length).toBeGreaterThan(0);
    expect(vi.sections.length).toBe(en.sections.length);
    for (let i = 0; i < vi.sections.length; i++) {
      expect(vi.sections[i][0].trim().length).toBeGreaterThan(0);
      expect(en.sections[i][0].trim().length).toBeGreaterThan(0);
      expect(vi.sections[i][1].length).toBe(en.sections[i][1].length);
    }
  }
});

test("privacy page keeps five sections and names every external recipient in both languages", () => {
  expect(privacyText.vi.sections.length).toBe(5);
  expect(privacyText.en.sections.length).toBe(5);
  for (const locale of ["vi", "en"] as const) {
    const recipients = privacyText[locale].sections[2][1].join(" ");
    for (const name of ["Stripe", "SePay", "Mailtrap", "Google", "Facebook", "Anthropic", "AI", "YouTube", "Vimeo"]) {
      expect(recipients).toContain(name);
    }
  }
  expect(privacyText.vi.sections[0][1].join(" ")).toContain("Mục vừa xem");
  expect(privacyText.en.sections[0][1].join(" ")).toContain("Recently viewed");
  expect(privacyText.vi.sections[0][1].join(" ")).toContain("Sổ địa chỉ");
  expect(privacyText.en.sections[0][1].join(" ")).toContain("Address book");
});

test("privacy leads with account controls and keeps every inventory item once", () => {
  for (const locale of ["vi", "en"] as const) {
    const html = renderToStaticMarkup(createElement(MemoryRouter, null, createElement(Privacy, { locale })));
    expect(html.match(/href="\/account\/security"/g)).toHaveLength(1);
    expect(html.indexOf('href="/account/security"')).toBeLessThan(html.indexOf('id="data-we-keep"'));
    expect(html.match(/href="#recipients"/g)).toHaveLength(2);
    expect(html.match(/href="#retention"/g)).toHaveLength(2);
    for (const item of privacyText[locale].sections[0][1]) {
      expect(html.split(item.replaceAll("'", "&#x27;"))).toHaveLength(2);
    }
    expect(html).not.toContain("SePay");
  }
});

test("privacy renders the test provider and names Gmail only for live delivery", () => {
  for (const [locale, disclosure] of [
    ["vi", "Thư của Tori đi qua một nhà cung cấp dịch vụ email. Khi bật gửi thư thật, nhà cung cấp là Gmail của Google."],
    ["en", "Tori uses a mail service provider. Once live delivery is enabled, that provider is Gmail by Google."],
  ] as const) {
    const html = renderToStaticMarkup(createElement(MemoryRouter, null, createElement(Privacy, { locale })));
    expect(html).toContain(disclosure);
    expect(html).toContain("Mailtrap");
    expect(html).not.toContain("[SMTP provider]");
  }
});

test("privacy says which chat texts go to the AI provider and that the filter can miss some", () => {
  const told = {
    vi: ["cả tin nhắn nhân viên đã trả lời", "cố bỏ thêm tên trên đơn hàng", "Số điện thoại, địa chỉ hay tên viết theo cách khác vẫn có thể lọt qua", "Thông tin viết theo cách khác và tên riêng vẫn có thể lọt qua"],
    en: ["the replies of staff in that chat", "tries to remove the name on your order", "A phone number, address or name typed in another form can still pass", "Details typed in another form and names can still pass"],
  };
  for (const locale of ["vi", "en"] as const) {
    const all = privacyText[locale].sections.flatMap(([, items]) => [...items]).join(" ");
    for (const words of told[locale]) expect(all).toContain(words);
  }
});

test("privacy says what popularity, delivery dates, the service date and counter sales rest on", () => {
  for (const [locale, facts] of [
    ["vi", ["số đơn đã trả tiền có sản phẩm đó", "dựa vào ngày giao của các đơn trước", "chỉ khi bạn bật gợi ý trong tài khoản", "Đơn mua tại quầy chỉ ghi tên hoặc số điện thoại"]],
    ["en", ["the paid orders with that product", "the delivery dates of past orders", "only when you turn suggestions on", "at the counter with only a name or phone number"]],
  ] as const) {
    const all = privacyText[locale].sections.flatMap(([, items]) => [...items]).join(" ");
    for (const fact of facts) expect(all).toContain(fact);
  }
});

test("privacy names the contact taken for a test ride, how it is counted and when it goes", () => {
  for (const [locale, word] of [["vi", "thử xe"], ["en", "test ride"]] as const) {
    const lines = privacyText[locale].sections.flatMap(([, items]) => [...items]).filter((line) => line.includes(word));
    expect(lines.length, locale).toBe(3);
  }
});

test("terms tell how late and how often each kind of visit can be moved or cancelled", () => {
  const rules = {
    vi: ["lịch thử xe trên web đến giờ hẹn, tối đa 3 lần", "lịch hẹn khác tự đổi được đến 24 giờ trước", "Lịch nào cũng hủy được đến giờ hẹn"],
    en: ["move a test ride online until it starts, at most 3 times", "any other visit online up to 24 hours before", "cancel any visit until it starts"],
  };
  for (const locale of ["vi", "en"] as const) {
    const text = policyCopy.terms[locale].sections.flatMap(([, items]) => [...items]).join(" ");
    for (const rule of rules[locale]) expect(text).toContain(rule);
  }
});

test("shipping sends to the Stores page for the opening hours, which are published there", () => {
  expect(policyCopy.shipping.vi.sections[1][1][0]).toContain("giờ mở cửa từng ngày có ở trang Cửa hàng");
  expect(policyCopy.shipping.en.sections[1][1][0]).toContain("their addresses, where published, and each day's opening hours are on the Stores page");
});

test("privacy tells how long backups stay and what holds up a deletion", () => {
  const [vi, en] = (["vi", "en"] as const).map((locale) => privacyText[locale].sections.flatMap(([, items]) => [...items]).join(" "));
  // backup.sh keeps the seven newest and the last one of each of the seven newest days.
  expect(vi).toContain("7 bản sao lưu mới nhất và bản cuối cùng của mỗi ngày trong 7 ngày gần nhất");
  expect(en).toContain("7 newest backups and the last one of each of the 7 newest days");
  // blockers() in account_deletion.py.
  expect(vi).toContain("có khoản thu cũ của chiếc xe cửa hàng đã nhận quay lại");
  expect(en).toContain("a trade-in credit for a bike the store already has came back");
});
