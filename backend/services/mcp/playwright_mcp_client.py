import asyncio
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from logger import putlog

log = putlog("PlaywrightMCPClient")


def _find_npx_path() -> Optional[str]:
    npx_path = shutil.which("npx")
    if npx_path:
        return npx_path
    if sys.platform == "win32":
        npx_path = shutil.which("npx.cmd")
        if npx_path:
            return npx_path

    backend_dir = Path(__file__).resolve().parent.parent
    node_base = backend_dir / "bin" / "node_install"
    if node_base.exists():
        for child in node_base.iterdir():
            candidate = child / "bin" / "npx"
            if candidate.exists():
                return str(candidate)
    return None


def _write_linux_mcp_config() -> Optional[str]:
    try:
        cfg = {
            "browser": {
                "browserName": "chromium",
                "launchOptions": {
                    "headless": True,
                    "args": [
                        "--no-sandbox",
                        "--disable-setuid-sandbox",
                        "--disable-dev-shm-usage",
                        "--disable-gpu",
                        "--disable-blink-features=AutomationControlled",
                    ],
                },
                "contextOptions": {"ignoreHTTPSErrors": True},
            },
            "timeouts": {"navigation": 60000, "action": 15000, "expect": 15000},
        }
        fd, path = tempfile.mkstemp(prefix="pw_mcp_", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        return path
    except Exception as e:
        log.warning(f"Could not write MCP config file: {e}")
        return None


def _playwright_mcp_argv(npx_path: str) -> List[str]:
    argv: List[str] = [npx_path, "@playwright/mcp@latest"]
    if platform.system() == "Linux":
        argv.extend(["--headless", "--no-sandbox", "--ignore-https-errors"])
        cfg_path = _write_linux_mcp_config()
        if cfg_path:
            argv.extend(["--config", cfg_path])
    return argv


def _node_env() -> Dict[str, str]:
    env = os.environ.copy()
    backend_dir = Path(__file__).resolve().parent.parent
    node_base = backend_dir / "bin" / "node_install"
    if node_base.exists():
        for child in node_base.iterdir():
            bin_path = child / "bin"
            if bin_path.is_dir() and (bin_path / "node").exists():
                current = env.get("PATH", "")
                bp = str(bin_path)
                if bp not in current:
                    env["PATH"] = f"{bp}:{current}"
                break
    if platform.system() == "Linux":
        env["PLAYWRIGHT_MCP_HEADLESS"] = "1"
        env["PLAYWRIGHT_MCP_NO_SANDBOX"] = "1"
        env.setdefault("PLAYWRIGHT_MCP_IGNORE_HTTPS_ERRORS", "1")
        env.setdefault("TMPDIR", "/tmp")
        env.setdefault("PLAYWRIGHT_BROWSERS_PATH", "/tmp/pw-browsers")
        launch_opts = {
            "headless": True,
            "args": [
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",
                "--disable-blink-features=AutomationControlled",
            ],
        }
        env.setdefault("PLAYWRIGHT_LAUNCH_OPTIONS", json.dumps(launch_opts))
    return env


class WindowsAsyncProcess:

    def __init__(self, process: subprocess.Popen):
        self._process = process
        self.stdin = process.stdin
        self.stdout = process.stdout
        self.stderr = process.stderr
        self.returncode = process.returncode

    def terminate(self):
        self._process.terminate()

    def kill(self):
        self._process.kill()

    async def wait(self):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._process.wait)


class PlaywrightMCPClient:

    def __init__(self):
        self.process: Optional[
            Union[asyncio.subprocess.Process, WindowsAsyncProcess]
        ] = None
        self.request_id = 0
        self._initialized = False
        self._lock = asyncio.Lock()
        self._is_windows = sys.platform == "win32"

    async def start(self) -> bool:
        if self.process is not None:
            log.warning("MCP server already running")
            return True
        try:
            npx_path = _find_npx_path()
            if not npx_path:
                log.error("npx not found in PATH")
                return False
            mcp_argv = _playwright_mcp_argv(npx_path)
            log.info(f"Starting Playwright MCP server using: {' '.join(mcp_argv)}")
            env = _node_env()
            if self._is_windows:
                proc = subprocess.Popen(
                    mcp_argv,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    creationflags=(
                        subprocess.CREATE_NO_WINDOW
                        if hasattr(subprocess, "CREATE_NO_WINDOW")
                        else 0
                    ),
                    env=env,
                )
                self.process = WindowsAsyncProcess(proc)
            else:
                self.process = await asyncio.create_subprocess_exec(
                    *mcp_argv,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    env=env,
                )
            await self._initialize()
            log.info("Playwright MCP server started successfully")
            return True
        except Exception as e:
            stderr_tail = ""
            try:
                if self.process is not None and not self._is_windows:
                    try:
                        stderr_bytes = await asyncio.wait_for(
                            self.process.stderr.read(4096), timeout=1.0
                        )
                        if stderr_bytes:
                            stderr_tail = stderr_bytes.decode("utf-8", errors="replace").strip()
                    except Exception:
                        pass
            except Exception:
                pass
            if stderr_tail:
                log.error(
                    f"Failed to start Playwright MCP server: {e} | stderr: {stderr_tail[:800]}"
                )
            else:
                log.error(f"Failed to start Playwright MCP server: {e}")
            try:
                if self.process is not None:
                    self.process.kill()
            except Exception:
                pass
            self.process = None
            return False

    async def stop(self):
        if self.process is not None:
            try:
                self.process.terminate()
                await asyncio.wait_for(self.process.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                self.process.kill()
            except Exception as e:
                log.warning(f"Error stopping MCP server: {e}")
            finally:
                self.process = None
                self._initialized = False
                log.info("Playwright MCP server stopped")

    async def _initialize(self):
        init_request = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "AssureAlpha", "version": "1.0.0"},
            },
        }
        response = await self._send_request(init_request)
        if response and "result" in response:
            self._initialized = True
            log.info(
                f"MCP initialized: {response.get('result', {}).get('serverInfo', {})}"
            )
        else:
            raise RuntimeError(f"MCP initialization failed: {response}")

    def _next_id(self) -> int:
        self.request_id += 1
        return self.request_id

    async def _send_request(self, request: Dict) -> Optional[Dict]:
        if self.process is None or self.process.stdin is None:
            log.error("MCP server not running")
            return None
        async with self._lock:
            try:
                request_json = json.dumps(request) + "\n"
                if self._is_windows:
                    loop = asyncio.get_running_loop()
                    await loop.run_in_executor(
                        None,
                        lambda: (
                            self.process.stdin.write(request_json.encode()),
                            self.process.stdin.flush(),
                        ),
                    )
                else:
                    self.process.stdin.write(request_json.encode())
                    await self.process.stdin.drain()
                if self.process.stdout is None:
                    return None
                if self._is_windows:
                    loop = asyncio.get_running_loop()
                    response_line = await asyncio.wait_for(
                        loop.run_in_executor(None, self.process.stdout.readline),
                        timeout=60.0,
                    )
                else:
                    response_line = await asyncio.wait_for(
                        self.process.stdout.readline(), timeout=60.0
                    )
                if not response_line:
                    return None
                return json.loads(
                    response_line.decode()
                    if isinstance(response_line, bytes)
                    else response_line
                )
            except asyncio.TimeoutError:
                log.error("MCP request timed out")
                return None
            except Exception as e:
                log.error(f"MCP request failed: {e}")
                return None

    async def call_tool(
        self, name: str, arguments: Dict[str, Any] = None
    ) -> Optional[Dict]:
        if not self._initialized:
            log.error("MCP not initialized")
            return None
        request = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments or {}},
        }
        response = await self._send_request(request)
        if response and "result" in response:
            return response["result"]
        elif response and "error" in response:
            log.error(f"MCP tool error: {response['error']}")
            return None
        return None

    async def navigate(self, url: str) -> bool:
        result = await self.call_tool("browser_navigate", {"url": url})
        if result is not None:
            try:
                settle_ms = 3000 if platform.system() == "Linux" else 800
                await self.call_tool("browser_evaluate", {
                    "expression": f"""
                    () => new Promise(resolve => {{
                        const settle = {settle_ms};
                        if (document.readyState === 'complete') {{
                            setTimeout(resolve, settle);
                        }} else {{
                            window.addEventListener('load', () => setTimeout(resolve, settle));
                            // fallback if load never fires
                            setTimeout(resolve, settle + 5000);
                        }}
                    }})
                    """
                })
            except Exception:
                pass
        return result is not None

    async def click(self, element: str, ref: Optional[str] = None) -> bool:
        args = {"element": element}
        if ref:
            args["ref"] = ref
        result = await self.call_tool("browser_click", args)
        return result is not None

    async def fill(self, element: str, value: str, ref: Optional[str] = None) -> bool:
        args = {"element": element, "value": value}
        if ref:
            args["ref"] = ref
        result = await self.call_tool("browser_type", args)
        return result is not None

    async def console_messages(self) -> Optional[Dict]:
        return await self.call_tool("browser_console_messages")

    async def drag(self, source: str, target: str, ref: Optional[str] = None) -> Optional[Dict]:
        args: Dict[str, Any] = {"source": source, "target": target}
        if ref:
            args["ref"] = ref
        return await self.call_tool("browser_drag", args)

    async def evaluate(self, expression: str) -> Optional[Dict]:
        return await self.call_tool("browser_evaluate", {"expression": expression})

    async def file_upload(self, element: str, file_path: str, ref: Optional[str] = None) -> Optional[Dict]:
        args: Dict[str, Any] = {"element": element, "filePath": file_path}
        if ref:
            args["ref"] = ref
        return await self.call_tool("browser_file_upload", args)

    async def fill_form(self, form_data: Dict[str, Any]) -> Optional[Dict]:
        return await self.call_tool("browser_fill_form", form_data)

    async def generate_locator(self, description: str) -> Optional[Dict]:
        return await self.call_tool("browser_generate_locator", {"description": description})

    async def handle_dialog(self, accept: bool = True, prompt_text: Optional[str] = None) -> Optional[Dict]:
        args: Dict[str, Any] = {"accept": accept}
        if prompt_text is not None:
            args["promptText"] = prompt_text
        return await self.call_tool("browser_handle_dialog", args)

    async def hover(self, element: str, ref: Optional[str] = None) -> Optional[Dict]:
        args: Dict[str, Any] = {"element": element}
        if ref:
            args["ref"] = ref
        return await self.call_tool("browser_hover", args)

    async def install(self) -> Optional[Dict]:
        return await self.call_tool("browser_install")

    async def mouse_click_xy(self, x: int, y: int, button: str = "left", click_count: int = 1) -> Optional[Dict]:
        return await self.call_tool(
            "browser_mouse_click_xy",
            {"x": x, "y": y, "button": button, "clickCount": click_count},
        )

    async def mouse_drag_xy(self, from_x: int, from_y: int, to_x: int, to_y: int) -> Optional[Dict]:
        return await self.call_tool(
            "browser_mouse_drag_xy",
            {"fromX": from_x, "fromY": from_y, "toX": to_x, "toY": to_y},
        )

    async def mouse_move_xy(self, x: int, y: int) -> Optional[Dict]:
        return await self.call_tool("browser_mouse_move_xy", {"x": x, "y": y})

    async def navigate_back(self) -> Optional[Dict]:
        return await self.call_tool("browser_navigate_back")

    async def network_requests(self) -> Optional[Dict]:
        return await self.call_tool("browser_network_requests")

    async def open(self) -> Optional[Dict]:
        return await self.call_tool("browser_open")

    async def pdf_save(self, path: str) -> Optional[Dict]:
        return await self.call_tool("browser_pdf_save", {"path": path})

    async def press_key(self, key: str) -> Optional[Dict]:
        return await self.call_tool("browser_press_key", {"key": key})

    async def press_sequentially(self, text: str, delay_ms: Optional[int] = None) -> Optional[Dict]:
        args: Dict[str, Any] = {"text": text}
        if delay_ms is not None:
            args["delayMs"] = delay_ms
        return await self.call_tool("browser_press_sequentially", args)

    async def run_code(self, code: str) -> Optional[Dict]:
        return await self.call_tool("browser_run_code", {"code": code})

    async def select_option(self, element: str, value: str, ref: Optional[str] = None) -> Optional[Dict]:
        args: Dict[str, Any] = {"element": element, "value": value}
        if ref:
            args["ref"] = ref
        return await self.call_tool("browser_select_option", args)

    async def get_snapshot(self) -> Optional[str]:
        result = await self.call_tool("browser_snapshot")
        if result and "content" in result:
            content = result["content"]
            if isinstance(content, list) and len(content) > 0:
                return content[0].get("text", "")
        return None

    async def take_screenshot(self) -> Optional[bytes]:
        result = await self.call_tool("browser_take_screenshot")
        if result and "content" in result:
            content = result["content"]
            if isinstance(content, list) and len(content) > 0:
                import base64

                data = content[0].get("data", "")
                if data:
                    return base64.b64decode(data)
        return None

    async def start_tracing(self) -> Optional[Dict]:
        return await self.call_tool("browser_start_tracing")

    async def stop_tracing(self, path: Optional[str] = None) -> Optional[Dict]:
        args: Dict[str, Any] = {}
        if path is not None:
            args["path"] = path
        return await self.call_tool("browser_stop_tracing", args)

    async def tabs(self) -> Optional[Dict]:
        return await self.call_tool("browser_tabs")

    async def type_text(self, element: str, text: str, ref: Optional[str] = None) -> Optional[Dict]:
        args: Dict[str, Any] = {"element": element, "text": text}
        if ref:
            args["ref"] = ref
        return await self.call_tool("browser_type", args)

    async def verify_element_visible(self, element: str, ref: Optional[str] = None) -> Optional[Dict]:
        args: Dict[str, Any] = {"element": element}
        if ref:
            args["ref"] = ref
        return await self.call_tool("browser_verify_element_visible", args)

    async def verify_list_visible(self, elements: List[str], ref: Optional[str] = None) -> Optional[Dict]:
        args: Dict[str, Any] = {"elements": elements}
        if ref:
            args["ref"] = ref
        return await self.call_tool("browser_verify_list_visible", args)

    async def verify_text_visible(self, text: str) -> Optional[Dict]:
        return await self.call_tool("browser_verify_text_visible", {"text": text})

    async def verify_value(self, element: str, value: str, ref: Optional[str] = None) -> Optional[Dict]:
        args: Dict[str, Any] = {"element": element, "value": value}
        if ref:
            args["ref"] = ref
        return await self.call_tool("browser_verify_value", args)

    async def wait_for(self, timeout_ms: Optional[int] = None) -> Optional[Dict]:
        args: Dict[str, Any] = {}
        if timeout_ms is not None:
            args["timeoutMs"] = timeout_ms
        return await self.call_tool("browser_wait_for", args)

    async def detect_popup_or_overlay(self, timeout_ms: int = 10000) -> Optional[Dict]:
        """
        Dynamically detect any popup, modal, flyout, drawer, or side panel that appeared.

        This method does NOT use hardcoded selectors. Instead, it analyzes the DOM to find:
        1. Elements with high z-index that overlay other content
        2. Fixed/absolute positioned elements that appeared recently
        3. Elements with ARIA roles indicating dialogs/modals
        4. Side panels/drawers that slide in from edges (like cart drawers)

        Args:
            timeout_ms: Maximum time to wait for popup detection

        Returns:
            Dict with detected popup info including its selector path
        """
        js_code = f"""
        async () => {{
            const timeout = {timeout_ms};
            const startTime = Date.now();
            
            function isOverlayElement(el) {{
                if (!el || el === document.body || el === document.documentElement) return false;
                
                const style = window.getComputedStyle(el);
                const rect = el.getBoundingClientRect();
                
                // Skip hidden elements
                if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
                if (rect.width < 50 || rect.height < 50) return false;
                
                const position = style.position;
                const zIndex = parseInt(style.zIndex) || 0;
                
                // Fixed positioning (common for overlays)
                const isFixed = position === 'fixed';
                
                // Absolute with high z-index
                const isAbsoluteHighZ = position === 'absolute' && zIndex > 50;
                
                // High z-index regardless of position
                const hasHighZIndex = zIndex > 100;
                
                // ARIA indicators
                const role = el.getAttribute('role');
                const ariaModal = el.getAttribute('aria-modal');
                const isAriaDialog = role === 'dialog' || role === 'alertdialog' || ariaModal === 'true';
                
                // RIGHT-SIDE PANEL DETECTION (cart drawers typically slide from right)
                // Panel is at right edge if its right boundary is near viewport right
                const isRightSidePanel = rect.right >= window.innerWidth - 10 && 
                                         rect.left > window.innerWidth * 0.5 &&
                                         rect.height > 100;
                
                // LEFT-SIDE PANEL DETECTION
                const isLeftSidePanel = rect.left <= 10 && 
                                        rect.right < window.innerWidth * 0.5 &&
                                        rect.height > 100;
                
                const isSidePanel = isRightSidePanel || isLeftSidePanel;
                
                // Check if element overlays the viewport (covers part of the screen)
                const coversSignificantArea = (rect.width * rect.height) > (window.innerWidth * window.innerHeight * 0.05);
                
                // Content analysis - look for cart-related text
                const text = el.textContent?.toLowerCase() || '';
                const hasOverlayContent = text.includes('cart') || text.includes('basket') || 
                                         text.includes('shopping') || text.includes('checkout') || 
                                         text.includes('subtotal') || text.includes('total') ||
                                         text.includes('item') || text.includes('view cart') ||
                                         text.includes('close') || text.includes('×');
                
                // Determine if it's an overlay
                const isOverlay = isFixed || isAbsoluteHighZ || hasHighZIndex || isAriaDialog || isSidePanel;
                
                // Accept if it's an overlay AND (has relevant content OR is large enough OR is a detected side panel)
                return isOverlay && (hasOverlayContent || coversSignificantArea || isSidePanel || isAriaDialog);
            }}
            
            function getUniqueSelector(el) {{
                // Priority 1: ID
                if (el.id) return '#' + el.id;
                
                // Priority 2: data-testid
                const dataTestId = el.getAttribute('data-testid');
                if (dataTestId) return '[data-testid="' + dataTestId + '"]';
                
                // Priority 3: ARIA role
                const role = el.getAttribute('role');
                if (role === 'dialog' || role === 'alertdialog' || role === 'complementary') {{
                    return '[role="' + role + '"]';
                }}
                
                // Priority 4: Meaningful classes
                const classes = Array.from(el.classList)
                    .filter(c => !c.match(/^(ng-|_|js-|is-|has-|active|open|show|visible)/) && c.length > 2)
                    .slice(0, 3);
                if (classes.length > 0) {{
                    return el.tagName.toLowerCase() + '.' + classes.join('.');
                }}
                
                // Priority 5: Tag name with position
                return el.tagName.toLowerCase();
            }}
            
            while (Date.now() - startTime < timeout) {{
                const allElements = document.querySelectorAll('*');
                const candidates = [];
                
                for (const el of allElements) {{
                    if (isOverlayElement(el)) {{
                        const rect = el.getBoundingClientRect();
                        const style = window.getComputedStyle(el);
                        const zIndex = parseInt(style.zIndex) || 0;
                        
                        candidates.push({{
                            el,
                            zIndex,
                            rect,
                            style
                        }});
                    }}
                }}
                
                // Sort by z-index (highest first) to get the topmost overlay
                candidates.sort((a, b) => b.zIndex - a.zIndex);
                
                if (candidates.length > 0) {{
                    const best = candidates[0];
                    const el = best.el;
                    const rect = best.rect;
                    const style = best.style;
                    
                    return {{
                        detected: true,
                        selector: getUniqueSelector(el),
                        tagName: el.tagName,
                        className: el.className,
                        id: el.id || null,
                        role: el.getAttribute('role'),
                        position: {{ 
                            top: rect.top, 
                            left: rect.left, 
                            right: rect.right,
                            bottom: rect.bottom,
                            width: rect.width, 
                            height: rect.height 
                        }},
                        style: {{ 
                            position: style.position, 
                            zIndex: style.zIndex 
                        }},
                        isSidePanel: rect.right >= window.innerWidth - 10 || rect.left <= 10,
                        panelSide: rect.right >= window.innerWidth - 10 ? 'right' : rect.left <= 10 ? 'left' : 'center',
                        textPreview: el.textContent?.substring(0, 500)?.trim()
                    }};
                }}
                
                await new Promise(r => setTimeout(r, 150));
            }}
            return {{ detected: false, message: 'No popup/overlay detected within timeout' }};
        }}
        """
        return await self.call_tool("browser_evaluate", {"expression": js_code})

    async def read_popup_contents_dynamic(self) -> Optional[Dict]:
        """
        Dynamically read contents from any visible popup/overlay/side panel without hardcoded selectors.
        Works with cart drawers, flyouts, modals - any overlay type.
        Analyzes the DOM structure to find product names, prices, quantities, and totals.
        """
        js_code = """
        () => {
            function findPopupElement() {
                const candidates = [];
                const allElements = document.querySelectorAll('*');
                
                for (const el of allElements) {
                    const style = window.getComputedStyle(el);
                    const rect = el.getBoundingClientRect();
                    
                    if (style.display === 'none' || style.visibility === 'hidden') continue;
                    if (rect.width < 50 || rect.height < 50) continue;
                    
                    const position = style.position;
                    const zIndex = parseInt(style.zIndex) || 0;
                    const role = el.getAttribute('role');
                    const ariaModal = el.getAttribute('aria-modal');
                    
                    // Detect overlay by CSS properties
                    const isFixed = position === 'fixed';
                    const isAbsoluteHighZ = position === 'absolute' && zIndex > 50;
                    const hasHighZIndex = zIndex > 100;
                    const isAriaDialog = role === 'dialog' || role === 'alertdialog' || ariaModal === 'true';
                    
                    // Detect side panels (right edge or left edge)
                    const isRightSidePanel = rect.right >= window.innerWidth - 10 && rect.left > window.innerWidth * 0.5;
                    const isLeftSidePanel = rect.left <= 10 && rect.right < window.innerWidth * 0.5;
                    const isSidePanel = (isRightSidePanel || isLeftSidePanel) && rect.height > 100;
                    
                    if (isFixed || isAbsoluteHighZ || hasHighZIndex || isAriaDialog || isSidePanel) {
                        candidates.push({ el, zIndex, area: rect.width * rect.height });
                    }
                }
                
                // Sort by z-index then by area
                candidates.sort((a, b) => (b.zIndex - a.zIndex) || (b.area - a.area));
                return candidates[0]?.el || null;
            }
            
            const popup = findPopupElement();
            if (!popup) return { error: 'No popup found', detected: false };
            
            const rect = popup.getBoundingClientRect();
            const result = { 
                detected: true, 
                productNames: [], 
                prices: [], 
                quantities: [], 
                total: null, 
                itemCount: 0, 
                rawText: popup.textContent?.substring(0, 2000),
                panelSide: rect.right >= window.innerWidth - 10 ? 'right' : rect.left <= 10 ? 'left' : 'center'
            };
            
            // Extract all text nodes
            const textNodes = [];
            const walker = document.createTreeWalker(popup, NodeFilter.SHOW_TEXT, null, false);
            let node;
            while (node = walker.nextNode()) {
                const text = node.textContent?.trim();
                if (text && text.length > 1) textNodes.push(text);
            }
            
            // Find prices - look for currency patterns
            textNodes.forEach(text => {
                // Match: $17.00, €25.99, £10, ¥1000, 17.00$, etc.
                if (text.match(/^[$€£¥]\\s*[\\d,]+\\.?\\d*$/) || 
                    text.match(/^[\\d,]+\\.\\d{2}\\s*[$€£¥]?$/) ||
                    text.match(/^[$€£¥][\\d,]+\\.\\d{2}$/)) {
                    result.prices.push(text);
                }
            });
            
            // Find subtotal/total - look for text followed by price
            for (let i = 0; i < textNodes.length; i++) {
                const text = textNodes[i].toLowerCase();
                if (text.includes('subtotal') || text === 'total' || text.includes('order total')) {
                    // Look ahead for the price value
                    for (let j = i + 1; j < Math.min(i + 5, textNodes.length); j++) {
                        if (textNodes[j].match(/[$€£¥]?\\s*[\\d,]+\\.\\d{2}/)) {
                            result.total = textNodes[j];
                            break;
                        }
                    }
                }
            }
            
            // Find quantities from inputs
            popup.querySelectorAll('input').forEach(input => {
                const type = input.type?.toLowerCase();
                const name = (input.name || '').toLowerCase();
                const id = (input.id || '').toLowerCase();
                const ariaLabel = (input.getAttribute('aria-label') || '').toLowerCase();
                
                if (type === 'number' || 
                    name.includes('qty') || name.includes('quantity') ||
                    id.includes('qty') || id.includes('quantity') ||
                    ariaLabel.includes('quantity')) {
                    result.quantities.push(input.value || '1');
                }
            });
            
            // Also check for quantity in text (e.g., "Quantity: 1")
            textNodes.forEach(text => {
                const qtyMatch = text.match(/quantity[:\\s]+([\\d]+)/i);
                if (qtyMatch) {
                    result.quantities.push(qtyMatch[1]);
                }
            });
            
            // Find product names - look for elements that seem like product titles
            const allDescendants = popup.querySelectorAll('*');
            allDescendants.forEach(el => {
                const text = el.textContent?.trim();
                const className = (el.className || '').toString().toLowerCase();
                const tagName = el.tagName.toLowerCase();
                
                // Skip if this is an input, button, or script
                if (['input', 'button', 'script', 'style'].includes(tagName)) return;
                
                // Heuristics for product names - element classes often indicate product info
                const isLikelyProductName = 
                    className.includes('product') || className.includes('item') || 
                    className.includes('name') || className.includes('title') ||
                    className.includes('heading');
                
                // Or check if it's a heading-like element
                const isHeadingLike = ['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'strong', 'b'].includes(tagName);
                
                if ((isLikelyProductName || isHeadingLike) && 
                    text && text.length > 3 && text.length < 200 &&
                    !text.match(/^[$€£¥]/) &&
                    !text.toLowerCase().includes('cart') &&
                    !text.toLowerCase().includes('checkout') &&
                    !text.toLowerCase().includes('subtotal') &&
                    !text.toLowerCase().includes('total') &&
                    !result.productNames.includes(text)) {
                    result.productNames.push(text);
                }
            });
            
            // Count items
            result.itemCount = Math.max(result.productNames.length, result.quantities.length, 1);
            
            // Generate selector for the popup
            if (popup.id) {
                result.selector = '#' + popup.id;
            } else if (popup.getAttribute('role')) {
                result.selector = '[role="' + popup.getAttribute('role') + '"]';
            } else {
                const classes = Array.from(popup.classList)
                    .filter(c => !c.match(/^(ng-|_|js-|is-|has-|active|open|show)/))
                    .slice(0, 2);
                result.selector = popup.tagName.toLowerCase() + (classes.length ? '.' + classes.join('.') : '');
            }
            
            return result;
        }
        """
        return await self.call_tool("browser_evaluate", {"expression": js_code})

    async def wait_for_popup(self, popup_type: str = "generic", timeout_ms: int = 10000) -> Optional[Dict]:
        """
        Wait for a popup/modal/flyout to appear.

        Args:
            popup_type: Type of popup - 'generic', 'cart', 'quickView', 'confirmation'
            timeout_ms: Maximum time to wait in milliseconds

        Returns:
            Dict with popup visibility status and snapshot
        """
        popup_selectors = {
            "generic": ".modal, .popup, .flyout, .drawer, [role='dialog'], [aria-modal='true']",
            "cart": ".flyout-cart, .mini-cart, .cart-popup, .cart-flyout, .cart-dropdown, [class*='cart'][class*='popup'], [class*='cart'][class*='flyout']",
            "quickView": ".quick-view, .quickview, [class*='quick-view']",
            "confirmation": ".confirmation, .confirm-dialog, [role='alertdialog']"
        }
        selector = popup_selectors.get(popup_type, popup_selectors["generic"])

        # Use browser_evaluate to wait for and check popup
        js_code = f"""
        async () => {{
            const selector = "{selector}";
            const timeout = {timeout_ms};
            const startTime = Date.now();
            
            while (Date.now() - startTime < timeout) {{
                const popup = document.querySelector(selector);
                if (popup && popup.offsetParent !== null) {{
                    return {{
                        visible: true,
                        selector: selector,
                        tagName: popup.tagName,
                        className: popup.className,
                        textContent: popup.textContent?.substring(0, 500)
                    }};
                }}
                await new Promise(r => setTimeout(r, 100));
            }}
            return {{ visible: false, selector: selector }};
        }}
        """
        return await self.call_tool("browser_evaluate", {"expression": js_code})

    async def read_popup_contents(self, popup_type: str = "cart") -> Optional[Dict]:
        """
        Read contents from a visible popup (e.g., cart popup).

        Args:
            popup_type: Type of popup to read from

        Returns:
            Dict containing popup contents (items, prices, total, etc.)
        """
        popup_selectors = {
            "cart": ".flyout-cart, .mini-cart, .cart-popup, .cart-flyout, .cart-dropdown, [class*='cart'][class*='popup']",
            "quickView": ".quick-view, .quickview, [class*='quick-view']",
        }
        selector = popup_selectors.get(popup_type, popup_selectors["cart"])

        js_code = f"""
        () => {{
            const popup = document.querySelector("{selector}");
            if (!popup) return {{ error: 'Popup not found' }};
            
            // Get product names
            const nameSelectors = '.product-name, .item-name, .cart-item-name, .product-title';
            const names = Array.from(popup.querySelectorAll(nameSelectors)).map(el => el.textContent?.trim());
            
            // Get prices
            const priceSelectors = '.product-price, .item-price, .cart-item-price, .price';
            const prices = Array.from(popup.querySelectorAll(priceSelectors)).map(el => el.textContent?.trim());
            
            // Get quantities
            const qtyInputs = popup.querySelectorAll('input[type="number"], input.quantity');
            const quantities = Array.from(qtyInputs).map(el => el.value || '1');
            
            // Get total
            const totalEl = popup.querySelector('.cart-total, .order-total, .subtotal, .total');
            const total = totalEl?.textContent?.trim() || null;
            
            // Count items
            const items = popup.querySelectorAll('.cart-item, .product-item, .line-item');
            
            return {{
                productNames: names.filter(n => n),
                prices: prices.filter(p => p),
                quantities: quantities,
                total: total,
                itemCount: items.length,
                popupText: popup.textContent?.substring(0, 1000)
            }};
        }}
        """
        return await self.call_tool("browser_evaluate", {"expression": js_code})

    async def close_popup(self, method: str = "auto") -> Optional[Dict]:
        """
        Close a visible popup using various methods.

        Args:
            method: 'button' (click close button), 'escape' (press Escape),
                   'clickOutside' (click backdrop), 'auto' (try all)

        Returns:
            Dict with success status
        """
        if method in ["button", "auto"]:
            # Try clicking close button
            close_selectors = ".close, .close-button, .close-btn, .btn-close, [aria-label='Close']"
            result = await self.call_tool("browser_click", {"element": close_selectors})
            if result:
                return {"success": True, "method": "button"}

        if method in ["escape", "auto"]:
            # Try pressing Escape
            result = await self.call_tool("browser_press_key", {"key": "Escape"})
            if result:
                return {"success": True, "method": "escape"}

        if method in ["clickOutside", "auto"]:
            # Try clicking backdrop
            backdrop_selectors = ".overlay-backdrop, .modal-backdrop, .popup-overlay"
            result = await self.call_tool("browser_click", {"element": backdrop_selectors})
            if result:
                return {"success": True, "method": "clickOutside"}

        return {"success": False, "error": "Could not close popup"}

    async def generator_read_log(self) -> Optional[Dict]:
        return await self.call_tool("generator_read_log")

    async def generator_setup_page(self, url: str) -> Optional[Dict]:
        return await self.call_tool("generator_setup_page", {"url": url})

    async def generator_write_test(self, test_name: str, steps: List[Dict[str, Any]]) -> Optional[Dict]:
        return await self.call_tool(
            "generator_write_test",
            {"testName": test_name, "steps": steps},
        )

    async def planner_save_plan(self, plan: Dict[str, Any]) -> Optional[Dict]:
        return await self.call_tool("planner_save_plan", plan)

    async def planner_setup_page(self, url: str) -> Optional[Dict]:
        return await self.call_tool("planner_setup_page", {"url": url})

    async def planner_submit_plan(self, plan_id: str) -> Optional[Dict]:
        return await self.call_tool("planner_submit_plan", {"planId": plan_id})

    async def test_debug(self, test_file: str, test_name: Optional[str] = None) -> Optional[Dict]:
        args: Dict[str, Any] = {"testFile": test_file}
        if test_name is not None:
            args["testName"] = test_name
        return await self.call_tool("test_debug", args)

    async def test_list(self) -> Optional[Dict]:
        return await self.call_tool("test_list")

    async def test_run(self, test_file: str, test_name: Optional[str] = None) -> Optional[Dict]:
        args: Dict[str, Any] = {"testFile": test_file}
        if test_name is not None:
            args["testName"] = test_name
        return await self.call_tool("test_run", args)

    async def list_tools(self) -> Optional[list]:
        request = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "tools/list",
            "params": {},
        }
        response = await self._send_request(request)
        if response and "result" in response:
            return response["result"].get("tools", [])
        return None


_mcp_client_instance: Optional[PlaywrightMCPClient] = None


def get_playwright_mcp_client() -> PlaywrightMCPClient:
    global _mcp_client_instance
    if _mcp_client_instance is None:
        _mcp_client_instance = PlaywrightMCPClient()
    return _mcp_client_instance
