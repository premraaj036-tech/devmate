"""Live weather from Open-Meteo (free for non-commercial use, no key)."""
import httpx
from langchain_core.tools import tool

SOURCE = [{"title": "Weather data by Open-Meteo.com", "url": "https://open-meteo.com/"}]


def get(url, **params):
    reply = httpx.get(url, params=params, timeout=15)
    reply.raise_for_status()
    return reply.json()


@tool(response_format="content_and_artifact")
def current_weather(city: str):
    """Current weather and today's high and low for a city. Give the city name only,
    for example 'Patna', not a state or country."""
    try:
        places = get("https://geocoding-api.open-meteo.com/v1/search",
                     name=city, count=1).get("results")
        if not places:
            return f"No city called {city!r} was found.", []
        place = places[0]
        data = get("https://api.open-meteo.com/v1/forecast",
                   latitude=place["latitude"], longitude=place["longitude"], timezone="auto",
                   forecast_days=1, daily="temperature_2m_max,temperature_2m_min",
                   current="temperature_2m,apparent_temperature,relative_humidity_2m,"
                           "precipitation,cloud_cover,wind_speed_10m")
        now, day = data["current"], data["daily"]
        text = (f"{place['name']}, {place.get('admin1', '')}, {place.get('country', '')}. "
                f"Estimate for {now['time']} local time: {now['temperature_2m']} C, "
                f"feels like {now['apparent_temperature']} C, humidity {now['relative_humidity_2m']}%, "
                f"cloud cover {now['cloud_cover']}%, rain {now['precipitation']} mm, "
                f"wind {now['wind_speed_10m']} km/h. Today: high {day['temperature_2m_max'][0]} C, "
                f"low {day['temperature_2m_min'][0]} C.")
    except Exception as error:
        return f"Weather service failed: {type(error).__name__}", []
    return text, SOURCE
