"""
Horizon Internet Module — Real internet access: search, fetch, weather, news.
"""

import re
import json
import requests
from bs4 import BeautifulSoup
from horizon.logger import log, log_action, log_error

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )
}
TIMEOUT = 8


# ── Web Search (DuckDuckGo — returns real results) ─────────────────────────

def web_search(query: str, max_results: int = 5) -> list[dict]:
    """
    Search the web using DuckDuckGo. Returns list of {title, url, snippet}.
    """
    try:
        from ddgs import DDGS
        results = []
        with DDGS() as ddgs:
            for r in ddgs.text(query, max_results=max_results):
                results.append({
                    "title":   r.get("title", ""),
                    "url":     r.get("href", ""),
                    "snippet": r.get("body", "")
                })
        log_action("web_search", f"'{query}' → {len(results)} results")
        return results
    except Exception as e:
        log_error("web_search", e)
        return []


def search_and_answer(query: str) -> str:
    """
    Search the web and return a concise answer extracted from top results.
    This is the main 'ask the internet' tool.
    """
    try:
        results = web_search(query, max_results=4)
        if not results:
            return f"No results found for: {query}"

        # Build a short context from snippets
        context_parts = []
        for r in results:
            snippet = r["snippet"].strip()
            if snippet:
                context_parts.append(f"• {r['title']}: {snippet[:300]}")

        if not context_parts:
            return f"Found results but couldn't extract text. Try: {results[0]['url']}"

        # Return the raw context — the agent's LLM will summarize it
        summary = "\n".join(context_parts[:3])
        log_action("search_and_answer", query)
        return f"Web results for '{query}':\n{summary}"

    except Exception as e:
        log_error("search_and_answer", e)
        return f"Search failed: {e}"


# ── Page Fetcher ────────────────────────────────────────────────────────────

def fetch_page(url: str, max_chars: int = 2000) -> str:
    """
    Fetch a webpage and return its cleaned text content.
    """
    try:
        if not url.startswith("http"):
            url = "https://" + url
        resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "lxml")

        # Remove noise
        for tag in soup(["script", "style", "nav", "footer", "header",
                          "aside", "form", "noscript", "iframe"]):
            tag.decompose()

        text = soup.get_text(separator=" ", strip=True)
        # Collapse whitespace
        text = re.sub(r'\s{2,}', ' ', text).strip()

        log_action("fetch_page", f"{url} ({len(text)} chars)")
        return text[:max_chars] + ("..." if len(text) > max_chars else "")

    except Exception as e:
        log_error("fetch_page", e)
        return f"Could not fetch page: {e}"


# ── Weather ─────────────────────────────────────────────────────────────────

def get_weather(location: str = "") -> str:
    """
    Get current weather for a location using wttr.in (no API key needed).
    """
    try:
        loc = location.strip().replace(" ", "+") or "auto"
        url = f"https://wttr.in/{loc}?format=3"
        resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
        result = resp.text.strip()
        log_action("get_weather", location or "auto-detect")
        return result if result else f"Could not get weather for {location}"
    except Exception as e:
        log_error("get_weather", e)
        return f"Weather unavailable: {e}"


def get_weather_detailed(location: str = "") -> str:
    """Get detailed weather forecast (today + 2 days)."""
    try:
        loc = location.strip().replace(" ", "+") or "auto"
        url = f"https://wttr.in/{loc}?format=j1"
        resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
        data = resp.json()

        current = data["current_condition"][0]
        area = data.get("nearest_area", [{}])[0]
        city = area.get("areaName", [{}])[0].get("value", location)
        country = area.get("country", [{}])[0].get("value", "")

        temp_c = current["temp_C"]
        feels = current["FeelsLikeC"]
        desc = current["weatherDesc"][0]["value"]
        humidity = current["humidity"]
        wind = current["windspeedKmph"]

        result = (
            f"{city}, {country}: {desc}, {temp_c}°C "
            f"(feels like {feels}°C), humidity {humidity}%, "
            f"wind {wind} km/h"
        )
        log_action("get_weather_detailed", location)
        return result
    except Exception as e:
        log_error("get_weather_detailed", e)
        # Fall back to simple format
        return get_weather(location)


# ── News ─────────────────────────────────────────────────────────────────────

def get_news(topic: str = "top news") -> str:
    """
    Get latest news headlines for a topic via DuckDuckGo News.
    """
    try:
        from ddgs import DDGS
        headlines = []
        with DDGS() as ddgs:
            for r in ddgs.news(topic, max_results=5):
                title = r.get("title", "")
                source = r.get("source", "")
                date = r.get("date", "")[:10]
                if title:
                    headlines.append(f"• [{date}] {title} ({source})")

        if not headlines:
            return f"No news found for: {topic}"

        result = f"Latest news — {topic}:\n" + "\n".join(headlines)
        log_action("get_news", topic)
        return result

    except Exception as e:
        log_error("get_news", e)
        return f"News fetch failed: {e}"


# ── Quick Facts ──────────────────────────────────────────────────────────────

def quick_answer(question: str) -> str:
    """
    Try to get an instant answer using DuckDuckGo's instant answer API.
    Falls back to search_and_answer if no instant result.
    """
    try:
        resp = requests.get(
            "https://api.duckduckgo.com/",
            params={"q": question, "format": "json", "no_html": "1", "skip_disambig": "1"},
            headers=HEADERS,
            timeout=TIMEOUT
        )
        data = resp.json()
        answer = (
            data.get("Answer") or
            data.get("Abstract") or
            (data.get("RelatedTopics") or [{}])[0].get("Text", "")
        )
        if answer and len(answer) > 20:
            log_action("quick_answer", question)
            return answer[:500]
    except Exception:
        pass

    # Fall back to full search
    return search_and_answer(question)
