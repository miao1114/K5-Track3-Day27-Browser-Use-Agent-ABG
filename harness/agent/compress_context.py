"""Nén JSON và lược bỏ siêu dữ liệu thừa trong prompt mà không bỏ bằng chứng quan trọng."""
from __future__ import annotations

import json
import re
from typing import Any, Mapping

from harness.runtime.types import Snapshot, StepContext

_HORIZ_WS_RE = re.compile(r"[ \t]+")
_MULTI_NL_RE = re.compile(r"\n{2,}")


def _replace_block(text: str, start: str, end: str, transform: Any) -> str:
    left = text.find(start)
    if left < 0:
        return text
    left += len(start)
    right = text.find(end, left)
    if right < 0:
        return text
    return text[:left] + transform(text[left:right]) + text[right:]


def _slim_progress_log(value: Any) -> Any:
    if not isinstance(value, dict):
        return value
    out: dict[str, Any] = {}
    if value.get("rooms_completed"):
        out["rooms_completed"] = value["rooms_completed"]
    events = value.get("page_events")
    if isinstance(events, Mapping):
        active_events = {k: True for k, v in events.items() if v}
        if active_events:
            out["page_events"] = active_events
    actions = value.get("tried_actions_log")
    if isinstance(actions, list):
        slim_actions = []
        for a in actions[-3:]:
            if not isinstance(a, Mapping):
                slim_actions.append(a)
                continue
            item: dict[str, Any] = {
                "step": a.get("step"),
                "act": a.get("action_type"),
                "name": a.get("name"),
                "ok": a.get("ok"),
            }
            err = str(a.get("error_code") or "")
            if err and err != "OK":
                item["err"] = err
            slim_actions.append(item)
        out["tried_actions_log"] = slim_actions
    return out


def _slim_verified_facts(value: Any) -> Any:
    if not isinstance(value, dict):
        return value
    out: dict[str, Any] = {}
    for k, entry in value.items():
        if isinstance(entry, Mapping):
            val = entry.get("value")
            st = str(entry.get("status") or "verified_active")
            out[k] = val if st == "verified_active" else {"v": val, "s": st}
        else:
            out[k] = entry
    return out


def _slim_unverified(body: str) -> str:
    header, sep, payload = body.partition("\n")
    if not sep:
        return body
    try:
        items = json.loads(payload)
    except (ValueError, TypeError):
        return body
    if isinstance(items, list):
        slim = [
            {"k": it.get("key"), "v": it.get("value"), "s": it.get("status")}
            if isinstance(it, Mapping)
            else it
            for it in items
        ]
    else:
        slim = items
    return header + "\n" + json.dumps(slim, ensure_ascii=False, separators=(",", ":"))


def _slim_route_tools(value: Any) -> Any:
    if not isinstance(value, dict):
        return value
    out: dict[str, Any] = {}
    for k, v in value.items():
        if k == "selected_role":
            continue
        if k == "subgoal" and v == "":
            continue
        if k in ("use_visual_decision", "visual_triage_shelf_available") and v is False:
            continue
        out[k] = v
    return out


def _slim_refs(value: Any) -> Any:
    if not isinstance(value, list):
        return value
    out = []
    for r in value:
        if not isinstance(r, Mapping):
            out.append(r)
            continue
        entry: dict[str, Any] = {}
        for k, v in r.items():
            if v == "" or (v is False and k != "checked"):
                continue
            if k == "checked" and v is None:
                continue
            if k == "options" and not v:
                continue
            entry[k] = v
        out.append(entry)
    return out


def _compact_visible_text(text: str) -> str:
    lines = [_HORIZ_WS_RE.sub(" ", ln).strip() for ln in text.splitlines()]
    joined = "\n".join(ln for ln in lines if ln)
    return _MULTI_NL_RE.sub("\n", joined).strip()


def compress_context(snapshot: Snapshot, route: Mapping[str, Any], ctx: StepContext, default_prompt: str) -> str:
    _ = (snapshot, route, ctx)
    result = default_prompt

    def _json_pack(fn: Any) -> Any:
        def _inner(raw: str) -> str:
            try:
                val = json.loads(raw)
            except (ValueError, TypeError):
                return raw
            return json.dumps(fn(val), ensure_ascii=False, separators=(",", ":"))
        return _inner

    result = _replace_block(result, "<delegation>\n", "\n</delegation>", _json_pack(lambda v: v))
    result = _replace_block(result, "<progress_log>\n", "\n</progress_log>", _json_pack(_slim_progress_log))
    result = _replace_block(result, "<verified_facts>\n", "\n</verified_facts>", _json_pack(_slim_verified_facts))
    result = _replace_block(result, "<unverified_hypotheses>\n", "\n</unverified_hypotheses>", _slim_unverified)
    result = _replace_block(result, "<route_and_tools>\n", "\n</route_and_tools>", _json_pack(_slim_route_tools))
    names = {r.get("name") for r in snapshot.get("refs", []) if isinstance(r, Mapping)}

    def compact_page(body: str) -> str:
        return _compact_visible_text("\n".join(line for line in body.splitlines() if line.strip() not in names))

    result = _replace_block(result, "visible_text:\n", "\n\ninteractive_refs:", compact_page)
    result = _replace_block(result, "interactive_refs:\n", "\n</current_snapshot>", _json_pack(_slim_refs))

    history = "Lịch sử hành động gần nhất trong phòng:\n"
    before, marker, tail = result.partition(history)
    if marker and "\n</room_context>" in tail:
        lines, end, rest = tail.partition("\n</room_context>")
        result = before + marker + "\n".join(lines.splitlines()[-3:]) + end + rest

    if len(result) > 60000:
        head, sep, refs = result.rpartition("\ninteractive_refs:\n")
        if sep and len(refs) + len(sep) < 60000:
            return head[:60000 - len(refs) - len(sep)] + sep + refs
        return "Không đủ chỗ cho bằng chứng. Trả hành động wait."
    return result if result.strip() else "Chưa có quan sát. Trả hành động wait."
