/** A typed price as digits: "30.000.000", "30tr", "1,5 triệu", "500k". Empty for no text, nothing for text that is no price. */
export function readPrice(text: string): string | undefined {
  const plain = text.toLowerCase().normalize("NFD").replace(/[\p{M}\s$₫]/gu, "").replaceAll("đ", "d");
  if (!plain) return "";
  const [, number, thousand, million] = /^([\d.,]+)(?:(k|nghin|ngan)|(tr|trieu|million))?(?:d|dong|vnd|usd)?$/.exec(plain) ?? [];
  if (!number) return undefined;
  const whole = /^\d+$|^\d{1,3}([.,])\d{3}(?:\1\d{3})*$/.test(number);
  // Part of a thousand or a million may follow one sign: 1,5 triệu.
  if (!whole && !((thousand || million) && /^\d+[.,]\d{1,2}$/.test(number))) return undefined;
  const amount = Math.round(Number(whole ? number.replace(/\D/g, "") : number.replace(",", ".")) * (million ? 1e6 : thousand ? 1e3 : 1));
  return amount < 1e15 ? String(amount) : undefined;
}

/** A typed height in centimetres: "170", "1.7", "1,7", "1m70" and "1m7" are all 170. Nothing for text that is no height, such as 5.7 in feet. */
export function readHeight(text: string): number | undefined {
  const plain = text.toLowerCase().replace(/\s/g, "").replace(",", ".");
  const [, metres, rest] = /^(\d)m(\d{1,2})(?:cm)?$/.exec(plain) ?? [];
  if (metres) return Number(metres) * 100 + Number(rest.padEnd(2, "0"));
  const [, number, unit] = /^(\d+(?:\.\d+)?)(cm|m)?$/.exec(plain) ?? [];
  // Nobody is under 3 cm, so such a number is in metres.
  const height = Number(number) * (unit === "m" || (!unit && Number(number) < 3) ? 100 : 1);
  return height >= 10 ? Math.round(height * 100) / 100 : undefined;
}
