import json
import sys
from pathlib import Path

from config.config_file import (
    APP_HOST,
    APP_PORT,
    BACKEND_PORT,
    BACKEND_URL,
    FRONTEND_PORT,
    FRONTEND_URL,
)

sys.path.insert(0, str(Path(__file__).parent))


def extract_host_port(url):
    if url.startswith("http://"):
        url = url[7:]
    elif url.startswith("https://"):
        url = url[8:]
    if ":" in url:
        (host, port) = url.split(":", 1)
        return (host, int(port))
    return (url, None)


(backend_host, backend_port_from_url) = extract_host_port(BACKEND_URL)
(frontend_host, frontend_port_from_url) = extract_host_port(FRONTEND_URL)
config = {
    "BACKEND_URL": BACKEND_URL,
    "FRONTEND_URL": FRONTEND_URL,
    "BACKEND_PORT": BACKEND_PORT or backend_port_from_url or APP_PORT,
    "FRONTEND_PORT": FRONTEND_PORT or frontend_port_from_url or 3000,
    "BACKEND_HOST": backend_host or "localhost",
    "FRONTEND_HOST": frontend_host or "localhost",
    "APP_HOST": APP_HOST,
    "APP_PORT": APP_PORT,
}
output_file = Path(__file__).parent / "react_frontend" / "src" / "app_config.json"
with open(output_file, "w") as f:
    json.dump(config, f, indent=2)
print(f"Generated frontend config at: {output_file}")
print(json.dumps(config, indent=2))
