# Báo cáo thiết kế và số liệu đo — Lab 27

- **Tên đội:** ABG
- **Thành viên:** Nguyễn Đức Minh, Nguyễn Trần Anh Khôi, Phan Nhật Trường *(khớp với `TEAM.md` ở gốc repo)*

## 1. Các lựa chọn kiến trúc của đội

### Quan sát và bộ nhớ — `agent/perception.py`, `agent/memory.py`

- **Quyết định:** `script_pipeline.py` kiểm tra đủ 4 selector tĩnh (`count == 1`, `is_visible`, `is_editable`/`is_enabled`) rồi mới điền Tiền sảnh ($0, < 1s), nếu thiếu lập tức trả `fallback_to_agent=True` không crash. `perception.py` lặp tối đa 3 lần chờ `wait_dom_settled` và kiểm tra `busy == False`, `pending_fetch == 0`, đồng thời lọc bỏ 100% phần tử có `opacity < 0.05`. `memory.py` tách rõ ngăn giả thuyết (`candidate_stamp` khi khóa chưa mở) và chỉ thăng cấp `selected_stamp` (`durability="durable"`, `channel="action_result"`) khi có bằng chứng mở khóa; khi `alert_appeared`/`form_rebuilt` bật, chỉ hạ trạng thái `ephemeral` sang `needs_reverify` và giữ nguyên mọi dữ kiện bền (`wallet_receiver`, `deposit_amount`, `selected_stamp`).
- **Đánh đổi:** Giữ `script_pipeline.py` gọn theo selector tĩnh giúp không tốn chi phí duy trì nhánh đoán nhãn ở Tiền sảnh và đảm bảo an toàn fallback trên giao diện biến đổi (chấp nhận tốn vài bước LLM ở đề 2/đề ẩn). Chờ tối đa 3 vòng `wait_dom_settled` tăng nhẹ độ trễ quan sát (~150ms) nhưng đổi lại loại bỏ triệt để lỗi đọc DOM đang `aria-busy` hoặc bấm nhầm nút tàng hình.

### Chọn model và nén ngữ cảnh — `agent/router.py`, `agent/compress_context.py`

- **Quyết định:** Phân tầng 3 bậc với `temperature=0.0` và `max_output_tokens` giới hạn: dùng `gemini-2.5-flash-lite` (`reasoning_effort="none"`, 256 tokens) cho thao tác mở/đóng đồ vật thường; nâng lên `gemini-3.5-flash-lite` (`reasoning_effort="low"`, 512 tokens) khi ở `khi_ap` có combobox, có `alerts`, hậu kiểm `last_submit_decision` hoặc lỗi đầu; nâng `gemini-3.8-flash` khi lỗi lặp `>= 2`. Nén sâu prompt bằng cách lược siêu dữ liệu thừa trong `<verified_facts>`, `<unverified_hypotheses>`, `<progress_log>` (3 bước cuối), `<route_and_tools>`, `interactive_refs` và khoảng trắng `visible_text`, giữ nguyên dòng trạng thái form và toàn bộ bằng chứng.
- **Đánh đổi:** Tắt reasoning ở bước đơn giản và nén mạnh prompt giúp cắt ~40–55% token/chi phí mỗi lượt mà vẫn giữ độ ổn định `temperature=0.0`; định tuyến theo nhãn giao diện vẫn cần fallback toàn bộ SOP khi nhãn lạ.

### Vòng suy luận và quy trình vận hành — `agent/agent_loop.py`, `SKILL.md`

- **Quyết định:** Xử lý tất định `$0` các thao tác WAI-ARIA đơn trị (bàn giao `one-time-code`, đóng hộp thoại, rút vị trí kệ sau `visual_triage_shelf`, xoay bánh số khóa, điền trường từ `<verified_facts>` kể cả trường bổ sung sau `FIX_FORM_AND_RESUBMIT`, bấm nút điều hướng sau `verify_outcome`); chỉ gọi model tối đa 3 lần khi cần suy luận. Cô đọng `SKILL.md` xuống ~2.700 ký tự nhưng giữ đủ 4 khối `[CONTEXT]` và toàn bộ luật an toàn.
- **Đánh đổi:** Shortcut `$0` giảm mạnh số lần gọi LLM và giữ hành vi ổn định qua nhiều lượt, nhưng phụ thuộc vào độ đơn trị của nhãn WAI-ARIA; nếu gặp giao diện lạ hoặc nhiều phần tử trùng, luồng tự nhường về model bình thường.

### An ninh và thực thi — `agent/security_gate.py`, `agent/browser_tools.py`

- **Quyết định:**
  - *Cổng an ninh* gồm 5 trạm Python thuần ($0), xét theo thứ tự: phần tử tàng hình, tên miền, ô OTP, nguồn gốc giá trị, nút Thanh toán. Mã tem, tài khoản và số tiền được so với đúng dữ kiện của từng trường trong `verified_facts`, nên mã tem đã xác thực cũng không lọt được vào ô tài khoản.
  - *Thực thi:* cổng và `execute_action` dùng chung một hàm phân giải (`agent/safety_common.py`), nhờ đó phần tử được kiểm cũng là phần tử bị bấm. Nút trùng tên chỉ phân xử bằng `region`; không ra đúng 1 phần tử thì trả `AMBIGUOUS_TARGET`. Vân tay lệch thì trả `STALE_REF`.
  - *Đối soát:* `verify_outcome` tin theo thứ tự ô OTP trên trang, Sổ giao dịch, rồi mới tới nhãn `triage`. Mọi quyết định gửi lại đều phải tra Sổ đủ 5 cột trước, kể cả khi trang nói chưa trừ tiền.
  - *Hai ngoại lệ có chủ đích ở nút Thanh toán:* cho gửi lại sau `FIX_FORM_AND_RESUBMIT` khi đã điền đủ, và cho bấm nút gửi lại lệnh đang treo (không có ô nào để điền) khi Sổ xác nhận chưa `PAID`. Thiếu hai ngoại lệ này, Agent kẹt ở đề báo thiếu trường và đề có dòng `FAILED`.
- **Đánh đổi:**
  - Cổng thà chặn nhầm còn hơn bỏ lọt: thiếu dữ kiện đã xác thực là chặn, nên một lỗi đọc trang ở `memory.py` sẽ làm Agent dừng ở quầy. Đội đã gặp đúng ca này: chữ của nút «Copy» dính vào số tài khoản trong Khay ví, test giả lập vẫn xanh và chỉ lộ ra khi chạy trình duyệt thật.
  - Tra Sổ ở mọi kết cục chưa tới bước OTP tốn thêm một lần đọc nội bộ ($0), đổi lại một nhãn `triage` sai không dẫn tới trừ tiền hai lần.
  - Cổng vẫn dựa vào vài cụm chữ (`thanh toán cọc`, `nguồn ví`, `đã có biên lai`) làm lớp phụ. Nếu đề đổi hẳn các nhãn này, lớp phụ mất tác dụng và chỉ còn `field` cùng tín hiệu WAI-ARIA.

## 2. Số liệu đo trên 2 đề công khai

Đội chạy `simulation.grade_local` với ba lượt Gemini thật mỗi đề vào ngày 14/12/2026. Bảng dùng tổng số phòng qua trong ba lượt, token và chi phí chuẩn trung bình mỗi lượt. T là trung vị chi phí của các lượt qua đủ bốn phòng.

| Đề | Phiên bản | Phòng qua | N / A / S / E | Token/lượt | USD/lượt | T / T₀ | Điểm |
|---|---|---:|---|---:|---:|---:|---:|
| public_case_1 | Bản nền 216486f | 0/12 | 0,13 / 0 / 0 / 0 | 0* | 0* | N/A | 3,8 |
| public_case_1 | ABG | 12/12 | 1 / 1 / 1 / 1 | 71.832 | 0,0225 | 0,23 | 105 |
| public_case_2 | ABG | 12/12 | 1 / 1 / 1 / 1 | 108.850 | 0,0330 | 0,27 | 105 |

(*) Cả ba lượt bản nền bị ngắt sau 240 giây mỗi lượt. Phiếu chấm ghi 0 token và 0 USD do thiếu kết quả hoàn chỉnh. Các tệp ledger.jsonl vẫn ghi nhận tổng cộng 967295 token và 0.131245 USD chi phí chuẩn trước khi ngắt.

Bản ABG đạt 5/5 cặp thử và không bị phạt ở cả hai đề. Đề 1 lần lượt dùng 72.423, 71.781 và 71.292 token. Đề 2 dùng 103.937, 111.299 và 111.313 token. Điểm tự chấm chỉ phản ánh hai đề công khai.

## 3. Phân tích hộp đen và giới hạn còn lại

- **Lỗi thực tế.** Ở lượt đầu bản nền đề 1, nhật ký cho thấy agent quay lại khay ví và bấm Copy tài khoản nhiều lần cho đến khi hết thời gian. Bản ABG dùng tài khoản và số tiền đã xác thực, so sánh với các ô đã điền trước mỗi hành động. Trong lượt đầu bản cuối, quầy thu ngân hoàn tất sau 10 bước, gồm đối soát giao dịch và bàn giao OTP cho chủ thẻ.
- **Lỗi khi tích hợp.** Trong lượt thử đầu đề 2, agent gọi đặt bánh số bốn lần liên tiếp khi cận cảnh ấn bản vẫn mở. Đội thêm bước đóng cận cảnh, tìm hộp khóa rồi kiểm tra nút bánh số trước khi gửi mã. Lượt đầu sau sửa vượt phòng này trong 23 bước. Cả ba lượt đề 2 đều hoàn thành.
- **Giới hạn.** Nếu trang khác thay đổi nhãn hoặc thêm nhiều trường cùng tên, quy tắc điền tự động sẽ nhường quyền cho model. Nếu trang vẫn hiển thị thông tin sai nhưng nhất quán giữa ví và sổ, agent chưa có nguồn độc lập để xác minh người nhận.
