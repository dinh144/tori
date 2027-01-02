import type { Locale } from "./api";

// Makers name the parts in Vietnamese, in English or in both ("Yên/Saddle"). Each row: Vietnamese, English, other ways of writing it.
const names: string[][] = [
  ["Kích cỡ", "Sizes"], ["Màu sắc", "Colours", "Colors"], ["Sơn", "Paint"], ["Mẫu", "Model"], ["Tên mẫu trước đây", "Previous model name"], ["Đời xe", "Generation"], ["Năm", "Year"],
  ["Kiểu đi", "World"], ["Dáng xe", "Style"], ["Hợp nhất với", "Best for"], ["Chất liệu", "Material"], ["Thông tin sản phẩm", "Product Details"], ["Mã sản phẩm", "Product codes"],
  ["Khung", "Frame", "Khung xe", "Chất liệu khung"], ["Khung chính", "Main Frame"], ["Khung sau", "Rear Frame"], ["Khung và phuộc", "Frameset"],
  ["Phuộc", "Fork", "Phuộc trước"], ["Phuộc nhún trước", "Suspension Fork"], ["Mẫu phuộc nhún", "Suspension Fork Model"], ["Hãng phuộc nhún", "Suspension Brand"], ["Giảm xóc", "Suspension"], ["Phuộc sau", "Rear Shock", "Shock Absorber", "Shock"],
  ["Ghi đông", "Handlebar", "Tay lái"], ["Khu vực lái", "Cockpit"], ["Pô tăng", "Stem", "Cổ lái"], ["Tay nắm", "Grips", "Bao tay nắm", "Bao tay"], ["Dây quấn ghi đông", "Handlebar Tape", "Dây quấn", "Dây quấn tay lái"], ["Bộ điều khiển trên ghi đông", "Handlebar Control"],
  ["Chén cổ", "Headset", "Bạc đạn cổ"], ["Nắp chén cổ", "Top cap"], ["Vòng đệm cổ", "Spacer"],
  ["Yên", "Saddle", "Yên xe"], ["Cốt yên", "Seatpost", "Cọc yên"], ["Kẹp cốt yên", "Seatpost Clamp", "Seatclamp"], ["Cốt yên nâng hạ", "Dropper Post"], ["Kẹp bản lề", "Hinge Clamps"],
  ["Bàn đạp", "Pedals"], ["Bộ truyền động", "Drivetrain"], ["Số tốc độ", "Speed"], ["Số cấp số", "Number of gears"], ["Tay đề", "Shifters", "Shift Lever"], ["Tay đề và tay phanh", "Shift-/ Brake Lever"],
  ["Đề trước", "Front Derailleur", "Chuyển dĩa"], ["Đề sau", "Rear Derailleur", "Chuyển líp", "Gạt líp sau", "Củ đề sau"], ["Bộ đề", "Derailleur"], ["Hãng đề sau", "Rear Derailleur Brand"], ["Loại đề sau", "Rear Derailleur Type"], ["Mẫu đề sau", "Rear Derailleur Model"], ["Pat đề", "Derailleur hanger", "Pat đề (Transmission hanger)"], ["Dẫn cáp", "Cable guide"],
  ["Giò đĩa", "Crankset", "Giò dĩa", "Giò đạp", "Chainset", "Crank"], ["Đĩa xích", "Chainring"], ["Số đĩa xích", "Number of Chainrings"], ["Cỡ đĩa xích tối đa", "Max Chainring Size"], ["Chắn xích", "Chainguard"], ["Trục giữa", "Bottom Bracket", "B.B", "Chén trục giữa", "Chén trục giữa BB"],
  ["Líp", "Cassette", "Bộ líp", "Ổ líp"], ["Nhông", "Sprockets"], ["Số răng đĩa xích", "Chainring teeth", "chainring_teeth"], ["Số răng nhông", "Sprocket teeth", "sprockets_teeth"], ["Xích", "Chain", "Sên", "Sên xe"],
  ["Phanh", "Brakes", "Bộ thắng", "Thắng Xe", "Hệ thống thắng"], ["Phanh đĩa", "Disc Brake"], ["Loại phanh", "Brake Type"], ["Hãng phanh", "Brake Brand"], ["Tay phanh", "Brake Levers", "Tay thắng"], ["Tay phanh trước", "Front brake lever"], ["Tay phanh sau", "Rear brake lever"], ["Đĩa phanh", "Brake Rotor", "Đĩa thắng"],
  ["Bánh xe", "Wheels"], ["Bánh trước", "Front Wheel"], ["Bánh sau", "Rear Wheel"], ["Hãng bánh xe", "Wheel Brand"], ["Chất liệu bánh xe", "Wheel Material"], ["Bánh và lốp", "Wheels & Tires"], ["Vành", "Rims", "Vành xe"], ["Băng vành", "Rim strip"], ["Đùm", "Hubs"], ["Đùm trước", "Front hub", "Moay-ơ trước"], ["Đùm sau", "Rear hub", "Moay-ơ sau"], ["Căm", "Spokes", "Căm xe"],
  ["Trục", "Thru Axle"], ["Trục đùm trước", "Front axle"], ["Trục đùm sau", "Rear axle", "Trục sau"], ["Trục đùm trước và sau", "Front and rear axles"],
  ["Lốp", "Tyres", "Tires", "Tyre", "Lốp xe"], ["Săm", "Tubes", "Ruột"], ["Cỡ lốp tối đa", "Max Tire Clearance", "Kích thước tối đa"], ["Cỡ lốp tối đa của khung", "Frame tyre clearance"], ["Cỡ lốp tối đa của phuộc", "Fork tyre clearance"],
  ["Pin", "Battery"], ["Dây pin", "Battery Cable"], ["Động cơ", "Motor"], ["Hãng động cơ", "Motor Brand"], ["Mẫu động cơ", "Motor Model"], ["Đèn", "Lighting"], ["Chuông", "Bells"], ["Bơm", "Pump"], ["Chắn bùn", "Mudguards"], ["Baga", "Rack"], ["Giá chở phía trước", "Front Carrier"], ["Bánh lăn", "Roller Wheels"], ["Chân chống", "Kickstand"],
  ["Phụ kiện", "Accessories"], ["Phụ kiện trên xe", "On Bike Accessories"], ["Đi kèm", "Included", "Extras"], ["Khối lượng tham khảo", "Reference weight", "Trọng lượng tham khảo"], ["Khối lượng không pin", "Weight without battery"], ["Tải trọng tối đa", "Maximum load", "Tải trọng"],
  ["Lưu ý của hãng", "Disclaimer"], ["Ghi chú", "Notes"], ["Thay thế", "Substitutions"],
];
const byName = new Map(names.flatMap(([vi, en, ...others]) => [vi, en, ...others].map((name) => [name.toLowerCase(), { vi, en }] as const)));

/** The name of a part in the language of the page; a name the shop does not know stays as the maker writes it. */
export function specName(name: string, locale: Locale) {
  const plain = name.trim().toLowerCase();
  const known = byName.get(plain) ?? byName.get(plain.split("/").at(-1)!);
  return known?.[locale] ?? name;
}

// Trek bikes whose maker's page was read in Vietnamese. Other values are in English or are model names.
const english: Record<string, string> = {
  "Trọng lượng tối đa giới hạn: 125kg (gồm trọng lượng xe, người đạp xe, và hàng hóa vận chuyển trên xe)": "Maximum weight 125 kg (bike, rider and cargo together)",
  "Trọng lượng tối đa giới hạn: 136kg (gồm trọng lượng xe, người đạp xe, và hàng hóa vận chuyển trên xe)": "Maximum weight 136 kg (bike, rider and cargo together)",
  "Kích cỡ XS: Hợp kim nhôm Alpha Silver, ống ngang uốn cong, đi dây âm trong khung cho tăng tốc và cọc yên thủy lực, sẵn sàng gắn baga, chân chống, trục sau ThruSkew 135 x 5 mm. Kích cỡ S – XXL: Hợp kim nhôm Alpha Silver, đi dây âm trong khung cho tăng tốc và cọc yên thủy lực, sẵn sàng gắn baga, chân chống, trục sau ThruSkew 135 x 5 mm.":
    "Size XS: Alpha Silver aluminium, curved top tube, internal routing for the derailleur and dropper post, rack and kickstand mounts, 135 x 5 mm ThruSkew rear axle. Sizes S – XXL: Alpha Silver aluminium, internal routing for the derailleur and dropper post, rack and kickstand mounts, 135 x 5 mm ThruSkew rear axle.",
  "Kích cỡ XS, S: RockShox Judy – lò xo cơ học, chỉnh độ nén, khóa hành trình TurnKey, offset 42 mm cho bánh 27.5\", hành trình 100 mm, trục nhanh 100 mm. Kích cỡ M – XXL: RockShox Judy – lò xo cơ học, chỉnh độ nén, khóa hành trình TurnKey, offset 46 mm cho bánh 29\", hành trình 100 mm, trục nhanh 100 mm.":
    "Sizes XS, S: RockShox Judy, coil spring, preload, TurnKey lockout, 42 mm offset for 27.5\" wheels, 100 mm travel, 100 mm quick release. Sizes M – XXL: RockShox Judy, coil spring, preload, TurnKey lockout, 46 mm offset for 29\" wheels, 100 mm travel, 100 mm quick release.",
  "Formula DC-20, vỏ nhôm, 6 lỗ đĩa, trục ThruSkew 100 mm.": "Formula DC-20, alloy, 6-bolt disc, 100 mm ThruSkew axle.",
  "Kích cỡ XS, S: Formula DC-22, vỏ nhôm, 6 lỗ đĩa, tương thích líp Shimano 8/9/10, trục nhanh 135 x 5 mm. Kích cỡ M – XXL: Formula DC-22, vỏ nhôm, 6 lỗ đĩa, tương thích líp Shimano 8/9/10, trục nhanh 135 x 5 mm.":
    "Sizes XS, S: Formula DC-22, alloy, 6-bolt disc, for Shimano 8/9/10 cassettes, 135 x 5 mm quick release. Sizes M – XXL: Formula DC-22, alloy, 6-bolt disc, for Shimano 8/9/10 cassettes, 135 x 5 mm quick release.",
  "Trục nhanh 173 x 5 mm.": "Quick release, 173 x 5 mm.",
  "Kích cỡ XS – XXL: Bontrager Kovee, vành đôi, Tubeless Ready, van Presta, rộng trong 23 mm. Kích cỡ M – XXL: 32 lỗ; Các cỡ khác: 28 lỗ.":
    "Sizes XS – XXL: Bontrager Kovee, double-wall, Tubeless Ready, Presta valve, 23 mm internal width. Sizes M – XXL: 32 holes; other sizes: 28 holes.",
  "Kích cỡ XS, S: Maxxis Ikon, Tubeless Ready, vỏ EXO, gấp, 60 TPI, 27.5 x 2.35. Kích cỡ M – XXL: Maxxis Rekon Race, Tubeless Ready, vỏ EXO, gấp, 60 TPI, 29 x 2.35.":
    "Sizes XS, S: Maxxis Ikon, Tubeless Ready, EXO casing, folding, 60 TPI, 27.5 x 2.35. Sizes M – XXL: Maxxis Rekon Race, Tubeless Ready, EXO casing, folding, 60 TPI, 29 x 2.35.",
  "Shimano U6000, 10 tốc độ.": "Shimano U6000, 10-speed.",
  "Kích cỡ XS – ML: Shimano U4000, 1 đĩa 30 răng, chiều dài 170 mm. Kích cỡ L – XXL: Shimano U4000, 1 đĩa 30 răng, chiều dài 175 mm.":
    "Sizes XS – ML: Shimano U4000, single 30T ring, 170 mm length. Sizes L – XXL: Shimano U4000, single 30T ring, 175 mm length.",
  "Shimano, lắp ren, rộng 73 mm, trục 122,5 mm.": "Shimano, threaded, 73 mm wide, 122.5 mm axle.",
  "Shimano CUES LG300, LINKGLIDE, 11–48 răng, 10 tốc độ.": "Shimano CUES LG300, LINKGLIDE, 11–48T, 10-speed.",
  "VP-536, bản nhựa Nylon.": "VP-536, nylon platform.",
  "Bontrager Verse Short, thanh yên thép không gỉ.": "Bontrager Verse Short, stainless steel rails.",
  "Kích cỡ XS, S: TranzX JD-YSI34, hành trình 100 mm, đi dây âm, đường kính 34.9 mm, dài 350 mm. Kích cỡ M: Hành trình 125 mm, dài 405 mm. Kích cỡ ML – XL: Hành trình 150 mm, dài 456 mm. Kích cỡ XXL: Hành trình 170 mm, dài 500 mm.":
    "Sizes XS, S: TranzX JD-YSI34, 100 mm travel, internal routing, 34.9 mm diameter, 350 mm length. Size M: 125 mm travel, 405 mm length. Sizes ML – XL: 150 mm travel, 456 mm length. Size XXL: 170 mm travel, 500 mm length.",
  "Kích cỡ XS: Bontrager, hợp kim nhôm, đường kính 31.8 mm, độ vênh 5 mm, rộng 690 mm. Kích cỡ S: Rộng 720 mm, độ vênh 15 mm. Kích cỡ M – XXL: Rộng 750 mm, độ vênh 15 mm.":
    "Size XS: Bontrager alloy, 31.8 mm diameter, 5 mm rise, 690 mm width. Size S: 720 mm width, 15 mm rise. Sizes M – XXL: 750 mm width, 15 mm rise.",
  "Trek Line Comp, khóa vặn nhựa nylon.": "Trek Line Comp, nylon lock-on.",
  "Kích cỡ XS, S: Bontrager Comp, dài 35 mm, 7°, đường kính 31.8 mm. Kích cỡ M – L: Dài 50 mm, tương thích Blendr. XL: Dài 60 mm; XXL: Dài 70 mm.":
    "Sizes XS, S: Bontrager Comp, 35 mm length, 7°, 31.8 mm diameter. Sizes M – L: 50 mm length, Blendr compatible. XL: 60 mm length; XXL: 70 mm length.",
  "Loại bán tích hợp, đường kính 1-1/8\".": "Semi-integrated, 1-1/8\".",
  "Đĩa thủy lực Shimano MT200.": "Shimano MT200 hydraulic disc.",
  "Tất cả kích cỡ: Shimano RT26, 6 lỗ, 160 mm. Kích cỡ M – XXL: Đĩa trước nâng lên 180 mm.": "All sizes: Shimano RT26, 6-bolt, 160 mm. Sizes M – XXL: 180 mm front rotor.",
  "Kích cỡ M – 15.00 kg (33.07 lbs).": "Size M – 15.00 kg (33.07 lbs).",
  "Tổng trọng lượng tối đa (xe + người + hành lý): 136 kg.": "Maximum total weight (bike + rider + luggage): 136 kg.",
  "Alpha Silver Aluminum, khung xe trẻ em 20\"": "Alpha Silver Aluminum, 20\" kids' frame",
  "Phuộc giảm xóc, cổ lái không ren, hành trình 35mm": "Suspension fork, threadless steerer, 35mm travel",
  "Pat đề kiểu Trek ATB, 1 bu lông, màu bạc (không kèm đai ốc)": "Trek ATB hanger, 1 bolt, silver (nut not included)",
  "Đệm 10mm, 1-1/8\", màu đen": "10mm spacer, 1-1/8\", black",
  "FP-H801S, không ren, 1-1/8\", bạc đạn rời": "FP-H801S, threadless, 1-1/8\", loose bearings",
  "Top cap 1-1/8\", màu đen": "Top cap 1-1/8\", black",
  "Dẫn cáp dưới trục giữa": "Cable guide under the bottom bracket",
  "Màu Marianas Blue TK547-P, bóng": "Marianas Blue TK547-P, gloss",
  "Trek hợp kim cho xe 20\", dài 235mm": "Trek alloy for 20\" bikes, 235mm length",
  "Shimano RV300, 7 tốc độ (dạng vặn)": "Shimano RV300, 7-speed (twist)",
  "Shimano Tourney RD-TY300, 6/7 tốc độ": "Shimano Tourney RD-TY300, 6/7-speed",
  "SunRun 14–28T, 7 tốc độ": "SunRun 14–28T, 7-speed",
  "ProWheel hợp kim, đĩa 32T, có chắn đĩa, dài 127mm": "ProWheel alloy, 32T ring with guard, 127mm length",
  "KMC Z7, 7 tốc độ": "KMC Z7, 7-speed",
  "Trek platform cho trẻ em, ren 9/16": "Trek kids' platform, 9/16 thread",
  "20\", moay-ơ đen, vành đen, 32 lỗ": "20\", black hub, black rim, 32 holes",
  "Trục 3/8\"-26T, 32H": "3/8\"-26T axle, 32H",
  "Trục 3/8\"-26T, 7-speed": "3/8\"-26T axle, 7-speed",
  "Hợp kim 20\", 32 lỗ, van Schrader": "Alloy 20\", 32 holes, Schrader valve",
  "20x2.25, van Schrader": "20x2.25, Schrader valve",
  "Phanh V (V-brake) trước & sau": "V-brakes, front & rear",
  "VBL212A, màu đen": "VBL212A, black",
  "Thép, rộng 560mm, nâng 40mm, kẹp 25.4mm": "Steel, 560mm width, 40mm rise, 25.4mm clamp",
  "Bontrager, kẹp 25.4mm, góc 15°, dài 60mm": "Bontrager, 25.4mm clamp, 15°, 60mm length",
  "Tay nắm trẻ em, dài 130mm": "Kids' grips, 130mm length",
  "Trek Precaliber 20, tích hợp tay cầm, cọc yên 27.2mm": "Trek Precaliber 20, built-in handle, 27.2mm seatpost",
  "W591884, W230026, W579649… (tùy linh kiện)": "W591884, W230026, W579649… (depends on the part)",
  "Một số linh kiện không có sẵn, chỉ mang tính tham khảo": "Some parts are not available; for reference only",
  "Có thể thay thế linh kiện tương đương": "Equivalent parts may be substituted",
};

const vietnamese: Record<string, string> = {
  "Frame Specialized A1 Premium Aluminum, Fitness Geometry, butted tubing, internal cable routing, flat-mount disc, Plug + Play rack/fender mounts":
    "Khung nhôm Specialized A1 Premium, dáng xe thể thao, ống có độ dày thay đổi, dây đi âm, ngàm phanh đĩa lắp phẳng, ngàm baga và chắn bùn Plug + Play.",
  "Shift Levers MicroSHIFT, 8-speed Rear Derailleur MicroSHIFT Acolyte 8-speed, with Clutch Cassette MicroSHIFT, 8-Speed, 12-42t Chain KMC X8 w/ Missing Link™, 8-speed Crankset 3 pc, Alloy Forged Arms Chainrings 40T, chainguard Bottom Bracket 68mm, square taper, 124.5mm length":
    "Tay đề MicroSHIFT 8 tốc độ, đề sau MicroSHIFT Acolyte 8 tốc độ có ly hợp, líp MicroSHIFT 12–42 răng, xích KMC X8 có khóa Missing Link™, giò đĩa ba mảnh tay nhôm rèn, đĩa 40 răng có chắn xích, trục giữa cốt vuông 68 mm, dài 124,5 mm.",
};

/** A maker's value in the language of the page. */
export const specWords = (value: string, locale: Locale) => (locale === "en" ? english : vietnamese)[value] ?? value;
