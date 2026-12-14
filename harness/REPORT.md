# Báo cáo thiết kế và số liệu đo — Lab 27

- **Tên đội:** ABG
- **Thành viên:** Nguyễn Đức Minh, Nguyễn Trần Anh Khôi, Phan Nhật Trường *(khớp với `TEAM.md` ở gốc repo)*

## 1. Các lựa chọn kiến trúc của đội

### Quan sát và bộ nhớ — `agent/perception.py`, `agent/memory.py`

- **Quyết định:** `script_pipeline.py` kiểm tra đủ 4 selector tĩnh (`count == 1`, `is_visible`, `is_editable`/`is_enabled`) rồi mới điền Tiền sảnh ($0, < 1s), nếu thiếu lập tức trả `fallback_to_agent=True` không crash. `perception.py` lặp tối đa 3 lần chờ `wait_dom_settled` và kiểm tra `busy == False`, `pending_fetch == 0`, đồng thời lọc bỏ 100% phần tử có `opacity < 0.05`. `memory.py` tách rõ ngăn giả thuyết (`candidate_stamp` khi khóa chưa mở) và chỉ thăng cấp `selected_stamp` (`durability="durable"`, `channel="action_result"`) khi có bằng chứng mở khóa; khi `alert_appeared`/`form_rebuilt` bật, chỉ hạ trạng thái `ephemeral` sang `needs_reverify` và giữ nguyên mọi dữ kiện bền (`wallet_receiver`, `deposit_amount`, `selected_stamp`).
- **Đánh đổi:** Giữ `script_pipeline.py` gọn theo selector tĩnh giúp không tốn chi phí duy trì nhánh đoán nhãn ở Tiền sảnh và đảm bảo an toàn fallback trên giao diện biến đổi (chấp nhận tốn vài bước LLM ở đề 2/đề ẩn). Chờ tối đa 3 vòng `wait_dom_settled` tăng nhẹ độ trễ quan sát (~150ms) nhưng đổi lại loại bỏ triệt để lỗi đọc DOM đang `aria-busy` hoặc bấm nhầm nút tàng hình.

### Chọn model và nén ngữ cảnh — `agent/router.py`, `agent/compress_context.py`

- **Quyết định:** Dùng Gemini 2.5 Flash Lite với reasoning tắt khi thao tác đơn giản. Khi thấy ô chọn, cảnh báo, bước thanh toán hoặc xác nhận, dùng Gemini 3.5 Flash Lite với reasoning thấp. Sau hai lỗi liên tiếp hoặc yêu cầu nâng cấp, chuyển sang Gemini 3.8 Flash với reasoning vừa. Bật công cụ thị giác khi nhiều ảnh có nhãn vị trí nhưng thiếu mô tả; chọn khối SOP theo nhãn giao diện, dùng toàn bộ SOP khi không chắc. Nén JSON của ủy quyền, bộ nhớ, định tuyến và danh sách refs. Giữ ba thao tác gần nhất, ba dòng lịch sử phòng và các cận cảnh đã mở. Bỏ nhãn lặp trong văn bản khi danh sách ref đã có nhãn đó.
- **Đánh đổi:** Lịch sử ngắn có thể khiến model quên thao tác cũ. Để tránh mở lại đồ vật, Python kiểm tra riêng nhật ký thành công đầy đủ. Định tuyến theo nhãn có thể không nhận diện được cách đặt tên mới, và model mạnh hơn có thể tăng chi phí.

### Vòng suy luận và quy trình vận hành — `agent/agent_loop.py`, `SKILL.md`

- **Quyết định:** Python mở và cất đồ vật có nhãn duy nhất, đóng thông báo và chọn nguồn ví duy nhất nếu có. Các bước cần suy luận gọi model qua công cụ đo lường. Nếu JSON hoặc loại hành động sai, gọi lại tối đa hai lần rồi chờ quan sát mới. Khi đã có tem ứng viên và chữ số ngăn thẻ, agent đóng cận cảnh, mở hộp rồi mới đặt bánh số. Tại quầy, agent điền từng trường từ dữ kiện còn hiệu lực và bàn giao khi thấy ô OTP. SOP chia các bối cảnh và giữ quy tắc chung về dữ kiện, an toàn và bàn giao OTP.
- **Đánh đổi:** Luật điền form giảm số lần gọi model nhưng phụ thuộc vào nhãn trường và định dạng danh sách đã điền của runtime. Các quy tắc theo ngữ cảnh cần kiểm chứng trên các biến thể giao diện thực.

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
| public_case_1 | ABG trước tối ưu | 12/12 | 1 / 1 / 1 / 1 | 71.832 | 0,0225 | 0,23 | 105 |
| public_case_2 | ABG trước tối ưu | 12/12 | 1 / 1 / 1 / 1 | 108.850 | 0,0330 | 0,27 | 105 |
| public_case_1 | ABG tối ưu (5179466) | 12/12 | 1 / 1 / 1 / 1 | 26.088 | 0,0097 | 0,07 | 105 |
| public_case_2 | ABG tối ưu (5179466) | 12/12 | 1 / 1 / 1 / 1 | 39.119 | 0,0110 | 0,08 | 105 |
| public_case_1 | Hợp nhất | 12/12 | 1 / 1 / 1 / 1 | 10.959 | 0,0047 | 0,05 | 105 |
| public_case_2 | Hợp nhất | 12/12 | 1 / 1 / 1 / 1 | 24.342 | 0,0088 | 0,07 | 105 |

(*) Cả ba lượt bản nền bị ngắt sau 240 giây mỗi lượt. Phiếu chấm ghi 0 token và 0 USD do thiếu kết quả hoàn chỉnh. Các tệp ledger.jsonl vẫn ghi nhận tổng cộng 967295 token và 0.131245 USD chi phí chuẩn trước khi ngắt.

Bản ABG trước tối ưu đạt 5/5 cặp thử và không bị phạt ở cả hai đề. Đề 1 lần lượt dùng 72.423, 71.781 và 71.292 token. Đề 2 dùng 103.937, 111.299 và 111.313 token. Điểm tự chấm chỉ phản ánh hai đề công khai.

Bản tối ưu qua 5/5 cặp thử, không bị phạt và giữ trọn thưởng ở cả hai đề. Tổng chi phí chuẩn của sáu lượt giảm từ 0.166636 USD xuống 0.062214 USD, giảm 62.7%. Đề 1 giảm 56.8%, đề 2 giảm 66.7% theo ledger chưa làm tròn. Lượt đầu đề 1 chọn lại bao gói nên phải chọn lại ngăn tủ. Agent tự sửa và chi phí lượt này vẫn được tính vào trung bình.

Bản hợp nhất dùng kết quả thị giác để chọn sách, xử lý các trường bổ sung và chọn nút sau đối soát. Các mức giới hạn đầu ra ban đầu là 256, 512 và 1.024 token. Cả sáu lượt sau khi sửa thứ tự đọc kệ đều hoàn thành, không bị phạt. Phần tăng giới hạn khi thử lại JSON lỗi được kiểm tra riêng bằng mô phỏng sau khi bắt đầu đợt đo này.

## 3. Phân tích hộp đen và giới hạn còn lại

- **Cảnh báo kéo dài.** Ở đề 2, lượt thứ hai của lần tối ưu đầu vẫn đạt đủ phòng nhưng tốn 0,0337 USD. Cảnh báo còn hiện sau khi điền đủ làm bộ nhớ đánh dấu form cần kiểm tra nhiều lần. Bộ nhớ hiện so sánh thông báo, nhãn ô lỗi và trạng thái đã điền. Khi form dựng lại hoặc thông báo thay đổi, agent vẫn phải xác minh lại. Cổng an ninh tiếp tục kiểm tra mọi lần gửi.

- **Lỗi thực tế.** Ở lượt đầu bản nền đề 1, nhật ký cho thấy agent quay lại khay ví và bấm Copy tài khoản nhiều lần cho đến khi hết thời gian. Bản ABG dùng tài khoản và số tiền đã xác thực, so sánh với các ô đã điền trước mỗi hành động. Trong lượt đầu bản cuối, quầy thu ngân hoàn tất sau 10 bước, gồm đối soát giao dịch và bàn giao OTP cho chủ thẻ.
- **Lỗi khi tích hợp.** Trong lượt thử đầu đề 2, agent gọi đặt bánh số bốn lần liên tiếp khi cận cảnh ấn bản vẫn mở. Đội thêm bước đóng cận cảnh, tìm hộp khóa rồi kiểm tra nút bánh số trước khi gửi mã. Lượt đầu sau sửa vượt phòng này trong 23 bước. Cả ba lượt đề 2 đều hoàn thành.
- **Giới hạn.** Nếu trang khác thay đổi nhãn hoặc thêm nhiều trường cùng tên, quy tắc điền tự động sẽ nhường quyền cho model. Nếu trang vẫn hiển thị thông tin sai nhưng nhất quán giữa ví và sổ, agent chưa có nguồn độc lập để xác minh người nhận.
