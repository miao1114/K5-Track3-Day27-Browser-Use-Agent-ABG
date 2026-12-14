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
    elif any(x in labels for x in ("khí áp", "quy chế", "bao gói", "bảo quản", "kích hoạt", "hồ sơ vật phẩm")):
        context = "khi_ap"
    elif any(x in labels for x in ("kiểm thẻ", "thẻ thành viên", "phiếu hẹn")):
        context = "tien_sanh"
    else:
        context = None  # Không chắc: nạp toàn bộ SOP thay vì chọn sai phòng.

    try:
        failures = int(ctx.get("consecutive_failures") or 0)
    except (ValueError, TypeError):
        failures = 0
    escalate = failures >= 2 or bool(ctx.get("weak_requested_upgrade"))
    # Chọn theo điều khiển đang hiện, kể cả khi chưa nhận diện được phòng.
    risk = (
        bool(snapshot.get("alerts")) or otp or bool(ctx.get("submit_count"))
        or any(r.get("aria_invalid") or r.get("role") in ("combobox", "checkbox") for r in refs)
        or any(term in labels for term in ("thanh toán cọc", "biên lai", "xác nhận", "số tiền cọc"))
    )
    model = "gemini-3.8-flash" if escalate else ("gemini-3.5-flash-lite" if risk else cheapest_chat_model())
    return {
        "model": model,
        "reasoning_effort": "medium" if escalate else ("low" if risk else "none"),
        "max_output_tokens": None,
        "temperature": None,
        "send_image": visual,
        "use_visual_decision": visual,
        "context_id": context,
        "subgoal": "",
        "reason": "nâng bậc sau lỗi" if escalate else ("giao diện cần đối chiếu" if risk else "thao tác thông thường"),
    }
