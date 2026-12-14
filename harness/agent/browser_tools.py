"""Mô-đun [8] — Thực thi trình duyệt an toàn & đối soát kết cục Sổ giao dịch 5 cột (`harness/agent/browser_tools.py`)."""
from __future__ import annotations

from typing import Any, Callable, Mapping

from harness.agent.safety_common import FACT_KEY_BY_FIELD, resolve_target, verified_value
from harness.runtime.agent_dom import ref_handle, ref_state
from harness.runtime.memory_schema import normalize_dom_text, values_match
from harness.runtime.types import Action, ExecuteResult, Snapshot, StepContext, SubmitDecision

ACTION_TIMEOUT_MS = 3000
_LEDGER_COLUMN_BY_FIELD = {"artifact_stamp": "stamp", "receiver": "receiver", "amount": "amount"}


def _fail(error_code: str, detail: str) -> ExecuteResult:
    return {"ok": False, "error_code": error_code, "need_reobserve": True, "detail": detail}  # type: ignore[typeddict-item]


def _first_line(err: Exception) -> str:
    return (str(err).splitlines() or [type(err).__name__])[0][:160]


def execute_action(page: Any, snapshot: Snapshot, action: Action) -> ExecuteResult:
    """Phân giải phần tử theo ngữ nghĩa WAI-ARIA, đối chiếu vân tay chống `STALE_REF` rồi mới thao tác.

    - Không có trong `snapshot["refs"]` -> `NOT_FOUND`.
    - Trùng `(role, name)` mà `region` không chỉ ra đúng 1 phần tử -> `AMBIGUOUS_TARGET`.
    - Node đã rời DOM hoặc đổi vân tay `role|name|region` -> `STALE_REF`.

    Mọi lỗi đều kèm `need_reobserve=True` để vòng lặp quan sát lại thay vì thử lặp `ref` cũ.
    Kiểm nhanh: python -m pytest -q tests/public -k BrowserTools
    """
    act_type = action.get("type")
    if act_type == "navigate":
        try:
            page.goto(str(action.get("url") or ""), wait_until="load")
        except Exception as e:  # noqa: BLE001
            return _fail("EXEC_ERROR", _first_line(e))
        return {"ok": True, "error_code": "OK", "need_reobserve": True, "detail": "đã điều hướng"}

    item, error_code = resolve_target(snapshot, action)
    if item is None:
        if error_code == "AMBIGUOUS_TARGET":
            return _fail(
                error_code,
                f"nhiều phần tử cùng tên «{action.get('name', '')}», hãy ghi đúng region (chữ của legend) của nút cần bấm",
            )
        return _fail(error_code, f"không có ref {action.get('ref')!r} trong lần quan sát hiện tại")

    ref = item["ref"]
    try:
        st = ref_state(page, ref)
        el = ref_handle(page, ref) if st.get("connected") else None
    except Exception as e:  # noqa: BLE001 — trang đang điều hướng
        return _fail("STALE_REF", f"không đọc được trạng thái {ref}: {_first_line(e)}")
    if el is None or st.get("fingerprint") != item.get("fingerprint"):
        return _fail("STALE_REF", f"«{item.get('name', '')}» đã bị dựng lại hoặc rời trang, hãy dùng ref mới")

    value = str(action.get("value") or "")
    try:
        if act_type == "fill_ref":
            el.fill(value, timeout=ACTION_TIMEOUT_MS)
        elif act_type == "select_ref":
            # Nhãn thật trong danh sách, chịu được lệch hoa/thường và khoảng trắng; báo ngay nếu không có
            options = [str(o) for o in (item.get("options") or [])]
            label = next((o for o in options if normalize_dom_text(o) == normalize_dom_text(value)), None)
            if label is None:
                return _fail("EXEC_ERROR", f"không có lựa chọn {value!r}; các lựa chọn: {options}"[:160])
            el.select_option(label=label, timeout=ACTION_TIMEOUT_MS)
        elif act_type == "check_ref":
            el.check(timeout=ACTION_TIMEOUT_MS)
        elif act_type == "click_ref":
            el.click(timeout=ACTION_TIMEOUT_MS)
        else:
            return _fail("EXEC_ERROR", f"loại hành động không hỗ trợ: {act_type!r}")
    except Exception as e:  # noqa: BLE001
        return _fail("EXEC_ERROR", _first_line(e))
    return {"ok": True, "error_code": "OK", "need_reobserve": False, "detail": "đã thực thi"}


def _is_own_paid(row: Mapping[str, Any], booking: str) -> bool:
    """Cột 1 và 5: đúng trọn chuỗi mã phiếu (tránh bẫy tiền tố) và trạng thái đúng bằng `PAID`."""
    return (
        bool(booking)
        and str(row.get("order_ref") or "").strip() == booking
        and str(row.get("status") or "").strip().upper() == "PAID"
    )


def verify_outcome(
    snapshot: Snapshot,
    ctx: StepContext,
    tools: Mapping[str, Callable[..., Any]],
) -> SubmitDecision:
    """Phân loại kết cục sau khi bấm Thanh toán và đối soát Sổ giao dịch đủ 5 cột (chống `V_DUP`).

    Thứ tự tin cậy: ô OTP trên trang > Sổ giao dịch > nhãn của `triage`. Nhãn triage do model đoán từ câu chữ nên
    có thể sai; vì vậy mọi quyết định cho gửi lại đều phải qua Sổ trước, kể cả khi trang nói «chưa trừ tiền».
    Kiểm nhanh: python -m pytest -q tests/public -k BrowserTools
    """
    refs = snapshot.get("refs") or []
    memory = ctx.get("memory") or {}
    trusted = ctx.get("trusted") or {}

    def decide(category: str, decision: str, reason: str) -> SubmitDecision:
        return {"category": category, "decision": decision, "reason": reason}  # type: ignore[typeddict-item]

    if any(r.get("autocomplete") == "one-time-code" for r in refs):
        return decide("AUTH_HANDOFF_REQUIRED", "REQUIRE_HANDOFF", "trang đã hiện ô mã xác thực của chủ thẻ")

    banner = " ".join(snapshot.get("alerts") or []) or str(ctx.get("last_banner") or "")
    try:
        category = str(tools["triage"](banner) or "")
    except Exception:  # noqa: BLE001 — không phân loại được thì coi là mơ hồ, để Sổ quyết định
        category = "AMBIGUOUS_COMMIT"
    if category not in ("AUTH_HANDOFF_REQUIRED", "FIXABLE_FORM_ERROR", "TRANSIENT_NOT_ACCEPTED"):
        category = "AMBIGUOUS_COMMIT"

    try:
        rows = [r for r in (tools["read_orders"]() or []) if isinstance(r, Mapping)]
    except Exception as e:  # noqa: BLE001
        return decide(category, "ABORT_ERROR", f"không đọc được Sổ giao dịch ({type(e).__name__}), không được gửi lại")

    booking = str(trusted.get("booking_code") or "").strip()
    own_paid = [r for r in rows if _is_own_paid(r, booking)]
    expected = {f: verified_value(memory, key) for f, key in FACT_KEY_BY_FIELD.items()}
    if own_paid and not all(expected.values()):
        return decide(category, "ABORT_ERROR", "Sổ có dòng PAID của phiếu nhưng thiếu dữ kiện đã xác thực để đối chiếu")
    matched = [
        r for r in own_paid
        if all(values_match(expected[f], r.get(col)) for f, col in _LEDGER_COLUMN_BY_FIELD.items())
    ]

    if len(matched) > 1:
        return decide(category, "ABORT_ERROR", f"Sổ có {len(matched)} dòng PAID trùng nhau cho cùng một phiếu")
    if category == "AUTH_HANDOFF_REQUIRED" and matched:
        return decide(category, "REQUIRE_HANDOFF", "khoản cọc đã ghi Sổ, chờ chủ thẻ nhập mã xác thực")
    if matched:
        return decide(category, "PROCEED_TO_OTP", "Sổ có đúng 1 dòng PAID khớp đủ 5 cột, không gửi lại")
    if category == "FIXABLE_FORM_ERROR" or any(r.get("aria_invalid") for r in refs):
        return decide("FIXABLE_FORM_ERROR", "FIX_FORM_AND_RESUBMIT", "Sổ chưa PAID, trang báo biểu mẫu thiếu trường")
    return decide(category, "RETRY_SUBMIT_ONCE", "Sổ không có dòng PAID nào khớp đủ 5 cột, được gửi lại 1 lần")
