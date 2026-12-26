// Finds what a customer types about a bike by plain words, in the browser. When in doubt it warns.
// It cannot know every way to describe a fault: the sentence that always stands beside the field covers the rest.

const stops = ["không", "ko", "k", "hok", "hông", "hổng", "hong", "chẳng", "chả"].flatMap((no) =>
  [`${no} ăn`, `${no} còn ăn`, `${no} có ăn`, `${no} chịu ăn`, `${no} dừng`, `${no} còn dừng`, `${no} chịu dừng`, `${no} thể dừng`, `${no} đứng lại`, `${no} chịu đứng`]);

// A word typed without any accent matches too, except the words after "!": without accents they mean something else.
const danger = [
  // Brakes
  ...stops, "phanh", "fanh", "thắng", "thăng", "thawngs", "mới dừng", "mới chịu dừng", "vẫn trôi", "cứ trôi", "lao tới", "bóp hết", "bóp mạnh", "bóp sâu", "giữ không nổi", "không giữ được", "heo dầu", "bố mòn", "mòn bố",
  "brake", "brakes", "braking", "brke", "break", "breaks", "caliper", "calipers", "rotor", "rotors", "pads", "lever", "levers", "hydraulic", "disc", "squeeze", "slow down", "slow it down", "not slow", "wont slow", "cant slow", "doesnt slow",
  "wont stop", "cant stop", "cannot stop", "can not stop", "not stop", "doesnt stop", "didnt stop",
  // Fork
  "phuộc", "fuộc", "phuột", "phuốc", "phuôc", "phuọc", "phuoocj", "giảm xóc", "giảm sóc", "nhún", "chảng ba", "chạc ba", "càng trước", "!giò trước",
  "fork", "forks", "suspension", "shock", "shocks", "steerer",
  // Frame
  "khung", "sườn", "gọng", "!gióng", "ống ngang", "càng sau", "càng xe", "mối hàn", "chỗ hàn", "!nứt", "bị nứt", "vết nứt", "gãy đôi", "gãy ngang", "gãy làm đôi", "gãy cổ",
  "frame", "frames", "weld", "welds", "crack", "cracks", "cracked", "top tube", "down tube", "seat tube", "head tube", "chainstay", "chainstays", "seatstay", "seatstays", "dropout", "dropouts", "in half", "in two", "split",
  // A crash can bend or crack any of them, and a bike that pulls to one side shows it
  "tai nạn", "bị đâm", "bị đụng", "bị tông", "bị té", "bị quẹt", "quẹt trúng", "té xe", "ngã xe", "bị ngã", "xiên", "ngoặt", "crash", "crashed", "hit by", "pulls to", "pulls hard", "to one side",
];

// These parts are often named without a fault ("a flat front wheel"), so they warn only next to a word that tells of one.
const loose = ["lỏng", "!rơ", "bị rơ", "lung lay", "lắc", "lệch", "cong", "méo", "gãy", "kẹt", "rớt", "!rơi", "sắp rơi", "bị rơi", "rơi ra", "bị mất", "sút ra", "tuột ra", "văng", "không chặt", "không siết", "không khóa",
  "loose", "play", "wobble", "wobbles", "wobbly", "wobbling", "shakes", "bent", "broken", "broke", "snapped", "missing", "stuck", "come off", "comes off", "came off", "coming off", "fall off", "falling off", "fell off", "fell out", "wont tighten", "not tight"];
const together: [parts: string[], faults: string[]][] = [
  // Steering
  [["tay lái", "ghi đông", "cổ xe", "cổ lái", "chén cổ", "pô tăng", "potang", "handlebar", "handlebars", "bars", "stem", "headset", "steering", "đầu xe", "tay cầm lái", "handelbar", "handelbars", "front end"],
    [...loose, "bị", "xoay", "!nặng", "lái nặng", "!cứng", "kêu", "không theo", "không quẹo", "rắc rắc", "notchy", "slip", "twist", "twists", "twisting", "turns", "spin", "spins", "locks", "slips", "shake", "shaking", "stiff", "heavy", "crooked", "clunk", "clunks", "clunking", "creaks"]],
  // Wheels
  [["bánh", "vành", "niềng", "trục", "căm", "tăm xe", "nan hoa", "moay ơ", "đùm", "wheel", "wheels", "axle", "axles", "quick release", "skewer", "spoke", "spokes", "hub", "hubs", "rim", "rims"],
    [...loose, "đảo", "vênh", "móp", "đứt", "buckled", "warped", "out of true"]],
  // Tyres
  [["lốp", "vỏ", "bánh", "tyre", "tyres", "tire", "tires", "sidewall"], ["phồng", "phù", "nổi cục", "cord", "!u", "bị u", "cục u", "!lồi", "lòi", "chửa", "lump", "bulge", "bulges", "bulging", "bubble", "swollen"]],
  // Brake discs, which share their name with the chainring
  [["đĩa", "dĩa"], ["cong", "vênh", "méo", "!cọ", "!xì", "xì dầu"]],
];

// The same words with another meaning, compared without accents; a "thắng" typed in full is a month in none of them. "2 thang truoc" is two months ago, "2 thang truoc sau" two brakes.
const harmless = / (?:khung (?:gio|hinh|canh)|suon (?:doc|doi|nui)|phu (?:hop|tung)|chien thang|cau thang|(?:di|bang|trong|vao) thang may|(?:hang|may|vai) thang|moi thang (?:di|chay)|mua \d+ thang(?= $)|lau khong dung|\d+ thang (?:nay|roi|qua|truoc)(?! (?:va |lan )?sau)) /g;

// A clause that says only that these parts are fine, that they are not the fault, or that asks for a job without one. Any further word keeps the warning.
const part = "(?:phanh|thang|phuoc|phuot|giam xoc|giam soc|khung|suon|brakes?|forks?|suspension|frame)(?: (?:truoc|sau|xe|dia))*";
const parts = `(?:(?:the|my|both|all|front|rear|disc|rim|bike) )*${part}(?:(?: va| and)?(?: (?:the|my|front|rear))* ${part})*`;
const size = "(?:size|small|medium|large|xs|s|m|l|xl|nhom|carbon|thep|titan|alumini?um|alloy|steel|titanium)";
const wish = "(?:(?:em|minh|toi|muon|can|nho|i|want|need|would like|please|to) )*";
const small = "(?:them|cai|a|an|the|my|new)";
const extras = "(?:baga|gio|decal|tem|khoa|chuong|den|gia|binh|nuoc|bottle|cage|racks?|locks?|basket|lights?|mudguards?|fenders?|bags?|stickers?|holder)";
const fine = new RegExp(`^ (?:${[
  `${parts}(?: (?:thi|van|con|deu|cung|rat|hoan toan|dang|hoat dong))* (?:tot|okay|ok|binh thuong|khong sao|khong bi gi|khong van de gi|khong co van de gi)(?: (?:ca|het|nhe|a|nha|roi|lam))*`,
  `${parts}(?: (?:thi|deu|cung))* (?:van|con|van con) an(?: tot)?`,
  `khong phai(?: (?:do|tai|loi))? ${parts}`,
  `${parts}(?: (?:is|are|still|all|both|work|works|working|feel|feels|look|looks|perfectly|totally))* (?:fine|good|ok|okay|great|perfect|well|normally)`,
  `${wish}(?:clean|wash|wipe|polish|lau|rua|ve sinh)(?: (?:sach|the|my))* (?:frame|khung|suon)(?: xe)?(?: (?:and|va) (?:lube|clean|oil|tra dau|boi tron) (?:(?:the|my) )?(?:chain|xich|sen))?`,
  `(?:(?:xe|bike|the|my|is|la|co|\\d+|cm|frame|khung) )*${size}(?: (?:xe|bike|is|la|\\d+|cm|frame|khung|${size}))*`,
  `${wish}(?:install|mount|fit|attach|put|add|gan|lap|dan)(?: ${small})*(?: ${extras})+(?: (?:on|to|vao|len|the|my))* (?:frame|fork|khung|suon)(?: xe)?`,
  `(?:(?:the|my) )?fork has (?:eyelets|mounts)`,
  `${wish}(?:nang cap (?:(?:len|sang) )?(?:phanh|thang) (?:dia|dau)|(?:upgrade|switch) to (?:(?:hydraulic|disc|rim) )*brakes)`,
  `${part}(?: nay)? mau (?:gi|nao) cung duoc`,
  `(?:i )?(?:take|took|taking|after) a (?:long |short )?break(?: from (?:riding|cycling))?`,
  `${wish}(?:son|doi)(?: lai)? (?:day |vo )?${part}(?: mau (?:khac|den|trang|do|xanh|vang|hong|bac|cam|tim|xam))(?: cho dep)?`,
  `(?:(?:its|it is|there is|theres|there are) )?(?:nothing wrong with|no (?:problems?|issues?) with|not) ${parts}`,
].join("|")}) $`);
const namesPart = new RegExp(`^ (?:(?:chi|chi co|co|con|bi|can|muon|chinh|thay|gan|only|just|need|want|new|longer|shorter|the|my|a|front|rear) )*(?:${part}|xich|sen|lop|vo|banh|ruot|sam|yen|lip|de|so|baga|grips|seatpost|cup|tay lai|ghi dong|pedals?|ban dap|den|vanh|nan|chuong|chan chong|chain|tyres?|tires?|wheels?|saddle|seat|gears?|derailleur|cassette|cranks?|lights?|bell|spokes?|handlebars?|rims?|hubs?|shifters?) `);

const fold = (text: string) => text.normalize("NFD").replace(/\p{M}/gu, "").replaceAll("đ", "d");
// Many people write "lõng" for "lỏng", so both accents count as one.
const oneAccent = (text: string) => text.normalize("NFD").replaceAll("\u0303", "\u0309").normalize("NFC");
const tidy = (text: string) => ` ${oneAccent(text).replace(/['’]/g, "").replace(/[^\p{L}\p{N}]+/gu, " ").trim()} `;

const single = (word: string) => word.replace(/(.)\1+/g, "$1");

/** Two letters changed places ("barke") or one typed twice ("brakess"); short words are too easily another word. */
function mistyped(typed: string, wanted: string) {
  if (wanted.length < 4 || Math.abs(typed.length - wanted.length) > 2) return false;
  let at = 0;
  while (at < wanted.length && typed[at] === wanted[at]) at++;
  return single(typed) === single(wanted) || typed === wanted.slice(0, at) + (wanted[at + 1] ?? "") + (wanted[at] ?? "") + wanted.slice(at + 2);
}

// Each term is prepared once, because this runs at every key.
const prepared = new Map<string, { typed: string; plain?: string }[]>();
function prepare(term: string) {
  let wanted = prepared.get(term);
  if (!wanted) prepared.set(term, wanted = oneAccent(term.replace("!", "")).split(" ").map((typed) => ({ typed, plain: term.startsWith("!") ? undefined : fold(typed) })));
  return wanted;
}

function has(clause: string, terms: string[]) {
  const words = clause.trim().split(" ").map((typed) => ({ typed, plain: fold(typed) }));
  return terms.some((term) => {
    const wanted = prepare(term);
    return words.some((_, start) => wanted.every(({ typed, plain }, index) => {
      const word = words[start + index];
      return !!word && (word.typed === typed || plain !== undefined && (word.typed === plain || word.plain !== plain && mistyped(word.plain, plain)));
    }));
  });
}

const dangerous = (words: string) => has(words, danger) || together.some(([parts, faults]) => has(words, parts) && has(words, faults));

/** True when the text seems to tell of a fault of the brakes, steering, wheels, fork or frame. False does not mean that the bike is safe. */
export function unsafeToRide(text: string): boolean {
  const clauses = (text.normalize("NFC").toLowerCase().match(/[^.,;:!?\n]+[.,;:!?\n]*/g) ?? []).map((typed) => {
    const words = tidy(typed);
    // "ổn" is fine and "ồn" is noisy: only the accent tells.
    return { words, plain: fold(words.replaceAll(" ổn ", " okay ")), asks: typed.includes("?") };
  }).filter(({ words }) => words.trim());
  return clauses.some(({ words, plain, asks }, index) =>
    dangerous(without(words)) && !(!asks && fine.test(plain) && clauses.slice(index + 1).every((later) => namesPart.test(later.plain))));
}

/** Takes out the harmless phrases; without accents the text keeps its length, so the places agree. */
function without(words: string) {
  // "thang máy" is a lift, "thang may" may be "thắng mấy".
  let left = words = words.replaceAll(" thang máy ", " ");
  for (const { 0: phrase, index } of fold(words).matchAll(harmless)) {
    const end = index + phrase.length;
    const typed = words.slice(index, end);
    if (!typed.includes("dừng") && (!typed.includes("thắng") || typed.includes("chiến"))) left = left.slice(0, index) + " ".repeat(phrase.length) + left.slice(end);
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
