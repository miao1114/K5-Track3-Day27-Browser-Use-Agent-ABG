"""Chọn model và quy trình theo tín hiệu giao diện, không theo thứ tự phòng."""
from __future__ import annotations

from harness.runtime.models_catalog import cheapest_chat_model
from harness.runtime.types import ModelRoute, Snapshot, StepContext


def select_model(snapshot: Snapshot, ctx: StepContext) -> ModelRoute:
    refs = snapshot.get("refs") or []
    # Cửa dẫn tới phòng kế tiếp thường chứa tên phòng đích; không dùng tên cửa để phân loại phòng hiện tại.
    room_refs = [r for r in refs if not str(r.get("name") or "").casefold().startswith("cửa ")]
    labels = " ".join(
        str(r.get(k) or "") for r in room_refs for k in ("name", "region", "accessible_name")
    ).casefold()
    images = [r for r in refs if r.get("role") == "img"]
    visual = len(images) >= 4 and any(
        not str(r.get("name") or r.get("accessible_name") or "").strip()
        or "vị trí" in str(r.get("name") or r.get("accessible_name") or "").casefold()
        for r in images
    )
    otp = any(r.get("autocomplete") == "one-time-code" for r in refs)
    if otp or any(x in labels for x in ("thu ngân", "thanh toán", "giao dịch", "khay ví", "đặt cọc")):
        context = "thu_ngan"
    elif visual or any(x in labels for x in ("ngăn thẻ", "ấn bản vị trí", "giá trưng bày", "ổ khóa", "ổ khoá")):
        context = "muc_luc"
    elif any(x in labels for x in ("khí áp", "quy chế", "bao gói", "bảo quản", "kích hoạt", "hồ sơ vật phẩm", "hồ sơ ấn bản")):
        context = "khi_ap"
    elif any(x in labels for x in ("kiểm thẻ", "thẻ thành viên", "phiếu hẹn")):
        context = "tien_sanh"
    else:
        context = None  # Không chắc: nạp toàn bộ SOP thay vì chọn sai phòng.

    try:
        failures = int(ctx.get("consecutive_failures") or 0)
    except (ValueError, TypeError):
        failures = 0

    has_dialog = any(r.get("in_dialog") for r in refs)
    has_combobox = any(r.get("role") == "combobox" for r in refs)
    has_alert = bool(snapshot.get("alerts"))
    has_post_submit = bool(ctx.get("last_submit_decision"))

    escalate = failures >= 2 or bool(ctx.get("weak_requested_upgrade"))
    needs_strong = (not has_dialog) and (
        has_alert
        or otp or bool(ctx.get("submit_count"))
        or any(r.get("aria_invalid") or r.get("role") in ("combobox", "checkbox") for r in refs)
        or any(term in labels for term in ("thanh toán cọc", "biên lai", "xác nhận", "số tiền cọc"))
        or has_post_submit
        or failures >= 1
        or (context == "khi_ap" and has_combobox)
        or context is None
    )

    if escalate:
        model = "gemini-3.8-flash"
        effort = "medium"
        max_tokens = 1024
        reason = "nâng bậc sau lỗi"
    elif needs_strong:
        model = "gemini-3.5-flash-lite"
        effort = "low"
        max_tokens = 512
        reason = "giao diện cần đối chiếu"
    else:
        model = cheapest_chat_model()
        effort = "none"
        max_tokens = 256
        reason = "thao tác thông thường"

    return {
        "model": model,
        "reasoning_effort": effort,
        "max_output_tokens": max_tokens,
        "temperature": 0.0,
        "send_image": visual,
        "use_visual_decision": visual,
        "context_id": context,
        "subgoal": "",
        "reason": reason,
    }
