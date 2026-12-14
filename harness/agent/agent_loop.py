"""Gọi model qua runtime và thử lại khi phản hồi không phải hành động hợp lệ."""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Mapping

from harness.runtime.types import Snapshot, StepContext

_VALID_TYPES = frozenset({"click_ref", "fill_ref", "select_ref", "check_ref", "navigate",
                          "visual_triage_shelf", "set_lock_wheels", "request_handoff",
                          "handoff", "wait", "done"})


def _prepare_lock(snapshot: Snapshot, ctx: StepContext) -> dict[str, Any] | None:
    """Dùng mã ứng viên riêng cho bước kiểm chứng tại ổ khóa."""
    memory = ctx.get("memory") or {}
    facts = memory.get("verified_facts") or {}
    drawer = facts.get("drawer_digit") or {}
    if drawer.get("status") != "verified_active" or snapshot.get("alerts"):
        return None
    stamps = {str(h.get("value")) for h in memory.get("unverified_hypotheses") or []
              if isinstance(h, Mapping) and h.get("key") == "candidate_stamp"}
    if len(stamps) != 1 or "selected_stamp" in facts:
        return None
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
    return None


def run_agent_step(snapshot: Snapshot, route: Mapping[str, Any], ctx: StepContext,
                   llm_tools: Mapping[str, Callable[..., Any]]) -> dict[str, Any] | None:
    for item in snapshot.get("refs", []):
        if item.get("autocomplete") == "one-time-code":
            return {"type": "request_handoff", "ref": item["ref"], "reason": "Chủ thẻ xác thực"}
    if route.get("context_id") == "muc_luc":
        action = _prepare_lock(snapshot, ctx)
        if action:
            return action
    if route.get("context_id") == "thu_ngan":
        action = _next_field(snapshot, ctx)
        if action:
            return action
    system = llm_tools["compose_system_prompt"](route.get("context_id"))
    prompt = str(ctx.get("compressed_prompt") or "")
    for attempt in range(3):
        user_text = prompt if attempt == 0 else (prompt + "\nPhản hồi trước không hợp lệ. Chỉ trả một đối tượng JSON hành động có type hợp lệ.")
        response = llm_tools["call_chat"](
            system_prompt=system, user_text=user_text,
            model=str(route.get("model") or ""),
            reasoning_effort=str(route.get("reasoning_effort") or "default"),
            max_output_tokens=route.get("max_output_tokens"), temperature=route.get("temperature"),
            send_image=bool(route.get("send_image") and not route.get("use_visual_decision")),
        )
        parsed = response.get("parsed") if isinstance(response, Mapping) else None
        if isinstance(parsed, Mapping) and isinstance(parsed.get("type"), str) and parsed["type"] in _VALID_TYPES:
            return dict(parsed)
    # Không phát sinh lời gọi fallback thứ tư sau khi đã dùng hết ngân sách mỗi bước.
    return {"type": "wait", "reason": "Model trả hành động không hợp lệ sau ba lần thử"}
