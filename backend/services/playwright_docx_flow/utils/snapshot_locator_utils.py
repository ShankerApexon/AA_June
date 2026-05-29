import re
from typing import Dict, List, Optional, Set, Tuple

ROLE_NAME_PATTERN = re.compile(
    r"^\s*-?\s*(searchbox|textbox|combobox)\s+\"([^\"]+)\"",
    re.MULTILINE | re.IGNORECASE,
)
GETBY_PLACEHOLDER_PATTERN = re.compile(
    r"getByPlaceholder\(\s*['\"]([^'\"]+)['\"]",
    re.IGNORECASE,
)
CSS_PLACEHOLDER_PATTERN = re.compile(
    r"\[placeholder=[\"']([^\"']+)[\"']\]",
    re.IGNORECASE,
)
KNOWN_BAD_PLACEHOLDERS = frozenset({"search product"})


def extract_snapshot_roles(snapshot: str) -> Dict[str, List[str]]:
    roles: Dict[str, List[str]] = {"searchbox": [], "textbox": [], "combobox": []}
    if not snapshot:
        return roles
    for match in ROLE_NAME_PATTERN.finditer(snapshot):
        role = match.group(1).lower()
        name = match.group(2).strip()
        if name and name not in roles.get(role, []):
            roles.setdefault(role, []).append(name)
    return roles


def extract_allowed_placeholder_strings(snapshot: str) -> Set[str]:
    allowed: Set[str] = set()
    if not snapshot:
        return allowed
    lower_snapshot = snapshot.lower()
    for match in re.finditer(r'placeholder[=:\s]+["\']?([^"\'\]\s]+)', snapshot, re.IGNORECASE):
        allowed.add(match.group(1).strip().lower())
    for role_list in extract_snapshot_roles(snapshot).values():
        for name in role_list:
            allowed.add(name.lower())
            for part in re.split(r"[:]\s*", name):
                token = part.strip().lower()
                if len(token) > 2:
                    allowed.add(token)
    if "search" in lower_snapshot:
        allowed.add("search")
    return allowed


def is_placeholder_allowed(placeholder: str, snapshot: Optional[str]) -> bool:
    if not snapshot:
        return True
    ph_lower = placeholder.strip().lower()
    if ph_lower in KNOWN_BAD_PLACEHOLDERS:
        return False
    allowed = extract_allowed_placeholder_strings(snapshot)
    if ph_lower in allowed:
        return True
    if ph_lower in snapshot.lower():
        return True
    return False


def build_search_locator_ts(snapshot: Optional[str], receiver: str = "page") -> str:
    roles = extract_snapshot_roles(snapshot or "")
    searchboxes = roles.get("searchbox", [])
    if searchboxes:
        primary = searchboxes[0]
        pattern = re.escape(primary).replace(r"\ ", r"\s+")
        return (
            f"{receiver}.getByRole('searchbox', {{ name: /{pattern}/i }}).first()"
        )
    return (
        f'{receiver}.locator(\'input[type="search"], '
        f'input[placeholder*="search" i]\').first()'
    )


def build_search_example_snippet(snapshot: Optional[str]) -> str:
    locator = build_search_locator_ts(snapshot)
    return (
        "  * Example: If test says \"search for a product\" and snapshot shows "
        "`searchbox \"Search\"`, navigate to homepage first, then:\n"
        f"    await page.goto('/');\n"
        f"    await {locator}.fill('product name');\n"
        f"    await {locator}.press('Enter');"
    )


def build_snapshot_locator_hints(snapshot: Optional[str]) -> str:
    if not snapshot:
        return ""
    roles = extract_snapshot_roles(snapshot)
    search_loc = build_search_locator_ts(snapshot)
    lines = [
        "SNAPSHOT-DERIVED LOCATOR HINTS (MANDATORY — use these exact patterns):",
        f"- Preferred search field locator: {search_loc}",
    ]
    if roles.get("searchbox"):
        lines.append(
            "- Snapshot searchbox names: "
            + ", ".join(f'"{n}"' for n in roles["searchbox"])
        )
    if roles.get("textbox"):
        lines.append(
            "- Snapshot textbox names (use getByLabel when label ends with colon): "
            + ", ".join(f'"{n}"' for n in roles["textbox"][:8])
        )
    allowed = sorted(extract_allowed_placeholder_strings(snapshot))
    if allowed:
        sample = ", ".join(repr(a) for a in allowed[:12])
        lines.append(f"- Allowed getByPlaceholder strings from snapshot: {sample}")
    lines.append(
        "- FORBIDDEN: getByPlaceholder('Search Product') or any placeholder not listed above."
    )
    lines.append(
        "- If snapshot shows searchbox \"Search\", use getByRole('searchbox', { name: /search/i }), "
        "NOT getByPlaceholder."
    )
    return "\n".join(lines)


def _replacement_for_placeholder(
    placeholder: str, snapshot: Optional[str], receiver: str = "page"
) -> Optional[str]:
    ph_lower = placeholder.strip().lower()
    if ph_lower in KNOWN_BAD_PLACEHOLDERS or (
        "search" in ph_lower and "searchbox" in (snapshot or "").lower()
    ):
        return build_search_locator_ts(snapshot, receiver)
    roles = extract_snapshot_roles(snapshot or "")
    for name in roles.get("textbox", []):
        if ph_lower in name.lower():
            label = name.rstrip(":")
            return f"{receiver}.getByLabel('{label}')"
    if ph_lower in KNOWN_BAD_PLACEHOLDERS:
        return build_search_locator_ts(snapshot, receiver)
    return None


def apply_snapshot_locator_fixes(content: str, snapshot: Optional[str]) -> Tuple[str, List[str]]:
    if not snapshot or not content:
        return content, []

    fixes: List[str] = []
    updated = content

    def repl_getby(match: re.Match) -> str:
        ph = match.group(1)
        if is_placeholder_allowed(ph, snapshot):
            return match.group(0)
        replacement = _replacement_for_placeholder(ph, snapshot)
        if not replacement:
            return match.group(0)
        fixes.append(f"getByPlaceholder('{ph}') -> {replacement}")
        return replacement

    updated = GETBY_PLACEHOLDER_PATTERN.sub(repl_getby, updated)

    def repl_css(match: re.Match) -> str:
        ph = match.group(1)
        if is_placeholder_allowed(ph, snapshot):
            return match.group(0)
        replacement = _replacement_for_placeholder(ph, snapshot)
        if not replacement:
            return match.group(0)
        fixes.append(f"[placeholder=\"{ph}\"] -> {replacement}")
        return replacement

    updated = CSS_PLACEHOLDER_PATTERN.sub(repl_css, updated)

    for bad in KNOWN_BAD_PLACEHOLDERS:
        if bad in updated.lower():
            search_loc = build_search_locator_ts(snapshot)
            if f"getByPlaceholder('{bad.title()}')" in updated or f'getByPlaceholder("{bad.title()}")' in updated:
                updated = re.sub(
                    rf"getByPlaceholder\(\s*['\"]{re.escape(bad.title())}['\"]\s*\)",
                    search_loc,
                    updated,
                    flags=re.IGNORECASE,
                )
                fixes.append(f"removed hallucinated placeholder {bad!r}")

    return updated, fixes


def merge_homepage_search_locators(content: str, snapshot: Optional[str]) -> str:
    content, _ = apply_snapshot_locator_fixes(content, snapshot)
    search_loc = build_search_locator_ts(snapshot)
    search_prop_patterns = [
        (
            r"(this\.(?:searchBar|searchInput|searchField)\s*=\s*)page\.getByPlaceholder\([^;]+\);",
            rf"\1{search_loc};",
        ),
        (
            r"(this\.(?:searchBar|searchInput|searchField)\s*=\s*)page\.waitForSelector\(\s*['\"]\[placeholder=[^'\"]+['\"][^;]*\);",
            rf"\1{search_loc};",
        ),
        (
            r"(this\.(?:searchBar|searchInput|searchField)\s*=\s*)page\.locator\(\s*['\"]\[placeholder=[^'\"]+['\"]\s*\)[^;]*;",
            rf"\1{search_loc};",
        ),
    ]
    for pattern, replacement in search_prop_patterns:
        if re.search(pattern, content, re.IGNORECASE):
            content = re.sub(pattern, replacement, content, count=1, flags=re.IGNORECASE)

    if "getByRole('searchbox'" not in content and "searchbox" in (snapshot or "").lower():
        constructor_anchor = re.search(
            r"(constructor\s*\([^)]*\)\s*\{[^}]*super\([^;]+;)",
            content,
            re.DOTALL,
        )
        if constructor_anchor and "searchInput" not in content and "searchBar" not in content:
            insert = (
                f"\n    this.searchInput = {search_loc};"
                f"\n    this.searchButton = page.locator('button[type=\"submit\"]').first();"
            )
            pos = constructor_anchor.end()
            content = content[:pos] + insert + content[pos:]

    search_this = build_search_locator_ts(snapshot, "this.page")
    content = re.sub(
        r"await\s+this\.page\.waitForSelector\(\s*['\"]\[placeholder=[^'\"]+['\"][^;]*;",
        f"await {search_this}.waitFor({{ state: 'visible', timeout: 15000 }});",
        content,
        count=0,
        flags=re.IGNORECASE,
    )

    if re.search(r"async\s+(?:goto|open)\s*\(", content):
        if "getByRole('searchbox'" not in content:
            open_method = re.search(
                r"(async\s+(?:goto|open)\s*\([^)]*\)\s*\{)([^}]*)(\})",
                content,
                re.DOTALL,
            )
            if open_method and "getByRole('searchbox'" not in open_method.group(2):
                body = open_method.group(2)
                if "waitForLoadState" in body and "searchbox" not in body.lower():
                    extra = (
                        "\n    try {\n"
                        f"      await {search_this}.waitFor({{ state: 'visible', timeout: 15000 }});\n"
                        "    } catch {\n"
                        "      await this.searchInput.waitFor({ state: 'visible', timeout: 15000 });\n"
                        "    }\n"
                    )
                    content = (
                        content[: open_method.end(2)]
                        + extra
                        + content[open_method.end(2) :]
                    )

    return content


def validate_generated_locators(
    files: Dict[str, str], snapshot: Optional[str]
) -> List[str]:
    warnings: List[str] = []
    if not snapshot:
        return warnings
    for path, content in files.items():
        for match in GETBY_PLACEHOLDER_PATTERN.finditer(content):
            ph = match.group(1)
            if not is_placeholder_allowed(ph, snapshot):
                warnings.append(
                    f"{path}: getByPlaceholder('{ph}') not found in page snapshot"
                )
        for match in CSS_PLACEHOLDER_PATTERN.finditer(content):
            ph = match.group(1)
            if not is_placeholder_allowed(ph, snapshot):
                warnings.append(
                    f"{path}: [placeholder=\"{ph}\"] not found in page snapshot"
                )
    return warnings


def load_snapshot_from_output(output_dir: str) -> Optional[str]:
    from pathlib import Path

    snapshot_path = Path(output_dir) / "logs" / "page_snapshot.txt"
    if snapshot_path.is_file():
        return snapshot_path.read_text(encoding="utf-8")
    return None


def postprocess_generated_file(
    file_path: str, content: str, snapshot: Optional[str]
) -> str:
    content, fixes = apply_snapshot_locator_fixes(content, snapshot)
    if fixes:
        from services.playwright_docx_flow.utils.pw_logger import get_logger

        get_logger("SnapshotLocatorUtils").info(
            f"Snapshot locator fixes in {file_path}: {fixes}"
        )
    if snapshot and "HomePage" in file_path.replace("\\", "/"):
        content = merge_homepage_search_locators(content, snapshot)
    return content
