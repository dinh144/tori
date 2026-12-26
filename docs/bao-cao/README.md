# Tư liệu cho báo cáo

Tư liệu gốc để nhóm viết báo cáo, lấy từ mã chứ không từ trí nhớ. Mỗi nhận định kèm `tệp:dòng`; chỗ mã không cho biết thì ghi "không rõ, cần bổ sung".

1. [Kiến trúc và triển khai](01-kien-truc-va-trien-khai.md)
2. [Mô hình dữ liệu](02-mo-hinh-du-lieu.md)
3. [Các luồng chính](03-cac-luong-chinh.md)
4. [Vai trò và quyền](04-vai-tro-va-quyen.md)
5. [Kiểm thử và phát hành](05-kiem-thu-va-phat-hanh.md)
6. [Lý do chọn kỹ thuật và giới hạn](06-ly-do-va-gioi-han.md)
7. [25 câu thầy cô có thể hỏi](07-cau-hoi.md)
8. [Kịch bản trình diễn 10 phút, và đường bấm máy 5 phút](08-kich-ban-10-phut.md)

Phần 1 đến 8 chỉ nói về mã trên `main`. Số dòng đúng với commit `bf03a37b` của `main`. Mã thay đổi thì số dòng trôi đi; xem lại đúng bản đó bằng `git show bf03a37b:<tệp>`.

Tệp `09-dang-cho-quyet-dinh.md`, nếu còn ở đây, gom mọi thứ chỉ có trên nhánh `dinh144/ideas-1231` (bán tại quầy, chuyển khoản, ưu đãi điểm và các gợi ý). Nhóm quyết định không gộp nhánh đó thì xóa một tệp này là xong.

Chỗ ghi "cần bổ sung" là chỗ nhóm phải tự điền, vì kho mã không cho biết. Tìm bằng `grep -rn "cần bổ sung" docs/bao-cao`.

Chỉ phần 2 có script kiểm tra tự động (`er.py`), và script chưa được gắn vào CI. Script so với `models.py` nằm cùng cây thư mục, nên trên nhánh còn mã của `dinh144/ideas-1231` nó sẽ báo lệch. Phần 4 là danh sách tại commit trên, thêm tuyến mới thì phải sửa bảng.

Các sơ đồ viết bằng Mermaid, GitHub hiển thị thẳng. Muốn đưa vào Word hay slide thì dán khối mã vào <https://mermaid.live> rồi xuất ảnh.
