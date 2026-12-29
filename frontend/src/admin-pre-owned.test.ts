import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, test, vi } from "vitest";
import { PreOwnedDesk } from "./admin-pre-owned";

vi.mock("./staff-request", () => ({
  useAdminData: (path: string) => ({ data: path === "/admin/desk-stores" ? [{ id: 17, name_en: "Shop" }] : [] }),
}));

test("a linked draft starts without customer text or inspection outcomes", () => {
  const draft = { trade_in_id: "12345678", store_id: 17, bike: "Private bike", condition: "Private condition" };
  const html = renderToStaticMarkup(createElement(PreOwnedDesk, { locale: "en", admin: false, draft }));

  expect(html).toContain("Listing from trade-in 12345678");
  expect(html).not.toContain("Private bike");
  expect(html).not.toContain("Private condition");
  for (const part of ["frame", "brakes", "drivetrain", "wheels", "tyres"]) {
    const select = html.match(new RegExp(`<select[^>]*name="check_${part}"[^>]*>.*?</select>`))?.[0];
    expect(select).toMatch(/<select[^>]* required=""/);
    expect(select).toMatch(/<option[^>]*value=""[^>]* disabled=""[^>]* selected=""/);
  }
});
