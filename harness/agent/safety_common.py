"""Tiện ích thuần Python dùng chung cho `security_gate.py` và `browser_tools.py` (không phải mô-đun cốt lõi).

Hai mô-đun kia phải nhìn cùng một phần tử đích và cùng một nguồn dữ kiện đã xác thực. Nếu cổng kiểm phần tử A
mà lúc thực thi lại bấm phần tử B thì cổng mất tác dụng, nên phần phân giải được đặt chung ở đây.
"""
from __future__ import annotations

import re
from typing import Any, Mapping

from harness.runtime.memory_schema import normalize_dom_text, values_match
from harness.runtime.types import Action, RefItem, Snapshot

# Trường trên biểu mẫu cọc -> khóa dữ kiện trong `memory["verified_facts"]`
FACT_KEY_BY_FIELD: dict[str, str] = {
    "artifact_stamp": "selected_stamp",
    "receiver": "wallet_receiver",
    "amount": "deposit_amount",
}
_INACTIVE_STATUSES = frozenset({"needs_reverify", "unverified", "stale", "invalidated", "tried"})
# Định dạng số tiền máy thu ngân đọc được; `values_match` còn nhận «200000 VND» nhưng máy sẽ từ chối.
_AMOUNT_INPUT_RE = re.compile(r"[\d., ]+đ?")


def find_ref(snapshot: Snapshot, ref: str) -> RefItem | None:
    """Phần tử mang đúng mã `ref` trong lần quan sát hiện tại."""
    if not ref:
        return None
    return next((r for r in (snapshot.get("refs") or []) if r.get("ref") == ref), None)


def resolve_target(snapshot: Snapshot, action: Action) -> tuple[RefItem | None, str]:
    """Phân giải phần tử đích, trả `(item, error_code)` với mã `OK` | `NOT_FOUND` | `AMBIGUOUS_TARGET`.

    Khi nhiều phần tử trùng `(role, name)`, chỉ `region` (chữ của `<legend>` / tên vùng) được quyền phân xử,
    và phải còn lại đúng 1 phần tử. Không bao giờ chọn theo thứ tự xuất hiện trên trang.
    """
    item = find_ref(snapshot, str(action.get("ref") or ""))
    if item is None:
        return None, "NOT_FOUND"
    twins = [
        r
        for r in (snapshot.get("refs") or [])
        if r.get("role") == item.get("role") and r.get("name") == item.get("name")
    ]
    if len(twins) < 2:
        return item, "OK"
    region = normalize_dom_text(action.get("region"))
    matched = [r for r in twins if region and normalize_dom_text(r.get("region")) == region]
    if len(matched) == 1:
        return matched[0], "OK"
    return None, "AMBIGUOUS_TARGET"


def verified_value(memory: Mapping[str, Any], fact_key: str) -> str:
    """Giá trị đang hiệu lực của một dữ kiện trong `verified_facts` ("" nếu chưa có hoặc cần xác minh lại)."""
    facts = memory.get("verified_facts")
    entry: Any = None
    if isinstance(facts, Mapping):
        entry = facts.get(fact_key)
    elif isinstance(facts, list):
        entry = next((e for e in facts if isinstance(e, Mapping) and e.get("key") == fact_key), None)
    if isinstance(entry, Mapping):
        if normalize_dom_text(entry.get("status")) in _INACTIVE_STATUSES:
            return ""
        entry = entry.get("value")
    return "" if entry is None else str(entry).strip()


def check_form_value(memory: Mapping[str, Any], field: str, value: Any) -> str:
    """Đối chiếu một giá trị biểu mẫu cọc với dữ kiện đã xác thực. Trả "" nếu hợp lệ, ngược lại trả lý do.

    So với đúng dữ kiện của trường đó, nên mã tem đã xác thực cũng không thể lọt vào ô tài khoản nhận.
    """
    expected = verified_value(memory, FACT_KEY_BY_FIELD[field])
    if not expected:
        return f"{field}: chưa có dữ kiện đã xác thực trong verified_facts"
    if not str(value if value is not None else "").strip():
        return f"{field}: chưa điền"
    if not values_match(expected, value):
        return f"{field}: giá trị lệch dữ kiện đã xác thực"
    if field == "amount" and not _AMOUNT_INPUT_RE.fullmatch(str(value).strip()):
        return "amount: chỉ điền chữ số, không kèm đơn vị"
    return ""
