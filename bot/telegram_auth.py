"""
Telegram identity and initData validation.

validate_init_data() verifies the HMAC-SHA256 signature that Telegram
attaches to Mini App launch data so the backend can trust the user identity
without a separate password or token.

Production tenant resolution happens after validation through TenantService.
derive_tenant_id() remains only for isolated compatibility tests.
"""
from __future__ import annotations

import hashlib
import hmac
import time
import urllib.parse
from typing import Optional


def validate_init_data(init_data: str, bot_token: str) -> dict:
    """
    Validate Telegram WebApp initData and return the parsed user dict.

    Raises ValueError on any validation failure so callers never silently
    accept invalid data.

    Reference: https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app
    """
    if not init_data:
        raise ValueError("init_data is empty")
    if not bot_token:
        raise ValueError("bot_token is required for validation")

    params = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))

    received_hash = params.pop("hash", None)
    if not received_hash:
        raise ValueError("init_data missing hash field")

    # Check timestamp freshness (reject data older than 1 hour)
    auth_date = params.get("auth_date")
    if auth_date:
        try:
            age = int(time.time()) - int(auth_date)
            if age > 3600:
                raise ValueError(f"init_data expired (age={age}s)")
            if age < -60:
                raise ValueError("init_data auth_date is in the future")
        except (ValueError, TypeError) as e:
            if "expired" in str(e) or "future" in str(e):
                raise
            raise ValueError(f"invalid auth_date: {auth_date}") from e

    # Build data-check string: alphabetically sorted key=value pairs joined by \n
    data_check_string = "\n".join(
        f"{k}={v}"
        for k, v in sorted(params.items())
    )

    # Compute expected HMAC
    secret_key = hmac.new(
        b"WebAppData",
        bot_token.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    expected_hash = hmac.new(
        secret_key,
        data_check_string.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(expected_hash, received_hash):
        raise ValueError("init_data hash mismatch — possible forgery")

    # Parse user JSON
    user_str = params.get("user")
    if not user_str:
        raise ValueError("init_data missing user field")

    import json
    try:
        user = json.loads(user_str)
    except Exception as e:
        raise ValueError(f"init_data user field is not valid JSON: {e}") from e

    user_id = user.get("id")
    if not user_id:
        raise ValueError("init_data user has no id field")

    return {
        "user_id": int(user_id),
        "first_name": user.get("first_name", ""),
        "last_name": user.get("last_name", ""),
        "username": user.get("username", ""),
        "language_code": user.get("language_code", ""),
        "is_premium": user.get("is_premium", False),
        "auth_date": int(params.get("auth_date", 0)),
    }


def derive_tenant_id(telegram_user_id: int) -> str:
    """Legacy deterministic identifier used only by isolated tests/fakes."""
    return f"tg:{telegram_user_id}"


def make_test_init_data(
    user_id: int,
    first_name: str,
    bot_token: str,
    auth_date_offset: int = 0,
) -> str:
    """
    Generate a valid initData string for tests.  NOT for production use.

    auth_date_offset: seconds added to current time (negative = older timestamp).
    """
    import json
    import time as _time

    user_payload = json.dumps({
        "id": user_id,
        "first_name": first_name,
        "language_code": "en",
    }, separators=(",", ":"))

    auth_date = str(int(_time.time()) + auth_date_offset)
    params = {
        "auth_date": auth_date,
        "user": user_payload,
    }
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(params.items()))

    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    sig = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()

    params["hash"] = sig
    return urllib.parse.urlencode(params)
