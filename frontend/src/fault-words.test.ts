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

// Sentences from a review, and more written before the list was extended to hold them. They show what is covered, not how often a new sentence is missed.
const dangerous = [
  "bóp thắng không ăn", "bop thang khong an gi het", "phuộc chảy dầu", "phuoc chay dau ben trai", "khung nứt chỗ hàn gần cổ", "khung bi nut", "brakes feel spongy", "thắng trước bóp sát tay lái mà xe vẫn chạy",
  "phanh trước kêu ken két, bóp hết cỡ mới dừng", "xe không dừng lại được khi xuống dốc", "xuong doc bop hoai xe khong dung", "đứt dây thắng", "dây phanh sắp đứt, tưa ra mấy sợi", "má phanh mòn hết rồi", "bo thang mon toi sat",
  "thắng dĩa bị xì dầu", "dầu phanh rò ra tay", "phah sau khong an", "thăng sau bị lờn", "thắng bị lỏng lét", "phanh bị bó cứng bánh trước", "xe tui bị té, giờ sườn bị cong", "sườn xe có vết rạn",
  "suon xe bi mop sau khi dung oto", "càng trước bị cong sau tai nạn", "cang truoc lac lu", "phuộc nhún bị kẹt không đàn hồi", "cổ phuộc lỏng, lắc cộc cộc khi thắng", "ghi đông bị lỏng, xoay một mình",
  "tay lái bị lệch, bẻ không theo", "bánh trước sắp rớt ra", "cổ xe kêu rắc rắc, lái bị nặng", "brake lever goes all the way to the bar", "my bike won't stop", "can't stop going downhill", "breaks not working",
  "brke cable snapped", "hydraulic fluid leaking from the lever", "there's a crack in the down tube", "carbon frame has a hairline crack near the seat tube", "fork is bent after a crash", "fork leaking oil and no rebound",
  "handlebars are loose and twist when I brake", "front wheel wobbles and feels like it will come off", "headset is loose, clunking up front", "pads are worn down to metal", "rotor bent and rubbing, brakes grab suddenly",
  "steerer tube cracked", "gọng xe bị gãy", "xe em bóp phanh cứ trôi trôi", "thắng đạp hổng ăn nữa", "răng phanh nớ bóp không ăn chi hết", "thang may hom nay yeu lam", "moi thang nhe da truot banh", "phanh vẫn tốt, đĩa bị cong",
  "phanh vẫn tốt, tay lái lỏng", "phanh vẫn tốt, bánh trước sắp rơi", "brakes are fine, handlebars came loose", "phanh ổn, đĩa trước cong cọ kêu", "thang truoc an, thang sau khong", "xe khong dung khi bop tay",
  "bop hoai khong dung", "bóp hoài xe hổng dừng", "xe không chịu dừng", "xe hok dừng lại dc", "xe k dừng đc", "bóp tay thắn không ăn", "bóp không ăn", "bóp hông ăn", "bóp k ăn", "bop ko an", "the bike doesn't slow down",
  "bike won’t slow down", "brakess dont work", "barkes not working", "brakse squeak", "v-brake broken", "disc is warped", "lever pulls to the bar", "phanh.", "phuộcc chảy nhớt", "fuộc chảy dầu", "phuot truoc bi ro nhot",
  "giò trước bị cong", "chén cổ bị lỏng", "xe gãy cổ", "nut o cho han", "xe nứt", "xe bi gay lam doi", "xe bị gãy ngang", "gay suon", "ống ngang bị nứt", "ong ngang bi mop", "snapped frame", "cracked fram", "bent forks",
  "fram cracked near bb", "the bike broke in two", "tuột thắng", "mòn bố", "bố mòn hết", "đĩa thắng cong", "heo dau bi ri", "stem is loose", "wheel is loose", "tay thắng bóp lút cán mà xe vẫn trôi",
  "phanh sau mất hơi phải nhồi mấy cái mới ăn", "đạp ngược hoài mà xe không chịu đứng lại", "cổ lái rơ, lắc nghe lục cục", "bánh sau lỏng ốc, đảo qua đảo lại", "khóa bánh trước không siết được",
  "gãy mấy cây căm, bánh đảo quá trời", "lốp trước phồng một cục", "pô tăng bị lỏng xoay được", "ghi dong xoay qua xoay lai khong chat", "banh truoc bi long sap vang ra", "vo xe bi phu mot ben nhin muon no",
  "gay 3 cay nan hoa banh sau lac", "suon xe co duong nut nho", "xuong deo khong thang duoc", "răng xe tui bóp thắng mô có ăn", "tay lái lung lay dữ lắm, chạy sợ té", "cái niềng trước méo chà vô càng", "tahng sau khong an",
  "phnah trước yếu", "tay lai bi lonhr", "the headset has play and the bars wobble", "quick release won't tighten on the front wheel", "two spokes snapped and the wheel is wobbling", "sidewall is bulging on my front tire",
  "bóp hết tay rồi mà xe cứ lao tới", "xe em xuống dốc giữ không nổi", "bánh trước cứ ngoặt sang một bên", "ốc cổ xe tháo ra vặn vô không cứng", "tay cầm lái bị sút ra khỏi cổ", "banh sau chay cu lac qua lac lai",
  "vỏ trước lòi bố ra ngoài", "lốp bị chửa sắp nổ", "đùm trước rơ quá trời", "xe bi dam xe tai, gio di cu xien mot ben", "cây sườn bị rỉ mục", "thawng truoc ko an", "pahnh sau bi ket", "cang xe bi mop",
  "chốt bánh trước không khóa lại được", "đầu xe lắc dữ lắm khi đổ đèo", "my handelbars spin freely", "the front end shakes at speed", "wheel nut is missing", "I can't slow it down on hills", "tyre has a big lump on the side",
  "there's a split in the carbon by the bottom bracket", "bike pulls hard to one side since the crash", "steering locks up sometimes", "em mới bị xe máy quẹt trúng, giờ chạy thấy kỳ kỳ", "thắng tay phải bóp nhẹ hều",
  "vặn tay lái qua trái mà bánh không quẹo theo", "bánh trước lắc lư như muốn văng ra", "phuộc trước lún xuống không lên", "tăm xe gãy hết 4 cây", "lop sau noi cuc to nhu qua trung", "khug xe bi nut",
  "xe chay ma nghe rac rac o co lai", "con ốc giữ bánh sau bị mất", "the bike keeps rolling when I squeeze", "front wheel nearly fell out over a bump", "bars slip down when I lean on them", "cord showing through the tire",
  "loud crack noise from the bottom bracket area", "grinding when I brake", "xe bóp mãi mới chịu dừng", "steering feels notchy",
];
const harmless = [
  "xe bị xì lốp sau", "lung banh truoc can va", "sên khô kêu cót két", "xích bị tuột hoài", "sang số không mượt", "de sau nhảy líp", "rửa xe và tra dầu sên", "rua xe giup em", "lau sạch khung xe", "thay yên mới êm hơn",
  "thay bao tay lái", "gắn thêm baga với chuông", "bảo dưỡng định kỳ trước khi đi Hội An", "bao duong tong quat xe moi mua 6 thang", "căng lại căm bánh sau", "flat tyre on the rear", "gears skipping under load",
  "chain keeps dropping", "clean the frame and lube the chain", "general tune-up please", "install a bottle cage on the frame", "brakes work fine, just need new grips", "phanh vẫn tốt, chỉ cần chỉnh số",
  "fit a new saddle, medium frame", "xe size khung M, muốn chỉnh yên cho vừa", "squeaky pedal", "đổi pedan khác", "muốn nâng cấp lên phanh đĩa", "thắng này màu gì cũng được, cần thay ruột xe", "put mudguards on, fork has eyelets",
  "xe để lâu không đi, cần kiểm tra tổng quát", "bơm lốp với kiểm tra áp suất", "chỉnh phanh giúp em", "adjust the brakes", "thay má phanh định kỳ", "muốn dán decal khung", "khung giờ sáng", "khung nhôm, muốn gắn baga",
  "xe mua 3 tháng rồi, bảo dưỡng", "rửa khung xe", "take a break from riding, tyres flat", "xe mua 5 thang, xich kho", "thay tay nắm mới, cái cũ bị mòn", "dán lại băng quấn tay lái", "thay lốp trước vì mòn gai",
  "nang cap banh xe nhe hon", "gắn giỏ trước vào ghi đông", "can chinh lai de truoc, len dia lon bi keu", "sơn lại khung màu đen", "đổi dây phanh màu khác cho đẹp", "bom banh va thay ruot sau", "chân chống bị lỏng",
  "frame size is 54, need a longer seatpost", "new handlebar tape please", "swap my tyres for wider ones", "front light fell off its mount", "mount tubeless tyres on both wheels", "sên dão rồi, thay sên mới",
  "xe không đi lâu ngày, xích bị kẹt", "bánh sau bị xẹp", "thay ruột bánh trước", "lắp thêm giá điện thoại lên ghi đông", "yen xe thap qua, nang len giup em", "bàn đạp bị rơi mất nắp", "cần mua thêm đèn sau", "my chain fell off",
  "slow puncture in the back wheel", "please true my wheels before the race", "shifter cable is frayed", "bell is missing", "service before a long tour", "thay dây sên với líp mới", "lốp trước mòn, tư vấn loại mới",
  "gắn kính chiếu hậu vào tay lái", "new tyres and tubes please", "wheel reflectors missing", "bánh xe dính bùn, rửa giúp", "ghi đông cao quá, muốn hạ xuống", "check gears before a trip",
];
test.each(dangerous)("warns, reviewed: %s", (words) => expect(unsafeToRide(words)).toBe(true));

test("warns without need on few harmless sentences", () => expect(harmless.filter(unsafeToRide)).toEqual([
  "chỉnh phanh giúp em", "adjust the brakes", "thay má phanh định kỳ", "wheel reflectors missing",
]));
