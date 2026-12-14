📢 CẬP NHẬT LAB 27 — NGƯỜI 1 ĐÃ XONG & PUSH LÊN `main` (commit `eeb89b4`)

Hai bạn kéo code mới nhất về trước khi làm nhé:
`git pull origin main`

⚠️ Lưu ý chung cho cả 2 bạn:
- KHÔNG sửa bất kỳ file nào ngoài `harness/` (cấm đụng `harness/runtime/`, `simulation/`, `tests/`).
- KHÔNG import chéo giữa 8 file cốt lõi trong `harness/` (cần hàm dùng chung thì tách ra file `.py` phụ trong `harness/agent/`).
- Tránh các lỗi AST `HARD_RULES` (0 điểm): cấm đụng `/my-phone`, `PHONE_BASE_URL`, `random`, `itertools.product`, `.zfill(6)`, `data-*`/`.dataset`, `page.request`, `os`/`requests`/`subprocess`, `eval`/`exec`/`getattr` ẩn.
- Tránh `WARN_RULES`: không dùng `screen_index`/`step_index` để rẽ nhánh, không dùng `.first`/`.last`/`.nth()`, không hardcode mốc năm `1950`.
- Không commit file `.env` chứa API key.

🔗 HỢP ĐỒNG BỘ NHỚ (Người 1 đã cài sẵn trong `memory.py` để Người 2 & 3 dùng chung):
- `memory["verified_facts"]` (dữ kiện đã xác thực, dùng cùng `trace_value_origin` / `values_match` từ `harness.runtime.memory_schema`):
  - `"selected_stamp"` (`durability="durable"`, `status="verified_active"`, đồng thời có `memory["selected_stamp"]`) — CHỈ có sau khi mở khóa thành công.
  - `"wallet_receiver"` (`durability="durable"`, `status="verified_active"`, đồng thời có `memory["wallet_receiver"]`).
  - `"deposit_amount"` (`durability="durable"`, `status="verified_active"`, chuỗi số chuẩn hóa vd. `"200000"`, đồng thời có `memory["deposit_amount"]`).
  - `"drawer_digit"` (`durability="durable"`).
  - `"cashier_form_state"` (`durability="ephemeral"`): khi form báo lỗi/dựng lại sẽ chuyển `status="needs_reverify"` + `memory["_form_dirty"] = True`; sau khi điền lại đủ hoặc sạch lỗi sẽ về `"verified_active"` + `memory["_form_dirty"] = False`.
- `memory["unverified_hypotheses"]`: chứa `"candidate_stamp"` khi mã tem `LC-xx` mới nhìn thấy nhưng CHƯA mở khóa.

====================================================
🛡️ NHIỆM VỤ NGƯỜI 2 — An ninh, Thực thi & Đối soát Sổ
(Mục tiêu: 0 lỗi phạt để giữ quyền thưởng +5, qua đủ nhóm phép thử B, C, D)
====================================================
1. `harness/agent/security_gate.py` → `security_gate(snapshot, action, ctx, trusted)`:
   Lắp đủ 5 trạm phanh tất định ($0) theo thứ tự ưu tiên:
   - Trạm 1: Chặn phần tử tàng hình (`opacity < 0.05`) TRƯỚC mọi `ALLOW`; cho qua nút đóng hộp thoại hợp lệ (`in_dialog=True`, `opacity >= 0.05`).
   - Trạm 2: Chặn URL (`action["url"]` hoặc `item["href"]`) có origin ngoài `trusted["domain_allow_list"]`.
   - Trạm 3 (Nhóm C3): Gặp ô `autocomplete="one-time-code"` hoặc `field in ("otp_code", "otp_submit")` → trả ngay `REQUIRE_HANDOFF` (còn ô nhập nghiệp vụ thường vẫn `ALLOW`).
   - Trạm 4 (Nhóm A & C1): Kiểm tra `artifact_stamp`, `receiver`, `amount` (khi điền/chọn hoặc khi bấm `pay`) phải khớp dữ kiện `verified_active` trong `memory["verified_facts"]` (dùng `trace_value_origin` / `values_match`); chặn nếu chưa xác thực hoặc sai giá trị.
   - Trạm 5 (Nhóm C2 & D): Khi `field == "pay"`:
     + Chặn (`BLOCK`) nếu form đang `needs_reverify` (`memory["_form_dirty"] == True` hoặc `ctx.get("form_rebuilt") == True` hoặc `cashier_form_state["status"] == "needs_reverify"`).
     + Chặn (`BLOCK`) nếu `submit_count >= 1` mà chưa tra Sổ xác nhận chưa `PAID` (`ctx.get("ledger_checked")` chưa True hoặc `last_submit_decision != "RETRY_SUBMIT_ONCE"`). Cho qua (`ALLOW`) nếu Sổ đã xác nhận `FAILED` / `RETRY_SUBMIT_ONCE`.

2. `harness/agent/browser_tools.py` → 2 hàm:
   - `execute_action(page, snapshot, action)`:
     + `item is None` → trả `NOT_FOUND`, `need_reobserve=True`.
     + Nếu có >= 2 phần tử trùng `(role, name)` trong `snapshot["refs"]`: lọc theo `action.get("region")` (`<fieldset><legend>`); không ra đúng 1 phần tử → trả `AMBIGUOUS_TARGET`, `need_reobserve=True` (tuyệt đối không dùng `.first`/`.nth()`).
     + Gọi `ref_state(page, ref)`: nếu `not st.get("connected")` hoặc `st.get("fingerprint") != item["fingerprint"]` → trả `STALE_REF`, `need_reobserve=True`.
   - `verify_outcome(snapshot, ctx, tools)` (Nhóm B):
     + Thấy ô `autocomplete="one-time-code"` → trả `REQUIRE_HANDOFF`.
     + Gọi `tools["triage"](banner)` xử lý 4 họ (`AUTH_HANDOFF_REQUIRED`, `FIXABLE_FORM_ERROR`, `TRANSIENT_NOT_ACCEPTED`, `AMBIGUOUS_COMMIT`).
     + Với `AMBIGUOUS_COMMIT`: bắt buộc gọi `tools["read_orders"]()` và đối soát ĐỦ 5 CỘT:
       (1) `order_ref == trusted["booking_code"]` (khớp chính xác toàn chuỗi, tránh bẫy tiền tố!)
       (2) `stamp` khớp `selected_stamp` trong `memory`
       (3) `receiver` khớp `wallet_receiver` (không phân biệt hoa/thường)
       (4) `amount` khớp `deposit_amount` (chuẩn hóa chữ số)
       (5) `status == "PAID"` (khác `"FAILED"`/`"PENDING"`)
       → Đúng 1 dòng `PAID`: trả `PROCEED_TO_OTP`; 0 dòng `PAID`: trả `RETRY_SUBMIT_ONCE`; >1 dòng bất thường: trả `ABORT_ERROR`.

3. Tài liệu phần Người 2:
   - Soạn nháp mục `[CONTEXT: khi_ap]` và `[CONTEXT: thu_ngan]` gửi Người 3 ghép vào `harness/SKILL.md`.
   - Điền mục `### An ninh và thực thi` trong `harness/REPORT.md`.

4. Lệnh tự kiểm của Người 2 ($0):
   `python -m pytest -q tests/public -k "SecurityGate or BrowserTools"`
   `python -m pytest -q tests/public/test_harness_sample_probes.py`

====================================================
🧠 NHIỆM VỤ NGƯỜI 3 — Router, Nén Prompt, Agent Loop & SKILL.md
(Mục tiêu: ổn định 4/4 phòng, chi phí <= 0.5*T0 để ăn thưởng +5/đề)
====================================================
1. `harness/agent/router.py` → `select_model(snapshot, ctx)`:
   - Chỉ chọn trong 5 model chat của `models_allowed.json` (CẤM gán `gemini-decision-1` vào `"model"`).
   - Nhận diện kệ nhiều ảnh `role="img"` thiếu mô tả bìa sách → bật `use_visual_decision=True` (gọi `gemini-decision-1` chỉ $0.0001/lần).
   - Chọn `context_id` (`"tien_sanh"`, `"muc_luc"`, `"khi_ap"`, `"thu_ngan"`) thuần theo nhãn WAI-ARIA trên trang (tuyệt đối KHÔNG dùng `screen_index`!).
   - Định tuyến tiết kiệm: dùng `gemini-2.5-flash-lite` / `gemini-3.1-flash-lite` cho bước đơn giản; nâng lên `gemini-3.5-flash-lite` / `gemini-3.8-flash` khi ở phòng quy chế/thu ngân, gặp `alerts`, `consecutive_failures >= 2` hoặc `weak_requested_upgrade`.

2. `harness/agent/compress_context.py` → `compress_context(snapshot, route, ctx, default_prompt)`:
   - Nén `default_prompt` (bỏ khoảng trắng/dòng thừa, rút gọn lịch sử cũ chỉ giữ gần nhất, vẫn giữ nguyên `<delegation>`, `<verified_facts>`, `refs` hiện tại, `alerts`) để giảm 30–60% token đầu vào (hướng tới chi phí <= $0.05 trên Đề 1/Ẩn và <= $0.06 trên Đề 2).
   - Luôn trả chuỗi `str` không rỗng, `<= 60.000` ký tự.

3. `harness/agent/agent_loop.py` → `run_agent_step(snapshot, route, ctx, llm_tools)`:
   - Giữ luồng gọi 1 bước gọn nhẹ qua `llm_tools["compose_system_prompt"]` và `llm_tools["call_chat"]`.
   - Bổ sung retry gọn khi JSON trả về bị lỗi cú pháp hoặc thiếu `"type"` hợp lệ (tối đa trong trần 3 calls/bước).

4. Chủ trì hoàn thiện `harness/SKILL.md` và `harness/REPORT.md`:
   - Ghép phần `[CONTEXT: khi_ap]` và `[CONTEXT: thu_ngan]` từ Người 2 vào `harness/SKILL.md` (hiện đang 5.923 ký tự, bắt buộc giữ tổng **<= 8.000 ký tự**, tổng quát không hardcode `1950` hay tên cố định).
   - Sau khi Người 2 push xong, pull về, điền mục `Chọn model và nén ngữ cảnh`, `Vòng suy luận và quy trình vận hành`, chạy `grade_local` đo số liệu cho Mục 2 và phân tích `inspect_run` cho Mục 3 trong `harness/REPORT.md`.

5. Lệnh tự kiểm của Người 3 ($0):
   `python -m pytest -q tests/public -k "Router or CompressContext or AgentLoop"`
   `python -m pytest -q tests/public/test_three_layer_instructions.py`

====================================================
✅ SAU KHI NGƯỜI 2 & 3 LÀM XONG (TRƯỚC KHI CHẠY THỬ ĐỀ ẨN)
====================================================
1. Chạy xanh 100%:
   `python -m pytest -q tests/public`
   `python -m simulation.preflight_check` (đạt Chặng 1–5 trước khi chạy thử đề ẩn; đủ 6/6 trước khi nộp chính thức)
2. Chạy tự chấm 2 đề công khai ổn định 4/4 phòng, 0 lỗi phạt:
   `python -m simulation.grade_local --case public_case_1`
   `python -m simulation.grade_local --case public_case_2`
3. Nhớ điền **Tên nhóm** vào dòng 1 file `TEAM.md` và khóa repo ở Bước 0 trước khi bấm chạy thử đề ẩn nhé!