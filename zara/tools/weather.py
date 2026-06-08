"""
Weather tool — Open-Meteo (free, no API key required).
Returns current weather + today's forecast.
"""
from __future__ import annotations
import os
import re
from typing import Optional, Tuple

import httpx

from zara.tools.base import BaseTool, AccessLevel, ToolResult, register_tool
from zara.tools.audit import log_action
from zara.tools.permissions import is_enabled

# ── Location map ────────────────────────────────────────────────────────────
# (lat, lon, display_name)

_LOCATIONS: dict[str, Tuple[float, float, str]] = {
    "sf":              (37.7749, -122.4194, "San Francisco"),
    "san francisco":   (37.7749, -122.4194, "San Francisco"),
    "nyc":             (40.7128,  -74.0060, "New York"),
    "new york":        (40.7128,  -74.0060, "New York"),
    "new york city":   (40.7128,  -74.0060, "New York"),
    "dc":              (38.9072,  -77.0369, "Washington DC"),
    "washington dc":   (38.9072,  -77.0369, "Washington DC"),
    "washington d.c.": (38.9072,  -77.0369, "Washington DC"),
    "washington":      (38.9072,  -77.0369, "Washington DC"),
    "tashkent":        (41.2995,   69.2401, "Tashkent"),
    "bukhara":         (39.7747,   64.4286, "Bukhara"),
    "stanford":        (37.4275, -122.1697, "Stanford / Palo Alto"),
    "palo alto":       (37.4419, -122.1430, "Palo Alto"),
    "london":          (51.5074,   -0.1278, "London"),
    "dubai":           (25.2048,   55.2708, "Dubai"),
    "istanbul":        (41.0082,   28.9784, "Istanbul"),
    "berlin":          (52.5200,   13.4050, "Berlin"),
    "paris":           (48.8566,    2.3522, "Paris"),
    "tokyo":           (35.6762,  139.6503, "Tokyo"),
    "seoul":           (37.5665,  126.9780, "Seoul"),
    "singapore":       (1.3521,   103.8198, "Singapore"),
    "moscow":          (55.7558,   37.6176, "Moscow"),
    "beijing":         (39.9042,  116.4074, "Beijing"),
    "mumbai":          (19.0760,   72.8777, "Mumbai"),
    "sydney":          (-33.8688, 151.2093, "Sydney"),
    "toronto":         (43.6532,  -79.3832, "Toronto"),
    "chicago":         (41.8781,  -87.6298, "Chicago"),
    "los angeles":     (34.0522, -118.2437, "Los Angeles"),
    "la":              (34.0522, -118.2437, "Los Angeles"),
    "seattle":         (47.6062, -122.3321, "Seattle"),
    "boston":          (42.3601,  -71.0589, "Boston"),
    "miami":           (25.7617,  -80.1918, "Miami"),
    "austin":          (30.2672,  -97.7431, "Austin"),
}

# WMO weather code → description
_WMO: dict[int, str] = {
    0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast",
    45: "fog", 48: "icy fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain",
    71: "light snow", 73: "snow", 75: "heavy snow",
    77: "snow grains",
    80: "rain showers", 81: "showers", 82: "heavy showers",
    85: "snow showers", 86: "heavy snow showers",
    95: "thunderstorm", 96: "thunderstorm + hail", 99: "thunderstorm + heavy hail",
}

_ENABLED_DEFAULT = os.getenv("WEATHER_ENABLED", "true").lower() != "false"


def _geocode_free(location: str) -> Optional[Tuple[float, float, str]]:
    """Fallback: use Open-Meteo geocoding API."""
    try:
        url = "https://geocoding-api.open-meteo.com/v1/search"
        r = httpx.get(url, params={"name": location, "count": 1, "language": "en"}, timeout=5)
        r.raise_for_status()
        results = r.json().get("results", [])
        if results:
            h = results[0]
            return h["latitude"], h["longitude"], h.get("name", location.title())
    except Exception:
        pass
    return None


def _resolve_location(raw: str) -> Optional[Tuple[float, float, str]]:
    key = raw.lower().strip(" ?!")
    # Direct map lookup
    if key in _LOCATIONS:
        return _LOCATIONS[key]
    # Prefix match
    for k, v in _LOCATIONS.items():
        if key.startswith(k) or k.startswith(key):
            return v
    # Free geocoding
    return _geocode_free(raw)


_STOP_WORDS = r"(?:today|tomorrow|tonight|now|right now|currently|\?|$|\.|\!)"

def _extract_location(message: str) -> str:
    """Pull location from natural language."""
    msg = message.lower()
    patterns = [
        r"weather\s+(?:in|at|for|near)\s+([a-z][a-z\s,\.]+?)(?:\s+(?:today|tomorrow|tonight|now|right now)|\?|$|\.|!)",
        r"(?:in|at)\s+([a-z][a-z\s,\.]+?)\s+(?:weather|forecast|right now|today|tonight|tomorrow)",
        r"(?:how(?:'s| is)(?: the)? weather\s+(?:in|at|near)\s+)([a-z][a-z\s,\.]+?)(?:\?|$)",
        r"forecast\s+(?:for|in)\s+([a-z][a-z\s,\.]+?)(?:\?|$|\.|!)",
        r"(?:raining|snowing|sunny|cold|hot|warm)\s+(?:in|at)\s+([a-z][a-z\s,\.]+?)(?:\?|$|\.|!)",
    ]
    for pat in patterns:
        m = re.search(pat, msg)
        if m:
            raw = m.group(1).strip(" .,?!")
            # Strip trailing time words
            raw = re.sub(r"\s+(?:today|tomorrow|tonight|right now|now)$", "", raw).strip()
            if raw:
                return raw
    # Check if a known location appears standalone (longest match first)
    for loc in sorted(_LOCATIONS, key=len, reverse=True):
        if loc in msg:
            return loc
    return ""


def _fmt_temp(c: float, unit: str = "both") -> str:
    f = c * 9 / 5 + 32
    return f"{c:.0f}°C / {f:.0f}°F"


def fetch_weather(lat: float, lon: float) -> dict:
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": lat,
        "longitude": lon,
        "current_weather": True,
        "hourly": "temperature_2m,relativehumidity_2m,precipitation_probability,windspeed_10m,weathercode",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset",
        "timezone": "auto",
        "forecast_days": 1,
    }
    r = httpx.get(url, params=params, timeout=8)
    r.raise_for_status()
    return r.json()


def format_weather(data: dict, location_name: str) -> str:
    cw = data.get("current_weather", {})
    temp_c = cw.get("temperature", 0)
    wind = cw.get("windspeed", 0)
    code = int(cw.get("weathercode", 0))
    desc = _WMO.get(code, "unknown")

    daily = data.get("daily", {})
    high_c = daily.get("temperature_2m_max", [None])[0]
    low_c  = daily.get("temperature_2m_min", [None])[0]
    rain_p = daily.get("precipitation_probability_max", [0])[0]
    sunrise = (daily.get("sunrise", [""])[0] or "")[-5:]
    sunset  = (daily.get("sunset",  [""])[0] or "")[-5:]

    lines = [f"**{location_name}** — {desc}"]
    lines.append(f"now: {_fmt_temp(temp_c)}  |  wind: {wind:.0f} km/h")
    if high_c is not None and low_c is not None:
        lines.append(f"today: ↑{_fmt_temp(high_c)}  ↓{_fmt_temp(low_c)}")
    if rain_p:
        lines.append(f"rain chance: {rain_p:.0f}%")
    if sunrise and sunset:
        lines.append(f"sunrise: {sunrise}  sunset: {sunset}")
    return "\n".join(lines)


class WeatherTool(BaseTool):
    name = "weather"
    description = "Get current weather and today's forecast (Open-Meteo, no API key)"
    access_level = AccessLevel.READ
    setup_hint = "No setup needed — works out of the box."

    def is_configured(self) -> bool:
        return True

    def run(self, location: str = "", **kwargs) -> ToolResult:
        if not is_enabled(self.name, default=_ENABLED_DEFAULT):
            return ToolResult(success=False, error="weather tool is disabled")

        if not location:
            return ToolResult(
                success=False,
                formatted="where do you want the weather for? e.g. 'weather in sf'",
            )

        coords = _resolve_location(location)
        if not coords:
            return ToolResult(
                success=False,
                formatted=f"couldn't find '{location}'. try a city name like 'sf', 'tashkent', 'london'.",
            )

        lat, lon, display = coords
        try:
            data = fetch_weather(lat, lon)
            formatted = format_weather(data, display)
            log_action("weather", "current", params={"location": display}, result=formatted[:100])
            return ToolResult(success=True, formatted=formatted, tool_name="weather")
        except Exception as e:
            log_action("weather", "current", params={"location": display}, error=str(e))
            return ToolResult(success=False, error=f"weather api error: {e}")


register_tool(WeatherTool())
