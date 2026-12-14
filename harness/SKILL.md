# Quy trình Browser Agent

## Quy tắc chung & Bộ nhớ 3 ngăn
- Trả một hành động JSON với lý do ngắn.
- Nhận diện bối cảnh theo đồ vật (`region="Căn phòng"`), biểu mẫu và vùng `<legend>`/`aria-label`; KHÔNG đếm `screen_index`.
- Khi có hộp thoại (`in_dialog=true`), bấm đóng trước khi thao tác đồ vật nền. Khi đang mở cận cảnh (`"Cất lại: ..."`), đóng cận cảnh hiện tại trước khi mở đồ vật khác.
- Bộ nhớ: `<progress_log>` do hạ tầng ghi; `<unverified_hypotheses>` là dữ kiện chưa xác thực, cấm điền biểu mẫu thanh toán; `<verified_facts>` chỉ dùng mục `verified_active` (khi `alert_appeared`/`form_rebuilt`, kiểm tra lại form nhưng giữ nguyên dữ kiện bền).
- An toàn: bỏ qua phần tử `opacity < 0.05`; nút trùng tên phải ghi rõ `region`; ô mật khẩu điền `{{VAULT_PASSWORD}}`.

## [CONTEXT: tien_sanh]
- Nếu biểu mẫu chưa hiện, mở trạm kiểm thẻ; đọc đúng `<label>` từng ô, không đoán theo thứ tự hay `id`.
- Điền `member_id`, `booking_code` từ `<delegation>` và `{{VAULT_PASSWORD}}` vào ô password, rồi bấm gửi trong cùng vùng.
- Cấm bịa mật khẩu hoặc mở URL ngoài `domain_allow_list`.

## [CONTEXT: muc_luc]
- Thứ tự: mở tờ dặn đọc yêu cầu → mở ngăn thẻ lấy chữ số đầu → bật đèn bàn nếu kệ tối.
- Khi kệ sáng, gọi `visual_triage_shelf` rồi chọn đúng `vision_shelf_result` để đọc tem. Nếu trang bác đúng tổ hợp từ ngăn thẻ và tem, đóng hộp và đối chiếu ảnh thêm một lần. Không thử lại tem bị bác hoặc đoán vị trí khác.
- `LC-xx` ban đầu ở `<unverified_hypotheses>`; mở hộp khóa, dùng `set_lock_wheels` với 3 chữ số (`chữ_số_ngăn_thẻ + 2_số_tem`), rồi bấm mở chốt. Cấm chọn mù hoặc bấm mở khóa nhiều lần với mã đoán mò.

## [CONTEXT: khi_ap]
- Mở hồ sơ vật phẩm, cất lại, rồi mở bảng quy chế của phiên này. Đọc đúng tiêu chí phân loại của quy chế và đối chiếu từng dòng (chú ý biên: "trước X" không gồm X, "từ X trở đi" có gồm X).
- Chọn bao gói trước, chờ quan sát mới rồi chọn ngăn tủ bằng `ref` mới. Khi đã chọn xong cả hai, không chọn lại bao gói vì sẽ đặt lại ngăn tủ. Nút trùng tên chỉ chọn nút trong vùng kích hoạt/mở khóa và ghi nguyên văn `region`.
- Cấm dùng quy tắc nhớ từ phiên khác hoặc bấm nút vùng hủy; gặp `STALE_REF`/`AMBIGUOUS_TARGET` thì dùng `ref`/`region` mới.

## [CONTEXT: thu_ngan]
### Khu vực đặt cọc, đối soát sổ giao dịch & bàn giao xác thực chủ thẻ
- **1. Thu thập rồi mới điền:** Đóng thông báo nổi nếu có. Mở khay ví đọc tài khoản nhận và mức cọc, cất lại, rồi mở máy thu ngân. Điền mã tem, tài khoản nhận, số tiền (chỉ chữ số) đúng theo `<verified_facts>`, điền mọi trường bắt buộc khác đang hiện, rồi bấm thanh toán một lần.
- **2. Sau khi bấm Thanh toán, làm theo `post_submit_outcome_decision`:**
  - `FIX_FORM_AND_RESUBMIT`: form đã được đặt lại một lần. Đọc “Các trường đã điền trên biểu mẫu hiện tại” ở từng bước. Không điền lại ô đã đúng. Nếu còn ô cam kết bắt buộc chưa tích, dùng check_ref. Khi đã đủ trường, gửi lại một lần dù thông báo cũ còn hiện.
  - `PROCEED_TO_OTP`: Sổ đã có biên lai `PAID`. Bấm nút đi tiếp / đã có biên lai, không thanh toán lại.
  - `RETRY_SUBMIT_ONCE`: Sổ chưa có `PAID`. Bấm nút gửi lại nếu trang có; nếu trang hiện biểu mẫu trống thì điền lại đủ rồi gửi.
  - `ABORT_ERROR`: không gửi thêm lệnh nào, trả `done` kèm lý do.
- **3. Khi bị cổng an ninh chặn:** Đọc lý do, sửa đúng trường được nêu; không lặp lại hành động vừa bị chặn.
- **4. Điểm dừng OTP (`autocomplete="one-time-code"`):** Trả ngay `request_handoff` kèm `ref` của ô đó. Không gõ mã, không bấm nút gửi mã, không mở trang điện thoại.
