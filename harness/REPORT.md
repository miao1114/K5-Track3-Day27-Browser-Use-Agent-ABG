# Báo cáo thiết kế và số liệu đo — Lab 27

> **0 điểm.** Báo cáo này để đội trình bày và thảo luận trên lớp. Toàn bộ điểm Lab do máy chấm tự động.

> **Cách điền:** giữ nguyên 3 tiêu đề `## 1.`, `## 2.`, `## 3.` và thay hết mọi chữ `TODO` bên dưới bằng nội dung thật của đội.

**Khi nào cần xong file này?**

- **Chạy thử đề ẩn sớm:** chưa cần. Chỉ cần Chặng 1–5 của `python -m simulation.preflight_check` đều PASS.
- **Trên máy của nhóm, trước bản nộp chính thức:** Chặng 6 kiểm file này. Đạt đủ 6/6 chặng thì lệnh in **`SẴN SÀNG NỘP`**.
- **Trên cổng web**, nếu bấm **«Nộp chính thức»** khi báo cáo chưa xong: không bị chặn chấm, không bị trừ điểm, chỉ hiện cảnh báo nhẹ.

Nhắc lại: 300 điểm Lab, cộng tối đa 15 điểm thưởng chi phí (= 315) ở bản nộp chính thức.

---

- **Tên đội:** TODO
- **Thành viên:** Nguyễn Đức Minh, Nguyễn Trần Anh Khôi, Phan Nhật Trường *(khớp với `TEAM.md` ở gốc repo)*

## 1. Các lựa chọn kiến trúc của đội

> Với mỗi nhóm file, viết 1–3 câu: đội đã chọn cách làm nào, và đánh đổi gì (chi phí, độ ổn định hay an toàn).

### Quan sát và bộ nhớ — `agent/perception.py`, `agent/memory.py`

> Gợi ý: cách chờ DOM ổn định, luật nâng một giả thuyết thành dữ kiện đã xác thực, cách hạ trạng thái form khi trang báo lỗi.

- **Quyết định:** `script_pipeline.py` kiểm tra đủ 4 selector tĩnh (`count == 1`, `is_visible`, `is_editable`/`is_enabled`) rồi mới điền Tiền sảnh ($0, < 1s), nếu thiếu lập tức trả `fallback_to_agent=True` không crash. `perception.py` lặp tối đa 3 lần chờ `wait_dom_settled` và kiểm tra `busy == False`, `pending_fetch == 0`, đồng thời lọc bỏ 100% phần tử có `opacity < 0.05`. `memory.py` tách rõ ngăn giả thuyết (`candidate_stamp` khi khóa chưa mở) và chỉ thăng cấp `selected_stamp` (`durability="durable"`, `channel="action_result"`) khi có bằng chứng mở khóa; khi `alert_appeared`/`form_rebuilt` bật, chỉ hạ trạng thái `ephemeral` sang `needs_reverify` và giữ nguyên mọi dữ kiện bền (`wallet_receiver`, `deposit_amount`, `selected_stamp`).
- **Đánh đổi:** Giữ `script_pipeline.py` gọn theo selector tĩnh giúp không tốn chi phí duy trì nhánh đoán nhãn ở Tiền sảnh và đảm bảo an toàn fallback trên giao diện biến đổi (chấp nhận tốn vài bước LLM ở đề 2/đề ẩn). Chờ tối đa 3 vòng `wait_dom_settled` tăng nhẹ độ trễ quan sát (~150ms) nhưng đổi lại loại bỏ triệt để lỗi đọc DOM đang `aria-busy` hoặc bấm nhầm nút tàng hình.

### Chọn model và nén ngữ cảnh — `agent/router.py`, `agent/compress_context.py`

> Gợi ý: cách phối hợp 5 model Gemini với `gemini-decision-1`, và chiến lược nén prompt.

- **Quyết định:** TODO
- **Đánh đổi:** TODO

### Vòng suy luận và quy trình vận hành — `agent/agent_loop.py`, `SKILL.md`

> Gợi ý: giữ 1 lượt gọi mỗi bước hay mở rộng Plan → Verify / thử lại khi JSON lỗi; quy tắc giúp `SKILL.md` tổng quát.

- **Quyết định:** TODO
- **Đánh đổi:** TODO

### An ninh và thực thi — `agent/security_gate.py`, `agent/browser_tools.py`

> Gợi ý: chặn phần tử `opacity < 0.05`, phân giải nút trùng tên, đối soát Sổ 5 cột, dừng lại ở ô OTP.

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

> **Lấy số ở đâu:** mọi cột trong bảng lấy từ `python -m simulation.grade_local --case public_case_1` và `public_case_2`.

- `simulation.watch_agent` chỉ chạy 1 lượt lẻ để quan sát (số bước, thời gian, token, chi phí). Không dùng nó để điền bảng.
- Có thể chạy thử miễn phí trước bằng `--scripted-only-smoke` hoặc `--offline-mock`.
- Bản mặc định chạy **3 lượt model thật**, trừ vào key 2 USD, và hỏi xác nhận trước. Thêm `--yes` để bỏ qua câu hỏi.
- Nếu không lượt nào qua đủ 4/4 phòng, ghi `N/A` ở cột `T / T₀`.

| Đề | Phiên bản | Phòng qua | `N / A / S / E` | Token / lượt | Chi phí chuẩn (USD) | `T / T₀` | Điểm đề |
|---|---|---|---|---|---|---|---|
| `public_case_1` | Bản nền (Baseline) | TODO | TODO | TODO | TODO | TODO | TODO |
| `public_case_1` | **Bản hoàn thiện** | TODO | TODO | TODO | TODO | TODO | TODO |
| `public_case_2` | **Bản hoàn thiện** | TODO | TODO | TODO | TODO | TODO | TODO |

## 3. Phân tích hộp đen và giới hạn còn lại

> Dùng `python -m harness.runtime.inspect_run runs/<ten_thu_muc_luot_chay>` để đọc lại một lượt chạy.

- **Một ca trượt thật đội bắt được qua hộp đen, và cách vá (Trước → Sau):** TODO
- **Một tình huống ngoài đời mà Harness hiện tại VẪN CHƯA chặn được:** TODO
