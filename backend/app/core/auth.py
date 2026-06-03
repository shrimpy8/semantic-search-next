"""
Admin authentication dependency for destructive/mutating endpoints.

Provides require_local_admin(), a FastAPI dependency that enforces an
admin token when the server is accessed from non-loopback clients.

Behavior:
- If SEMANTIC_SEARCH_ADMIN_TOKEN is set: every request must supply it
  as `Authorization: Bearer <token>`.
- If the env var is NOT set: requests from loopback (127.0.0.1, ::1,
  localhost) are allowed unauthenticated; requests from any other origin
  are rejected with 403 to avoid accidental public exposure.

Usage:
    from app.core.auth import require_local_admin
    from fastapi import Depends

    @router.delete("/{id}", dependencies=[Depends(require_local_admin)])
    async def delete_thing(...): ...
"""

import os

from fastapi import HTTPException, Request


def require_local_admin(request: Request) -> None:
    """
    Enforce admin access on destructive or mutating endpoints.

    Raises:
        HTTPException 403: When the request does not satisfy the admin policy.
    """
    token = os.environ.get("SEMANTIC_SEARCH_ADMIN_TOKEN", "")
    client_host = (request.client.host if request.client else "") or ""
    is_loopback = client_host in ("127.0.0.1", "::1", "localhost", "")

    if token:
        auth = request.headers.get("Authorization", "")
        if auth != f"Bearer {token}":
            raise HTTPException(status_code=403, detail="Invalid admin token")
    elif not is_loopback:
        raise HTTPException(
            status_code=403,
            detail=(
                "Admin token required for non-local requests. "
                "Set SEMANTIC_SEARCH_ADMIN_TOKEN."
            ),
        )
