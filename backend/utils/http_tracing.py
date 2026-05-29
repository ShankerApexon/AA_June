from logger import get_correlation_id, get_tab_session_id


def traced_headers(extra: dict = None) -> dict:
    headers = {
        "X-Correlation-ID": get_correlation_id(),
        "X-Session-ID": get_tab_session_id(),
    }
    if extra:
        headers.update(extra)
    return headers
