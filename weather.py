"""Live weather from Open-Meteo (free for non-commercial use, no key)."""
import httpx
from langchain_core.tools import tool

SOURCE = [{"title": "Weather data by Open-Meteo.com", "url": "https://open-meteo.com/"}]
# States are too big for one reading. Delhi, Chandigarh and Puducherry are also cities.
STATES = {s.strip() for s in """india, andhra pradesh, arunachal pradesh, assam, bihar,
chhattisgarh, goa, gujarat, haryana, himachal pradesh, jharkhand, karnataka, kerala,
madhya pradesh, maharashtra, manipur, meghalaya, mizoram, nagaland, odisha, punjab,
rajasthan, sikkim, tamil nadu, telangana, tripura, uttar pradesh, uttarakhand,
west bengal, jammu and kashmir, ladakh""".replace("\n", " ").split(",")}


def ask_for_city(name):
    return f"{name} is a state or country, not a city. Ask the user which city in it.", []


def get(url, **params):
    reply = httpx.get(url, params=params, timeout=15)
    reply.raise_for_status()
    return reply.json()


@tool(response_format="content_and_artifact")
def current_weather(city: str):
    """Current weather and today's high and low for a city. Give the city name only,
    for example 'Patna', not a state or country."""
    if " ".join(city.lower().split()) in STATES:
        return ask_for_city(city)
    try:
        places = get("https://geocoding-api.open-meteo.com/v1/search",
                     name=city, count=1).get("results")
        if not places:
            return f"No city called {city!r} was found.", []
        place = places[0]
        if place.get("feature_code") == "ADM1":  # a state or province elsewhere
            return ask_for_city(city)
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
