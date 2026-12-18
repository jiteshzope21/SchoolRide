import re
from app.core.exceptions import BadRequestException


def normalize_mobile(raw: str) -> str:
    """Normalize a mobile number by stripping whitespace, dashes, dots, and parentheses.

    Preserves a leading '+' if supplied and validates 7 to 15 digits.
    """
    if not raw or not raw.strip():
        raise BadRequestException("Mobile number is required")
    cleaned = re.sub(r"[\s\-().]", "", raw.strip())
    if cleaned.startswith("00"):
        cleaned = "+" + cleaned[2:]
    digits = cleaned[1:] if cleaned.startswith("+") else cleaned
    if not digits.isdigit() or not (7 <= len(digits) <= 15):
        raise BadRequestException("Invalid mobile number format (expected 7–15 digits)")
    return cleaned
