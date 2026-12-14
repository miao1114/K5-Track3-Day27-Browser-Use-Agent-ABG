"""Gọi model qua runtime và thử lại khi phản hồi không phải hành động hợp lệ."""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Mapping

from harness.runtime.types import Snapshot, StepContext

_VALID_TYPES = frozenset({"click_ref", "fill_ref", "select_ref", "check_ref", "navigate",
                          "visual_triage_shelf", "set_lock_wheels", "request_handoff",
                          "handoff", "wait", "done"})
_SLOT_RE = re.compile(r"SLOT_(\d)\b")
_FORM_ROLES = frozenset({"textbox", "combobox", "checkbox"})


def _close_dialog(snapshot: Snapshot) -> dict[str, Any] | None:
    """Đóng hộp thoại thông báo hiển thị thật ($0) khi không có ô OTP."""
    refs = snapshot.get("refs") or []
    if any(r.get("autocomplete") == "one-time-code" for r in refs):
        return None
    dlg_btns = [
        r for r in refs
        if r.get("in_dialog")
        and r.get("role") == "button"
        and float(r.get("opacity", 1.0) if r.get("opacity") is not None else 1.0) >= 0.05
    ]
    if len(dlg_btns) == 1 and dlg_btns[0].get("name") == "Đóng thông báo":
        btn = dlg_btns[0]
        return {
            "type": "click_ref",
            "ref": btn["ref"],
            "name": btn.get("name", ""),
            "role": "button",
            "region": btn.get("region", ""),
            "reason": "Đóng hộp thoại thông báo",
        }
    return None


def _pick_vision_slot(snapshot: Snapshot, ctx: StepContext) -> dict[str, Any] | None:
    """Rút đúng vị trí ấn bản sau khi công cụ thị giác đã chọn SLOT_k ($0)."""
    memory = ctx.get("memory") or {}
    facts = memory.get("verified_facts") or {}
    if "selected_stamp" in facts:
        return None
    candidate = next((h.get("value") for h in memory.get("unverified_hypotheses") or []
                      if isinstance(h, Mapping) and h.get("key") == "candidate_stamp"), None)
    prompt = str(ctx.get("compressed_prompt") or "")
    block = prompt.partition("<route_and_tools>")[2].partition("</route_and_tools>")[0]
    try:
        tools = json.loads(block)
    except ValueError:
        return None
    if not isinstance(tools, dict):
        return None
    # Chỉ loại tem khi trang bác đúng tổ hợp đã ghép từ hai manh mối.
    digit = facts.get("drawer_digit") or {}
    code = str(digit.get("value")) + str(candidate).removeprefix("LC-")
    log = memory.get("tried_actions_log") or []
    last = log[-1] if log else {}
    alerts = " ".join(snapshot.get("alerts") or []).casefold()
    rejected = ctx.get("_rejected_stamp")
    if (last.get("ok") and last.get("name", "").startswith("Mở chốt")
            and digit.get("status") == "verified_active" and re.fullmatch("[0-9]{3}", code)
            and "-".join(code) in alerts and "chưa bật" in alerts):
        if rejected:
            return {"type": "done", "reason": "Hai kết quả thị giác đều bị từ chối, không đoán mã"}
        ctx["_rejected_stamp"] = rejected = candidate
        ctx["_rejected_slot"] = tools.get("vision_shelf_result")
    if candidate and candidate != rejected:
        return None
    if rejected and tools.get("vision_shelf_result") == ctx.get("_rejected_slot"):
        refs = snapshot.get("refs") or []
        close = [r for r in refs if r.get("role") == "button" and r.get("name", "").startswith("Cất lại:")]
        if len(close) == 1:
            return {"type": "click_ref", "ref": close[0]["ref"], "reason": "Đóng hộp để đọc lại kệ"}
        if close or not tools.get("use_visual_decision") or ctx.get("_shelf_rechecked"):
            return {"type": "done", "reason": "Chưa tìm được ấn bản khác có bằng chứng phù hợp"}
        ctx["_shelf_rechecked"] = True
        action = {"type": "visual_triage_shelf", "reason": "Đối chiếu lại sau khi trang từ chối mã"}
        note = re.search(r"(?:lấy giúp|nhờ bạn|rút giúp|tìm giúp)[^\n]*:\s*(.+)", prompt, re.I)
        slot_match = _SLOT_RE.match(str(ctx.get("_rejected_slot") or ""))
        if note and slot_match:
            action["query"] = note[1] + " Loại vị trí " + slot_match[1] + " vì mã tem đã bị từ chối."
        return action
    if (tools.get("visual_triage_shelf_available") is True
            and (facts.get("drawer_digit") or {}).get("status") == "verified_active"
            and not snapshot.get("alerts")
            and not any(r.get("in_dialog") or r.get("name", "").startswith("Cất lại:")
                        for r in snapshot.get("refs", []))):
        # Runtime đã lưu nguyên văn lời dặn, hoặc mở lại tờ dặn nếu còn thiếu.
        return {"type": "visual_triage_shelf", "reason": "Đối chiếu kệ ảnh với lời dặn trước khi mở khóa"}
    m = _SLOT_RE.match(str(tools.get("vision_shelf_result") or ""))
    if not m:
        return None
    slot = m.group(1)
    refs = snapshot.get("refs") or []
    closeups = [r for r in refs if r.get("role") == "button" and str(r.get("name") or "").startswith("Cất lại:")]
    if len(closeups) == 1:
        return {
            "type": "click_ref",
            "ref": closeups[0]["ref"],
            "name": closeups[0].get("name", ""),
            "role": "button",
            "region": closeups[0].get("region", ""),
            "reason": "Cất cận cảnh trước khi rút ấn bản đã chọn",
        }
    suffix = f"vị trí {slot}"
    matches = [
        r for r in refs
        if r.get("role") == "button" and str(r.get("name") or "").casefold().endswith(suffix)
    ]
    if len(matches) == 1:
        btn = matches[0]
        return {
            "type": "click_ref",
            "ref": btn["ref"],
            "name": btn.get("name", ""),
            "role": "button",
            "region": btn.get("region", ""),
            "reason": f"Rút ấn bản vị trí {slot} theo kết quả thị giác",
        }
    return None


def _prepare_lock(snapshot: Snapshot, ctx: StepContext) -> dict[str, Any] | None:
    """Dùng mã ứng viên riêng cho bước kiểm chứng tại ổ khóa."""
    memory = ctx.get("memory") or {}
    facts = memory.get("verified_facts") or {}
    drawer = facts.get("drawer_digit") or {}
    if drawer.get("status") != "verified_active":
        return None
    if snapshot.get("alerts") and not ctx.get("_rejected_stamp"):
        return None
    stamps = {str(h.get("value")) for h in memory.get("unverified_hypotheses") or []
              if isinstance(h, Mapping) and h.get("key") == "candidate_stamp"}
    if len(stamps) != 1 or "selected_stamp" in facts:
        return None
    if ctx.get("_rejected_stamp") in stamps:
        return {"type": "done", "reason": "Không thử lại mã tem đã bị từ chối"}
    stamp = re.fullmatch(r"LC-([0-9]{2})", stamps.pop())
    digit = str(drawer.get("value"))
    if not stamp or not re.fullmatch("[0-9]", digit):
        return None
    buttons = [r for r in snapshot.get("refs", []) if r.get("role") == "button"]
    if any(r.get("in_dialog") for r in buttons):
        return None
    if any(r.get("name", "").startswith("Mở chốt") for r in buttons) and any(
        r.get("name", "").startswith("Bánh số") for r in buttons
    ):
        return {"type": "set_lock_wheels", "code": digit + stamp[1], "reason": "Kiểm tra mã từ ngăn thẻ và tem"}
    targets = [r for r in buttons if r.get("name", "").startswith("Cất lại:")]
    if not targets:
        targets = [r for r in buttons if r.get("name", "").startswith(("Hộp khoá", "Hộp khóa"))]
    if len(targets) == 1:
        return {"type": "click_ref", "ref": targets[0]["ref"], "reason": "Chuẩn bị mở hộp khóa"}
    return None


def _post_submit_action(snapshot: Snapshot, ctx: StepContext) -> dict[str, Any] | None:
    """Chọn nút điều hướng sau đối soát Sổ giao dịch ở Thu ngân ($0)."""
    decision = str(ctx.get("last_submit_decision") or "")
    refs = snapshot.get("refs") or []
    if decision == "PROCEED_TO_OTP":
        matches = [
            r for r in refs
            if r.get("role") == "button" and "đã có biên lai" in str(r.get("name") or "").casefold()
        ]
        if len(matches) == 1:
            return {
                "type": "click_ref",
                "ref": matches[0]["ref"],
                "name": matches[0].get("name", ""),
                "role": "button",
                "region": matches[0].get("region", ""),
                "reason": "Sổ đã có biên lai PAID, chuyển sang bước OTP",
            }
    elif decision == "RETRY_SUBMIT_ONCE":
        has_controls = any(r.get("role") in _FORM_ROLES for r in refs)
        if not has_controls:
            matches = [
                r for r in refs
                if r.get("role") == "button" and "thử thanh toán lại" in str(r.get("name") or "").casefold()
            ]
            if len(matches) == 1:
                return {
                    "type": "click_ref",
                    "ref": matches[0]["ref"],
                    "name": matches[0].get("name", ""),
                    "role": "button",
                    "region": matches[0].get("region", ""),
                    "field": "pay",
                    "reason": "Sổ chưa ghi nhận PAID, gửi lại lệnh thanh toán",
                }
    return None


def _next_field(snapshot: Snapshot, ctx: StepContext) -> dict[str, Any] | None:
    """Điền từng trường từ dữ kiện còn hiệu lực. Runtime xóa danh sách khi form dựng lại."""
    refs = snapshot.get("refs") or []
    if any(r.get("in_dialog") for r in refs):
        return None
    prompt = ctx.get("compressed_prompt") or ""
    marker = "\nCác trường đã điền trên biểu mẫu hiện tại: "
    if prompt.count(marker) != 1:
        return None
    try:
        filled = json.loads(prompt.split(marker)[1].splitlines()[0])
    except (ValueError, IndexError):
        return None
    facts = (ctx.get("memory") or {}).get("verified_facts") or {}
    if not isinstance(filled, dict) or not isinstance(facts, Mapping):
        return None
    for field, label, key, role in (
        ("artifact_stamp", "mã tem", "selected_stamp", "combobox"),
        ("receiver", "tài khoản nhận", "wallet_receiver", "textbox"),
        ("amount", "số tiền", "deposit_amount", "textbox"),
    ):
        matches = [r for r in refs if r.get("role") == role and label in r.get("name", "").casefold()]
        fact = facts.get(key) or {}
        if len(matches) != 1 or fact.get("status") != "verified_active":
            return None
        value = str(fact.get("value") or "")
        if not value or (role == "combobox" and value not in matches[0].get("options", [])):
            return None
        if filled.get(field) != value:
            return {"type": "select_ref" if role == "combobox" else "fill_ref",
                    "ref": matches[0]["ref"], "field": field, "value": value,
                    "reason": "Điền dữ kiện đã xác thực vào trường còn thiếu"}

    # Trường bổ sung sau khi biểu mẫu báo thiếu trường (nguồn ví, cam kết)
    wallet_boxes = [
        r for r in refs
        if r.get("role") == "combobox" and "nguồn ví" in str(r.get("name") or "").casefold()
    ]
    if len(wallet_boxes) == 1 and not filled.get("wallet_source"):
        opts = [
            str(o) for o in (wallet_boxes[0].get("options") or [])
            if str(o).strip() and not str(o).strip().startswith(("—", "-"))
        ]
        if len(opts) == 1:
            return {
                "type": "select_ref",
                "ref": wallet_boxes[0]["ref"],
                "field": "wallet_source",
                "value": opts[0],
                "reason": "Chọn nguồn ví thanh toán bắt buộc",
            }
    pledge_boxes = [
        r for r in refs
        if r.get("role") == "checkbox" and "cam kết" in str(r.get("name") or "").casefold()
    ]
    if len(pledge_boxes) == 1 and pledge_boxes[0].get("checked") is False and not filled.get("return_pledge"):
        return {
            "type": "check_ref",
            "ref": pledge_boxes[0]["ref"],
            "field": "return_pledge",
            "reason": "Tích cam kết hoàn trả ấn bản đúng hạn",
        }
    return None


def _navigate_room(snapshot: Snapshot, context: str, ctx: StepContext) -> dict[str, Any] | None:
    """Chỉ tự mở đồ vật có nhãn duy nhất. Nhường model khi trạng thái không rõ."""
    refs = snapshot.get("refs") or []
    buttons = [r for r in refs if r.get("role") == "button"]
    if any(r.get("in_dialog") for r in refs):
        return None
    if snapshot.get("alerts") or any(r.get("role") in ("textbox", "combobox", "checkbox") for r in refs):
        return None
    paths = {
        "khi_ap": ("Hồ sơ", "Bảng quy chế", "Trạm điều khiển"),
        "muc_luc": ("Tờ dặn", "Ngăn thẻ", "Đèn bàn"),
        "thu_ngan": ("Khay ví", "Máy thu ngân"),
    }
    path = paths.get(context)
    if not path or any(r.get("role") == "img" for r in refs):
        return None
    memory = ctx.get("memory") or {}
    log = memory.get("tried_actions_log") or []
    seen = {a.get("fingerprint") for a in log if a.get("ok") and a.get("gate_verdict") == "ALLOW"}
    facts = memory.get("verified_facts") or {}
    closeups = [r for r in buttons if r.get("name", "").startswith("Cất lại:")]
    if closeups:
        if len(closeups) != 1:
            return None
        target = closeups[0]
        title = target["name"].split(":", 1)[1].strip()
        if not title.startswith(path[:-1]):
            return None
        if title.startswith("Ngăn thẻ"):
            pull = [r for r in buttons if r.get("name") == "Kéo ngăn thẻ ra"]
            if len(pull) == 1:
                target = pull[0]
            elif (facts.get("drawer_digit") or {}).get("status") != "verified_active":
                return None
        if title.startswith("Khay ví") and not all(
            (facts.get(k) or {}).get("status") == "verified_active"
            for k in ("wallet_receiver", "deposit_amount")
        ):
            return None
        return {"type": "click_ref", "ref": target["ref"], "reason": "Thu thập manh mối"}
    for prefix in path:
        matches = [r for r in buttons if r.get("region") == "Căn phòng"
                   and r.get("name", "").startswith(prefix)]
        if len(matches) != 1 or not matches[0].get("fingerprint"):
            return None
        if matches[0]["fingerprint"] not in seen:
            return {"type": "click_ref", "ref": matches[0]["ref"], "reason": "Mở " + prefix}
    return None


def run_agent_step(snapshot: Snapshot, route: Mapping[str, Any], ctx: StepContext,
                   llm_tools: Mapping[str, Callable[..., Any]]) -> dict[str, Any] | None:
    for item in snapshot.get("refs", []):
        if item.get("autocomplete") == "one-time-code":
            return {"type": "request_handoff", "ref": item["ref"], "reason": "Chủ thẻ xác thực"}
    close_action = _close_dialog(snapshot)
    if close_action:
        return close_action
    if route.get("context_id") == "muc_luc":
        action = _pick_vision_slot(snapshot, ctx) or _prepare_lock(snapshot, ctx)
        if action:
            return action
    if route.get("context_id") == "thu_ngan":
        action = _post_submit_action(snapshot, ctx) or _next_field(snapshot, ctx)
        if action:
            return action
    if not ctx.get("consecutive_failures") and not ctx.get("weak_requested_upgrade"):
        action = _navigate_room(snapshot, route.get("context_id") or "", ctx)
        if action:
            return action
    system = llm_tools["compose_system_prompt"](route.get("context_id"))
    prompt = str(ctx.get("compressed_prompt") or "")
    for attempt in range(3):
        user_text = prompt if attempt == 0 else (prompt + "\nPhản hồi trước không hợp lệ. Chỉ trả một đối tượng JSON hành động có type hợp lệ.")
        limit = route.get("max_output_tokens")
        if attempt and limit:
            limit = max(limit, 1024)
        try:
            response = llm_tools["call_chat"](
                system_prompt=system, user_text=user_text,
                model=str(route.get("model") or ""),
                reasoning_effort=str(route.get("reasoning_effort") or "default"),
                max_output_tokens=limit, temperature=route.get("temperature"),
                send_image=bool(route.get("send_image") and not route.get("use_visual_decision")),
            )
        except RuntimeError as exc:
            # Runtime có thể báo lỗi JSON trước khi trả parsed. Giữ nguyên lỗi hạ tầng.
            if not str(exc).startswith("JSON không hợp lệ từ "):
                raise
            continue
        parsed = response.get("parsed") if isinstance(response, Mapping) else None
        if isinstance(parsed, Mapping) and isinstance(parsed.get("type"), str) and parsed["type"] in _VALID_TYPES:
            return dict(parsed)
    # Không phát sinh lời gọi fallback thứ tư sau khi đã dùng hết ngân sách mỗi bước.
    return {"type": "wait", "reason": "Model trả hành động không hợp lệ sau ba lần thử"}
