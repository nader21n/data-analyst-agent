from __future__ import annotations

import secrets
import time
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from app.approvals import (
    ApprovalError,
    ApprovalRequest,
    ApprovalStatus,
    sha256_hex,
)
from redis.asyncio import Redis
from redis.exceptions import WatchError

_KEY_PREFIX = "approval:"


def _text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        return value.decode("utf-8")
    return str(value)


def _field(data: Mapping[str, Any], key: str) -> str | None:
    return _text(data.get(key))


def _datetime_from_epoch(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromtimestamp(float(value), tz=UTC)


def _request_from_hash(
    approval_id: str,
    data: Mapping[str, Any],
) -> ApprovalRequest:
    status = ApprovalStatus(_field(data, "status") or "pending")
    created_at = _datetime_from_epoch(_field(data, "created_at"))
    expires_at = _datetime_from_epoch(_field(data, "expires_at"))
    resolved_at = _datetime_from_epoch(_field(data, "resolved_at"))
    if created_at is None or expires_at is None:
        raise ApprovalError("invalid_approval_record")
    return ApprovalRequest(
        approval_id=approval_id,
        sql=_field(data, "sql") or "",
        sql_hash=_field(data, "sql_hash") or "",
        requesting_principal_hash=_field(data, "requesting_principal_hash") or "",
        question_hash=_field(data, "question_hash") or "",
        status=status,
        created_at=created_at,
        expires_at=expires_at,
        resolved_at=resolved_at,
        resolved_by=_field(data, "resolved_by"),
    )


class RedisApprovalStore:
    """Redis-backed approval store for multi-instance deployments."""

    def __init__(
        self,
        redis: Redis,
        *,
        default_ttl_seconds: int = 300,
    ) -> None:
        if default_ttl_seconds <= 0:
            raise ValueError("default_ttl_seconds must be greater than 0")
        self._redis = redis
        self._default_ttl_seconds = default_ttl_seconds

    def _key(self, approval_id: str) -> str:
        return f"{_KEY_PREFIX}{approval_id}"

    async def create(
        self,
        sql: str,
        requesting_principal_hash: str,
        question_hash: str,
        ttl_seconds: int | None = None,
    ) -> ApprovalRequest:
        if ttl_seconds is None:
            ttl_seconds = self._default_ttl_seconds
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be greater than 0")

        now = time.time()
        expires_at = now + ttl_seconds
        approval_id = secrets.token_urlsafe(24)
        key = self._key(approval_id)
        sql_hash = sha256_hex(sql)
        await self._redis.hset(
            key,
            mapping={
                "sql": sql,
                "sql_hash": sql_hash,
                "requesting_principal_hash": requesting_principal_hash,
                "question_hash": question_hash,
                "status": ApprovalStatus.pending.value,
                "created_at": str(now),
                "expires_at": str(expires_at),
                "resolved_at": "",
                "resolved_by": "",
            },
        )
        await self._redis.pexpire(key, int(ttl_seconds * 1000))
        return ApprovalRequest(
            approval_id=approval_id,
            sql=sql,
            sql_hash=sql_hash,
            requesting_principal_hash=requesting_principal_hash,
            question_hash=question_hash,
            created_at=datetime.fromtimestamp(now, tz=UTC),
            expires_at=datetime.fromtimestamp(expires_at, tz=UTC),
        )

    async def pending_count(self, requesting_principal_hash: str | None = None) -> int:
        count = 0
        async for key in self._redis.scan_iter(match=f"{_KEY_PREFIX}*"):
            data = await self._redis.hgetall(key)
            if data.get("status") != ApprovalStatus.pending.value:
                continue
            if (
                requesting_principal_hash is not None
                and data.get("requesting_principal_hash") != requesting_principal_hash
            ):
                continue
            count += 1
        return count

    async def cancel(self, approval_id: str) -> bool:
        key = self._key(approval_id)
        data = await self._redis.hgetall(key)
        if data.get("status") != ApprovalStatus.pending.value:
            return False
        await self._redis.delete(key)
        return True

    async def cleanup_expired(self) -> int:
        now = time.time()
        count = 0
        async for key in self._redis.scan_iter(match=f"{_KEY_PREFIX}*"):
            data = await self._redis.hgetall(key)
            if data.get("status") != ApprovalStatus.pending.value:
                continue
            try:
                expires_at = float(data.get("expires_at", "0"))
            except ValueError:
                continue
            if now >= expires_at:
                await self._redis.delete(key)
                count += 1
        return count

    async def get(self, approval_id: str) -> ApprovalRequest | None:
        return await self._load_expiring(approval_id)

    async def approve(
        self,
        approval_id: str,
        resolved_by: str | None = None,
    ) -> ApprovalRequest:
        return await self._resolve(
            approval_id,
            ApprovalStatus.approved,
            resolved_by,
        )

    async def deny(
        self,
        approval_id: str,
        resolved_by: str | None = None,
    ) -> ApprovalRequest:
        return await self._resolve(
            approval_id,
            ApprovalStatus.denied,
            resolved_by,
        )

    async def _load_expiring(self, approval_id: str) -> ApprovalRequest | None:
        key = self._key(approval_id)
        while True:
            try:
                async with self._redis.pipeline(transaction=False) as pipe:
                    await pipe.watch(key)
                    data = await pipe.hgetall(key)
                    if not data:
                        await pipe.unwatch()
                        return None
                    request = _request_from_hash(approval_id, data)
                    now = time.time()
                    if (
                        request.status is ApprovalStatus.pending
                        and now >= request.expires_at.timestamp()
                    ):
                        pipe.multi()
                        await pipe.hset(
                            key,
                            mapping={
                                "status": ApprovalStatus.expired.value,
                                "resolved_at": str(now),
                            },
                        )
                        await pipe.execute()
                        return replace(
                            request,
                            status=ApprovalStatus.expired,
                            resolved_at=datetime.fromtimestamp(now, tz=UTC),
                        )
                    await pipe.unwatch()
                    return request
            except WatchError:
                continue

    async def _resolve(
        self,
        approval_id: str,
        status: ApprovalStatus,
        resolved_by: str | None,
    ) -> ApprovalRequest:
        key = self._key(approval_id)
        while True:
            try:
                async with self._redis.pipeline(transaction=False) as pipe:
                    await pipe.watch(key)
                    data = await pipe.hgetall(key)
                    if not data:
                        await pipe.unwatch()
                        raise ApprovalError("not_found")

                    request = _request_from_hash(approval_id, data)
                    now = time.time()

                    if (
                        request.status is ApprovalStatus.pending
                        and now >= request.expires_at.timestamp()
                    ):
                        pipe.multi()
                        await pipe.hset(
                            key,
                            mapping={
                                "status": ApprovalStatus.expired.value,
                                "resolved_at": str(now),
                            },
                        )
                        await pipe.execute()
                        raise ApprovalError("expired")

                    if request.status is ApprovalStatus.expired:
                        raise ApprovalError("expired")

                    if request.status is not ApprovalStatus.pending:
                        await pipe.unwatch()
                        raise ApprovalError("already_terminal")

                    pipe.multi()
                    await pipe.hset(
                        key,
                        mapping={
                            "status": status.value,
                            "resolved_at": str(now),
                            "resolved_by": resolved_by or "",
                        },
                    )
                    await pipe.execute()
                    return replace(
                        request,
                        status=status,
                        resolved_at=datetime.fromtimestamp(now, tz=UTC),
                        resolved_by=resolved_by,
                    )
            except WatchError:
                continue
