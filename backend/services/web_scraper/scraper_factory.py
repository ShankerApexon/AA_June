from typing import Dict, Optional

from logger import putlog

log = putlog("ScraperFactory")
try:
    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False
    log.warning("Playwright not available")
try:
    import requests

    BEAUTIFULSOUP_AVAILABLE = True
except ImportError:
    BEAUTIFULSOUP_AVAILABLE = False
    log.warning("BeautifulSoup/requests not available")


def detect_content_type(url: str) -> str:
    try:
        response = requests.head(url, timeout=5, allow_redirects=True)
        content_type = response.headers.get("content-type", "").lower()
        if "text/html" in content_type:
            return "html"
        elif "application/json" in content_type:
            return "json"
        else:
            return "unknown"
    except Exception as e:
        log.warning(f"Error detecting content type: {e}")
        return "html"


def should_use_playwright(url: str) -> bool:
    if not PLAYWRIGHT_AVAILABLE:
        return False
    try:
        response = requests.get(url, timeout=5)
        html = response.text.lower()
        indicators = [
            "react",
            "vue",
            "angular",
            "spa",
            "single-page",
            "javascript",
            "data-react",
            "ng-app",
            "v-if",
        ]
        for indicator in indicators:
            if indicator in html:
                return True
        return False
    except Exception:
        return True


def create_scraper(
    url: str,
    use_playwright: Optional[bool] = None,
    auth_credentials: Optional[Dict] = None,
):
    if use_playwright is None:
        use_playwright = should_use_playwright(url)
    if use_playwright and PLAYWRIGHT_AVAILABLE:
        from services.web_scraper.playwright_scraper import PlaywrightScraper

        return PlaywrightScraper(url, auth_credentials)
    elif BEAUTIFULSOUP_AVAILABLE:
        from services.web_scraper.beautifulsoup_scraper import BeautifulSoupScraper

        return BeautifulSoupScraper(url)
    else:
        raise ValueError(
            "No scraper available. Please install playwright or beautifulsoup4"
        )
