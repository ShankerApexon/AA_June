import ipaddress
import socket
from urllib.parse import urlparse

import requests

BLOCKED_IPV4_NETWORKS = [
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("0.0.0.0/8"),
]

BLOCKED_IPV6_NETWORKS = [
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
]

BLOCKED_HOSTNAMES = {"localhost", "localhost.localdomain"}

ALLOWED_SCHEMES = {"http", "https"}

REDIRECT_LIMIT = 5


def _is_ip_blocked(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
        if ip.version == 4:
            return any(ip in net for net in BLOCKED_IPV4_NETWORKS)
        return any(ip in net for net in BLOCKED_IPV6_NETWORKS)
    except ValueError:
        return True


def _resolve_host(host: str) -> list:
    try:
        results = socket.getaddrinfo(host, None)
        ips = []
        for family, _, _, _, sockaddr in results:
            if family == socket.AF_INET:
                ips.append(sockaddr[0])
            elif family == socket.AF_INET6:
                ips.append(sockaddr[0])
        return ips
    except (socket.gaierror, socket.herror):
        return []


def is_safe_url(url: str) -> bool:
    if not url or not isinstance(url, str) or not url.strip():
        return False
    try:
        parsed = urlparse(url.strip())
        scheme = parsed.scheme.lower()
        if scheme not in ALLOWED_SCHEMES:
            return False
        return True
    except Exception:
        return False


def safe_fetch(url: str, headers: dict, timeout: int = 15, max_redirects: int = REDIRECT_LIMIT):
    if not is_safe_url(url):
        return None
    try:
        response = requests.get(
            url,
            headers=headers,
            timeout=timeout,
            verify=True,
            allow_redirects=False,
        )
        redirect_count = 0
        while response.status_code in (301, 302, 307, 308) and redirect_count < max_redirects:
            location = response.headers.get("Location")
            if not location:
                break
            if location.startswith("/"):
                parsed = urlparse(url)
                base = f"{parsed.scheme}://{parsed.netloc}"
                location = base + location
            else:
                location = requests.utils.urljoin(url, location)
            if not is_safe_url(location):
                return None
            url = location
            response = requests.get(
                url,
                headers=headers,
                timeout=timeout,
                verify=True,
                allow_redirects=False,
            )
            redirect_count += 1
        return response
    except Exception:
        return None
