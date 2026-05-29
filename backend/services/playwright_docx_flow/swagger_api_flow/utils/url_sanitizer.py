"""
Utilities for sanitizing and normalizing URLs in the test pipeline.
"""

import logging

log = logging.getLogger("UrlSanitizer")


def sanitize_base_url(base_url: str) -> str:
    """
    Clean up malformed base URLs that might have duplicates.
    
    Examples:
    - "https://restful-booker.herokuapp.comhttps://restful-booker.herokuapp.com" 
      → "https://restful-booker.herokuapp.com"
    - "https://petstore.swagger.iohttps://petstore.swagger.io" 
      → "https://petstore.swagger.io"
    
    Returns: Cleaned base URL
    """
    if not base_url:
        return base_url
    
    original = base_url
    
    # Detect doubled URLs (https://...https://...)
    if "https://" in base_url and base_url.count("https://") > 1:
        log.warning(f" DETECTED DOUBLED HTTPS URL: {base_url}")
        # Extract first occurrence
        parts = base_url.split("https://")
        # parts[0] is empty, parts[1] is first domain, parts[2] is second domain onwards
        if len(parts) >= 3:
            first_domain = parts[1]
            base_url = f"https://{first_domain}"
            log.info(f"  FIXED: {original}")
            log.info(f"  TO:    {base_url}")
    
    # Same for http://
    elif "http://" in base_url and base_url.count("http://") > 1:
        log.warning(f" DETECTED DOUBLED HTTP URL: {base_url}")
        parts = base_url.split("http://")
        if len(parts) >= 3:
            first_domain = parts[1]
            base_url = f"http://{first_domain}"
            log.info(f"  FIXED: {original}")
            log.info(f"  TO:    {base_url}")
    
    # Remove trailing slashes for consistency
    base_url = base_url.rstrip('/')
    
    return base_url
