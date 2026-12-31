"""Clients for hourzad.net public API with safe fallback to bundled data."""
import asyncio
import time
from typing import Any

import httpx

import hourzad_data as data

API = f"{data.SITE}/api/v1"
TTL = 3600  # 1 hour

_cache: dict[str, Any] = {}
_cache_at: float = 0.0
_lock = asyncio.Lock()


async def refresh() -> None:
    """Refresh public catalogue from the live website (best effort)."""
    global _cache, _cache_at
    if _cache and time.time() - _cache_at < TTL:
        return
    async with _lock:
        if _cache and time.time() - _cache_at < TTL:
            return
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                services, faqs, process, guides = await asyncio.gather(
                    client.get(f"{API}/services/"),
                    client.get(f"{API}/faqs/"),
                    client.get(f"{API}/process/"),
                    client.get(f"{API}/guides/documents/"),
                )
                services.raise_for_status()
                faqs.raise_for_status()
                process.raise_for_status()
                guides.raise_for_status()
            _cache = {
                "services": services.json(),
                "faqs": [(x["question"], x["answer"]) for x in faqs.json()],
                "process": [(x["title"], x["body"]) for x in process.json()],
                "guides": [(x["title"], x["body"]) for x in guides.json()],
            }
            _cache_at = time.time()
        except Exception:
            # Offline or changed API: bundled snapshot keeps the bot working.
            _cache_at = time.time()


def services() -> list[dict]:
    return _cache.get("services") or data.SERVICES


def faqs() -> list[tuple[str, str]]:
    return _cache.get("faqs") or data.FAQS


def process() -> list[tuple[str, str]]:
    return _cache.get("process") or data.PROCESS


def guides() -> list[tuple[str, str]]:
    return _cache.get("guides") or data.GUIDES


def service_by_id(service_id: str) -> dict | None:
    return next((s for s in services() if s["id"] == service_id), None)


def local_estimate(service_id: str, members: int) -> dict | None:
    s = service_by_id(service_id)
    if not s:
        return None
    extra = max(0, members - s.get("included_members", 2)) * s.get("per_member_fee", 0)
    service_fee = s.get("base_fee", 0) + extra
    official_fee = s.get("official_fee", 0)
    return {
        "service": service_id,
        "service_fee": service_fee,
        "official_fee": official_fee,
        "total": service_fee + official_fee,
        "conditional_items": "نیازمند بررسی کارشناس",
    }


async def estimate(service_id: str, members: int) -> dict | None:
    """Call live estimate endpoint; fall back to local tariff calculation."""
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            res = await client.post(
                f"{API}/estimate/",
                json={"service": service_id, "members": members},
            )
            res.raise_for_status()
            return res.json()
    except Exception:
        return local_estimate(service_id, members)
