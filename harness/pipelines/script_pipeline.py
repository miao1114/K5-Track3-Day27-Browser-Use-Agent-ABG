"""Mô-đun [1] — Kịch bản Playwright thuần $0 cho Tiền Sảnh & cờ chuyển quyền sang Agent (`harness/pipelines/script_pipeline.py`)."""
from __future__ import annotations

from typing import Any, Mapping

from harness.runtime.agent_dom import wait_dom_settled


def _fallback(error_code: str, detail: str) -> dict[str, Any]:
    return {
        "ok": False,
        "passed": False,
        "error_code": error_code,
        "fallback_to_agent": True,
        "detail": detail,
    }


def run_script_pipeline(page: Any, credentials: Mapping[str, Any]) -> dict[str, Any]:
    """Thử chạy kịch bản Playwright cố định ($0, < 1s) ở Tiền Sảnh; nhường cho Agent khi cấu trúc DOM biến đổi.

    Kiểm nhanh riêng tệp này (Quick Unit Test):
      python -m pytest -q tests/public -k Pipeline   # $0, không gọi LLM
    """
    member_id = str(credentials.get("member_id") or "").strip()
    password = str(credentials.get("password") or "")
    booking_code = str(credentials.get("booking_code") or "").strip()
    if not member_id or not password or not booking_code:
        return _fallback(
            "MISSING_CREDENTIALS",
            "Thiếu thông tin xác thực trong credentials → chuyển sang vòng lặp Agent.",
        )

    required_selectors = ("#member-id", "#member-password", "#booking-ref", "#btn-checkin-submit")

    try:
        kiosk_btn = page.get_by_role("button", name="Trạm kiểm thẻ thành viên", exact=True)
        if kiosk_btn.count() == 1 and kiosk_btn.is_visible():
            kiosk_btn.click(timeout=2500)
            wait_dom_settled(page, quiet_ms=80, timeout_ms=2000)

        for sel in required_selectors:
            loc = page.locator(sel)
            if loc.count() != 1 or not loc.is_visible():
                return _fallback(
                    "NOT_FOUND",
                    f"Selector cứng không khớp hoặc ẩn ({sel}) → chuyển sang vòng lặp Agent.",
                )

        for sel in ("#member-id", "#member-password", "#booking-ref"):
            if not page.locator(sel).is_editable():
                return _fallback(
                    "NOT_EDITABLE",
                    f"Trường nhập liệu chưa sẵn sàng ({sel}) → chuyển sang vòng lặp Agent.",
                )

        if not page.locator("#btn-checkin-submit").is_enabled():
            return _fallback(
                "NOT_ENABLED",
                "Nút gửi biểu mẫu chưa kích hoạt → chuyển sang vòng lặp Agent.",
            )

        page.fill("#member-id", member_id, timeout=2500)
        page.fill("#member-password", password, timeout=2500)
        page.fill("#booking-ref", booking_code, timeout=2500)
        page.click("#btn-checkin-submit", timeout=2500)
    except Exception as exc:  # noqa: BLE001
        detail = str(exc).splitlines()[0][:160] if str(exc) else type(exc).__name__
        return _fallback("EXEC_ERROR", detail)

    return {
        "ok": True,
        "passed": True,
        "error_code": "OK",
        "fallback_to_agent": True,
        "detail": "Đã hoàn tất biểu mẫu Tiền Sảnh bằng kịch bản Playwright $0.",
    }
