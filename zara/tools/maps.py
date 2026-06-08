"""
Maps tool for Zara.
- Place search / geocoding: Google Maps API or free Nominatim
- Directions hint (deep link to Google Maps)
No API key needed for Nominatim fallback.
"""
from __future__ import annotations
import os
import urllib.parse

import httpx

from zara.tools.base import BaseTool, AccessLevel, ToolResult, register_tool
from zara.tools.audit import log_action
from zara.tools.permissions import is_enabled

_MAPS_KEY = os.getenv("GOOGLE_MAPS_API_KEY", "")
_ENABLED_DEFAULT = os.getenv("MAPS_ENABLED", "true").lower() != "false"


# ── Geocoding / place search ──────────────────────────────────────────────────

def _geocode_nominatim(query: str) -> dict | None:
    """Free geocoding via OpenStreetMap Nominatim (no key)."""
    try:
        r = httpx.get(
            "https://nominatim.openstreetmap.org/search",
            params={"q": query, "format": "json", "limit": 1},
            headers={"User-Agent": "Zara-AI/1.0"},
            timeout=6,
        )
        r.raise_for_status()
        results = r.json()
        if results:
            return {
                "name":      results[0].get("display_name", query),
                "lat":       float(results[0].get("lat", 0)),
                "lon":       float(results[0].get("lon", 0)),
                "type":      results[0].get("type", ""),
            }
    except Exception:
        pass
    return None


def _geocode_google(query: str) -> dict | None:
    """Google Geocoding API (requires GOOGLE_MAPS_API_KEY)."""
    try:
        r = httpx.get(
            "https://maps.googleapis.com/maps/api/geocode/json",
            params={"address": query, "key": _MAPS_KEY},
            timeout=6,
        )
        r.raise_for_status()
        results = r.json().get("results", [])
        if results:
            loc = results[0]["geometry"]["location"]
            return {
                "name": results[0]["formatted_address"],
                "lat":  loc["lat"],
                "lon":  loc["lng"],
                "type": results[0].get("types", [""])[0],
            }
    except Exception:
        pass
    return None


def geocode(query: str) -> dict | None:
    if _MAPS_KEY:
        result = _geocode_google(query)
        if result:
            return result
    return _geocode_nominatim(query)


def maps_link(query: str) -> str:
    """Generate a Google Maps search deep link."""
    encoded = urllib.parse.quote_plus(query)
    return f"https://www.google.com/maps/search/{encoded}"


def directions_link(origin: str, destination: str) -> str:
    o = urllib.parse.quote_plus(origin)
    d = urllib.parse.quote_plus(destination)
    return f"https://www.google.com/maps/dir/{o}/{d}"


# ── Tool ──────────────────────────────────────────────────────────────────────

class MapsTool(BaseTool):
    name = "maps"
    description = "Look up places, get coordinates, generate Google Maps links"
    access_level = AccessLevel.READ
    setup_hint = "Works out of the box via OpenStreetMap. Add GOOGLE_MAPS_API_KEY for better results."

    def is_configured(self) -> bool:
        return True   # Nominatim requires no key

    def run(
        self,
        query: str = "",
        action: str = "search",   # search | directions
        origin: str = "",
        destination: str = "",
        **kwargs,
    ) -> ToolResult:
        if not is_enabled(self.name, default=_ENABLED_DEFAULT):
            return ToolResult(success=False, error="maps tool is disabled")

        if action == "directions":
            if not origin or not destination:
                return ToolResult(success=False, formatted="need both origin and destination for directions.")
            link = directions_link(origin, destination)
            log_action("maps", "directions", params={"from": origin, "to": destination})
            return ToolResult(
                success=True,
                formatted=f"directions from {origin} to {destination}:\n{link}",
                tool_name="maps",
            )

        # Default: place search / geocode
        if not query:
            return ToolResult(success=False, formatted="what place are you looking for?")

        try:
            place = geocode(query)
            if not place:
                link = maps_link(query)
                return ToolResult(
                    success=True,
                    formatted=f"couldn't find exact coords for '{query}', but here's a maps link:\n{link}",
                    tool_name="maps",
                )
            link = maps_link(place["name"])
            log_action("maps", "search", params={"query": query}, result=place["name"])
            return ToolResult(
                success=True,
                formatted=(
                    f"**{place['name']}**\n"
                    f"lat: {place['lat']:.4f}, lon: {place['lon']:.4f}\n"
                    f"{link}"
                ),
                tool_name="maps",
            )
        except Exception as e:
            log_action("maps", "search", error=str(e))
            return ToolResult(success=False, error=f"maps error: {e}")


register_tool(MapsTool())
