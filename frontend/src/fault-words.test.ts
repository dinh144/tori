import { expect, test } from "vitest";
import { suggestService, unsafeToRide } from "./fault-words";

test.each([
  // Vietnamese, with accents
  "phanh không ăn", "Phanh trước bị kêu", "đĩa phanh cong", "má phanh mòn hết", "thắng sau yếu lắm", "bóp thắng không dính", "xe không dừng lại được",
  "mất phanh khi xuống dốc", "xe không có phanh sau", "phuộc bị chảy dầu", "phuột trước kêu cót két", "giảm xóc cứng đơ", "nhún trước không đàn hồi", "chảng ba bị cong",
  "khung xe bị nứt", "sườn xe bị cong", "gióng dưới có vết nứt", "mối hàn bị hở", "càng sau bị lệch", "xe gãy đôi", "Khung giờ nào cũng được, khung xe bị nứt",
  // Vietnamese, without accents or misspelt
  "phanh khong an", "thang truoc khong an", "thang sau yeu", "phuoc truoc bi cong", "giam xoc bi hong", "khung xe bi nut", "suon xe bi gay", "xe bi nut", "fanh sau ko an", "phuoocj chay dau", "thawngs khong an",
  "2 thang truoc sau deu mon", "PHANH HỎNG", "pha\u0309nh, phuo\u0323\u0302c kêu", "xe ko dung lai duoc", "xe khong dung duoc", "trượt khi mới thắng gấp", "thắng mấy hôm nay yếu",
  // English
  "The brakes squeal", "front brake is spongy", "my breaks dont work", "bent rotor", "It won't stop in the rain", "The bike can’t stop", "fork is leaking oil", "suspension feels loose", "steerer is loose",
  "crack near the seat tube", "The frame is cracked", "broken weld", "chainstay is dented", "the bike snapped in half",
  // Doubt keeps the warning
  "phanh vẫn tốt không?", "phanh vẫn tốt?", "phanh không tốt", "phanh không ổn", "phanh bị ồn", "phanh on", "phanh vẫn tốt nhưng hơi kêu", "phanh vẫn tốt, chỉ phải bóp rất sâu", "phanh vẫn tốt, phuộc bị chảy dầu",
  "phanh sau vẫn tốt, phanh trước không ăn", "phanh trước đây vẫn tốt", "không phải phanh thì là phuộc", "phanh vẫn tốt, xích kêu, bóp mạnh mới dừng",
  "The brakes are not fine", "Are the brakes fine", "the brakes are fine but they slip when wet", "brakes used to work fine", "The brakes are fine. They only squeal.", "brakes work well only when dry", "nothing wrong with the brakes, the fork is bent",
])("warns: %s", (words) => expect(unsafeToRide(words)).toBe(true));

test.each([
  "", "   ", "?!",
  "phanh vẫn tốt", "Phanh vẫn tốt.", "phanh van tot", "phanh trước và phanh sau vẫn còn tốt", "phanh ổn", "phanh vẫn ăn", "phanh và phuộc đều bình thường", "khung xe không sao", "phanh không bị gì",
  "phanh vẫn tốt, xích bị tuột", "xích kêu, phanh vẫn tốt", "không phải phanh", "không phải do phanh, xích kêu", "phanh vẫn tốt, phuộc cũng tốt, lốp bị xẹp",
  "The brakes are fine", "Brakes still work fine, the chain slips", "my front brake is okay", "it's not the brakes", "There is nothing wrong with the brakes. Gears skip.", "no problem with the fork",
  "xích bị tuột", "lốp bị xẹp", "khó sang số", "khung giờ sáng", "sườn dốc gần nhà", "đi mỗi tháng 200 km", "moi thang di 200 km", "3 thang nay chua bao duong", "mua xe 2 thang truoc", "leo cầu thang", "mừng chiến thắng", "xe lau khong dung", "leo cau thang",
  "xe đi thẳng được", "ở Phước Long", "đi phượt về, xe bẩn", "Flat tyre", "The chain is rusty", "gears skip", "in that timeframe", "saddle is too high",
])("does not warn: %s", (words) => expect(unsafeToRide(words)).toBe(false));

const all = ["quick-check", "ride-ready", "repair-assessment", "fit-basics", "build-check"];
test.each([
  ["phanh không ăn", "repair-assessment"], ["The frame is cracked, please clean it", "repair-assessment"], ["đi lâu bị đau lưng", "fit-basics"], ["yen cao qua", "fit-basics"], ["The reach is too long", "fit-basics"],
  ["rửa xe và tra dầu xích", "ride-ready"], ["chain is rusty", "ride-ready"], ["mới mua xe, cần lắp ráp", "build-check"], ["please assemble my new bike", "build-check"],
  ["kiểm tra tổng quát", "quick-check"], ["lop bi xep", "quick-check"], ["gears skip", "quick-check"], ["pedal bị gãy", "repair-assessment"], ["không biết bị gì", "repair-assessment"], ["moi mua, can lap rap", "build-check"], ["the chain should be cleaned", "quick-check"], ["xe bẩn quá", "ride-ready"],
  ["phanh vẫn tốt", undefined], ["xin chào", undefined], ["", undefined],
])("suggests for %j: %s", (words, service) => expect(suggestService(words, all)).toBe(service));

test("suggests only a service on offer", () => {
  expect(suggestService("phanh không ăn", ["quick-check"])).toBeUndefined();
  expect(suggestService("đau lưng", [])).toBeUndefined();
});
