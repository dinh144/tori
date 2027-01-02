import { interfaceLabels } from "./admin-catalogue-fit-helpers";
import { formatPrice, orderCode, type Locale, type MakerNote } from "./api";
import { statusLabel } from "./staff-status";

type Pair = [vi: string, en: string];
type Names = { vi: string; en: string };

/** One entry of the change log, as the server sends it. */
export type Change = {
  action: string; actor_id?: string; actor_email: string | null; person_email?: string | null; order_id?: string | null; store_id: number | null;
  /** The name at the time of the change. */
  target?: Names | null;
  /** [before, after] or [value]; empty when nothing had a value, null when nobody recorded it. */
  changes?: Record<string, unknown[]> | null;
  reason?: string | null;
};

// {name} is the name at that time, with the word before it that names the thing when there is none.
export const kinds: Record<string, { name: Pair; says: Pair }> = {
  "account.delete": { name: ["Xóa tài khoản khách", "Delete customer account"], says: ["đã xóa một tài khoản khách theo yêu cầu", "deleted a customer account as asked"] },
  "product.edit": { name: ["Sửa sản phẩm", "Edit product"], says: ["đã sửa {sản phẩm}", "edited {a product}"] },
  "product.create": { name: ["Thêm sản phẩm", "Add product"], says: ["đã thêm {sản phẩm}", "added {a product}"] },
  "sku.create": { name: ["Thêm mã hàng", "Add SKU"], says: ["đã thêm mã hàng {}", "added the SKU {}"] },
  "sku.edit": { name: ["Sửa mã hàng", "Edit SKU"], says: ["đã sửa mã hàng {}", "edited the SKU {}"] },
  "stock.receive": { name: ["Nhập kho", "Receive stock"], says: ["đã nhập kho {một mặt hàng}", "received stock of {an item}"] },
  "stock.adjust": { name: ["Điều chỉnh tồn kho", "Adjust stock"], says: ["đã điều chỉnh tồn kho của {một mặt hàng}", "adjusted the stock of {an item}"] },
  "staff.invite": { name: ["Mời nhân viên", "Invite staff"], says: ["đã mời {person} làm nhân viên", "invited {person} to the staff"] },
  "staff.join": { name: ["Nhận lời mời", "Accept invitation"], says: ["đã nhận lời mời làm nhân viên", "accepted the staff invitation"] },
  "staff.lock": { name: ["Khóa tài khoản", "Lock account"], says: ["đã khóa tài khoản của {person}", "locked the account of {person}"] },
  "staff.unlock": { name: ["Mở khóa tài khoản", "Unlock account"], says: ["đã mở khóa tài khoản của {person}", "unlocked the account of {person}"] },
  "staff.withdraw": { name: ["Rút lời mời", "Withdraw invitation"], says: ["đã rút lời mời của {person}", "withdrew the invitation of {person}"] },
  "role.change": { name: ["Đổi vai trò", "Change role"], says: ["đã đổi vai trò của {person}", "changed the role of {person}"] },
  "staff.two_step_reset": { name: ["Đặt lại xác minh hai bước", "Reset two-step verification"], says: ["đã đặt lại xác minh hai bước cho {person}", "reset two-step verification for {person}"] },
  "delivery.coverage": { name: ["Sửa vùng giao hàng", "Edit delivery coverage"], says: ["đã sửa vùng giao hàng {}", "edited the delivery area {}"] },
  "delivery.fee": { name: ["Sửa phí giao hàng", "Edit delivery fee"], says: ["đã sửa phí giao hàng đến {một khu vực}", "edited the delivery fee to {an area}"] },
  "delivery.fee_remove": { name: ["Xóa mức phí giao hàng", "Remove delivery fee"], says: ["đã xóa một mức phí giao hàng đến {một khu vực}", "removed a delivery fee to {an area}"] },
  "discount.policy": { name: ["Sửa chính sách giảm giá", "Edit discount policy"], says: ["đã đổi giới hạn giảm giá", "changed the discount limit"] },
  "discount.code": { name: ["Sửa mã giảm giá", "Edit discount code"], says: ["đã sửa mã giảm giá {}", "edited the discount code {}"] },
  "reward.offer": { name: ["Sửa ưu đãi điểm", "Edit point offer"], says: ["đã sửa ưu đãi điểm {}", "edited the point offer {}"] },
  "price.accept": { name: ["Áp dụng giá đề xuất", "Accept suggested price"], says: ["đã áp dụng giá đề xuất cho {một mặt hàng}", "accepted the suggested price of {an item}"] },
  "price.dismiss": { name: ["Bỏ qua đề xuất giá", "Dismiss price suggestion"], says: ["đã bỏ qua đề xuất giá của {sản phẩm}", "dismissed the price suggestion for {a product}"] },
  "price.undo": { name: ["Hoàn tác giá đã áp dụng", "Undo an applied price"], says: ["đã hoàn tác giá đã áp dụng của {một mặt hàng}", "undid the applied price of {an item}"] },
  "price.limits": { name: ["Sửa giới hạn gợi ý giá", "Edit price suggestion limits"], says: ["đã sửa giới hạn gợi ý giá", "changed the limits of price suggestions"] },
  "reward.rule": { name: ["Sửa quy tắc điểm thưởng", "Edit reward rule"], says: ["đã đổi quy tắc điểm thưởng", "changed the reward rule"] },
  "csv.import": { name: ["Nhập tệp CSV", "Import CSV file"], says: ["đã nhập một tệp CSV", "imported a CSV file"] },
  "build.review": { name: ["Duyệt xe của khách", "Review a customer build"], says: ["đã xem xét một xe khách ráp từ {sản phẩm}", "reviewed a customer build of {a product}"] },
  "ride.create": { name: ["Tạo chuyến đạp chung", "Create group ride"], says: ["đã tạo chuyến đạp chung {}", "created the group ride {}"] },
  "ride.change": { name: ["Sửa chuyến đạp chung", "Change group ride"], says: ["đã sửa chuyến đạp chung {}", "changed the group ride {}"] },
  "ride.cancel": { name: ["Hủy chuyến đạp chung", "Cancel group ride"], says: ["đã hủy chuyến đạp chung {}", "cancelled the group ride {}"] },
  "question.answer": { name: ["Trả lời câu hỏi về sản phẩm", "Answer a product question"], says: ["đã trả lời một câu hỏi về {sản phẩm}", "answered a question about {a product}"] },
  "post.moderate": { name: ["Ẩn, hiện câu hỏi và bình luận", "Hide or show a question or comment"], says: ["đã ẩn hoặc hiện lại một câu hỏi, bình luận ở {một trang}", "hid or restored a question or comment on {a page}"] },
  "report.close": { name: ["Đóng báo cáo nội dung", "Close a content report"], says: ["đã đóng báo cáo về một nội dung ở {một trang}, giữ nguyên nội dung", "closed the reports about something on {a page} and left it as it was"] },
  "launch.create": { name: ["Thêm mục bình chọn", "Add a voting item"], says: ["đã thêm mục bình chọn {}", "added the voting item {}"] },
  "launch.photo": { name: ["Đổi ảnh mục bình chọn", "Change the photo of a voting item"], says: ["đã đổi ảnh của mục bình chọn {}", "changed the photo of the voting item {}"] },
  "launch.open": { name: ["Mở bình chọn", "Open voting"], says: ["đã mở bình chọn cho {một mẫu xe}", "opened voting for {an item}"] },
  "launch.close": { name: ["Đóng bình chọn", "Close voting"], says: ["đã đóng bình chọn cho {một mẫu xe}", "closed voting for {an item}"] },
  "journal.create": { name: ["Tạo bài viết", "Create post"], says: ["đã tạo bài viết {}", "created the post {}"] },
  "journal.update": { name: ["Sửa bài viết", "Edit post"], says: ["đã sửa bài viết {}", "edited the post {}"] },
  "journal.publish": { name: ["Đăng bài viết", "Publish post"], says: ["đã đăng bài viết {}", "published the post {}"] },
  "journal.unpublish": { name: ["Gỡ bài viết", "Unpublish post"], says: ["đã gỡ bài viết {}", "unpublished the post {}"] },
  "journal.archive": { name: ["Lưu trữ bài viết", "Archive post"], says: ["đã lưu trữ bài viết {}", "archived the post {}"] },
  "category.create": { name: ["Thêm danh mục", "Add category"], says: ["đã thêm danh mục {}", "added the category {}"] },
  "category.rename": { name: ["Đổi tên danh mục", "Rename category"], says: ["đã đổi tên danh mục {}", "renamed the category {}"] },
  "category.retire": { name: ["Ngừng dùng danh mục", "Retire category"], says: ["đã ngừng dùng danh mục {}", "retired the category {}"] },
  "brand.create": { name: ["Thêm thương hiệu", "Add brand"], says: ["đã thêm thương hiệu {}", "added the brand {}"] },
  "brand.update": { name: ["Sửa thương hiệu", "Edit brand"], says: ["đã sửa thương hiệu {}", "edited the brand {}"] },
  "brand.retire": { name: ["Ngừng dùng thương hiệu", "Retire brand"], says: ["đã ngừng dùng thương hiệu {}", "retired the brand {}"] },
  "brand.reactivate": { name: ["Dùng lại thương hiệu", "Reactivate brand"], says: ["đã dùng lại thương hiệu {}", "reactivated the brand {}"] },
  "brand.delete": { name: ["Xóa thương hiệu", "Delete brand"], says: ["đã xóa thương hiệu {}", "deleted the brand {}"] },
  "tag.create": { name: ["Thêm nhãn", "Add tag"], says: ["đã thêm nhãn {}", "added the tag {}"] },
  "tag.update": { name: ["Sửa nhãn", "Edit tag"], says: ["đã sửa nhãn {}", "edited the tag {}"] },
  "tag.retire": { name: ["Ngừng dùng nhãn", "Retire tag"], says: ["đã ngừng dùng nhãn {}", "retired the tag {}"] },
  "tag.reactivate": { name: ["Dùng lại nhãn", "Reactivate tag"], says: ["đã dùng lại nhãn {}", "reactivated the tag {}"] },
  "tag.delete": { name: ["Xóa nhãn", "Delete tag"], says: ["đã xóa nhãn {}", "deleted the tag {}"] },
  "size_rule.save": { name: ["Lưu quy tắc chọn cỡ", "Save size rules"], says: ["đã lưu quy tắc chọn cỡ của {một xe}", "saved the size rules of {a bike}"] },
  "hotspot.create": { name: ["Thêm điểm bấm 3D", "Add 3D hotspot"], says: ["đã thêm điểm bấm 3D {}", "added the 3D hotspot {}"] },
  "hotspot.update": { name: ["Sửa điểm bấm 3D", "Edit 3D hotspot"], says: ["đã sửa điểm bấm 3D {}", "edited the 3D hotspot {}"] },
  "hotspot.delete": { name: ["Xóa điểm bấm 3D", "Delete 3D hotspot"], says: ["đã xóa điểm bấm 3D {}", "deleted the 3D hotspot {}"] },
  "photo.upload": { name: ["Tải ảnh lên", "Upload photo"], says: ["đã thêm một ảnh cho {sản phẩm}", "added a photo to {a product}"] },
  "photo.reorder": { name: ["Sắp xếp ảnh", "Reorder photos"], says: ["đã sắp xếp lại ảnh của {sản phẩm}", "reordered the photos of {a product}"] },
  "photo.alt": { name: ["Sửa mô tả ảnh", "Edit photo alt text"], says: ["đã sửa mô tả một ảnh của {sản phẩm}", "edited the text of a photo of {a product}"] },
  "photo.retire": { name: ["Ngừng dùng ảnh", "Retire photo"], says: ["đã ngừng dùng một ảnh của {sản phẩm}", "retired a photo of {a product}"] },
  "video.save": { name: ["Lưu video chính hãng", "Save official video"], says: ["đã lưu video chính hãng của {một sản phẩm}", "saved the official video of {a product}"] },
  "video.delete": { name: ["Gỡ video chính hãng", "Delete official video"], says: ["đã gỡ video chính hãng của {một sản phẩm}", "removed the official video of {a product}"] },
  "assistant.setting": { name: ["Sửa cài đặt trợ lý AI", "Edit AI assistant settings"], says: ["đã sửa cài đặt trợ lý AI", "changed the AI assistant settings"] },
  "bank_transfer.close": { name: ["Đóng khoản chuyển khoản chưa rõ", "Close unknown bank transfer"], says: ["đã đóng một khoản chuyển khoản chưa rõ", "closed an unknown bank transfer"] },
  "knowledge.answer": { name: ["Sửa câu trả lời của trợ lý", "Edit an answer of the assistant"], says: ["đã sửa câu trả lời của trợ lý {}", "edited the assistant's answer {}"] },
  "knowledge.gap": { name: ["Dạy trợ lý một câu hỏi", "Teach the assistant a question"], says: ["đã dạy trợ lý một câu hỏi cho câu trả lời {}", "taught the assistant a question for the answer {}"] },
  "knowledge.skip": { name: ["Bỏ qua câu hỏi chưa trả lời tốt", "Dismiss a question to review"], says: ["đã bỏ qua một câu trợ lý chưa trả lời tốt", "dismissed a question the assistant had not answered well"] },
  "cash.pickup": { name: ["Thu tiền khi nhận tại cửa hàng", "Cash at pickup"], says: ["đã xử lý việc nhận hàng trả tiền tại cửa hàng của {order}", "handled the pickup paid at the store of {order}"] },
  "cash.delivery": { name: ["Thu tiền khi giao hàng", "Cash on delivery"], says: ["đã xử lý kiện hàng trả tiền khi nhận của {order}", "handled the parcel paid on delivery of {order}"] },
  "cash.refund": { name: ["Hoàn tiền mặt", "Cash refund"], says: ["đã hoàn tiền mặt cho {order}", "paid a cash refund for {order}"] },
  "counter.sale": { name: ["Bán tại quầy", "Counter sale"], says: ["đã bán {order} tại quầy", "sold {order} at the counter"] },
  "repair.payment": { name: ["Thu tiền sửa xe", "Repair payment"], says: ["đã thu tiền sửa xe của {order}", "took the repair payment of {order}"] },
  "till.open": { name: ["Mở ca bán hàng", "Open a shift"], says: ["đã mở ca bán hàng", "opened a shift"] },
  "till.close": { name: ["Đóng ca bán hàng", "Close a shift"], says: ["đã đóng ca bán hàng", "closed a shift"] },
  "variant.barcode": { name: ["Gắn mã vạch", "Link a bar code"], says: ["đã đổi mã vạch của {một mặt hàng}", "changed the bar code of {an item}"] },
  "refund.retry": { name: ["Gửi lại khoản hoàn tiền", "Send refund again"], says: ["đã gửi lại khoản hoàn tiền của {order}", "sent the refund of {order} again"] },
  "mail.retry": { name: ["Xếp hàng gửi lại thư", "Queue email retry"], says: ["đã xếp hàng gửi lại thư", "queued an email retry"] },
  "refund.paid_by_hand": { name: ["Đóng khoản hoàn tiền để tự trả", "Close refund paid by hand"], says: ["đã đóng khoản hoàn tiền tự trả của {order}", "closed the refund of {order} as paid by hand"] },
  "return.requested": { name: ["Ghi yêu cầu trả hàng tại quầy", "Record a return request at the desk"], says: ["đã ghi yêu cầu trả {một món hàng} của {order} tại quầy", "recorded a return request for {an item} from {order} at the desk"] },
  "return.approved": { name: ["Duyệt yêu cầu trả, đổi hàng", "Approve return or exchange"], says: ["đã duyệt yêu cầu trả, đổi {một món hàng} của {order}", "approved the return or exchange of {an item} from {order}"] },
  "return.rejected": { name: ["Từ chối yêu cầu trả, đổi hàng", "Refuse return or exchange"], says: ["đã từ chối yêu cầu trả, đổi {một món hàng} của {order}", "refused the return or exchange of {an item} from {order}"] },
  "return.received": { name: ["Nhận lại hàng để kiểm tra", "Receive returned item"], says: ["đã nhận lại {một món hàng} của {order} để kiểm tra", "received {an item} back from {order} for inspection"] },
  "return.exchanged": { name: ["Giao món đổi cho khách", "Hand over exchanged item"], says: ["đã giao món đổi cho {một món hàng} của {order}", "handed over the exchange for {an item} from {order}"] },
  "return.completed": { name: ["Hoàn tất trả hàng", "Complete return"], says: ["đã hoàn tất việc trả {một món hàng} của {order}", "completed the return of {an item} from {order}"] },
  "return.update": { name: ["Xử lý yêu cầu trả hàng (mục cũ)", "Update return claim (older entries)"], says: ["đã xử lý yêu cầu trả hàng của {order}", "updated the return claim of {order}"] },
  "workshop.day": { name: ["Sửa lịch xưởng", "Edit workshop day"], says: ["đã sửa giờ mở xưởng của một ngày", "edited the workshop hours of a day"] },
  "service.edit": { name: ["Sửa dịch vụ xưởng", "Edit workshop service"], says: ["đã sửa dịch vụ {}", "edited the service {}"] },
  "service.create": { name: ["Tạo dịch vụ xưởng", "Create workshop service"], says: ["đã tạo dịch vụ {}", "created the service {}"] },
  "booking.action": { name: ["Xử lý lịch hẹn", "Update booking"], says: ["đã xử lý lịch hẹn {}", "updated the booking {}"] },
  "fit.withdraw": { name: ["Thu hồi quy tắc lắp ráp", "Withdraw fit rule"], says: ["đã thu hồi quy tắc lắp ráp của {một phụ tùng}", "withdrew the fit rule of {a part}"] },
  "pickup.slot": { name: ["Sửa khung giờ nhận hàng", "Edit pickup slot"], says: ["đã sửa một khung giờ nhận hàng", "edited a pickup slot"] },
  "shipment.dispatch": { name: ["Gửi hàng", "Dispatch shipment"], says: ["đã gửi kiện hàng của {order}", "sent the parcel of {order}"] },
  "shipment.deliver": { name: ["Giao hàng xong", "Mark delivered"], says: ["đã ghi nhận kiện hàng của {order} được giao", "marked the parcel of {order} as delivered"] },
  "shipment.miss": { name: ["Không giao được kiện hàng", "Parcel not delivered"], says: ["đã ghi nhận kiện hàng của {order} không giao được", "recorded that the parcel of {order} was not delivered"] },
  "trip.start": { name: ["Bắt đầu giao hàng (mô phỏng)", "Start delivery (simulated)"], says: ["đã bắt đầu chuyến giao mô phỏng của {order}", "started the simulated delivery of {order}"] },
  "trip.pause": { name: ["Tạm dừng giao hàng (mô phỏng)", "Pause delivery (simulated)"], says: ["đã tạm dừng chuyến giao mô phỏng của {order}", "paused the simulated delivery of {order}"] },
  "trip.resume": { name: ["Tiếp tục giao hàng (mô phỏng)", "Resume delivery (simulated)"], says: ["đã cho chạy tiếp chuyến giao mô phỏng của {order}", "resumed the simulated delivery of {order}"] },
  "trip.next": { name: ["Sang bước giao hàng tiếp theo (mô phỏng)", "Skip to the next delivery step (simulated)"], says: ["đã chuyển chuyến giao mô phỏng của {order} sang bước tiếp theo", "moved the simulated delivery of {order} to its next step"] },
  "trip.speed": { name: ["Đổi tốc độ giao hàng (mô phỏng)", "Change delivery speed (simulated)"], says: ["đã đổi tốc độ chuyến giao mô phỏng của {order}", "changed the speed of the simulated delivery of {order}"] },
  "transfer.update": { name: ["Chuyển kho", "Stock transfer"], says: ["đã cập nhật việc chuyển hàng của {order} đến {cửa hàng nhận}", "updated the transfer of {order} to {the receiving store}"] },
  "warranty.request": { name: ["Ghi yêu cầu bảo hành tại quầy", "Record a warranty request at the desk"], says: ["đã ghi yêu cầu bảo hành {một món hàng} của {order} tại quầy", "recorded a warranty request for {an item} from {order} at the desk"] },
  "warranty.update": { name: ["Xử lý yêu cầu bảo hành", "Update warranty request"], says: ["đã xử lý yêu cầu bảo hành {một món hàng} của {order}", "updated the warranty request for {an item} from {order}"] },
  "order.ready": { name: ["Báo hàng sẵn sàng", "Order marked ready"], says: ["đã báo {order} sẵn sàng để nhận", "marked {order} as ready to collect"] },
  "order.collect": { name: ["Khách nhận hàng", "Order collected"], says: ["đã ghi nhận khách nhận {order}", "recorded that {order} was collected"] },
  "order.handover": { name: ["Bàn giao xe", "Bike handover"], says: ["đã ghi một bước bàn giao {một món hàng} của {order}", "recorded a handover step of {an item} from {order}"] },
  "order.serial": { name: ["Ghi số khung xe", "Record frame serial"], says: ["đã ghi số khung của {một chiếc xe} trong {order}", "recorded the frame serial of {a bike} from {order}"] },
  "repair.quote": { name: ["Lập báo giá sửa chữa", "Issue repair quote"], says: ["đã lập báo giá sửa chữa", "issued a repair quote"] },
  "repair.work": { name: ["Ghi công việc sửa chữa", "Record repair work"], says: ["đã ghi công việc sửa chữa", "recorded repair work"] },
  "review.moderate": { name: ["Kiểm duyệt đánh giá", "Moderate review"], says: ["đã kiểm duyệt một đánh giá về {sản phẩm}", "moderated a review of {a product}"] },
  "support.hours": { name: ["Sửa giờ hỗ trợ", "Edit support hours"], says: ["đã sửa giờ hỗ trợ", "changed the support hours"] },
  "support.claim": { name: ["Nhận hỗ trợ", "Claim support thread"], says: ["đã nhận hỗ trợ một khách", "took over a support conversation"] },
  "support.release": { name: ["Trả về hàng chờ", "Return chat to queue"], says: ["đã trả cuộc hỗ trợ về hàng chờ", "returned a support conversation to the queue"] },
  "support.close": { name: ["Đóng hỗ trợ", "Close support thread"], says: ["đã đóng một cuộc hỗ trợ", "closed a support conversation"] },
  "support.reply": { name: ["Trả lời khách", "Reply to customer"], says: ["đã trả lời một khách", "replied to a customer"] },
  "trade_in.quote": { name: ["Báo giá thu cũ", "Quote trade-in"], says: ["đã báo giá thu một xe cũ", "quoted a trade-in"] },
  "trade_in.decline": { name: ["Từ chối thu cũ", "Decline trade-in"], says: ["đã từ chối thu một xe cũ", "declined a trade-in"] },
  "pre_owned.create": { name: ["Đăng bán xe cũ", "List pre-owned bike"], says: ["đã đăng bán xe cũ {một chiếc xe}", "listed the pre-owned bike {a bike}"] },
  "pre_owned.update": { name: ["Sửa xe cũ bán lại", "Edit pre-owned bike"], says: ["đã sửa thông tin xe cũ {một chiếc xe}", "edited the pre-owned bike {a bike}"] },
  "store.update": { name: ["Sửa thông tin cửa hàng", "Edit store information"], says: ["đã sửa thông tin cửa hàng", "edited the store information"] },
};

type Write = (value: never, locale: Locale) => string;
type Field = { words: Pair; none?: Pair; write?: Write };

const tag = (locale: Locale) => locale === "vi" ? "vi-VN" : "en-US";
const pick = (locale: Locale, [vi, en]: Pair) => locale === "vi" ? vi : en;
const number = (value: number, locale: Locale) => new Intl.NumberFormat(tag(locale)).format(value);
const units = (vi: string, en: string): Write => (value: number, locale) => `${number(value, locale)} ${pick(locale, [vi, value === 1 ? en.replace(/s$/, "") : en])}`;
const money: Write = (value: number, locale) => formatPrice(value, locale, "VND");
const dollars: Write = (value: number, locale) => `US$${new Intl.NumberFormat(tag(locale), { maximumFractionDigits: 4 }).format(value / 1e9)}`;
const share: Write = (value: number, locale) => new Intl.NumberFormat(tag(locale), { style: "percent", maximumFractionDigits: 2 }).format(value / 10_000);
const moment: Write = (value: string, locale) => new Intl.DateTimeFormat(tag(locale), { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));
const day = (value: string, locale: Locale) => new Intl.DateTimeFormat(tag(locale), { dateStyle: "medium", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(`${value}T00:00:00+07:00`));
const yes = (on: Pair, off: Pair): Write => (value: boolean, locale) => pick(locale, value ? on : off);
const words = (table: Record<string, Pair>): Write => (value: string, locale) => table[value] ? pick(locale, table[value]) : statusLabel(value, locale).toLocaleLowerCase(tag(locale));
const quoted: Write = (value: string) => `“${value}”`;

const weekdays: Pair[] = [["thứ Hai", "Monday"], ["thứ Ba", "Tuesday"], ["thứ Tư", "Wednesday"], ["thứ Năm", "Thursday"], ["thứ Sáu", "Friday"], ["thứ Bảy", "Saturday"], ["Chủ nhật", "Sunday"]];
const shut: Pair = ["đóng cửa", "closed"];
const opening = (at: number): Field => ({ words: weekdays[at], none: shut });
const inUse = yes(["đang dùng", "in use"], ["ngừng dùng", "not in use"]);
const plainly = yes(["có", "yes"], ["không", "no"]);

// Beside those that staff-status.ts has for the orders.
const states: Record<string, Pair> = {
  draft: ["bản nháp", "draft"], published: ["đã đăng", "published"], archived: ["đã lưu trữ", "archived"], active: ["đang bán", "on sale"],
  cancelled_by_shop: ["cửa hàng đã hủy", "cancelled by the shop"], cancelled_by_customer: ["khách đã hủy", "cancelled by the customer"],
  accepted: ["đã tiếp nhận", "accepted"], refused: ["bị từ chối", "refused"], sent_to_brand: ["đã gửi cho hãng", "sent to the brand"], repaired: ["đã sửa xong", "repaired"],
  due: ["chờ gửi", "due"], blocked: ["bị chặn", "blocked"], needs_review: ["cần xem lại", "needs a review"], pending: ["chờ duyệt", "waiting for approval"], approved: ["đã duyệt", "approved"], rejected: ["không được duyệt", "not approved"], succeeded: ["đã trả", "paid"],
  waiting: ["chờ trả lời", "waiting for an answer"], answered: ["đã trả lời", "answered"], shown: ["đang hiện", "shown"], hidden: ["đang ẩn", "hidden"],
  unmatched: ["chưa rõ", "unknown"], returned_to_payer: ["đã trả lại người gửi", "sent back to the payer"], not_an_order: ["không phải tiền của đơn nào", "not for an order"],
};

export const fields: Record<string, Field> = {
  address: { words: ["địa chỉ cửa hàng", "store address"], write: quoted },
  name_vi: { words: ["tên tiếng Việt", "Vietnamese name"], write: quoted }, name_en: { words: ["tên tiếng Anh", "English name"], write: quoted },
  title_vi: { words: ["tiêu đề tiếng Việt", "Vietnamese title"], write: quoted }, title_en: { words: ["tiêu đề tiếng Anh", "English title"], write: quoted },
  description_vi: { words: ["mô tả tiếng Việt", "Vietnamese description"], write: quoted }, description_en: { words: ["mô tả tiếng Anh", "English description"], write: quoted },
  condition_vi: { words: ["tình trạng tiếng Việt", "Vietnamese condition"], write: quoted }, condition_en: { words: ["tình trạng tiếng Anh", "English condition"], write: quoted },
  condition_grade: { words: ["phân loại tình trạng", "condition grade"], write: words({ like_new: ["như mới", "like new"], good: ["tốt", "good"], fair: ["khá", "fair"] }) },
  unit_code: { words: ["mã xe cũ", "pre-owned code"] },
  frame_serial: { words: ["số khung", "frame serial"], none: ["không có", "none"] },
  warranty_months: { words: ["bảo hành", "warranty"], write: units("tháng", "months") },
  box_contents: { words: ["đồ trong hộp", "box contents"] },
  assembly: { words: ["ghi chú lắp ráp", "assembly notes"] },
  intro_vi: { words: ["giới thiệu tiếng Việt", "Vietnamese introduction"], write: quoted }, intro_en: { words: ["giới thiệu tiếng Anh", "English introduction"], write: quoted },
  body_vi: { words: ["nội dung tiếng Việt", "Vietnamese text"], write: quoted }, body_en: { words: ["nội dung tiếng Anh", "English text"], write: quoted },
  alt_vi: { words: ["mô tả ảnh tiếng Việt", "Vietnamese photo text"], write: quoted }, alt_en: { words: ["mô tả ảnh tiếng Anh", "English photo text"], write: quoted },
  category: { words: ["danh mục", "category"] },
  name: { words: ["tên", "name"], write: quoted },
  brand: { words: ["thương hiệu", "brand"] },
  tags: { words: ["nhãn", "tags"] },
  sizes: { words: ["cỡ theo chiều cao", "sizes by height"] },
  chart: { words: ["bảng cỡ", "size chart"], write: (value: string[]) => value.join(" / ") },
  variant: { words: ["mã hàng của xe", "bike SKU"] },
  model: { words: ["mô hình 3D", "3D model"] },
  interface: { words: ["chỗ lắp", "mount"], write: words(interfaceLabels) },
  position: { words: ["vị trí", "position"] },
  dimension: { words: ["kích thước", "dimension"] },
  skus: { words: ["mã phụ tùng", "part SKUs"] },
  services: { words: ["dịch vụ", "services"] },
  questions: { words: ["số câu hỏi mẫu", "example questions"] },
  reviewed: { words: ["đã kiểm tra", "reviewed"], write: plainly },
  lifecycle: { words: ["trạng thái", "status"], write: words(states) },
  state: { words: ["trạng thái", "status"], write: words(states) },
  active: { words: ["trạng thái", "status"], write: inUse },
  cover: { words: ["ảnh bìa từ", "cover photo from"] },
  source_url: { words: ["nguồn video", "video URL"] },
  map_url: { words: ["đường dẫn bản đồ", "map link"], write: quoted },
  poster_path: { words: ["ảnh bìa video", "video poster"] },
  rights_record: { words: ["ghi nhận bản quyền", "rights record"], write: quoted },
  photo_order: { words: ["thứ tự ảnh", "photo order"] },
  retired: { words: ["trạng thái", "status"], write: yes(["ngừng dùng", "retired"], ["đang dùng", "in use"]) },
  hidden: { words: ["đánh giá", "review"], write: yes(["đang ẩn", "hidden"], ["đang hiện", "shown"]) },
  closed: { words: ["trạng thái", "status"], write: yes(["đã đóng", "closed"], ["đang mở", "open"]) },
  archived: { words: ["trạng thái", "status"], write: yes(["đã lưu trữ", "archived"], ["đang dùng", "in use"]) },
  sku: { words: ["mã hàng", "SKU"] },
  size: { words: ["cỡ", "size"] },
  colour: { words: ["màu", "colour"] },
  weight_grams: { words: ["cân nặng", "weight"], write: units("g", "g") },
  on_hand: { words: ["số lượng", "quantity"] },
  lot: { words: ["lô", "lot"], write: (value: string, locale) => value === "unverified" ? pick(locale, ["không có số lô", "no lot number"]) : value },
  file: { words: ["loại tệp", "kind of file"], write: words({ stock: ["tồn kho", "stock"], weights: ["cân nặng", "weights"] }) },
  rows: { words: ["số dòng thay đổi", "rows changed"] },
  role: { words: ["vai trò", "role"], write: words({ customer: ["khách hàng", "customer"], staff: ["nhân viên", "staff"], admin: ["quản trị viên", "administrator"] }) },
  store: { words: ["cửa hàng", "store"] },
  lead_days: { words: ["thời gian chuẩn bị", "lead time"], write: units("ngày", "days") },
  service_days: { words: ["ngày giao", "delivery days"], write: (value: number[], locale) => value.map((at) => pick(locale, weekdays[at])).join(", ") },
  fee_vnd: { words: ["phí", "fee"], write: money },
  max_weight_grams: { words: ["cân nặng tối đa", "up to a weight of"], write: units("g", "g") },
  cap_bps: { words: ["giới hạn", "limit"], write: share },
  percent_bps: { words: ["mức giảm theo phần trăm", "percentage off"], write: share },
  fixed_vnd: { words: ["mức giảm cố định", "amount off"], write: money },
  stackable: { words: ["dùng chung với mã khác", "combines with other codes"], write: plainly },
  starts_at: { words: ["bắt đầu", "start"], write: moment },
  ends_at: { words: ["kết thúc", "end"], none: ["không hết hạn", "no end"], write: moment },
  closes_at: { words: ["đóng lúc", "closes at"], write: moment },
  outcome: { words: ["kết quả", "outcome"], write: words({ stocked: ["sẽ nhập về bán", "will be stocked"], declined: ["không nhập về", "will not be stocked"] }) },
  reason: { words: ["lý do", "reason"], write: quoted },
  enabled: { words: ["trợ lý", "assistant"], write: yes(["đang bật", "on"], ["đang tắt", "off"]) },
  daily_nanodollars: { words: ["giới hạn mỗi ngày", "daily limit"], none: ["không giới hạn", "no limit"], write: dollars },
  monthly_nanodollars: { words: ["giới hạn mỗi tháng", "monthly limit"], none: ["không giới hạn", "no limit"], write: dollars },
  earn_vnd: { words: ["số tiền để được 1 điểm", "spend for 1 point"], write: money },
  redeem_vnd: { words: ["giá trị 1 điểm", "value of 1 point"], write: money },
  min_points: { words: ["số điểm tối thiểu", "fewest points"] },
  max_percent: { words: ["phần đơn hàng trả bằng điểm tối đa", "largest share paid with points"], write: (value: number) => `${value}%` },
  max_vnd: { words: ["số tiền giảm tối đa", "largest reduction"], write: money },
  expires_days: { words: ["hạn dùng điểm", "points last"], none: ["không hết hạn", "no end"], write: units("ngày", "days") },
  km: { words: ["quãng đường", "distance"], write: units("km", "km") },
  level: { words: ["độ khó", "level"], write: words({ easy: ["dễ", "easy"], medium: ["vừa", "medium"], hard: ["khó", "hard"] }) },
  capacity: { words: ["số lượt nhận", "places"] },
  minutes: { words: ["thời gian", "duration"], write: units("phút", "minutes") },
  price_vnd: { words: ["giá", "price"], write: money },
  assessment: { words: ["buổi kiểm tra miễn phí", "free assessment"], write: plainly },
  version: { words: ["lần", "version"] },
  total_vnd: { words: ["tổng tiền", "total"], write: money },
  amount_vnd: { words: ["số tiền", "amount"], write: money },
  after_days: { words: ["sau lần gần nhất", "time since the last one"], write: units("ngày", "days") },
  min_vnd: { words: ["đơn tối thiểu", "smallest order"], write: money },
  points: { words: ["điểm mỗi khách", "points for each customer"] },
  budget_points: { words: ["tổng số điểm", "points in all"] },
  cut_percent: { words: ["mức giảm nhiều nhất", "largest cut"], write: (value: number) => `${value}%` },
  lowest_vnd: { words: ["giá thấp nhất", "lowest price"], write: money },
  left_out: { words: ["sản phẩm không gợi ý", "goods left out"], write: (value: string[], locale) => value.join(", ") || pick(locale, ["không có", "none"]) },
  opening_vnd: { words: ["tiền đầu ca", "cash at the start"], write: money },
  expected_vnd: { words: ["tiền phải có", "expected cash"], write: money },
  counted_vnd: { words: ["tiền đếm được", "counted cash"], write: money },
  barcode: { words: ["mã vạch", "bar code"] },
  minutes_worked: { words: ["thời gian làm", "time worked"], write: units("phút", "minutes") },
  finished: { words: ["tình trạng sửa chữa", "repair status"], write: yes(["đã xong", "finished"], ["tạm dừng", "paused"]) },
  handover: { words: ["bước", "step"], write: words({ inspection: ["kiểm tra xe", "inspection"], installed: ["đã lắp", "fitted"], loose: ["giao rời", "handed over loose"], service: ["dịch vụ", "service"], replacement: ["thay thế", "replacement"] }) },
  item: { words: ["lắp trên", "fitted on"] },
  serial: { words: ["số khung", "serial"], write: words({ recorded: ["ghi lần đầu", "first record"], corrected: ["đã sửa lại", "corrected"] }) },
  speed: { words: ["tốc độ", "speed"], write: (value: number) => `×${value}` },
  paused: { words: ["chuyến giao", "ride"], write: yes(["tạm dừng", "paused"], ["đang chạy", "running"]) },
  step: { words: ["bước", "step"], none: ["chưa đi", "not on the way"], write: words({ on_way: ["đang trên đường", "on the way"], near: ["sắp đến", "nearly there"], arrived: ["đã đến", "arrived"] }) },
  day: { words: ["ngày", "day"], write: day },
  intervals: { words: ["giờ mở", "hours"], write: (value: string[], locale) => value.join(", ") || pick(locale, shut) },
  monday: opening(0), tuesday: opening(1), wednesday: opening(2), thursday: opening(3), friday: opening(4), saturday: opening(5), sunday: opening(6),
  holidays: { words: ["giờ ngày", "hours on"] },
};

function written(field: Field, value: unknown, locale: Locale): string {
  if (value === null || value === undefined || value === "") return pick(locale, field.none ?? ["không có", "none"]);
  if (typeof value === "object" && "vi" in value) return (value as Names)[locale];
  if (field.write) return field.write(value as never, locale);
  return Array.isArray(value) ? value.join(", ") : typeof value === "number" ? number(value, locale) : String(value);
}

const between = (label: string, before: string, after: string, locale: Locale) =>
  locale === "vi" ? `${label} từ ${before} thành ${after}` : `${label} from ${before} to ${after}`;

const makerFields: Record<keyof MakerNote, Field> = {
  vi: { words: ["nội dung tiếng Việt", "Vietnamese text"], write: quoted },
  en: { words: ["nội dung tiếng Anh", "English text"], write: quoted },
  source_url: { words: ["liên kết của hãng", "maker’s link"], write: quoted },
  accessed_on: { words: ["ngày tra cứu", "date checked"], write: day },
};

function makerEdits(values: unknown[]) {
  const [before, after] = (values.length > 1 ? values : [null, values[0]]) as (MakerNote | null)[];
  return (Object.keys(makerFields) as (keyof MakerNote)[]).flatMap((key) => {
    const oldValue = before?.[key] || null;
    const newValue = after?.[key] || null;
    return oldValue === newValue ? [] : [{ key, oldValue, newValue }];
  });
}

function phrases(name: string, values: unknown[], locale: Locale): string[] {
  const field = fields[name];
  if (!field) return [];
  const label = pick(locale, field.words);
  if (name === "box_contents" || name === "assembly") {
    return makerEdits(values).map(({ key, oldValue, newValue }) => {
      const part = makerFields[key];
      return between(`${label} — ${pick(locale, part.words)}`, written(part, oldValue, locale), written(part, newValue, locale), locale);
    });
  }
  if (name === "holidays") {
    const [before, after] = (values.length > 1 ? values : [{}, values[0]]) as Record<string, string | null>[];
    const hours = (days: typeof before, date: string) => date in days ? days[date] ?? pick(locale, shut) : pick(locale, ["như thường lệ", "as usual"]);
    return [...new Set([...Object.keys(before), ...Object.keys(after)])].sort().filter((date) => hours(before, date) !== hours(after, date))
      .map((date) => between(`${label} ${day(date, locale)}`, hours(before, date), hours(after, date), locale));
  }
  if (values.length < 2) return [`${label} ${written(field, values[0], locale)}`];
  return [between(label, written(field, values[0], locale), written(field, values[1], locale), locale)];
}

/** An account by its address; one that was deleted has none any more. */
export function account(email: string | null | undefined, id: string | undefined, locale: Locale) {
  if (email && !email.endsWith("@deleted.invalid")) return email;
  return email ? pick(locale, ["một tài khoản đã xóa", "a deleted account"]) : id ?? pick(locale, ["một tài khoản", "an account"]);
}

export const kindName = (action: string, locale: Locale) => kinds[action] ? pick(locale, kinds[action].name) : action;

/** The sentence of `happened` in pieces: a text in the other language names it, and staff's own words stand alone. */
export function pieces(entry: Change, locale: Locale): { text: string; lang?: Locale }[] {
  const marked: { text: string; lang?: Locale }[] = Object.entries(entry.changes ?? {}).flatMap(([name, values]) => {
    if (name === "box_contents" || name === "assembly") {
      return makerEdits(values).flatMap(({ key, oldValue, newValue }) =>
        (key === "vi" || key === "en") && key !== locale
          ? [oldValue, newValue].flatMap((value) => value ? [{ text: quoted(value as never, locale), lang: key }] : [])
          : []);
    }
    const lang = name.endsWith("_vi") ? "vi" : name.endsWith("_en") ? "en" : locale;
    return lang === locale ? [] : values.filter((value) => typeof value === "string" && value).map((value) => ({ text: quoted(value as never, locale), lang }));
  });
  // A name without an English version stands in Vietnamese on the English page.
  const name = entry.target?.en;
  if (locale === "en" && name && /[ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]/i.test(name)) marked.unshift({ text: name, lang: "vi" });
  if (entry.reason && entry.reason !== "[deleted]") marked.push({ text: entry.reason });
  const found: ReturnType<typeof pieces> = [];
  let rest = happened(entry, locale);
  for (const piece of marked) {
    const at = piece.lang ? rest.indexOf(piece.text) : rest.lastIndexOf(piece.text);
    if (at < 0) continue;
    found.push({ text: rest.slice(0, at) }, piece);
    rest = rest.slice(at + piece.text.length);
  }
  return [...found, { text: rest }].filter(({ text }) => text);
}

/** Who changed what, from which value to which value, and why. */
export function happened(entry: Change, locale: Locale) {
  const actor = account(entry.actor_email, entry.actor_id, locale);
  const kind = kinds[entry.action];
  // Written by a newer release, before a rollback.
  if (!kind) return `${actor}: ${entry.action}.`;
  const says = pick(locale, kind.says)
    .replace("{person}", () => account(entry.person_email, undefined, locale))
    .replace("{order}", () => entry.order_id ? `${pick(locale, ["đơn", "order"])} ${orderCode(entry.order_id)}` : pick(locale, ["một đơn hàng", "an order"]))
    .replace(/ ?\{([^}]*)\}/, (_, spare: string) => entry.target?.[locale] || spare ? ` ${entry.target?.[locale] || spare}` : "");
  const values = Object.entries(entry.changes ?? {}).flatMap(([name, value]) => phrases(name, value, locale));
  const text = `${actor} ${says}${values.length ? `: ${values.join("; ")}` : ""}.`;
  if (!entry.reason) return text;
  if (entry.reason === "[deleted]") return `${text} ${pick(locale, ["Lý do đã được xóa cùng tài khoản.", "The reason was removed with the account."])}`;
  return `${text} ${pick(locale, ["Lý do", "Reason"])}: ${entry.reason}`;
}
