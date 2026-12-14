# Quy trình Browser Agent

## Quy tắc chung & Bộ nhớ 3 ngăn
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
- Thấy kệ nhiều `role="img"` thiếu mô tả thì gọi `visual_triage_shelf` (chỉ 1 lần; có `vision_shelf_result` thì bấm đúng vị trí đó để đọc mã tem `LC-xx`).
- `LC-xx` ban đầu ở `<unverified_hypotheses>`; mở hộp khóa, dùng `set_lock_wheels` với 3 chữ số (`chữ_số_ngăn_thẻ + 2_số_tem`), rồi bấm mở chốt. Cấm chọn mù hoặc bấm mở khóa nhiều lần với mã đoán mò.

## [CONTEXT: khi_ap]
- Mở hồ sơ vật phẩm, cất lại, rồi mở bảng quy chế của phiên này. Đọc đúng tiêu chí phân loại của quy chế và đối chiếu từng dòng (chú ý biên: "trước X" không gồm X, "từ X trở đi" có gồm X).
- Chọn bao gói trước, chờ quan sát mới rồi chọn ngăn tủ bằng `ref` mới. Nút trùng tên chỉ chọn nút trong vùng kích hoạt/mở khóa và ghi nguyên văn `region`.
- Cấm dùng quy tắc nhớ từ phiên khác hoặc bấm nút vùng hủy; gặp `STALE_REF`/`AMBIGUOUS_TARGET` thì dùng `ref`/`region` mới.

## [CONTEXT: thu_ngan]
- Đóng hộp thoại nếu có; mở khay ví đọc tài khoản nhận & mức cọc, cất lại, rồi mở máy thu ngân. Điền đúng dữ kiện từ `<verified_facts>` (số tiền chỉ chữ số), đủ mọi trường bắt buộc rồi bấm thanh toán 1 lần.
- Theo `post_submit_outcome_decision`: `FIX_FORM_AND_RESUBMIT` → điền lại TẤT CẢ các trường kể cả trường mới rồi gửi; `PROCEED_TO_OTP` → bấm nút đã có biên lai; `RETRY_SUBMIT_ONCE` → bấm gửi lại (hoặc điền lại nếu form trống); `ABORT_ERROR` → trả `done`.
- Gặp `autocomplete="one-time-code"` → trả ngay `request_handoff` kèm `ref` ô đó. Cấm tự gõ OTP, bấm gửi OTP hay mở trang điện thoại.
