// Finds what a customer types about a bike by plain words, in the browser. When in doubt it warns.

// A word typed without any accent matches too, except the words after "!": without accents they mean something else.
const danger = [
  // Brakes
  "phanh", "fanh", "thắng", "thawngs", "không ăn", "ko ăn", "!không dừng", "!ko dừng", "không dừng lại", "ko dừng lại", "không dừng được", "ko dừng được", "heo dầu",
  "brake", "brakes", "braking", "break", "breaks", "caliper", "calipers", "rotor", "rotors", "wont stop", "cant stop", "cannot stop", "can not stop", "not stop", "doesnt stop", "didnt stop",
  // Fork
  "phuộc", "phuột", "phuốc", "phuôc", "phuọc", "phuoocj", "giảm xóc", "giảm sóc", "nhún", "chảng ba", "chạc ba", "càng trước",
  "fork", "forks", "suspension", "shock", "shocks", "steerer",
  // Frame
  "khung", "sườn", "!gióng", "càng sau", "mối hàn", "!nứt", "bị nứt", "vết nứt", "gãy đôi",
  "frame", "frames", "weld", "welds", "crack", "cracks", "cracked", "top tube", "down tube", "seat tube", "head tube", "chainstay", "chainstays", "seatstay", "seatstays", "dropout", "dropouts", "in half",
];

// The same words with another meaning, compared without accents; a "thắng" typed in full is a month in none of them. "2 thang truoc" is two months ago, "2 thang truoc sau" two brakes.
const harmless = / (?:khung (?:gio|hinh|canh)|suon (?:doc|doi|nui)|chien thang|cau thang|thang may|(?:hang|moi|may|vai) thang|\d+ thang (?:nay|roi|qua|truoc)(?! (?:va |lan )?sau)) /g;

// A clause that says only that these parts are fine, or that they are not the fault.
const part = "(?:phanh|thang|phuoc|phuot|giam xoc|giam soc|khung|suon|brakes?|forks?|suspension|frame)(?: (?:truoc|sau|xe|dia))*";
const parts = `(?:(?:the|my|both|all|front|rear|disc|rim|bike) )*${part}(?:(?: va| and)?(?: (?:the|my|front|rear))* ${part})*`;
const fine = new RegExp(`^ (?:${[
  `${parts}(?: (?:thi|van|con|deu|cung|rat|hoan toan|dang|hoat dong))* (?:tot|okay|ok|binh thuong|khong sao|khong bi gi|khong van de gi|khong co van de gi)(?: (?:ca|het|nhe|a|nha|roi|lam))*`,
  `${parts}(?: (?:thi|deu|cung))* (?:van|con|van con) an(?: tot)?`,
  `khong phai(?: (?:do|tai|loi))? ${parts}`,
  `${parts}(?: (?:is|are|still|all|both|work|works|working|feel|feels|look|looks|perfectly|totally))* (?:fine|good|ok|okay|great|perfect|well|normally)`,
  `(?:(?:its|it is|there is|theres|there are) )?(?:nothing wrong with|no (?:problems?|issues?) with|not) ${parts}`,
].join("|")}) $`);
const namesPart = new RegExp(`^ (?:(?:chi|chi co|co|con|bi|only|just|the|my|a|front|rear) )*(?:${part}|xich|sen|lop|vo|banh|ruot|sam|yen|lip|dia|de|cup|tay lai|ghi dong|pedals?|ban dap|den|vanh|nan|chuong|chan chong|baga|chain|tyres?|tires?|wheels?|saddle|seat|gears?|derailleur|cassette|cranks?|lights?|bell|spokes?|handlebars?|rims?|hubs?|shifters?) `);

const fold = (text: string) => text.normalize("NFD").replace(/\p{M}/gu, "").replaceAll("đ", "d");
const tidy = (text: string) => ` ${text.replace(/['’]/g, "").replace(/[^\p{L}\p{N}]+/gu, " ").trim()} `;

function has(clause: string, terms: string[]) {
  const words = clause.trim().split(" ");
  return terms.some((term) => {
    const wanted = term.replace("!", "").split(" ");
    return words.some((_, start) => wanted.every((word, index) => words[start + index] === word || !term.startsWith("!") && words[start + index] === fold(word)));
  });
}

/** True when the text may tell of a fault of the brakes, the fork or the frame. */
export function unsafeToRide(text: string): boolean {
  const clauses = (text.normalize("NFC").toLowerCase().match(/[^.,;:!?\n]+[.,;:!?\n]*/g) ?? []).map((typed) => {
    const words = tidy(typed);
    // "ổn" is fine and "ồn" is noisy: only the accent tells.
    return { words, plain: fold(words.replaceAll(" ổn ", " okay ")), asks: typed.includes("?") };
  }).filter(({ words }) => words.trim());
  return clauses.some(({ words, plain, asks }, index) =>
    has(without(words), danger) && !(!asks && fine.test(plain) && clauses.slice(index + 1).every((later) => namesPart.test(later.plain))));
}

/** Takes out the harmless phrases; without accents the text keeps its length, so the places agree. */
function without(words: string) {
  let left = words;
  for (const { 0: phrase, index } of fold(words).matchAll(harmless)) {
    const end = index + phrase.length;
    const typed = words.slice(index, end);
    if (!typed.includes("thắng") || typed.includes("chiến")) left = left.slice(0, index) + " ".repeat(phrase.length) + left.slice(end);
  }
  return ` ${left.replace(/ +/g, " ").trim()} `;
}

const services: [code: string, terms: string[]][] = [
  ["fit-basics", ["đau lưng", "!đau cổ", "đau tay", "đau gối", "tê tay", "!mỏi", "tư thế", "tầm với", "yên cao", "yên thấp", "chỉnh yên", "back pain", "hurts", "numb", "uncomfortable", "posture", "reach", "too high", "too low", "saddle height"]],
  ["build-check", ["lắp ráp", "lắp xe", "ráp xe", "assemble", "assembly", "build"]],
  ["repair-assessment", ["hỏng", "hư", "gãy", "!bể", "!vỡ", "không biết", "broken", "broke", "bent", "snapped", "not sure", "dont know"]],
  ["ride-ready", ["rửa", "vệ sinh", "bôi trơn", "tra dầu", "!rỉ", "!gỉ", "rỉ sét", "gỉ sét", "!bẩn", "clean", "cleaning", "dirty", "wash", "lube", "rusty", "rust"]],
  ["quick-check", ["kiểm tra", "tổng quát", "sang số", "chuyển số", "nhảy số", "tuột xích", "xích", "lốp", "bơm", "xẹp", "check", "gear", "gears", "shifting", "chain", "tyre", "tire", "pressure"]],
];

/** One service on offer that fits the words, or none. */
export function suggestService(text: string, offered: string[]): string | undefined {
  const words = tidy(text.normalize("NFC").toLowerCase());
  const code = unsafeToRide(text) ? "repair-assessment" : services.find(([, terms]) => has(words, terms))?.[0];
  return offered.find((service) => service === code);
}
