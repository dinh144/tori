package vn.tori.shop

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import vn.tori.shop.data.BOOKING_NOT_SENT
import vn.tori.shop.data.Visits
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.data
import vn.tori.shop.feature.account.AccountViewModel
import vn.tori.shop.feature.assistant.AssistantViewModel
import vn.tori.shop.feature.cart.CartNotice
import vn.tori.shop.feature.cart.CartViewModel
import vn.tori.shop.feature.workshop.WorkshopState
import vn.tori.shop.feature.workshop.WorkshopViewModel
import vn.tori.shop.feature.workshop.unsafeToRide
import java.time.LocalDate
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

class WorkshopTest {
    @get:Rule
    val shop = FakeShop()

    private val visits = Visits({ null }, {}, {})
    private val time = "2099-01-02T03:00:00Z"

    private var today = LocalDate.of(2099, 1, 1)
    private var owner: String? = null

    private fun model() = WorkshopViewModel(shop.api(), visits) { today }.apply {
        settled()
        chooseServiceByCode("repair-assessment")
    }

    private fun setupShop() {
        shop.answers["GET /api/services"] = {
            shop.reply(
                """{
                    "services":[
                        {"code":"other-assessment","name_vi":"Đánh giá khác","name_en":"Other assessment","minutes":30,"price_vnd":0,"assessment":true,"active":true,"revision":2},
                        {"code":"quick-check","name_vi":"Kiểm tra nhanh","name_en":"Quick check","minutes":30,"price_vnd":150000,"assessment":false,"active":true,"revision":1},
                        {"code":"repair-assessment","name_vi":"Đánh giá sửa chữa","name_en":"Repair assessment","minutes":30,"price_vnd":0,"assessment":true,"active":true,"revision":2},
                        {"code":"fit-basics","name_vi":"Chỉnh tư thế","name_en":"Fit basics","minutes":45,"price_vnd":300000,"assessment":false,"active":true,"revision":1}
                    ],
                    "stores":[
                        {"id":1,"name_vi":"Thành phố Hồ Chí Minh","name_en":"Ho Chi Minh City"},
                        {"id":2,"name_vi":"Hà Nội","name_en":"Hanoi"}
                    ],
                    "usd_rate":null
                }""",
            )
        }
        shop.answers["GET /api/workshop/availability"] = {
            shop.reply("""{"service_revision":4,"starts_at":["$time"]}""")
        }
        shop.answers["POST /api/bookings/assessment-session"] = { shop.reply(code = 204) }
        shop.answers["POST /api/bookings/assessments"] = {
            shop.reply(
                """{"id":"a1","service_code":"repair-assessment","name_en":"Repair assessment","name_vi":"Đánh giá sửa chữa",
                    "store_name_en":"Ho Chi Minh City","store_name_vi":"Thành phố Hồ Chí Minh","starts_at":"$time","state":"booked"}""",
                201,
            )
        }
        shop.answers["POST /api/workshop/suggestion"] = {
            shop.reply("""{"service":"fit-basics","answered":true}""")
        }
    }

    private fun WorkshopViewModel.settled(): WorkshopState =
        state.await { !it.busy && !it.suggestionBusy && it.catalogue !is Load.Loading && (it.selectedService == null || it.times !is Load.Loading) }

    private fun keys() = shop.requests.filter { it.target == "/api/bookings/assessments" }.map { it.headers["Idempotency-Key"] }

    private fun guestAccount(): AccountViewModel {
        shop.answers["GET /api/cart"] = { shop.reply("""{"checkout_id":"c1","revision":1,"lines":[]}""") }
        shop.answers["POST /api/auth/login"] = { shop.reply("""{"email":"an@example.test","role":"customer"}""") }
        shop.answers["GET /api/me"] = { shop.reply("""{"email":"an@example.test","role":"customer"}""") }
        shop.answers["GET /api/me/orders"] = { shop.reply("[]") }
        val cart = CartViewModel(shop.api())
        val assistant = AssistantViewModel(shop.api(), shop.assistant())
        return accountModel(shop.api(), ::owner, visits, cart, assistant)
    }

    @Test
    fun `waits for service choice before loading times and advances to first free day`() {
        setupShop()
        shop.answers["GET /api/workshop/availability"] = {
            val day = shop.requests.last().target.substringAfter("day=").substringBefore('&')
            shop.reply("""{"service_revision":4,"starts_at":[${if (day == "2099-01-03") "\"$time\"" else ""}]}""")
        }
        val model = WorkshopViewModel(shop.api(), visits) { today }
        val chooser = model.settled()
        assertNull(chooser.selectedService)
        assertTrue(shop.requests.none { it.target.startsWith("/api/workshop/availability") })
        model.chooseServiceByCode("repair-assessment")
        val state = model.settled()
        assertEquals("repair-assessment", state.selectedService?.code)
        assertEquals(1, state.selectedStoreId)
        assertEquals(LocalDate.of(2099, 1, 3), state.day)
        assertEquals(listOf(time), state.times.data?.startsAt)
    }

    @Test
    fun `books repair assessment idempotently and stores visit on phone`() {
        setupShop()
        val model = model()
        model.settled()
        model.chooseTime(time)
        shop.answers["POST /api/bookings/assessments"] = { shop.reply("oops", 502) }
        model.bookAssessment("0901234567")
        assertEquals(LoadError.SERVER, model.settled().problem?.error)

        setupShop()
        model.bookAssessment("0901234567")
        val done = model.settled()
        assertEquals("a1", done.booked?.id)
        assertEquals(1, visits.all.value.size)
        assertEquals(2, keys().size)
        assertEquals(keys()[0], keys()[1])

        model.bookAssessment("other@example.test")
        model.settled()
        assertEquals(3, keys().size)
        assertNotEquals(keys()[1], keys()[2])
    }

    @Test
    fun `only the supported free assessment can be selected or booked`() {
        setupShop()
        val model = model()
        val ready = model.settled()
        assertEquals(listOf("repair-assessment"), ready.services.filter { it.assessment }.map { it.code })
        val unsupported = ready.selectedService!!.copy(code = "other-assessment")
        model.chooseServiceByCode("other-assessment")
        model.chooseService(unsupported)
        assertEquals("repair-assessment", model.state.value.selectedService?.code)
        model.chooseServiceByCode("quick-check")
        model.settled()
        model.chooseTime(time)
        model.bookAssessment("0901234567")
        assertTrue(keys().isEmpty())
    }

    @Test
    fun `late assessment response cannot restore a signed out visit`() {
        setupShop()
        val answer = shop.answers.getValue("POST /api/bookings/assessments")
        val started = CountDownLatch(1)
        val release = CountDownLatch(1)
        shop.answers["POST /api/bookings/assessments"] = {
            started.countDown()
            release.await(5, TimeUnit.SECONDS)
            answer()
        }
        val model = model()
        model.settled()
        model.chooseTime(time)
        model.bookAssessment("0901234567")
        try {
            assertTrue(started.await(5, TimeUnit.SECONDS))
            visits.clear()
        } finally {
            release.countDown()
        }
        assertNull(model.settled().booked)
        assertTrue(visits.all.value.isEmpty())
    }

    @Test
    fun `guest signing in while an assessment booking is in flight keeps and shows it`() {
        setupShop()
        val account = guestAccount()

        val answer = shop.answers.getValue("POST /api/bookings/assessments")
        val started = CountDownLatch(1)
        val release = CountDownLatch(1)
        shop.answers["POST /api/bookings/assessments"] = {
            started.countDown()
            release.await(5, TimeUnit.SECONDS)
            answer()
        }
        val model = model()
        model.settled()
        model.chooseTime(time)
        model.bookAssessment("0901234567")
        try {
            assertTrue(started.await(5, TimeUnit.SECONDS))
            account.signIn("an@example.test", "a long password")
            account.state.await { !it.busy && it.orders is Load.Ready }
        } finally {
            release.countDown()
        }
        assertEquals("a1", model.state.await { it.booked != null }.booked?.id)
        assertEquals(listOf("a1"), visits.all.value.map { it.id })
    }

    @Test
    fun `guest signing in during visitor setup is told the assessment was not sent`() {
        setupShop()
        val account = guestAccount()
        val started = CountDownLatch(1)
        val release = CountDownLatch(1)
        shop.answers["POST /api/bookings/assessment-session"] = {
            started.countDown()
            release.await(5, TimeUnit.SECONDS)
            shop.reply(code = 204)
        }
        val model = model()
        model.settled()
        model.chooseTime(time)
        model.bookAssessment("0901234567")
        try {
            assertTrue(started.await(5, TimeUnit.SECONDS))
            account.signIn("an@example.test", "a long password")
            account.state.await { !it.busy && it.orders is Load.Ready }
        } finally {
            release.countDown()
        }
        val interrupted = model.state.await { it.problem != null }
        assertEquals(BOOKING_NOT_SENT, interrupted.problem?.code)
        assertFalse(interrupted.busy)
        assertNull(interrupted.booked)
        assertTrue(keys().isEmpty())
        assertTrue(visits.all.value.isEmpty())
    }

    @Test
    fun `assessment session refusal does not post or keep a booking`() {
        setupShop()
        shop.answers["POST /api/bookings/assessment-session"] = { shop.refuse("session_required", 401) }
        val model = model()
        model.settled()
        model.chooseTime(time)
        model.bookAssessment("0901234567")
        val refused = model.settled()
        assertEquals(LoadError.SIGN_IN, refused.problem?.error)
        assertNull(refused.booked)
        assertTrue(keys().isEmpty())
        assertTrue(visits.all.value.isEmpty())
    }

    @Test
    fun `resume and refresh roll the date window and preserve only in range picks`() {
        setupShop()
        val model = model()
        model.settled()
        val chosen = today.plusDays(1)
        model.chooseDay(chosen)
        model.settled()
        today = chosen
        model.resume()
        assertEquals(chosen, model.settled().day)
        assertEquals(chosen.plusDays(13), model.state.value.days.last())
        today = chosen.plusDays(1)
        model.refresh()
        val refreshed = model.settled()
        assertEquals(today, refreshed.days.first())
        assertEquals(today, refreshed.day)
        assertNull(refreshed.time)
        assertTrue(shop.asked.last().contains("day=$today"))
    }

    @Test
    fun `adds paid workshop service to cart`() {
        setupShop()
        shop.answers["GET /api/cart"] = {
            shop.reply("""{"checkout_id":"c1","revision":1,"lines":[],"services":[]}""")
        }
        shop.answers["POST /api/cart/services"] = {
            shop.reply("""{"checkout_id":"c1","revision":2,"lines":[],"services":[{"id":"s1","service":"quick-check","store_id":1,"starts_at":"$time"}]}""", 201)
        }
        val cart = CartViewModel(shop.api())
        val model = model()
        model.settled()
        model.chooseServiceByCode("quick-check")
        model.settled()
        model.chooseTime(time)
        model.addPaidService(cart)
        val cartState = cart.state.await { !it.busy && it.cart?.services?.isNotEmpty() == true }
        assertEquals("quick-check", cartState.cart?.services?.single()?.service)
        assertTrue(model.state.await { it.addedToCart }.addedToCart)
        assertTrue(shop.asked.any { it == """POST /api/cart/services {"checkout_id":"c1","revision":1,"service":"quick-check","store_id":1,"starts_at":"$time"}""" })
        model.addPaidService(cart)
        model.state.await { it.addedToCart }
        assertEquals(1, shop.asked.count { it.startsWith("POST /api/cart/services") })
    }

    @Test
    fun `changing service returns to the chooser and drops its time`() {
        setupShop()
        val model = model()
        model.settled()
        model.chooseTime(time)
        model.chooseService(null)
        val chooser = model.settled()
        assertNull(chooser.selectedService)
        assertNull(chooser.time)
        assertEquals(Load.Loading, chooser.times)
    }

    @Test
    fun `blank assessment contact does not start a visitor session`() {
        setupShop()
        val model = model()
        model.settled()
        model.chooseTime(time)
        model.bookAssessment("   ")
        assertFalse(model.state.value.busy)
        assertTrue(shop.requests.none { it.target.startsWith("/api/bookings/assessment") })
        assertTrue(visits.all.value.isEmpty())
    }

    @Test
    fun `a different store in the returned cart cannot confirm the appointment`() {
        setupShop()
        shop.answers["GET /api/cart"] = {
            shop.reply("""{"checkout_id":"c1","revision":1,"lines":[]}""")
        }
        shop.answers["POST /api/cart/services"] = {
            shop.reply("""{"checkout_id":"c1","revision":2,"lines":[],"services":[{"id":"s1","service":"quick-check","store_id":2,"starts_at":"$time"}]}""", 201)
        }
        val cart = CartViewModel(shop.api())
        val model = model()
        model.chooseServiceByCode("quick-check")
        model.settled()
        model.chooseTime(time)
        model.addPaidService(cart)
        assertEquals(CartNotice.ERROR, cart.state.await { it.notice == CartNotice.ERROR }.notice)
        assertFalse(model.state.value.addedToCart)
        assertEquals(time, model.state.value.time)

        shop.answers["POST /api/cart/services"] = { shop.refuse("cart_full") }
        model.addPaidService(cart)
        assertEquals(CartNotice.FULL, cart.state.await { it.notice == CartNotice.FULL }.notice)
        assertFalse(model.state.value.addedToCart)
        assertEquals(time, model.state.value.time)
    }

    @Test
    fun `detects unsafe brake, fork, and frame faults and skips AI call`() {
        assertTrue(unsafeToRide("Phanh trước không ăn"))
        assertTrue(unsafeToRide("Phuộc bị kêu và nứt khung"))
        assertTrue(unsafeToRide("Front brake rotor rubs and fork is loose"))
        assertTrue(unsafeToRide("Tay lái bị lỏng"))
        assertFalse(unsafeToRide("Yên cao quá cần chỉnh lại"))
        assertFalse(unsafeToRide("Phanh vẫn tốt, xích kêu"))
        assertFalse(unsafeToRide("Lên lịch kiểm tra 3 tháng nay rồi"))

        setupShop()
        val model = model()
        model.settled()
        shop.asked.clear()
        model.updateFaultWords("Phanh không ăn")
        model.suggestService()
        assertFalse(model.state.value.suggestionBusy)
        assertTrue(shop.asked.isEmpty())

        model.updateFaultWords("Yên cao quá, đau lưng")
        model.suggestService()
        val suggested = model.settled()
        assertEquals("fit-basics", suggested.suggestedCode)
        assertEquals(true, suggested.suggestionReplied)
        assertNull(suggested.problem)
    }

    @Test
    fun `cancels in-flight service suggestion when fault description changes`() {
        setupShop()
        val started = CountDownLatch(1)
        val release = CountDownLatch(1)
        shop.answers["POST /api/workshop/suggestion"] = {
            started.countDown()
            release.await(5, TimeUnit.SECONDS)
            shop.reply("""{"service":"fit-basics","answered":true}""")
        }
        val model = model()
        model.settled()

        try {
            model.updateFaultWords("Yên cao quá")
            model.suggestService()
            assertTrue(started.await(5, TimeUnit.SECONDS))
            assertTrue(model.state.value.suggestionBusy)

            model.updateFaultWords("Phanh không ăn")
            assertFalse(model.state.value.suggestionBusy)
            assertNull(model.state.value.suggestedCode)
            assertNull(model.state.value.suggestionReplied)
            assertTrue(model.state.value.unsafe)
        } finally {
            release.countDown()
        }

        Thread.sleep(100)
        assertFalse(model.state.value.suggestionBusy)
        assertNull(model.state.value.suggestedCode)
        assertNull(model.state.value.suggestionReplied)
    }

    @Test
    fun `matches web fault-words safety rules across all reviewed cases`() {
        val warns = listOf(
            "phanh không ăn", "Phanh trước bị kêu", "đĩa phanh cong", "má phanh mòn hết", "thắng sau yếu lắm", "bóp thắng không dính", "xe không dừng lại được",
            "mất phanh khi xuống dốc", "xe không có phanh sau", "phuộc bị chảy dầu", "phuột trước kêu cót két", "giảm xóc cứng đơ", "nhún trước không đàn hồi", "chảng ba bị cong",
            "khung xe bị nứt", "sườn xe bị cong", "gióng dưới có vết nứt", "mối hàn bị hở", "càng sau bị lệch", "xe gãy đôi", "Khung giờ nào cũng được, khung xe bị nứt",
            "phanh khong an", "thang truoc khong an", "thang sau yeu", "phuoc truoc bi cong", "giam xoc bi hong", "khung xe bi nut", "suon xe bi gay", "xe bi nut", "fanh sau ko an", "phuoocj chay dau", "thawngs khong an",
            "2 thang truoc sau deu mon", "PHANH HỎNG", "pha\u0309nh, phuo\u0323\u0302c kêu", "xe ko dung lai duoc", "xe khong dung duoc", "trượt khi mới thắng gấp", "thắng mấy hôm nay yếu",
            "The brakes squeal", "front brake is spongy", "my breaks dont work", "bent rotor", "It won't stop in the rain", "The bike can’t stop", "fork is leaking oil", "suspension feels loose", "steerer is loose",
            "crack near the seat tube", "The frame is cracked", "broken weld", "chainstay is dented", "the bike snapped in half",
            "phanh vẫn tốt không?", "phanh vẫn tốt?", "phanh không tốt", "phanh không ổn", "phanh bị ồn", "phanh on", "phanh vẫn tốt nhưng hơi kêu", "phanh vẫn tốt, chỉ phải bóp rất sâu", "phanh vẫn tốt, phuộc bị chảy dầu",
            "phanh sau vẫn tốt, phanh trước không ăn", "phanh trước đây vẫn tốt", "không phải phanh thì là phuộc", "phanh vẫn tốt, xích kêu, bóp mạnh mới dừng",
            "The brakes are not fine", "Are the brakes fine", "the brakes are fine but they slip when wet", "brakes used to work fine", "The brakes are fine. They only squeal.", "brakes work well only when dry", "nothing wrong with the brakes, the fork is bent",
        )
        warns.forEach { assertTrue("Expected unsafe: $it", unsafeToRide(it)) }

        val doesNotWarn = listOf(
            "", "   ", "?!",
            "phanh vẫn tốt", "Phanh vẫn tốt.", "phanh van tot", "phanh trước và phanh sau vẫn còn tốt", "phanh ổn", "phanh vẫn ăn", "phanh và phuộc đều bình thường", "khung xe không sao", "phanh không bị gì",
            "phanh vẫn tốt, xích bị tuột", "xích kêu, phanh vẫn tốt", "không phải phanh", "không phải do phanh, xích kêu", "phanh vẫn tốt, phuộc cũng tốt, lốp bị xẹp",
            "The brakes are fine", "Brakes still work fine, the chain slips", "my front brake is okay", "it's not the brakes", "There is nothing wrong with the brakes. Gears skip.", "no problem with the fork",
            "xích bị tuột", "lốp bị xẹp", "khó sang số", "khung giờ sáng", "sườn dốc gần nhà", "đi mỗi tháng 200 km", "moi thang di 200 km", "3 thang nay chua bao duong", "mua xe 2 thang truoc", "leo cầu thang", "mừng chiến thắng", "xe lau khong dung", "leo cau thang",
            "xe đi thẳng được", "ở Phước Long", "đi phượt về, xe bẩn", "Flat tyre", "The chain is rusty", "gears skip", "in that timeframe", "saddle is too high",
        )
        doesNotWarn.forEach { assertFalse("Expected safe: $it", unsafeToRide(it)) }

        val reviewedDangerous = listOf(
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
        )
        reviewedDangerous.forEach { assertTrue("Expected unsafe (reviewed): $it", unsafeToRide(it)) }

        val reviewedHarmless = listOf(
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
        )
        assertEquals(
            listOf("chỉnh phanh giúp em", "adjust the brakes", "thay má phanh định kỳ", "wheel reflectors missing"),
            reviewedHarmless.filter(::unsafeToRide),
        )
    }
}
