import os

import requests


class NewsIntelligence:
    def __init__(self):
        self.api_key = os.getenv("NEWS_API_KEY")

    def get_news_context(self, symbol: str, asset_type: str) -> dict:
        if not self.api_key:
            return self._default_neutral(symbol)

        try:
            query = symbol if asset_type != "forex" else f"{symbol[:3]} {symbol[3:6]}"
            url = f"https://newsapi.org/v2/everything?q={query}&sortBy=publishedAt&language=en&apiKey={self.api_key}"
            response = requests.get(url, timeout=10)
            response.raise_for_status()
            data = response.json()
            if data.get("status") == "ok" and data.get("totalResults", 0) > 0:
                titulares = [article["title"] for article in data.get("articles", [])[:3] if article.get("title")]
                return {
                    "symbol": symbol,
                    "macro_bias": "evaluar",
                    "event_risk_level": "medium",
                    "top_news": titulares or ["Sin noticias de alto impacto recientes"],
                    "block_new_entries": False,
                    "reason": "Noticias recientes obtenidas de internet",
                }
        except Exception:
            pass
        return self._default_neutral(symbol)

    def _default_neutral(self, symbol):
        return {
            "symbol": symbol,
            "macro_bias": "neutral",
            "event_risk_level": "low",
            "top_news": ["Sin noticias de alto impacto recientes"],
            "block_new_entries": False,
            "reason": "Vía libre técnica (sin noticias)",
        }
