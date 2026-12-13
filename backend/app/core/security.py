import secrets
from typing import Optional

from fastapi import Header, HTTPException, status

from app.core.config import settings


def is_admin_passcode_enabled() -> bool:
    return bool(settings.ADMIN_PASSCODE.strip())


def require_admin_key(
    x_admin_key: Optional[str] = Header(default=None, alias="X-Admin-Key"),
) -> None:
    """Enforce X-Admin-Key header when ADMIN_PASSCODE is configured."""
    expected = settings.ADMIN_PASSCODE.strip()
    if not expected:
        return
    if not x_admin_key or not secrets.compare_digest(x_admin_key.strip(), expected):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Valid X-Admin-Key passcode is required for this action.",
        )
