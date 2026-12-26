export const policyLinks = [
  ["terms", { vi: "Điều khoản", en: "Terms" }],
  ["shipping", { vi: "Giao hàng", en: "Shipping" }],
  ["returns", { vi: "Đổi trả", en: "Returns" }],
  ["privacy", { vi: "Quyền riêng tư", en: "Privacy" }],
] as const;

export type PolicySlug = (typeof policyLinks)[number][0];

export const policyNavLabel = {
  vi: "Chính sách và điều khoản",
  en: "Policies and terms",
} as const;

export const checkoutPolicyLead = {
  vi: "Trước khi đặt đơn, hãy xem:",
  en: "Before you place an order, read:",
} as const;
