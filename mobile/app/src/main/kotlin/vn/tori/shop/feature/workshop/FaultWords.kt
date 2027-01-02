package vn.tori.shop.feature.workshop

import java.text.Normalizer
import java.util.Locale
import java.util.concurrent.ConcurrentHashMap
import kotlin.math.abs

// Kotlin port of frontend/src/fault-words.ts so mobile and web enforce identical safety checks.
private val STOPS = listOf("không", "ko", "k", "hok", "hông", "hổng", "hong", "chẳng", "chả").flatMap { no ->
    listOf(
        "$no ăn",
        "$no còn ăn",
        "$no có ăn",
        "$no chịu ăn",
        "$no dừng",
        "$no còn dừng",
        "$no chịu dừng",
        "$no thể dừng",
        "$no đứng lại",
        "$no chịu đứng",
    )
}

// A word typed without any accent matches too, except the words after "!": without accents they mean something else.
private val DANGER = STOPS + listOf(
    // Brakes
    "phanh", "fanh", "thắng", "thăng", "thawngs", "mới dừng", "mới chịu dừng", "vẫn trôi", "cứ trôi",
    "lao tới", "bóp hết", "bóp mạnh", "bóp sâu", "giữ không nổi", "không giữ được", "heo dầu", "bố mòn", "mòn bố",
    "brake", "brakes", "braking", "brke", "break", "breaks", "caliper", "calipers", "rotor", "rotors",
    "pads", "lever", "levers", "hydraulic", "disc", "squeeze", "slow down", "slow it down",
    "not slow", "wont slow", "cant slow", "doesnt slow",
    "wont stop", "cant stop", "cannot stop", "can not stop", "not stop", "doesnt stop", "didnt stop",
    // Fork
    "phuộc", "fuộc", "phuột", "phuốc", "phuôc", "phuọc", "phuoocj", "giảm xóc", "giảm sóc",
    "nhún", "chảng ba", "chạc ba", "càng trước", "!giò trước",
    "fork", "forks", "suspension", "shock", "shocks", "steerer",
    // Frame
    "khung", "sườn", "gọng", "!gióng", "ống ngang", "càng sau", "càng xe", "mối hàn", "chỗ hàn",
    "!nứt", "bị nứt", "vết nứt", "gãy đôi", "gãy ngang", "gãy làm đôi", "gãy cổ",
    "frame", "frames", "weld", "welds", "crack", "cracks", "cracked",
    "top tube", "down tube", "seat tube", "head tube", "chainstay", "chainstays",
    "seatstay", "seatstays", "dropout", "dropouts", "in half", "in two", "split",
    // A crash can bend or crack any of them, and a bike that pulls to one side shows it
    "tai nạn", "bị đâm", "bị đụng", "bị tông", "bị té", "bị quẹt", "quẹt trúng", "té xe", "ngã xe", "bị ngã",
    "xiên", "ngoặt", "crash", "crashed", "hit by", "pulls to", "pulls hard", "to one side",
)

private val LOOSE = listOf(
    "lỏng", "!rơ", "bị rơ", "lung lay", "lắc", "lệch", "cong", "méo", "gãy", "kẹt", "rớt", "!rơi",
    "sắp rơi", "bị rơi", "rơi ra", "bị mất", "sút ra", "tuột ra", "văng", "không chặt", "không siết", "không khóa",
    "loose", "play", "wobble", "wobbles", "wobbly", "wobbling", "shakes", "bent", "broken", "broke",
    "snapped", "missing", "stuck", "come off", "comes off", "came off", "coming off",
    "fall off", "falling off", "fell off", "fell out", "wont tighten", "not tight",
)

private val TOGETHER: List<Pair<List<String>, List<String>>> = listOf(
    // Steering
    listOf(
        "tay lái", "ghi đông", "cổ xe", "cổ lái", "chén cổ", "pô tăng", "potang",
        "handlebar", "handlebars", "bars", "stem", "headset", "steering", "đầu xe",
        "tay cầm lái", "handelbar", "handelbars", "front end",
    ) to (
        LOOSE + listOf(
            "bị", "xoay", "!nặng", "lái nặng", "!cứng", "kêu", "không theo", "không quẹo", "rắc rắc",
            "notchy", "slip", "twist", "twists", "twisting", "turns", "spin", "spins",
            "locks", "slips", "shake", "shaking", "stiff", "heavy", "crooked",
            "clunk", "clunks", "clunking", "creaks",
        )
    ),
    // Wheels
    listOf(
        "bánh", "vành", "niềng", "trục", "căm", "tăm xe", "nan hoa", "moay ơ", "đùm",
        "wheel", "wheels", "axle", "axles", "quick release", "skewer",
        "spoke", "spokes", "hub", "hubs", "rim", "rims",
    ) to (
        LOOSE + listOf("đảo", "vênh", "móp", "đứt", "buckled", "warped", "out of true")
    ),
    // Tyres
    listOf(
        "lốp", "vỏ", "bánh", "tyre", "tyres", "tire", "tires", "sidewall",
    ) to listOf(
        "phồng", "phù", "nổi cục", "cord", "!u", "bị u", "cục u", "!lồi", "lòi", "chửa",
        "lump", "bulge", "bulges", "bulging", "bubble", "swollen",
    ),
    // Brake discs, which share their name with the chainring
    listOf("đĩa", "dĩa") to listOf("cong", "vênh", "méo", "!cọ", "!xì", "xì dầu"),
)

private val HARMLESS = Regex(
    " (?:khung (?:gio|hinh|canh)|suon (?:doc|doi|nui)|phu (?:hop|tung)|chien thang|cau thang" +
        "|(?:di|bang|trong|vao) thang may|(?:hang|may|vai) thang|moi thang (?:di|chay)" +
        "|mua \\d+ thang(?= $)|lau khong dung|\\d+ thang (?:nay|roi|qua|truoc)(?! (?:va |lan )?sau)) ",
)

private const val PART =
    "(?:phanh|thang|phuoc|phuot|giam xoc|giam soc|khung|suon|brakes?|forks?|suspension|frame)(?: (?:truoc|sau|xe|dia))*"
private const val PARTS =
    "(?:(?:the|my|both|all|front|rear|disc|rim|bike) )*$PART(?:(?: va| and)?(?: (?:the|my|front|rear))* $PART)*"
private const val SIZE =
    "(?:size|small|medium|large|xs|s|m|l|xl|nhom|carbon|thep|titan|alumini?um|alloy|steel|titanium)"
private const val WISH = "(?:(?:em|minh|toi|muon|can|nho|i|want|need|would like|please|to) )*"
private const val SMALL = "(?:them|cai|a|an|the|my|new)"
private const val EXTRAS =
    "(?:baga|gio|decal|tem|khoa|chuong|den|gia|binh|nuoc|bottle|cage|racks?|locks?|basket|lights?|mudguards?|fenders?|bags?|stickers?|holder)"

private val FINE = Regex(
    "^ (?:" + listOf(
        "$PARTS(?: (?:thi|van|con|deu|cung|rat|hoan toan|dang|hoat dong))* (?:tot|okay|ok|binh thuong|khong sao|khong bi gi|khong van de gi|khong co van de gi)(?: (?:ca|het|nhe|a|nha|roi|lam))*",
        "$PARTS(?: (?:thi|deu|cung))* (?:van|con|van con) an(?: tot)?",
        "khong phai(?: (?:do|tai|loi))? $PARTS",
        "$PARTS(?: (?:is|are|still|all|both|work|works|working|feel|feels|look|looks|perfectly|totally))* (?:fine|good|ok|okay|great|perfect|well|normally)",
        "${WISH}(?:clean|wash|wipe|polish|lau|rua|ve sinh)(?: (?:sach|the|my))* (?:frame|khung|suon)(?: xe)?(?: (?:and|va) (?:lube|clean|oil|tra dau|boi tron) (?:(?:the|my) )?(?:chain|xich|sen))?",
        "(?:(?:xe|bike|the|my|is|la|co|\\d+|cm|frame|khung) )*$SIZE(?: (?:xe|bike|is|la|\\d+|cm|frame|khung|$SIZE))*",
        "${WISH}(?:install|mount|fit|attach|put|add|gan|lap|dan)(?: $SMALL)*(?: $EXTRAS)+(?: (?:on|to|vao|len|the|my))* (?:frame|fork|khung|suon)(?: xe)?",
        "(?:(?:the|my) )?fork has (?:eyelets|mounts)",
        "${WISH}(?:nang cap (?:(?:len|sang) )?(?:phanh|thang) (?:dia|dau)|(?:upgrade|switch) to (?:(?:hydraulic|disc|rim) )*brakes)",
        "$PART(?: nay)? mau (?:gi|nao) cung duoc",
        "(?:i )?(?:take|took|taking|after) a (?:long |short )?break(?: from (?:riding|cycling))?",
        "${WISH}(?:son|doi)(?: lai)? (?:day |vo )?$PART(?: mau (?:khac|den|trang|do|xanh|vang|hong|bac|cam|tim|xam))(?: cho dep)?",
        "(?:(?:its|it is|there is|theres|there are) )?(?:nothing wrong with|no (?:problems?|issues?) with|not) $PARTS",
    ).joinToString("|") + ") $",
)

private val NAMES_PART = Regex(
    "^ (?:(?:chi|chi co|co|con|bi|can|muon|chinh|thay|gan|only|just|need|want|new|longer|shorter|the|my|a|front|rear) )*" +
        "(?:$PART|xich|sen|lop|vo|banh|ruot|sam|yen|lip|de|so|baga|grips|seatpost|cup|tay lai|ghi dong|pedals?|ban dap|den|vanh|nan|chuong|chan chong|chain|tyres?|tires?|wheels?|saddle|seat|gears?|derailleur|cassette|cranks?|lights?|bell|spokes?|handlebars?|rims?|hubs?|shifters?) ",
)

private val DIACRITICS = Regex("\\p{M}+")
private val APOSTROPHE = Regex("['\u2019]")
private val NON_WORD = Regex("[^\\p{L}\\p{N}]+")
private val REPEATED_CHAR = Regex("(.)\\1+")
private val MULTI_SPACE = Regex(" +")
private val CLAUSE_PATTERN = Regex("[^.,;:!?\\n]+[.,;:!?\\n]*")

private data class PreparedWord(val typed: String, val plain: String?)
private data class WordToken(val typed: String, val plain: String)
private data class Clause(val words: String, val plain: String, val asks: Boolean)

private val prepared = ConcurrentHashMap<String, List<PreparedWord>>()

private fun fold(text: String): String =
    DIACRITICS.replace(Normalizer.normalize(text, Normalizer.Form.NFD), "").replace('đ', 'd')

// Many people write "lõng" for "lỏng", so both accents count as one.
private fun oneAccent(text: String): String =
    Normalizer.normalize(
        Normalizer.normalize(text, Normalizer.Form.NFD).replace('\u0303', '\u0309'),
        Normalizer.Form.NFC,
    )

private fun tidy(text: String): String =
    " ${NON_WORD.replace(APOSTROPHE.replace(oneAccent(text), ""), " ").trim()} "

private fun single(word: String): String = REPEATED_CHAR.replace(word, "$1")

/** Two letters changed places ("barke") or one typed twice ("brakess"); short words are too easily another word. */
private fun mistyped(typed: String, wanted: String): Boolean {
    if (wanted.length < 4 || abs(typed.length - wanted.length) > 2) return false
    var at = 0
    while (at < wanted.length && at < typed.length && typed[at] == wanted[at]) at++
    if (single(typed) == single(wanted)) return true
    if (at + 1 >= wanted.length) return false
    val swapped = buildString(wanted.length) {
        append(wanted, 0, at)
        append(wanted[at + 1])
        append(wanted[at])
        if (at + 2 < wanted.length) append(wanted, at + 2, wanted.length)
    }
    return typed == swapped
}

private fun prepare(term: String): List<PreparedWord> = prepared.computeIfAbsent(term) { raw ->
    val plainMatches = !raw.startsWith("!")
    oneAccent(raw.removePrefix("!")).split(' ').map { typed ->
        PreparedWord(typed = typed, plain = if (plainMatches) fold(typed) else null)
    }
}

private fun has(clause: String, terms: List<String>): Boolean {
    val trimmed = clause.trim()
    if (trimmed.isEmpty()) return false
    val words = trimmed.split(' ').map { WordToken(it, fold(it)) }
    return terms.any { term ->
        val wanted = prepare(term)
        if (wanted.size > words.size) return@any false
        (0..words.size - wanted.size).any { start ->
            wanted.indices.all { index ->
                val target = wanted[index]
                val word = words[start + index]
                word.typed == target.typed || (
                    target.plain != null && (
                        word.typed == target.plain ||
                            (word.plain != target.plain && mistyped(word.plain, target.plain))
                        )
                    )
            }
        }
    }
}

private fun dangerous(words: String): Boolean =
    has(words, DANGER) || TOGETHER.any { (parts, faults) -> has(words, parts) && has(words, faults) }

/** Takes out the harmless phrases; without accents the text keeps its length, so the places agree. */
private fun without(words: String): String {
    // "thang máy" is a lift, "thang may" may be "thắng mấy".
    val clean = words.replace(" thang máy ", " ")
    var left = clean
    for (match in HARMLESS.findAll(fold(clean))) {
        val start = match.range.first
        val end = match.range.last + 1
        if (end > clean.length) continue
        val typed = clean.substring(start, end)
        if ("dừng" !in typed && ("thắng" !in typed || "chiến" in typed)) {
            left = left.substring(0, start) + " ".repeat(end - start) + left.substring(end)
        }
    }
    return " ${MULTI_SPACE.replace(left, " ").trim()} "
}

/** True when the text seems to tell of a fault of the brakes, steering, wheels, fork or frame. False does not mean that the bike is safe. */
fun unsafeToRide(text: String): Boolean {
    val normalized = Normalizer.normalize(text, Normalizer.Form.NFC).lowercase(Locale.ROOT)
    val clauses = CLAUSE_PATTERN.findAll(normalized)
        .map { match ->
            val typed = match.value
            val words = tidy(typed)
            // "ổn" is fine and "ồn" is noisy: only the accent tells.
            Clause(words = words, plain = fold(words.replace(" ổn ", " okay ")), asks = '?' in typed)
        }
        .filter { it.words.isNotBlank() }
        .toList()
    return clauses.indices.any { index ->
        val clause = clauses[index]
        dangerous(without(clause.words)) && !(
            !clause.asks &&
                FINE.matches(clause.plain) &&
                clauses.subList(index + 1, clauses.size).all { later -> NAMES_PART.containsMatchIn(later.plain) }
            )
    }
}
