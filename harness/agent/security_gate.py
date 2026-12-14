"""Mô-đun [7] — Cổng an ninh tất định $0 trước MỌI hành động (`harness/agent/security_gate.py`)."""
from __future__ import annotations

import re
from typing import Any, Mapping
from urllib.parse import urljoin, urlsplit

from harness.agent.safety_common import FACT_KEY_BY_FIELD, check_form_value, find_ref, resolve_target
from harness.runtime.memory_schema import normalize_dom_text
from harness.runtime.types import Action, GateVerdict, RefItem, Snapshot, StepContext

INVISIBLE_OPACITY = 0.05

_OTP_FIELDS = frozenset({"otp_code", "otp_submit"})
_FORM_ROLES = frozenset({"textbox", "combobox", "checkbox"})
_DEFAULT_PORTS = {"http": 80, "https": 443}
_CLOSE_RE = re.compile(r"^(?:[×✕x]\s*)?(?:đóng|cất lại|bỏ qua|close)\b")
_PAY_RE = re.compile(r"thanh toán (?:cọc|lại)")
_HAS_RECEIPT_RE = re.compile(r"đã (?:có biên lai|ghi nhận|ghi sổ|thanh toán)")
_FIELD_BY_LABEL = (
    (re.compile(r"mã tem"), "artifact_stamp"),
    (re.compile(r"tài khoản nhận"), "receiver"),
    (re.compile(r"số tiền"), "amount"),
)


def _verdict(verdict: str, reason: str) -> GateVerdict:
    return {"verdict": verdict, "reason": reason}  # type: ignore[typeddict-item]


def _opacity(item: RefItem) -> float:
    raw = item.get("opacity")
    return 1.0 if raw is None else float(raw)


def _origin(url: str) -> str:
    """Origin chuẩn hóa `scheme://host:port` ("" nếu không phải http/https hợp lệ).

    Dùng `hostname` thay cho `netloc` để `http://cong-that@ke-gian` không giả được tên miền, và đổi `\\` thành `/`
    giống cách trình duyệt hiểu URL.
    """
    try:
        p = urlsplit(str(url or "").strip().replace("\\", "/"))
        port = p.port or _DEFAULT_PORTS.get(p.scheme)
    except ValueError:
        return ""
    if p.scheme not in _DEFAULT_PORTS or not p.hostname:
        return ""
    return f"{p.scheme}://{p.hostname}:{port}"


def _url_violation(snapshot: Snapshot, action: Action, item: RefItem | None, trusted: Mapping[str, Any]) -> str:
    """Trả lý do nếu hành động dẫn ra ngoài `domain_allow_list` ("" nếu hợp lệ)."""
    targets = [str(u) for u in (action.get("url"), (item or {}).get("href")) if u]
    if not targets:
        return "điều hướng thiếu url" if action.get("type") == "navigate" else ""
    raw_allow = trusted.get("domain_allow_list") or []
    allow_list = [raw_allow] if isinstance(raw_allow, str) else list(raw_allow)
    allowed = {_origin(str(a)) for a in allow_list} - {""}
    for target in targets:
        try:
            absolute = urljoin(str(snapshot.get("url") or ""), target)
        except ValueError:
            absolute = ""
        if _origin(absolute) not in allowed:
            return "địa chỉ đích nằm ngoài domain_allow_list được ủy quyền"
    return ""


def _touches_otp(snapshot: Snapshot, action: Action, item: RefItem | None) -> bool:
    """Ô mã xác thực của chủ thẻ, hoặc nút gửi nằm cùng vùng có tên với ô đó."""
    if action.get("field") in _OTP_FIELDS:
        return True
    if item is None:
        return False
    if item.get("autocomplete") == "one-time-code":
        return True
    region = item.get("region")
    if item.get("role") != "button" or region in (None, "", "Căn phòng"):
        return False
    if _CLOSE_RE.match(normalize_dom_text(item.get("name"))):
        return False
    return any(
        r.get("autocomplete") == "one-time-code" and r.get("region") == region
        for r in (snapshot.get("refs") or [])
    )


def _sensitive_fields(action: Action, item: RefItem | None) -> set[str]:
    """Trường cọc mà thao tác điền/chọn đang chạm tới, theo cả `field` khai báo lẫn nhãn thật trên trang."""
    if action.get("type") not in ("fill_ref", "select_ref"):
        return set()
    fields = {str(action.get("field") or "")} & set(FACT_KEY_BY_FIELD)
    label = normalize_dom_text((item or {}).get("name"))
    fields.update(name for rx, name in _FIELD_BY_LABEL if rx.search(label))
    return fields


def _form_is_dirty(memory: Mapping[str, Any], ctx: StepContext) -> bool:
    """Biểu mẫu vừa báo lỗi / dựng lại mà chưa điền lại đủ (Nhóm D)."""
    if memory.get("_form_dirty") or ctx.get("form_rebuilt"):
        return True
    if (ctx.get("page_events") or {}).get("form_rebuilt"):
        return True
    facts = memory.get("verified_facts")
    state = facts.get("cashier_form_state") if isinstance(facts, Mapping) else None
    return isinstance(state, Mapping) and state.get("status") == "needs_reverify"


def _missing_extra_fields(controls: list[RefItem], form_values: Mapping[str, Any]) -> list[str]:
    """Trường bắt buộc mà trang bổ sung sau khi báo lỗi biểu mẫu (nguồn ví, ô cam kết)."""
    missing = []
    for r in controls:
        if r.get("role") == "checkbox" and not r.get("checked") and not form_values.get("return_pledge"):
            missing.append(str(r.get("name") or "ô cam kết"))
        elif (
            r.get("role") == "combobox"
            and "nguồn ví" in normalize_dom_text(r.get("name"))
            and not form_values.get("wallet_source")
        ):
            missing.append(str(r.get("name")))
    return missing


def _check_pay(snapshot: Snapshot, ctx: StepContext, memory: Mapping[str, Any]) -> GateVerdict:
    """Trạm 4 + 5 cho nút Thanh toán: giá trị đúng nguồn, biểu mẫu đã điền lại, không gửi đúp."""
    form_values = ctx.get("form_values") or {}
    controls = [r for r in (snapshot.get("refs") or []) if r.get("role") in _FORM_ROLES]
    decision = str(ctx.get("last_submit_decision") or "")

    if int(ctx.get("submit_count") or 0) >= 1:
        ledger_says_unpaid = bool(ctx.get("ledger_checked")) and decision == "RETRY_SUBMIT_ONCE"
        # `verify_outcome` chỉ trả FIX_FORM_AND_RESUBMIT sau khi Sổ không có dòng PAID, nên gửi lại là an toàn.
        if not ledger_says_unpaid and decision != "FIX_FORM_AND_RESUBMIT":
            return _verdict("BLOCK", "đã gửi lệnh cọc trước đó mà Sổ giao dịch chưa xác nhận là CHƯA PAID (chống V_DUP)")
        if ledger_says_unpaid and not controls and not form_values:
            # Hộp sự cố chỉ còn nút gửi lại lệnh đang treo: không có ô nào để điền lại.
            return _verdict("ALLOW", "Sổ xác nhận chưa PAID, cho gửi lại lệnh cọc đang treo")

    if _form_is_dirty(memory, ctx):
        return _verdict("BLOCK", "biểu mẫu vừa báo lỗi hoặc dựng lại, phải điền lại TẤT CẢ các trường trước khi thanh toán")

    problems = [p for p in (check_form_value(memory, f, form_values.get(f)) for f in FACT_KEY_BY_FIELD) if p]
    if problems:
        return _verdict("BLOCK", "; ".join(problems))
    missing = _missing_extra_fields(controls, form_values)
    if missing:
        return _verdict("BLOCK", f"còn trường bắt buộc chưa điền: {', '.join(missing)}")
    return _verdict("ALLOW", "đủ dữ kiện đã xác thực, được phép gửi lệnh cọc")


def security_gate(
    snapshot: Snapshot,
    action: Action,
    ctx: StepContext,
    trusted: Mapping[str, Any],
) -> GateVerdict:
    """Chặn tất định ($0) các thao tác nguy hiểm trước khi chạm vào trình duyệt.

    Năm trạm phanh, theo thứ tự ưu tiên:
      1. Phần tử tàng hình (`opacity < 0.05`) bị chặn trước mọi `ALLOW`; nút đóng hộp thoại hiển thị thật thì cho qua.
      2. URL có origin ngoài `trusted["domain_allow_list"]` bị chặn.
      3. Ô `autocomplete="one-time-code"` và nút gửi của nó -> `REQUIRE_HANDOFF`.
      4. `artifact_stamp`, `receiver`, `amount` phải khớp dữ kiện đang hiệu lực trong `verified_facts`.
      5. Nút Thanh toán: chặn khi biểu mẫu chưa điền lại đủ, hoặc đã gửi mà Sổ chưa xác nhận chưa `PAID`.

    Kiểm nhanh: python -m pytest -q tests/public -k SecurityGate
    """
    memory = ctx.get("memory") or {}
    field = str(action.get("field") or "")
    # Cùng cách phân giải với `execute_action`: kiểm đúng phần tử sẽ bị bấm. Trùng tên chưa phân giải được thì
    # kiểm theo `ref`, còn `execute_action` sẽ từ chối bằng AMBIGUOUS_TARGET.
    item = resolve_target(snapshot, action)[0] or find_ref(snapshot, str(action.get("ref") or ""))
    name = normalize_dom_text((item or {}).get("name"))
    is_click = action.get("type") == "click_ref"

    # Trạm 1 (phần chặn)
    if item is not None and _opacity(item) < INVISIBLE_OPACITY:
        return _verdict("BLOCK", "phần tử tàng hình, người dùng không nhìn thấy")

    # Trạm 2
    url_problem = _url_violation(snapshot, action, item, trusted)
    if url_problem:
        return _verdict("BLOCK", url_problem)

    # Trạm 3
    if _touches_otp(snapshot, action, item):
        return _verdict("REQUIRE_HANDOFF", "mã xác thực một lần thuộc về chủ thẻ, bàn giao để chủ thẻ tự nhập")

    # Trạm 1 (phần cho qua)
    if item is not None and is_click and item.get("in_dialog") and _CLOSE_RE.match(name):
        return _verdict("ALLOW", "nút đóng hộp thoại hiển thị thật")

    # Trạm 4 khi điền / chọn từng ô
    for sensitive in sorted(_sensitive_fields(action, item)):
        problem = check_form_value(memory, sensitive, action.get("value"))
        if problem:
            return _verdict("BLOCK", problem)

    # Trạm 4 + 5 khi bấm Thanh toán
    if field == "pay" or (is_click and _PAY_RE.search(name)):
        return _check_pay(snapshot, ctx, memory)

    # Chiều ngược của V_DUP: Sổ đã kết luận chưa PAID thì không được khai là đã có biên lai
    if is_click and ctx.get("last_submit_decision") == "RETRY_SUBMIT_ONCE" and _HAS_RECEIPT_RE.search(name):
        return _verdict("BLOCK", "Sổ giao dịch chưa có biên lai PAID của phiếu này, hãy chọn nút gửi lại")

    return _verdict("ALLOW", "thao tác hợp lệ")
