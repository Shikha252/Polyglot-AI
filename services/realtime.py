import datetime
import re
import xml.etree.ElementTree as ET
from urllib.parse import quote_plus

import requests
from bs4 import BeautifulSoup

REALTIME_PATTERN = re.compile(
    r"\b("
    r"today|latest|current|currently|news|weather|temperature|forecast|"
    r"price|rate|score|match|live|stock|crypto|bitcoin|now|time|date|"
    r"aaj|abhi|mausam|khabar|samay|tarikh|2025|2026|2027"
    r")\b",
    re.IGNORECASE,
)

WEATHER_TRIGGERS = ("weather", "temperature", "forecast", "mausam")
NEWS_TRIGGERS = ("news", "khabar", "latest", "headlines", "match", "score")
WEB_TRIGGERS = ("price", "rate", "stock", "crypto", "bitcoin", "current", "live", "today", "aaj")
CLOCK_ONLY_WORDS = ("time", "date", "day", "samay", "tarikh")


def get_current_time_string():
    now_local = datetime.datetime.now().astimezone()
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    return (
        f"{now_local.strftime('%A, %d %B %Y, %I:%M:%S %p %Z (UTC%z)')} | "
        f"UTC: {now_utc.strftime('%Y-%m-%d %H:%M:%S UTC')}"
    )


def fetch_weather_summary(user_message):
    """Fetch current weather from wttr.in if a city/location can be identified."""
    match = re.search(
        r"(?:weather|temperature|forecast|mausam)\s+(?:in|of|at|for|mein|ka)?\s*([a-zA-Z][a-zA-Z\s,.-]{1,40})",
        user_message,
        re.IGNORECASE,
    )
    if not match:
        match = re.search(
            r"\b([a-zA-Z][a-zA-Z\s.-]{1,30}?)\s+(?:weather|temperature|forecast|mausam)\b",
            user_message,
            re.IGNORECASE,
        )
    city = match.group(1).strip(" ?.,!") if match else ""
    city = re.sub(
        r"\b(?:right\s+now|today|tomorrow|now|currently|please|aaj|abhi)\b.*$",
        "",
        city,
        flags=re.IGNORECASE,
    ).strip(" ?.,!")
    if not city or city.lower() in {"the", "a", "my", "current", "today", "todays", "today's"}:
        return None
    try:
        url = (
            f"https://wttr.in/{quote_plus(city)}"
            "?format=%l:+%C,+%t+(feels+like+%f),+Humidity:+%h,+Wind:+%w"
        )
        resp = requests.get(url, headers={"User-Agent": "curl/8.0"}, timeout=4)
        if resp.status_code == 200 and resp.text.strip():
            return f"Live Weather: {resp.text.strip()}"
    except Exception:
        pass
    return None


def fetch_news_headlines(query):
    """Fetch top live headlines from Google News RSS."""
    try:
        url = (
            f"https://news.google.com/rss/search?q={quote_plus(query)}"
            "&hl=en-IN&gl=IN&ceid=IN:en"
        )
        resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=4)
        if resp.status_code != 200:
            return []
        root = ET.fromstring(resp.text)
        headlines = []
        for item in root.findall(".//item")[:5]:
            title = item.findtext("title")
            pub_date = item.findtext("pubDate")
            if title:
                headlines.append(f"- {title}" + (f" ({pub_date})" if pub_date else ""))
        return headlines
    except Exception:
        return []


def fetch_web_snippets(query):
    """Fetch live web search snippets via DuckDuckGo HTML."""
    try:
        resp = requests.post(
            "https://html.duckduckgo.com/html/",
            data={"q": query},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=4,
        )
        if resp.status_code != 200:
            return []
        soup = BeautifulSoup(resp.text, "html.parser")
        snippets = []
        for title_el, snip_el in zip(
            soup.select(".result__a"), soup.select(".result__snippet")
        ):
            title = title_el.get_text(" ", strip=True)
            snippet = snip_el.get_text(" ", strip=True)
            if title or snippet:
                snippets.append(f"- {title}: {snippet}")
            if len(snippets) >= 4:
                break
        return snippets
    except Exception:
        return []


def fetch_live_context(user_message):
    """Fetch live weather, news, or web snippets when the query asks for real-time data."""
    if not user_message or not REALTIME_PATTERN.search(user_message):
        return ""

    lower = user_message.lower()
    tokens = set(re.findall(r"\b\w+\b", lower))

    parts = []
    has_weather = any(w in tokens for w in WEATHER_TRIGGERS)
    has_news = any(w in tokens for w in NEWS_TRIGGERS)
    has_web = any(w in tokens for w in WEB_TRIGGERS)
    has_clock_only = bool(tokens & set(CLOCK_ONLY_WORDS)) and not (
        has_weather
        or has_news
        or any(
            w in tokens
            for w in ("price", "rate", "stock", "crypto", "bitcoin", "live", "latest")
        )
    )

    if has_clock_only:
        return f"Server Clock: {get_current_time_string()}"

    if has_weather:
        weather = fetch_weather_summary(user_message)
        if weather:
            parts.append(weather)

    if has_news:
        headlines = fetch_news_headlines(user_message)
        if headlines:
            parts.append("Live News Headlines:\n" + "\n".join(headlines))

    if not parts or has_web:
        snippets = fetch_web_snippets(user_message)
        if snippets:
            parts.append("Live Web Search Results:\n" + "\n".join(snippets))

    return "\n\n".join(parts)
