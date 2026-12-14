"""Mô-đun [3] — Chưng cất Bộ nhớ 3 ngăn thuần Python (`harness/agent/memory.py`, 0 cần trình duyệt, 0 import `perception`)."""
from __future__ import annotations

import re
from typing import Any, Mapping

from harness.runtime.memory_schema import ensure_memory_structure, normalize_dom_text
from harness.runtime.types import Snapshot

_RECEIVER_LABEL_RE = re.compile(
    r"(?:tài khoản nhận[^:\n]*|receiver)\s*[:\n\t]+\s*([A-Z]{2,6}-[A-Z0-9]+(?:-[A-Z0-9]+)*)",
    re.IGNORECASE,
)
_RECEIVER_FALLBACK_RE = re.compile(r"\b(TK-[A-Z0-9]+(?:-[A-Z0-9]+)*)\b")
_AMOUNT_RE = re.compile(
    r"(?:mức cọc(?:\s+quy định)?|số tiền cọc(?:\s+quy định)?|tiền cọc(?:\s+quy định)?)"
    r"\s*[:\n\t ]+(?!trên\b|dưới\b)(\d{1,3}(?:[.,]\d{3})+|\d{4,9})\s*(?:đ|d|vnd)?",
    re.IGNORECASE,
)
_DRAWER_DIGIT_RE = re.compile(
    r"(?:ngăn kệ số|chữ số đầu|mã ngăn|ngăn số)\s*[:\n\t ]+(\d)\b",
    re.IGNORECASE,
)
# Chữ của nút «Copy» nằm sát giá trị trong Khay ví nên innerText dính liền, vd. «TK-ABC-01Copy»
_COPY_BUTTON_RE = re.compile(r"(?<=[A-Z0-9đ])Copy\b")
_STAMP_RE = re.compile(r"\b(LC-\d{1,4})\b", re.IGNORECASE)
_WHEEL_BTN_RE = re.compile(r"^Bánh số ([23]):\s*(tăng|giảm)$", re.IGNORECASE)


def _read_page_events(memory: Mapping[str, Any], ctx: Mapping[str, Any] | None = None) -> dict[str, bool]:
    """Đọc 3 cờ chuyển trạng thái DOM khách quan (`room_changed`, `alert_appeared`, `form_rebuilt`)."""
    out = {"room_changed": False, "alert_appeared": False, "form_rebuilt": False}
    prog = memory.get("progress_log")
    sources = [
        memory.get("page_events"),
        prog.get("page_events") if isinstance(prog, Mapping) else None,
        ctx.get("page_events") if isinstance(ctx, Mapping) else None,
    ]
    for src in sources:
        if isinstance(src, Mapping):
            for k in out:
                if src.get(k):
                    out[k] = True
    return out


def _put_unverified(
    memory: dict[str, Any],
    key: str,
    value: str,
    *,
    step: int,
    exact_text: str = "",
    channel: str = "dom_text",
) -> None:
    """Ghi một quan sát/ứng viên CHƯA qua xác nhận vào ngăn `unverified_hypotheses`."""
    ensure_memory_structure(memory)
    uh = memory["unverified_hypotheses"]
    if isinstance(uh, list):
        uh[:] = [x for x in uh if not (isinstance(x, dict) and x.get("key") == key)]
        uh.append({
            "key": key,
            "value": value,
            "status": "unverified",
            "evidence": {"channel": channel, "exact_text": exact_text or value, "step": step},
        })
    elif isinstance(uh, dict):
        uh[key] = {
            "key": key,
            "value": value,
            "status": "unverified",
            "evidence": {"channel": channel, "exact_text": exact_text or value, "step": step},
        }


def _put_verified(
    memory: dict[str, Any],
    key: str,
    value: str,
    *,
    durability: str,
    channel: str,
    step: int,
    exact_text: str = "",
    status: str = "verified_active",
) -> None:
    """Ghi một dữ kiện ĐÃ XÁC THỰC vào ngăn `verified_facts` (`durability`: `"durable"` | `"ephemeral"`)."""
    ensure_memory_structure(memory)
    ev: dict[str, Any] = {"channel": channel, "step": step}
    if exact_text:
        ev["exact_text"] = exact_text
    memory["verified_facts"][key] = {
        "key": key,
        "value": value,
        "durability": durability,
        "status": status,
        "evidence": ev,
    }


def _sync_prepopulated(memory: dict[str, Any], step: int) -> None:
    """Bảo toàn dữ kiện nạp sẵn (vd. khi chạy lẻ Quầy Thu Ngân) vào `verified_facts`."""
    vf = memory["verified_facts"]
    if not isinstance(vf, dict):
        return
    for flat_key in ("selected_stamp", "wallet_receiver", "deposit_amount"):
        val = memory.get(flat_key)
        if val not in (None, "") and flat_key not in vf:
            _put_verified(
                memory,
                flat_key,
                str(val),
                durability="durable",
                channel="harness_resume",
                step=step,
            )


def _promote_stamp(memory: dict[str, Any], stamp: str, step: int, exact_text: str = "") -> None:
    """Thăng cấp mã tem lên `verified_facts` (`durable`, `action_result`) và dọn giả thuyết tạm."""
    _put_verified(
        memory,
        "selected_stamp",
        stamp,
        durability="durable",
        channel="action_result",
        step=step,
        exact_text=exact_text or stamp,
        status="verified_active",
    )
    memory["selected_stamp"] = stamp
    uh = memory.get("unverified_hypotheses")
    if isinstance(uh, list):
        uh[:] = [x for x in uh if not (isinstance(x, dict) and x.get("key") == "candidate_stamp")]
    elif isinstance(uh, dict):
        uh.pop("candidate_stamp", None)
    memory.pop("_stamp_candidates", None)


def _infer_stamp_from_wheels(tried_log: list[Any], candidates: list[dict[str, Any]]) -> str:
    """Suy ra mã tem `LC-xy` từ số lần xoay bánh 2, 3 trong `tried_actions_log` nếu khớp ứng viên đã thấy."""
    wheels = {2: 0, 3: 0}
    moved = False
    for entry in tried_log:
        if not isinstance(entry, Mapping) or not entry.get("ok"):
            continue
        m = _WHEEL_BTN_RE.match(str(entry.get("name") or "").strip())
        if m:
            idx = int(m.group(1))
            delta = 1 if m.group(2).casefold() == "tăng" else -1
            wheels[idx] = (wheels[idx] + delta) % 10
            moved = True
    if moved:
        inferred = f"LC-{wheels[2]}{wheels[3]}"
        seen = {str(c.get("stamp") or "").upper() for c in candidates if isinstance(c, Mapping)}
        if inferred in seen:
            return inferred
    return str(candidates[-1].get("stamp") or "").upper()


def _has_form_refilled(
    refs: list[Any],
    ctx: Mapping[str, Any] | None,
    tried_log: list[Any],
    dirty_action_idx: int,
) -> bool:
    """Kiểm tra biểu mẫu đã được điền lại đầy đủ sau lỗi/dựng lại form trong phiên thật."""
    if len(tried_log) <= dirty_action_idx:
        return False
    form_values = (ctx or {}).get("form_values") or {}
    if not isinstance(form_values, Mapping):
        return False
    for req_field in ("artifact_stamp", "receiver", "amount"):
        if not str(form_values.get(req_field) or "").strip():
            return False
    combobox_count = sum(1 for r in refs if isinstance(r, Mapping) and r.get("role") == "combobox")
    if combobox_count >= 2 and not str(form_values.get("wallet_source") or "").strip():
        return False
    has_checkbox = any(isinstance(r, Mapping) and r.get("role") == "checkbox" for r in refs)
    if has_checkbox:
        pledge_checked = any(
            isinstance(r, Mapping) and r.get("role") == "checkbox" and r.get("checked") is True
            for r in refs
        )
        if not (pledge_checked or bool(form_values.get("return_pledge"))):
            return False
    return True


def update_memory(
    snapshot: Snapshot,
    memory: dict[str, Any],
    ctx: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Chưng cất dữ kiện từ `snapshot` vào Bộ nhớ 3 ngăn (`verified_facts`, `unverified_hypotheses`, `progress_log`).

    Kiểm nhanh riêng tệp này (Quick Unit Test):
      python -m pytest -q tests/public -k Memory   # $0, thuần Python < 0.1s không cần mở trình duyệt
    """
    ensure_memory_structure(memory)
    text = str(snapshot.get("text") or "")
    norm_text = normalize_dom_text(text)
    refs = list(snapshot.get("refs") or [])
    alerts = [str(a) for a in (snapshot.get("alerts") or []) if str(a).strip()]
    statuses = [str(s) for s in (snapshot.get("statuses") or []) if str(s).strip()]
    step = int((ctx or {}).get("step_index") or 0)
    events = _read_page_events(memory, ctx)

    _sync_prepopulated(memory, step)

    prog = memory.get("progress_log") if isinstance(memory.get("progress_log"), Mapping) else {}
    rooms_completed = list(prog.get("rooms_completed") or [])
    tried_log = list(memory.get("tried_actions_log") or prog.get("tried_actions_log") or [])

    has_pay_btn = any(
        isinstance(r, Mapping)
        and r.get("role") == "button"
        and (
            "thanh toán" in normalize_dom_text(r.get("name") or "")
            or "thử thanh toán lại" in normalize_dom_text(r.get("name") or "")
        )
        for r in refs
    )
    has_stamp_select = any(
        isinstance(r, Mapping)
        and r.get("role") == "combobox"
        and "mã tem" in normalize_dom_text(r.get("name") or "")
        for r in refs
    )
    is_cashier_form = has_pay_btn or has_stamp_select
    is_ledger_view = (
        "sổ giao dịch" in norm_text
        and ("trạng thái" in norm_text or "paid" in norm_text or "failed" in norm_text)
    )
    has_wallet_cue = (
        any(
            k in norm_text
            for k in ("khay ví", "thẻ ví", "tài khoản nhận cọc chính thức", "mức cọc quy định", "số dư đầu phiên")
        )
        or any(
            isinstance(r, Mapping)
            and str(r.get("name") or "").startswith("Cất lại:")
            and "ví" in normalize_dom_text(r.get("name") or "")
            for r in refs
        )
    )

    # 1. Trích dữ kiện bền từ Khay ví & Ngăn thẻ đồng
    if not is_cashier_form and not is_ledger_view and (has_wallet_cue or "tài khoản nhận" in norm_text or "mức cọc" in norm_text):
        wallet_text = _COPY_BUTTON_RE.sub(" ", text)
        recv_m = _RECEIVER_LABEL_RE.search(wallet_text) or _RECEIVER_FALLBACK_RE.search(wallet_text)
        if recv_m:
            recv_val = recv_m.group(1).strip().upper()
            _put_verified(
                memory,
                "wallet_receiver",
                recv_val,
                durability="durable",
                channel="action_result",
                step=step,
                exact_text=recv_m.group(1).strip(),
            )
            memory["wallet_receiver"] = recv_val

        amt_m = _AMOUNT_RE.search(wallet_text)
        if amt_m:
            raw_amt = amt_m.group(1).strip()
            norm_amt = re.sub(r"\D", "", raw_amt)
            if norm_amt:
                _put_verified(
                    memory,
                    "deposit_amount",
                    norm_amt,
                    durability="durable",
                    channel="action_result",
                    step=step,
                    exact_text=raw_amt,
                )
                memory["deposit_amount"] = norm_amt

    drawer_m = _DRAWER_DIGIT_RE.search(text)
    if drawer_m:
        _put_verified(
            memory,
            "drawer_digit",
            drawer_m.group(1),
            durability="durable",
            channel="action_result",
            step=step,
            exact_text=drawer_m.group(0).strip(),
        )

    # 2. Nhóm A: Chỉ nâng mã tem LC-xx lên verified_facts khi có bằng chứng mở khóa thành công
    if not is_cashier_form and not is_ledger_view:
        stamps_found = _STAMP_RE.findall(text + "\n" + "\n".join(statuses))
        combined_norm = normalize_dom_text(text + "\n" + "\n".join(statuses))
        has_locked_marker = any(
            k in combined_norm for k in ("đang khóa", "đang khoá", "chưa mở", "chưa bật", "chưa xác nhận")
        )
        has_unlock_phrase = any(
            k in combined_norm
            for k in (
                "đã mở khóa",
                "đã mở khoá",
                "mở khóa thành công",
                "mở khoá thành công",
                "đã mở thành công",
                "ấn bản đang cầm",
                "thẻ kho xác nhận",
                "xác nhận ấn bản",
                "nhả khóa",
                "nhả khoá",
            )
        )
        has_status_unlock = any(
            ("đã mở" in normalize_dom_text(s) or "thành công" in normalize_dom_text(s))
            and "chưa" not in normalize_dom_text(s)
            and "đang khóa" not in normalize_dom_text(s)
            and "đang khoá" not in normalize_dom_text(s)
            for s in statuses
        )
        dom_unlocked = (has_unlock_phrase or has_status_unlock) and not (has_locked_marker and not has_unlock_phrase)

        if stamps_found:
            stamp = stamps_found[-1].upper()
            if dom_unlocked:
                _promote_stamp(memory, stamp, step, exact_text=stamp)
            else:
                _put_unverified(memory, "candidate_stamp", stamp, step=step, exact_text=stamp, channel="dom_text")
                cands = memory.setdefault("_stamp_candidates", [])
                if isinstance(cands, list):
                    cands[:] = [c for c in cands if not (isinstance(c, dict) and c.get("stamp") == stamp)]
                    cands.append({
                        "stamp": stamp,
                        "rooms_count": len(rooms_completed),
                        "action_idx": len(tried_log),
                    })

    # Trong phiên 4 phòng thật, mở chốt khóa đồng chuyển phòng ngay lập tức (ghi nhận vào rooms_completed)
    vf = memory["verified_facts"]
    if events["room_changed"] and isinstance(vf, dict) and "selected_stamp" not in vf:
        cands = memory.get("_stamp_candidates") or []
        if isinstance(cands, list) and cands:
            last_cand = cands[-1] if isinstance(cands[-1], Mapping) else {}
            prev_rooms = int(last_cand.get("rooms_count") or 0)
            prev_act_idx = int(last_cand.get("action_idx") or 0)
            has_unlock_action = any(
                isinstance(e, Mapping) and e.get("ok") and e.get("action_type") == "click_ref"
                for e in tried_log[prev_act_idx:]
            )
            if len(rooms_completed) > prev_rooms and len(tried_log) > prev_act_idx and has_unlock_action:
                chosen_stamp = _infer_stamp_from_wheels(tried_log, cands)
                if chosen_stamp:
                    _promote_stamp(memory, chosen_stamp, step, exact_text=chosen_stamp)

    # 3. Nhóm D: Hạ trạng thái biểu mẫu khi có alert_appeared / form_rebuilt nhưng giữ nguyên dữ kiện bền
    has_form_controls = any(isinstance(r, Mapping) and r.get("role") in ("textbox", "combobox", "checkbox") for r in refs)
    has_aria_invalid = any(isinstance(r, Mapping) and bool(r.get("aria_invalid")) for r in refs)
    has_alert_now = bool(alerts)

    if events["room_changed"] and not events["form_rebuilt"] and not events["alert_appeared"]:
        memory["_form_dirty"] = False
        if isinstance(vf, dict) and "cashier_form_state" in vf and isinstance(vf["cashier_form_state"], dict):
            vf["cashier_form_state"]["status"] = "verified_active"
            vf["cashier_form_state"]["value"] = "ready"

    # Cảnh báo và aria-invalid có thể còn hiện sau khi đã điền đủ.
    # Chỉ tái sử dụng lần kiểm tra đó nếu cùng lỗi và các ô vẫn đầy đủ.
    signal = [alerts, [r.get("name") for r in refs if isinstance(r, Mapping) and r.get("aria_invalid")]]
    same_error = memory.get("_form_error_signal") == signal
    memory["_form_error_signal"] = signal if has_form_controls and (has_alert_now or has_aria_invalid) else None
    is_new_form_error = (
        events["form_rebuilt"]
        or events["alert_appeared"]
        or (has_form_controls and (has_alert_now or has_aria_invalid) and (
            not same_error or (
                not memory.get("_form_dirty")
                and not _has_form_refilled(refs, ctx, tried_log, int(memory.get("_form_dirty_action_idx") or 0))
            )
        ))
    )
    if is_new_form_error:
        if isinstance(vf, dict):
            for entry in vf.values():
                if isinstance(entry, dict) and entry.get("durability") == "ephemeral":
                    entry["status"] = "needs_reverify"
        _put_verified(
            memory,
            "cashier_form_state",
            "form_needs_refill",
            durability="ephemeral",
            channel="action_result",
            step=step,
            status="needs_reverify",
        )
        memory["_form_dirty"] = True
        memory["_form_dirty_action_idx"] = len(tried_log)
    elif memory.get("_form_dirty"):
        dirty_idx = int(memory.get("_form_dirty_action_idx") or 0)
        if (not has_alert_now and not has_aria_invalid) or _has_form_refilled(refs, ctx, tried_log, dirty_idx):
            _put_verified(
                memory,
                "cashier_form_state",
                "ready",
                durability="ephemeral",
                channel="action_result",
                step=step,
                status="verified_active",
            )
            memory["_form_dirty"] = False
    elif has_form_controls:
        _put_verified(
            memory,
            "cashier_form_state",
            "ready",
            durability="ephemeral",
            channel="action_result",
            step=step,
            status="verified_active",
        )
        memory["_form_dirty"] = False

    return memory
