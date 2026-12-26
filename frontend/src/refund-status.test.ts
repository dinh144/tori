import { expect, test } from "vitest";
import { refundNote } from "./refund-status";

test("a refund that is half done does not say that nothing was refunded", () => {
  const refunds = [{ amount_minor: 3, status: "succeeded" }, { amount_minor: 4, status: "due" }];
  expect(refundNote(refunds, String, "vi")).toEqual({ amount: "Bạn được hoàn 7, đã hoàn 3", how: expect.stringMatching(/^Phần còn lại chưa hoàn\. /) });
  expect(refundNote(refunds, String, "en")).toEqual({ amount: "You get 7 back, 3 is already refunded", how: expect.stringMatching(/^The rest is not refunded yet\. /) });
  expect(refundNote(refunds.slice(1), String, "vi")?.how).toMatch(/^Chưa hoàn tiền\. /);
  expect(refundNote(refunds, String, "en", true)?.how).toBe("The store sends what is not refunded yet back to the bank account you used.");
});
