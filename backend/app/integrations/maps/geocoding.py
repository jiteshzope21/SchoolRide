import hashlib
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Optional
import httpx
from pydantic import BaseModel
from app.core.config import get_settings
from app.core.logging import logger
from app.database.mongodb import get_database


class GeocodeResult(BaseModel):
    lat: float
    lng: float
    display_name: str
    provider: str
    cached: bool = False


class GeocodingProvider(ABC):
    @abstractmethod
    async def geocode(self, address: str) -> Optional[GeocodeResult]:
        pass


class NominatimGeocodingProvider(GeocodingProvider):
    async def geocode(self, address: str) -> Optional[GeocodeResult]:
        settings = get_settings()
        url = f"{settings.NOMINATIM_BASE_URL.rstrip('/')}/search"
        headers = {"User-Agent": settings.NOMINATIM_USER_AGENT}
        params = {"q": address, "format": "json", "limit": 1}
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(url, params=params, headers=headers)
                resp.raise_for_status()
                data = resp.json()
                if not data:
                    return None
                item = data[0]
                return GeocodeResult(
                    lat=float(item["lat"]),
                    lng=float(item["lon"]),
                    display_name=item.get("display_name", address),
                    provider="nominatim",
                )
        except Exception as exc:
            logger.warning("Nominatim geocoding failed for '%s': %s", address, exc)
            return None


def get_geocoding_provider() -> GeocodingProvider:
    settings = get_settings()
    if settings.GEOCODING_PROVIDER.lower() == "nominatim":
        return NominatimGeocodingProvider()
    return NominatimGeocodingProvider()


async def geocode_address_cached(address: str) -> Optional[GeocodeResult]:
    normalized = " ".join(address.strip().lower().split())
    if not normalized:
        return None
    query_hash = hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    db = get_database()
    cached_doc = await db.geocode_cache.find_one({"query_hash": query_hash})
    if cached_doc:
        return GeocodeResult(
            lat=cached_doc["lat"],
            lng=cached_doc["lng"],
            display_name=cached_doc["display_name"],
            provider=cached_doc.get("provider", "cache"),
            cached=True,
        )

    provider = get_geocoding_provider()
    result = await provider.geocode(address)
    if result:
        await db.geocode_cache.update_one(
            {"query_hash": query_hash},
            {
                "$set": {
                    "query_hash": query_hash,
                    "address": address,
                    "lat": result.lat,
                    "lng": result.lng,
                    "display_name": result.display_name,
                    "provider": result.provider,
                    "updated_at": datetime.now(timezone.utc),
                }
            },
            upsert=True,
        )
    return result
