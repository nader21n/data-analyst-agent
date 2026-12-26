from __future__ import annotations

import asyncio
import secrets
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Protocol

from fastapi import HTTPException, Request


class ApprovalStatus(StrEnum):
    pending = "pending"
    approved = "approved"
    denied = "denied"
    expired = "expired"


class ApprovalError(Exception):
    def __init__(self, code: str, message: str | None = None) -> None:
        self.code = code
        super().__init__(message or code)


@dataclass(frozen=True, kw_only=True)
class ApprovalRequest:
    approval_id: str
    question: str
    sql: str
    status: ApprovalStatus = ApprovalStatus.pending
    created_at: datetime
    expires_at: datetime
    resolved_at: datetime | None = None
    resolved_by: str | None = None


Clock = Callable[[], datetime]


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _ensure_aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class ApprovalStore(Protocol):
    async def create(self, question: str, sql: str, ttl_seconds: int) -> ApprovalRequest: ...

    async def get(self, approval_id: str) -> ApprovalRequest | None: ...

    async def approve(
        self, approval_id: str, resolved_by: str | None = None
    ) -> ApprovalRequest: ...

    async def deny(self, approval_id: str, resolved_by: str | None = None) -> ApprovalRequest: ...


class InMemoryApprovalStore:
    """Single-instance approval store.

    A Redis-backed store should implement the same async interface for
    multi-instance deployments.
    """

    def __init__(
        self,
        *,
        default_ttl_seconds: int = 300,
        clock: Clock = _utcnow,
    ) -> None:
        if default_ttl_seconds <= 0:
            raise ValueError("default_ttl_seconds must be greater than 0")
        self._default_ttl_seconds = default_ttl_seconds
        self._clock = clock
        self._items: dict[str, ApprovalRequest] = {}
        self._lock = asyncio.Lock()

    async def create(
        self, question: str, sql: str, ttl_seconds: int | None = None
    ) -> ApprovalRequest:
        if ttl_seconds is None:
            ttl_seconds = self._default_ttl_seconds
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be greater than 0")

        async with self._lock:
            now = _ensure_aware(self._clock())
            approval_id = secrets.token_urlsafe(24)
            while approval_id in self._items:
                approval_id = secrets.token_urlsafe(24)
            request = ApprovalRequest(
                approval_id=approval_id,
                question=question,
                sql=sql,
                created_at=now,
                expires_at=now + timedelta(seconds=ttl_seconds),
            )
            self._items[approval_id] = request
            return request

    async def get(self, approval_id: str) -> ApprovalRequest | None:
        async with self._lock:
            return self._get_locked(approval_id)

    async def approve(self, approval_id: str, resolved_by: str | None = None) -> ApprovalRequest:
        return await self._resolve(approval_id, ApprovalStatus.approved, resolved_by)

    async def deny(self, approval_id: str, resolved_by: str | None = None) -> ApprovalRequest:
        return await self._resolve(approval_id, ApprovalStatus.denied, resolved_by)

    def _get_locked(self, approval_id: str) -> ApprovalRequest | None:
        request = self._items.get(approval_id)
        if request is None:
            return None
        now = _ensure_aware(self._clock())
        if request.status is ApprovalStatus.pending and now >= request.expires_at:
            expired = replace(
                request,
                status=ApprovalStatus.expired,
                resolved_at=now,
            )
            self._items[approval_id] = expired
            return expired
        return request

    async def _resolve(
        self,
        approval_id: str,
        status: ApprovalStatus,
        resolved_by: str | None,
    ) -> ApprovalRequest:
        async with self._lock:
            request = self._items.get(approval_id)
            if request is None:
                raise ApprovalError("not_found")

            now = _ensure_aware(self._clock())
            if request.status is ApprovalStatus.pending and now >= request.expires_at:
                expired = replace(
                    request,
                    status=ApprovalStatus.expired,
                    resolved_at=now,
                )
                self._items[approval_id] = expired
                raise ApprovalError("expired")

            if request.status is not ApprovalStatus.pending:
                raise ApprovalError("already_terminal")

            resolved = replace(
                request,
                status=status,
                resolved_at=now,
                resolved_by=resolved_by,
            )
            self._items[approval_id] = resolved
            return resolved


def get_approval_store(request: Request) -> ApprovalStore:
    store = getattr(request.app.state, "approval_store", None)
    if store is None:
        raise HTTPException(status_code=503, detail="Approval store is unavailable")
    return store
