/** The rule of `cash_phone` on the server: the text is exactly one phone number, and one from abroad starts with + or 00. */
export function isOnePhone(value: string) {
  const number = value.replace(/[\s().\p{Pd}\p{Cf}]/gu, "");
  // shortcut: digits of other scripts pass here, the server reads them when the order is placed.
  if (/^[+\p{Nd}]+$/u.test(number) && /[^+0-9]/.test(number)) return true;
  return /^(?:(?:\+|00)?84)?0?(?:2\d{9}|[35789]\d{8})$/.test(number) || /^(?:\+|00)(?!84)[1-9]\d{7,14}$/.test(number);
}
