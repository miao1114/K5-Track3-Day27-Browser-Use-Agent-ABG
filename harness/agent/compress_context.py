"""Nén JSON trình bày trong prompt mà không bỏ bằng chứng quan trọng."""
from __future__ import annotations

import json
from typing import Any, Mapping

from harness.runtime.types import Snapshot, StepContext


def compress_context(snapshot: Snapshot, route: Mapping[str, Any], ctx: StepContext, default_prompt: str) -> str:
    # Chỉ nén các vùng JSON có ranh giới xác định do runtime tạo; không sửa text trang.
    result = default_prompt
    for start, end in (("<delegation>\n", "\n</delegation>"),
                       ("<progress_log>\n", "\n</progress_log>"),
                       ("<verified_facts>\n", "\n</verified_facts>"),
                       ("<route_and_tools>\n", "\n</route_and_tools>"),
                       ("interactive_refs:\n", "\n</current_snapshot>")):
        left = result.find(start)
        if left < 0:
            continue
        left += len(start)
        right = result.find(end, left)
        if right < 0:
            continue
        try:
            value = json.loads(result[left:right])
        except (ValueError, TypeError):
            continue
        if start.startswith("<progress_log>") and isinstance(value, dict):
            actions = value.get("tried_actions_log")
            if isinstance(actions, list):
                value["tried_actions_log"] = actions[-3:]
        if start.startswith("interactive_refs") and isinstance(value, list):
            # Chỉ bỏ nhãn lặp trong visible_text, giữ nguyên mọi ref, vùng và tùy chọn.
            names = {row.get("name") for row in value if isinstance(row, dict)}
            head, mark, body = result[:left].rpartition("\nvisible_text:\n")
            if mark and body.endswith(start):
                text = "\n".join(line for line in body[:-len(start)].splitlines()
                                 if line.strip() and line.strip() not in names)
                prefix = head + mark + text + "\n" + start
                result = prefix + result[left:]
                right += len(prefix) - left
                left = len(prefix)
        packed = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        result = result[:left] + packed + result[right:]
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
