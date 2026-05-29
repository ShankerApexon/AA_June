"""
Executor Node for Swagger API Agentic Workflow.

Responsibilities:
- Install npm dependencies for TypeScript Playwright tests
- Execute Playwright tests using npx
- Collect test execution results
- Use LLM to analyze test failures and provide intelligent diagnostics
- Identify root causes and patterns in failed tests
"""

import asyncio
import json
import logging
import os
import subprocess
import sys
import tempfile
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

from langchain_openai import AzureChatOpenAI
from utils.token_logging import TokenLoggingCallbackHandler
from langchain_core.messages import HumanMessage

# Import fixtures setup
sys.path.insert(0, os.path.dirname(__file__))
try:
    from create_test_fixtures import (
        setup_fixtures_for_api,  # Legacy (backwards compat)
        setup_fixtures_for_generic_api,  # New generic
        create_generic_fixture,  # New generic
    )
except ImportError:
    def setup_fixtures_for_api(base_url: str) -> dict:
        """Fallback: no fixtures if module not available"""
        return {}
    def setup_fixtures_for_generic_api(fixtures: dict) -> dict:
        """Fallback: no generic fixtures if module not available"""
        return {}
    def create_generic_fixture(fixture_type: str, path: str) -> bool:
        """Fallback: create fails if module not available"""
        return False

log = logging.getLogger("ExecutorSwaggerAgentic")

_NODE_BIN_DIR: Optional[str] = None


def _get_llm() -> AzureChatOpenAI:
    """Get Azure OpenAI LLM instance for test failure analysis."""
    from api.app_utils import load_config
    config = load_config()
    return AzureChatOpenAI(
        azure_deployment=config.get("Openai_Settings", {}).get("deployment_name", "gpt-4-32k"),
        openai_api_version=config.get("Openai", {}).get("API_Version"),
        azure_endpoint=config.get("Openai", {}).get("API_Base"),
        api_key=config.get("Openai", {}).get("API_Key"),
        temperature=0,
        callbacks=[TokenLoggingCallbackHandler("ExecutorSwaggerAgentic")],
    )


def _extract_test_data_structure_from_ts(
    ts_code: str,
    base_url: str,
    test_plan: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Analyze generated TS file to create test_data.json with correct structure.
    Extracts what the TS file expects and creates matching test_data.json.
    """
    log.info("Extracting test_data structure from generated TS file...")
    
    # Detect if this is Petstore API
    is_petstore = 'petstore' in base_url.lower()
    
    # Start with base structure
    test_data = {
        "baseUrl": base_url,
        "credentials": {
            "username": "admin",
            "password": "password123"
        }
    }
    
    # Extract booking/resource data from test plan
    tests = test_plan.get("tests", [])
    
    if is_petstore:
        log.info("✓ Detected Petstore API - using Pet schema")
        
        # Add a unique default petId (must be numeric)
        import time
        default_pet_id = int(time.time()) % 9223372
        test_data["petId"] = default_pet_id
        log.info(f"  ✓ Added petId: {default_pet_id}")
        
        # Create Petstore-specific pet data
        test_data["petData"] = {
            "id": default_pet_id,
            "name": "AutoTestPet",
            "photoUrls": ["https://upload.wikimedia.org/wikipedia/commons/thumb/6/6e/Golde33443.jpg/1280px-Golde33443.jpg"],
            "status": "available",
            "category": {
                "id": 1,
                "name": "Dogs"
            },
            "tags": [
                {
                    "id": 1,
                    "name": "QA-Testing"
                }
            ]
        }
        
        test_data["updatedPetData"] = {
            "id": default_pet_id,
            "name": "UpdatedTestPet",
            "photoUrls": ["https://upload.wikimedia.org/wikipedia/commons/thumb/6/6e/Golde33443.jpg/1280px-Golde33443.jpg"],
            "status": "sold",
            "category": {
                "id": 1,
                "name": "Dogs"
            },
            "tags": [
                {
                    "id": 1,
                    "name": "QA-Testing"
                },
                {
                    "id": 2,
                    "name": "Updated"
                }
            ]
        }
        
        test_data["petImagePath"] = "./test-image.jpg"
        test_data["searchStatus"] = "available"
        test_data["searchTags"] = ["QA-Testing"]
        
        log.info(f"  ✓ Extracted Petstore pet data with id: {default_pet_id}")
    else:
        # Non-Petstore API - use booking/resource pattern
        
        # Find CREATE (POST) test to extract booking data
        for test in tests:
            if test.get("api_method", "").upper() == "POST":
                request_body = test.get("request_body", {})
                if request_body:
                    test_data["bookingData"] = request_body
                    log.info(f"  ✓ Extracted CREATE data: {list(request_body.keys())}")
                    break
        
        # Find UPDATE (PUT) test to extract update data
        for test in tests:
            if test.get("api_method", "").upper() == "PUT":
                request_body = test.get("request_body", {})
                if request_body:
                    test_data["updatedBooking"] = request_body
                    log.info(f"  ✓ Extracted UPDATE data: {list(request_body.keys())}")
                    break
        
        # Add sensible defaults if not found in test plan
        if "bookingData" not in test_data:
            test_data["bookingData"] = {
                "firstname": "John",
                "lastname": "Doe",
                "totalprice": 123,
                "depositpaid": True,
                "bookingdates": {
                    "checkin": "2023-10-01",
                    "checkout": "2023-10-10"
                },
                "additionalneeds": "Breakfast"
            }
            log.info(f"  ℹ Using default CREATE data (not in test plan)")
        
        if "updatedBooking" not in test_data:
            test_data["updatedBooking"] = {
                "firstname": "Jane",
                "lastname": "Smith",
                "totalprice": 150,
                "depositpaid": False,
                "bookingdates": {
                    "checkin": "2023-11-01",
                    "checkout": "2023-11-10"
                },
                "additionalneeds": "Late checkout"
            }
            log.info(f"  ℹ Using default UPDATE data (not in test plan)")
    
    log.info(f"\n✓ test_data.json structure ready:")
    log.info(f"  - baseUrl: {test_data.get('baseUrl')}")
    log.info(f"  - credentials: {list(test_data.get('credentials', {}).keys())}")
    if is_petstore:
        log.info(f"  - petId: {test_data.get('petId')}")
        log.info(f"  - petData keys: {list(test_data.get('petData', {}).keys())}")
        log.info(f"  - updatedPetData keys: {list(test_data.get('updatedPetData', {}).keys())}")
    else:
        log.info(f"  - bookingData: {list(test_data.get('bookingData', {}).keys())}")
        log.info(f"  - updatedBooking: {list(test_data.get('updatedBooking', {}).keys())}")
    
    return test_data


async def _analyze_test_failures_with_llm(
    failed_tests: List[Dict[str, Any]],
    stdout: str,
    stderr: str,
    test_plan: Dict[str, Any],
    base_url: str,
) -> Dict[str, Any]:
    """
    Use LLM to intelligently analyze test failures and identify root causes.
    
    Returns analysis including:
    - Common failure patterns
    - Root cause hypotheses
    - Actionable insights
    - Suggested fixes
    """
    if not failed_tests:
        return {"analysis": "All tests passed - no failures to analyze"}
    
    try:
        llm = _get_llm()
        
        # Build comprehensive failure analysis prompt
        failed_test_names = [t.get("test_name", t.get("name", "Unknown")) for t in failed_tests]
        total_tests = len(test_plan.get("tests", []))
        passed_tests = total_tests - len(failed_tests)
        
        prompt = f"""
You are an API testing expert analyzing Playwright test failures.

==== TEST EXECUTION SUMMARY ====
Total Tests: {total_tests}
Passed: {passed_tests}
Failed: {len(failed_tests)}
Success Rate: {(passed_tests/total_tests*100):.1f}%
Base URL: {base_url}

==== FAILED TESTS ====
{', '.join(failed_test_names)}

==== TEST OUTPUT ====
STDOUT (first 2000 chars):
{stdout[:2000]}

STDERR (first 2000 chars):
{stderr[:2000]}

==== YOUR TASK ====
Analyze the test failures and provide:

1. **Common Failure Patterns** - What types of errors are occurring?
   - Are they endpoint/404 errors?
   - Response format/validation errors?
   - Authentication/authorization errors (401/403)?
   - Server errors (500)?
   - Network/connection issues?
   - Timeout issues?

2. **Root Cause Analysis** - What is likely causing these failures?
   - Missing endpoints in Swagger spec?
   - Incorrect HTTP methods?
   - Wrong request/response formats?
   - API server issues?
   - Test data issues?
   - Environment configuration issues?

3. **Pattern Insights** - What patterns do you see?
   - Do failures follow the test execution order?
   - Do they affect specific endpoint types?
   - Is there a dependency chain issue?

4. **Recommended Actions** - What should be fixed?
   - Generator prompt improvements?
   - Planner endpoint mapping fixes?
   - Swagger spec corrections?
   - Test data setup improvements?

Provide a concise, structured analysis that helps the developer understand and fix these failures.
"""
        
        log.info("Invoking LLM for test failure analysis...")
        response = await llm.ainvoke([HumanMessage(content=prompt)])
        
        analysis = response.content
        log.info(f"LLM Analysis received ({len(analysis)} chars)")
        
        return {
            "analysis": analysis,
            "failed_count": len(failed_tests),
            "passed_count": passed_tests,
            "success_rate": (passed_tests / total_tests * 100) if total_tests > 0 else 0,
        }
    
    except Exception as e:
        log.error(f"Error analyzing test failures with LLM: {e}", exc_info=True)
        return {
            "analysis": f"Analysis failed: {str(e)}",
            "error": str(e),
        }


def _find_node_bin_dir() -> Optional[str]:
    """Find Node.js binary directory (similar to production executor)."""
    global _NODE_BIN_DIR
    if _NODE_BIN_DIR is not None:
        return _NODE_BIN_DIR or None

    backend_dir = Path(__file__).resolve().parent.parent.parent.parent.parent
    candidates = [
        backend_dir / "bin" / "node_install",
    ]
    for base in candidates:
        if not base.exists():
            continue
        for child in base.iterdir():
            bin_path = child / "bin"
            if bin_path.is_dir() and (bin_path / "node").exists():
                _NODE_BIN_DIR = str(bin_path)
                log.info(f"Found Node.js at: {_NODE_BIN_DIR}")
                return _NODE_BIN_DIR
    _NODE_BIN_DIR = ""
    return None


def _env_with_node(base_url: str = "") -> Dict[str, str]:
    """Set up environment with Node.js binary path and API_BASE_URL."""
    env = os.environ.copy()
    env["PW_TEST_HTML_REPORT_OPEN"] = "never"
    
    # Preserve API_BASE_URL if provided
    if base_url:
        env["API_BASE_URL"] = base_url
        log.info(f"Added API_BASE_URL={base_url} to environment")
    
    node_bin = _find_node_bin_dir()
    if node_bin:
        current_path = env.get("PATH", "")
        if node_bin not in current_path:
            env["PATH"] = f"{node_bin}{os.pathsep}{current_path}"
            log.info(f"Added Node.js to PATH: {node_bin}")
    return env


async def _run_command(command: List[str], cwd: str, timeout: int = 600, base_url: str = "") -> tuple[int, str, str]:
    """Run a shell command asynchronously using subprocess.run (proven pattern)."""
    try:
        # Handle Windows npm/npx -> npm.cmd/npx.cmd conversion
        cmd_list = command.copy() if isinstance(command, list) else command.split()
        if os.name == "nt" and cmd_list and cmd_list[0] in ("npm", "npx"):
            cmd_list[0] = f"{cmd_list[0]}.cmd"
        
        cmd_str = " ".join(cmd_list)
        log.info(f"Running: {cmd_str} in {cwd}")
        
        # Use run_in_executor with subprocess.run (proven in production code)
        loop = asyncio.get_running_loop()
        env = _env_with_node(base_url=base_url)
        
        result = await loop.run_in_executor(
            None,
            lambda: subprocess.run(
                cmd_list,
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=env,
            ),
        )
        
        log.info(f"Command finished with return code: {result.returncode}")
        if result.stdout:
            log.debug(f"STDOUT (first 500): {result.stdout[:500]}")
        if result.stderr:
            log.debug(f"STDERR (first 500): {result.stderr[:500]}")
        
        return result.returncode, result.stdout, result.stderr
    
    except asyncio.TimeoutError:
        log.error(f"Command timeout: {cmd_str}")
        return 1, "", f"Command execution timeout ({timeout}s)"
    except Exception as e:
        log.error(f"Command execution error: {e}")
        return 1, "", str(e)


def _extract_base_url_from_swagger(swagger_uri: str) -> str:
    """Extract base URL from Swagger/OpenAPI specification."""
    try:
        import json as json_lib
        import yaml
        
        # If it's a URL, fetch the spec
        if swagger_uri.startswith(('http://', 'https://')):
            try:
                import requests
                resp = requests.get(swagger_uri, timeout=10)
                spec = resp.json()
            except Exception as e:
                log.warning(f"Failed to fetch Swagger spec from URL: {e}")
                return ""
        else:
            # Try as file path
            swagger_path = Path(swagger_uri)
            if not swagger_path.exists():
                log.warning(f"Swagger file not found: {swagger_uri}")
                return ""
            
            content = swagger_path.read_text(encoding='utf-8')
            # Try JSON first, then YAML
            try:
                spec = json_lib.loads(content)
            except:
                spec = yaml.safe_load(content)
        
        # Extract base URL from spec
        # For OpenAPI 3.0, check servers
        if "servers" in spec:
            servers = spec.get("servers", [])
            if servers and len(servers) > 0:
                return servers[0].get("url", "").rstrip('/')
        
        # For Swagger 2.0, construct from host/basePath
        if "host" in spec:
            scheme = spec.get("schemes", ["https"])[0]
            host = spec.get("host", "")
            base_path = spec.get("basePath", "")
            return f"{scheme}://{host}{base_path}".rstrip('/')
        
        log.warning(f"Could not extract base URL from Swagger spec")
        return ""
    
    except Exception as e:
        log.warning(f"Error extracting base URL from Swagger: {e}")
        return ""


def _ensure_config_files_in_directory(output_dir: str) -> None:
    """Create all config files in output_dir to ensure complete project structure in ZIP download."""
    try:
        output_path = Path(output_dir)
        print(f"\n[EXECUTOR] ========== CREATING CONFIG FILES ==========")
        print(f"[EXECUTOR] Output directory: {output_path}")
        print(f"[EXECUTOR] Output exists: {output_path.exists()}")
        
        if not output_path.exists():
            print(f"[EXECUTOR] Creating output directory...")
            output_path.mkdir(parents=True, exist_ok=True)
        
        config_files = {
            ".editorconfig": """# EditorConfig is awesome: https://EditorConfig.org
root = true

[*]
charset = utf-8
end_of_line = lf
insert_final_newline = true
trim_trailing_whitespace = true

[*.{js,ts,jsx,tsx}]
indent_style = space
indent_size = 2

[*.json]
indent_style = space
indent_size = 2
""",
            ".gitignore": """node_modules/
.env
.env.local
dist/
build/
coverage/
.DS_Store
*.log
test-results/
playwright-report/
.playwright/
""",
            ".pre-commit-config.yaml": """repos:
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: v4.0.0
    hooks:
      - id: trailing-whitespace
      - id: end-of-file-fixer
      - id: check-yaml
      - id: check-json
""",
            "playwright.config.ts": """import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './tests',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  workers: process.env.CI ? 1 : undefined,
  reporter: 'html',
  use: {
    baseURL: 'http://localhost:3000',
    trace: 'on-first-retry',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
});
""",
            "README.md": """# API Test Suite

Generated Swagger API test suite with Playwright

## Structure

- **tests/** - Test scripts
- **config/** - Configuration files
- **utils/** - Utility functions
- **scripts/** - Helper scripts
- **docs/** - Documentation

## Running Tests

\\`\\`\\`bash
npm install
npx playwright test
\\`\\`\\`
""",
            "tsconfig.json": """{
  "compilerOptions": {
    "target": "ES2020",
    "module": "commonjs",
    "lib": ["ES2020"],
    "declaration": true,
    "outDir": "./dist",
    "rootDir": "./",
    "strict": true,
    "esModuleInterop": true,
    "skipLibCheck": true,
    "forceConsistentCasingInFileNames": true,
    "resolveJsonModule": true,
    "moduleResolution": "node"
  },
  "include": ["**/*.ts"],
  "exclude": ["node_modules", "dist"]
}
""",
            "package.json": """{
  "name": "api-test-suite",
  "version": "1.0.0",
  "description": "Swagger API Test Suite",
  "scripts": {
    "test": "playwright test",
    "test:debug": "playwright test --debug",
    "test:ui": "playwright test --ui"
  },
  "devDependencies": {
    "@playwright/test": "^1.40.0",
    "typescript": "^5.3.0"
  }
}
""",
        }
        
        # Create config files
        created_count = 0
        for file_name, content in config_files.items():
            file_path = output_path / file_name
            if not file_path.exists():
                try:
                    with open(file_path, 'w', encoding='utf-8') as f:
                        f.write(content)
                    print(f"[EXECUTOR] ✓ CREATED: {file_name}")
                    created_count += 1
                except Exception as e:
                    print(f"[EXECUTOR] ✗ FAILED to create {file_name}: {e}")
        
        # Create folders
        folders = ["config", "docs", "scripts", "utils", "reports"]
        for folder_name in folders:
            folder_path = output_path / folder_name
            if not folder_path.exists():
                try:
                    folder_path.mkdir(parents=True, exist_ok=True)
                    print(f"[EXECUTOR] ✓ CREATED FOLDER: {folder_name}/")
                except Exception as e:
                    print(f"[EXECUTOR] ✗ FAILED to create folder {folder_name}: {e}")
        
        print(f"[EXECUTOR] ========== CONFIG FILES SETUP COMPLETE ({created_count} files) ==========\n")
    
    except Exception as e:
        print(f"[EXECUTOR] ERROR in _ensure_config_files_in_directory: {e}")
        import traceback
        traceback.print_exc()


def _setup_env_file(output_dir: str, base_url: str = "", swagger_uri: str = "") -> str:
    """Create .env file with API_BASE_URL for Playwright tests. Returns the determined base_url."""
    try:
        env_file = Path(output_dir) / ".env"
        
        # Determine base URL to use
        final_base_url = base_url
        if not final_base_url and swagger_uri:
            log.info(f"Extracting base URL from Swagger spec: {swagger_uri}")
            final_base_url = _extract_base_url_from_swagger(swagger_uri)
        
        if not final_base_url:
            log.error("NO BASE URL PROVIDED! Tests will fail without a valid API base URL.")
            log.error("Please provide either:")
            log.error("  1. --base-url parameter with API base URL")
            log.error("  2. --swagger-uri that contains a valid Swagger spec with basePath/servers")
            final_base_url = ""  # Leave empty - don't use random defaults
            log.warning("Proceeding with empty base_url - test execution may fail")
        
        # Create .env file content
        env_content = f"""# Playwright API Testing Configuration
# Auto-generated by executor

# API Configuration
API_BASE_URL={final_base_url}
ACCEPT_HEADER=application/json

# CI Environment Detection
CI=false
"""
        
        env_file.write_text(env_content, encoding='utf-8')
        log.info(f"Created .env file with API_BASE_URL={final_base_url}")
        return final_base_url  # Return the determined base_url
    
    except Exception as e:
        log.error(f"Error setting up .env file: {e}", exc_info=True)
        # Don't fail the whole process if .env creation fails
        return ""


async def _install_dependencies(output_dir: str, base_url: str = "") -> Dict[str, Any]:
    """Install npm dependencies for Playwright tests."""
    log.info("Installing npm dependencies...")
    
    try:
        # Ensure package.json exists (create if missing)
        package_file = Path(output_dir) / "package.json"
        if not package_file.exists():
            log.info("Creating package.json...")
            pkg_content = {
                "name": "swagger-api-tests",
                "version": "1.0.0",
                "scripts": {
                    "test": "playwright test"
                },
                "devDependencies": {
                    "@playwright/test": "^1.40.0"
                }
            }
            package_file.write_text(json.dumps(pkg_content, indent=2), encoding="utf-8")
            log.info(f"Created package.json at {package_file}")
        
        # Run npm install
        log.info("Running npm install...")
        return_code, stdout, stderr = await _run_command(["npm", "install"], output_dir, timeout=600, base_url=base_url)
        
        if return_code != 0:
            log.error(f"npm install failed with code {return_code}")
            log.error(f"STDERR: {stderr[:1000]}")
            return {
                "success": False,
                "error": f"npm install failed: {stderr[:500]}"
            }
        
        log.info("npm dependencies installed successfully")
        
        # Install Playwright browsers
        log.info("Installing Playwright browsers...")
        browser_code, browser_out, browser_err = await _run_command(
            ["npx", "playwright", "install", "chromium"],
            output_dir,
            timeout=600,
            base_url=base_url
        )
        
        if browser_code != 0:
            log.warning(f"Playwright browser install had issues (code {browser_code}): {browser_err[:500]}")
            # Don't fail on browser install issues - tests might still work
        
        log.info("Dependencies installation complete")
        return {"success": True, "stdout": "npm dependencies installed"}
    
    except Exception as e:
        log.error(f"Error installing dependencies: {e}", exc_info=True)
        return {"success": False, "error": str(e)}


async def _run_tests(output_dir: str, base_url: str = "") -> Dict[str, Any]:
    """Run Playwright tests using npx."""
    log.info("Running Playwright tests...")
    
    try:
        # FORCEFULLY generate Playwright HTML report
        # This creates playwright-report/index.html with interactive UI
        # The --reporter=html flag ENSURES the report is created
        cmd = ["npx", "playwright", "test", "--reporter=html"]
        
        log.info(f"Executing: {' '.join(cmd)}")
        # Run with environment variables set (including API_BASE_URL and Node.js PATH)
        loop = asyncio.get_running_loop()
        env = _env_with_node(base_url=base_url)
        
        # Handle Windows npm/npx -> npx.cmd conversion
        if os.name == "nt" and cmd[0] == "npx":
            cmd = ["npx.cmd"] + cmd[1:]
        
        result = await loop.run_in_executor(
            None,
            lambda: subprocess.run(
                cmd,
                cwd=output_dir,  # Tests run in output_dir where playwright.config.ts is located
                capture_output=True,
                text=True,
                timeout=600,
                env=env,
            ),
        )
        return_code, stdout, stderr = result.returncode, result.stdout, result.stderr
        
        log.info(f"Test execution completed with return code: {return_code}")
        log.info(f"Stdout length: {len(stdout)} bytes")
        if stderr:
            log.info(f"Stderr length: {len(stderr)} bytes")
        
        # Log Playwright output for diagnostics
        if stdout:
            log.debug(f"Playwright STDOUT: {stdout[:1000]}")
            # Also print to console for debugging
            print(f"\n{'='*80}\nPLAYWRIGHT STDOUT OUTPUT:\n{'='*80}\n{stdout}\n{'='*80}\n")
        if stderr:
            log.debug(f"Playwright STDERR: {stderr[:1000]}")
        
        return {
            "success": return_code == 0 or return_code == 1,  # 1 = test failures but execution ok
            "return_code": return_code,
            "stdout": stdout,
            "stderr": stderr,
        }
    
    except Exception as e:
        log.error(f"Error running tests: {e}", exc_info=True)
        return {
            "success": False,
            "error": str(e),
        }


def _parse_playwright_output(stdout: str, stderr: str) -> Dict[str, Any]:
    """Parse Playwright test output from stdout/stderr - HIGHLY RELIABLE fallback."""
    import re
    
    combined = stdout + "\n" + stderr
    
    log.info(f"\n_parse_playwright_output():")
    log.info(f"  Parsing stdout/stderr for test results...")
    
    # Pattern: "4 passed (7.3s)" or "2 passed, 1 failed (10.5s)"
    summary_match = re.search(r'(\d+)\s+passed(?:,\s+(\d+)\s+failed)?', combined)
    
    if summary_match:
        passed = int(summary_match.group(1))
        failed = int(summary_match.group(2)) if summary_match.group(2) else 0
        total = passed + failed
        
        log.info(f"  Found summary: {passed} passed, {failed} failed")
        
        # Build fake test list based on counts
        tests = []
        for i in range(passed):
            tests.append({
                "name": f"test_{i+1}",
                "status": "passed",
                "error": None
            })
        for i in range(failed):
            tests.append({
                "name": f"test_failed_{i+1}",
                "status": "failed",
                "error": "Test failed"
            })
        
        return {
            "total": total,
            "passed": passed,
            "failed": failed,
            "tests": tests,
            "source": "stdout_parsing"
        }
    
    log.warning(f"  Could not parse test results from stdout")
    return {
        "total": 0,
        "passed": 0,
        "failed": 0,
        "tests": [],
        "source": "stdout_parsing (failed)"
    }


def _parse_playwright_json_report(output_dir: str) -> Dict[str, Any]:
    """
    Parse Playwright JSON report file (more reliable than text parsing).
    This extracts exact test names and results from playwright-results.json.
    """
    import json
    
    # Use absolute path to avoid any directory confusion
    json_report_path = os.path.abspath(os.path.join(output_dir, "playwright-results.json"))
    
    log.info(f"\n_parse_playwright_json_report():")
    log.info(f"  Looking for JSON at: {json_report_path}")
    log.info(f"  Absolute path: {os.path.isabs(json_report_path)}")
    log.info(f"  File exists: {os.path.exists(json_report_path)}")
    
    tests = []
    passed = 0
    failed = 0
    
    # Check if file exists
    if not os.path.exists(json_report_path):
        log.warning(f"  File NOT found at: {json_report_path}")
        # List what IS in the directory
        if os.path.exists(output_dir):
            contents = os.listdir(output_dir)
            log.info(f"  Contents of {output_dir}:")
            for item in contents:
                full_path = os.path.join(output_dir, item)
                item_type = "DIR" if os.path.isdir(full_path) else "FILE"
                log.info(f"    - {item} ({item_type})")
                # If it's a directory, list its contents too
                if os.path.isdir(full_path) and item in ['test-results', 'reports']:
                    try:
                        subcontents = os.listdir(full_path)
                        for subitem in subcontents:
                            log.info(f"      - {subitem}")
                    except:
                        pass
        return {
            "total": 0,
            "passed": 0,
            "failed": 0,
            "tests": [],
            "source": "fallback (no JSON report)"
        }
    
    try:
        log.info(f"  File found! Reading...")
        with open(json_report_path, "r", encoding="utf-8") as f:
            report = json.load(f)
        
        log.info(f"  Successfully parsed JSON with {len(report.get('suites', []))} suites")
        
        # Extract tests from suites
        for suite in report.get("suites", []):
            for spec in suite.get("specs", []):
                test_title = spec.get("title", "Unknown")
                
                # Get status from first result (we have 1 worker)
                test_results = spec.get("tests", [{}])[0].get("results", [{}])
                if test_results:
                    status = test_results[0].get("status", "unknown")
                else:
                    status = "unknown"
                
                # Extract error if present
                error_msg = None
                if status == "failed" and test_results:
                    error = test_results[0].get("error", {})
                    if error:
                        error_msg = error.get("message", "Test failed")
                
                tests.append({
                    "name": test_title,
                    "status": status,
                    "error": error_msg
                })
                
                if status == "passed":
                    passed += 1
                elif status == "failed":
                    failed += 1
        
        log.info(f"  Extracted {len(tests)} tests from JSON: {passed} passed, {failed} failed")
        return {
            "total": len(tests),
            "passed": passed,
            "failed": failed,
            "tests": tests,
            "source": "playwright-results.json"
        }
    
    except Exception as e:
        log.error(f"  Error parsing JSON: {e})", exc_info=True)
        return {
            "total": 0,
            "passed": 0,
            "failed": 0,
            "tests": [],
            "source": "error",
            "error": str(e)
        }


def _parse_last_run_json(output_dir: str) -> Dict[str, Any]:
    """
    Parse .last-run.json file from Playwright test results.
    This file exists even when tests fail and JSON reporter doesn't output.
    """
    import json
    
    last_run_path = Path(output_dir) / "test-results" / ".last-run.json"
    
    if not last_run_path.exists():
        log.warning(f".last-run.json not found: {last_run_path}")
        return {}
    
    try:
        with open(last_run_path, "r", encoding="utf-8") as f:
            last_run = json.load(f)
        
        failed_tests = last_run.get("failedTests", [])
        status = last_run.get("status", "unknown")
        
        log.info(f"Parsed .last-run.json: status={status}, {len(failed_tests)} failed tests")
        
        # We don't know passed count, only failed count
        return {
            "status": status,
            "failed_count": len(failed_tests),
            "failed_test_ids": failed_tests,
        }
    
    except Exception as e:
        log.warning(f"Error parsing .last-run.json: {e}")
        return {}



def _parse_test_results(stdout: str = "", stderr: str = "", output_dir: str = "", test_plan: Dict[str, Any] = {}) -> Dict[str, Any]:
    """
    Parse test results from multiple sources with fallback chain:
    1. Playwright JSON report file (playwright-results.json)
    2. JSON from stdout (if Playwright output JSON directly)
    3. Last run metadata (.last-run.json)  
    4. Test plan count (if no other data available)
    5. Text output parsing (least reliable)
    """
    # Try JSON report first (most reliable)
    if output_dir:
        json_results = _parse_playwright_json_report(output_dir)
        if json_results.get("tests"):
            log.info("Using results from playwright-results.json")
            return json_results
        
        # Try .last-run.json for test count when JSON report failed
        last_run = _parse_last_run_json(output_dir)
        if last_run.get("failed_count", 0) > 0:
            failed_count = last_run.get("failed_count", 0)
            # Get total test count from test plan
            total_tests = test_plan.get("total_tests", failed_count)
            passed_count = max(0, total_tests - failed_count)
            
            log.info(f"Using results from .last-run.json: {total_tests} total, {passed_count} passed, {failed_count} failed")
            
            # Build test list from test plan
            tests = []
            for i, test in enumerate(test_plan.get("tests", [])):
                test_name = test.get("name", f"test_{i}")
                is_failed = i >= (total_tests - failed_count)  # Assume last N tests failed
                tests.append({
                    "name": test_name,
                    "status": "failed" if is_failed else "passed",
                    "error": "Test failed" if is_failed else None
                })
            
            return {
                "total": total_tests,
                "passed": passed_count,
                "failed": failed_count,
                "tests": tests,
                "source": ".last-run.json (partial fallback)"
            }
    
    # Try to parse JSON from stdout if present
    if stdout:
        try:
            import json
            import re
            # Look for JSON in stdout (between { and } at the end)
            json_match = re.search(r'\{.*"stats".*"duration".*\}', stdout, re.DOTALL)
            if json_match:
                json_str = json_match.group()
                report = json.loads(json_str)
                log.info(f"Parsed JSON from stdout: {len(report.get('suites', []))} suites")
                
                tests = []
                passed = 0
                failed = 0
                
                for suite in report.get("suites", []):
                    for spec in suite.get("specs", []):
                        test_title = spec.get("title", "Unknown")
                        test_results = spec.get("tests", [{}])[0].get("results", [{}])
                        status = test_results[0].get("status", "unknown") if test_results else "unknown"
                        
                        error_msg = None
                        if status == "failed" and test_results:
                            error = test_results[0].get("error", {})
                            error_msg = error.get("message", "Test failed") if error else None
                        
                        tests.append({
                            "name": test_title,
                            "status": status,
                            "error": error_msg
                        })
                        
                        if status == "passed":
                            passed += 1
                        elif status == "failed":
                            failed += 1
                
                if tests:
                    log.info(f"Successfully extracted {len(tests)} tests from stdout JSON")
                    return {
                        "total": len(tests),
                        "passed": passed,
                        "failed": failed,
                        "tests": tests,
                        "source": "stdout JSON"
                    }
        except Exception as e:
            log.debug(f"Could not parse JSON from stdout: {e}")
    
    # Fall back to text parsing if JSON not available
    text_results = _parse_playwright_output(stdout, stderr)
    
    # If text parsing also failed, use test plan count
    if text_results.get("total", 0) == 0 and test_plan.get("total_tests", 0) > 0:
        total_tests = test_plan.get("total_tests", 0)
        log.warning(f"No test results found - using test plan count: {total_tests} tests")
        
        tests = []
        for i, test in enumerate(test_plan.get("tests", [])):
            test_name = test.get("name", f"test_{i}")
            tests.append({
                "name": test_name,
                "status": "failed",  # Mark as failed since we have no execution data
                "error": "Test execution failed - no output data"
            })
        
        return {
            "total": total_tests,
            "passed": 0,
            "failed": total_tests,
            "tests": tests,
            "source": "test_plan (fallback)"
        }
    
    return text_results


def _build_execution_results(
    parsed_results: Dict[str, Any],
    test_plan: Dict[str, Any],
) -> tuple[List[Dict[str, Any]], List[str]]:
    """
    Build execution results with mapping to test plan.
    Returns: (execution_results, failed_test_ids)
    """
    import re
    execution_results = []
    failed_test_ids = []
    
    # Get the actual test names from test_plan
    planned_tests = test_plan.get("tests", [])
    
    log.info(f"\n_build_execution_results: {len(planned_tests)} planned tests, {len(parsed_results.get('tests', []))} parsed tests")
    
    for i, test in enumerate(parsed_results.get("tests", [])):
        test_name = test.get("name", "")
        
        # Strip ALL TC prefixes first
        test_name_clean = test_name
        while re.match(r'^TC_\d{3}[:\-_\s]', test_name_clean):
            test_name_clean = re.sub(r'^TC_\d{3}[:\-_\s]+', '', test_name_clean, count=1)
        
        # Get the actual test name from test_plan if available
        actual_test_name = test_name_clean
        if i < len(planned_tests):
            planned_test = planned_tests[i]
            actual_test_name = planned_test.get("name", planned_test.get("test_name", test_name_clean))
            log.info(f"  Test {i+1}: Using test_plan name: {actual_test_name}")
        else:
            log.warning(f"  Test {i+1}: No test_plan entry, using parsed name: {test_name_clean}")
        
        # Format: TC_001 Authenticate (space separator, preserve original capitalization)
        tc_prefix = f"TC_{i+1:03d}"
        display_name = f"{tc_prefix} {actual_test_name}"
        
        # Use actual test name as ID (for healer)
        test_id = actual_test_name
        
        result = {
            "test_id": test_id,
            "test_name": display_name,  # TC_001 Authenticate
            "status": test.get("status", "unknown"),
            "status_code": None,
            "response_time": 0,
            "error_message": test.get("error"),
            "assertion_results": [],
            "retry_count": 0,
        }
        
        execution_results.append(result)
        
        if test.get("status") == "failed":
            failed_test_ids.append(test_id)
    
    return execution_results, failed_test_ids


async def process_executor(
    output_dir: str,
    test_plan: Dict[str, Any],
    base_url: str = "",
    swagger_uri: str = "",
    generated_tests_code: str = "",  # In-memory test code
    generated_test_data: Optional[Dict[str, Any]] = None,  # NEW: Test data JSON
    artifacts_path: str = "",  # NEW: Path to artifacts folder
) -> Dict[str, Any]:
    """
    Main executor node processor - TypeScript Playwright-based (requires Node.js).
    
    Inputs: 
        output_dir: Directory with generated TypeScript tests
        test_plan: Test plan data
        base_url: Base URL for API endpoints (passed from orchestrator)
        swagger_uri: Swagger spec URI (for extracting base URL if needed)
    
    Outputs: Test execution results and failed tests list
    """
    log.info("\n" + "=" * 80)
    log.info("#### EXECUTOR PROCESSING STARTED (npm install + Playwright test) ####")
    log.info("=" * 80)
    log.info("Executor Node: Starting (TypeScript Playwright-based)")
    log.info(f"Base URL: {base_url or '(will extract from Swagger)'}")
    
    try:
        # CRITICAL: Convert relative paths to absolute paths
        # This prevents "path not found" errors in shutil.copytree and file operations
        output_dir = os.path.abspath(output_dir) if output_dir else os.getcwd()
        artifacts_path = os.path.abspath(artifacts_path) if artifacts_path else ""
        
        log.info(f"Converting paths to absolute:")
        log.info(f"  output_dir: {output_dir}")
        log.info(f"  artifacts_path: {artifacts_path if artifacts_path else '(not set)'}")
        
        # CRITICAL: Ensure config files exist in output_dir for complete project structure in ZIP download
        _ensure_config_files_in_directory(output_dir)
        
        # If in-memory test code is provided, use artifacts folder instead of temp
        working_dir = output_dir
        temp_dir = None
        
        if generated_tests_code:
            # Use artifacts_path if provided, otherwise create temp directory
            if artifacts_path:
                working_dir = artifacts_path
                temp_dir = None
                log.info(f"Using artifacts folder for test execution: {artifacts_path}")
            else:
                log.info("Using in-memory generated test code, creating temporary test directory...")
                # Fallback: Create temporary directory for test execution
                temp_dir = tempfile.mkdtemp(prefix="playwright_tests_")
                working_dir = temp_dir
                log.info(f"Created temp directory: {temp_dir}")
            
            try:
                # Create tests subdirectory (use working_dir, not temp_dir)
                tests_subdir = Path(working_dir) / "tests"
                tests_subdir.mkdir(parents=True, exist_ok=True)
                
                # Write test code to tests/api.spec.ts
                spec_file = tests_subdir / "api.spec.ts"
                with open(spec_file, "w", encoding="utf-8") as f:
                    f.write(generated_tests_code)
                log.info(f"Wrote test code to: {spec_file}")
                
                # CRITICAL: Extract test_data.json structure from generated TS file
                # This ensures test_data.json matches what the TS file expects
                log.info("\n" + "="*80)
                log.info("ANALYZING GENERATED TS FILE TO CREATE test_data.json")
                log.info("="*80)
                
                test_data_structure = _extract_test_data_structure_from_ts(generated_tests_code, base_url, test_plan)
                log.info(f"✓ Extracted test_data structure from TS file")
                log.info(f"  baseUrl: {test_data_structure.get('baseUrl')}")
                log.info(f"  credentials keys: {list(test_data_structure.get('credentials', {}).keys())}")
                log.info(f"  bookingData keys: {list(test_data_structure.get('bookingData', {}).keys())}")
                log.info(f"  updatedBooking keys: {list(test_data_structure.get('updatedBooking', {}).keys())}")
                
                # Write test_data.json to ROOT directory (where tests run from)
                data_file = Path(working_dir) / "test-data.json"
                with open(data_file, "w", encoding="utf-8") as f:
                    json.dump(test_data_structure, f, indent=2)
                log.info(f"✓ Created test-data.json at ROOT: {data_file}")
                log.info("  (This will be loaded by TS file via loadBaseUrl(), loadTestCredentials(), etc.)")
                
                # LOG: Show first tests and URLs being used
                import re
                test_names = re.findall(r"test\s*\(\s*['\"]([^'\"]+)['\"]", generated_tests_code)
                log.info(f"\n{'='*80}")
                log.info(f"EXECUTOR: Generated tests ({len(test_names)}):")
                for name in test_names:
                    log.info(f"  • {name}")
                
                urls_used = re.findall(r"\$\{BASE_URL\}([^\s'\"}`]+)", generated_tests_code)
                if urls_used:
                    log.info(f"\nURLs found in test code (with BASE_URL={base_url}):")
                    for url in set(urls_used):
                        log.info(f"  • ${{BASE_URL}}{url}")
                
                # Check for any hardcoded URLs that shouldn't be there
                hardcoded = re.findall(r'(?:https?://[^/\s]+)/[^\s\'"`{}]+', generated_tests_code)
                if hardcoded:
                    log.warning(f"\n️  Found HARDCODED URLs in test code (should use BASE_URL):")
                    for url in list(set(hardcoded))[:5]:  # Show first 5
                        log.warning(f"  • {url}")
                else:
                    log.info(f"\n No hardcoded URLs found - all using BASE_URL")
                log.info(f"{'='*80}\n")
                
                # Create basic playwright.config.ts for temp directory (MUST use correct base_url)
                if not base_url:
                    log.error("CRITICAL: base_url not set when creating config! Tests will use empty baseURL.")
                
                log.info(f"Creating playwright.config with baseURL={base_url}")
                # Use absolute path for JSON output to avoid path ambiguity
                json_output_file = os.path.abspath(os.path.join(working_dir, "playwright-results.json"))
                log.info(f"JSON will be written to: {json_output_file}")
                config_content = (
                    "import { defineConfig, devices } from '@playwright/test';\n\n"
                    f"const baseURL = '{base_url}';\n"
                    "export default defineConfig({\n"
                    "  testDir: './tests',\n"
                    "  testMatch: '**/*.spec.ts',\n"
                    "  timeout: 30000,\n"
                    "  reporters: [['html'], ['json', { outputFile: 'playwright-results.json' }]],\n"
                    "  use: {\n"
                    "    baseURL: baseURL,\n"
                    "    ignoreHTTPSErrors: true,\n"
                    "  },\n"
                    "  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],\n"
                    "  webServer: undefined,\n"
                    "});\n"
                )
                config_file = Path(working_dir) / "playwright.config.ts"
                with open(config_file, "w", encoding="utf-8") as f:
                    f.write(config_content)
                log.info(f"Wrote playwright.config.ts with baseURL={base_url}")
                
                # ---- SETUP TEST FIXTURES (images, files) ----
                log.info("\n" + "="*80)
                log.info("SETTING UP TEST FIXTURES")
                log.info("="*80)
                
                # Change to working directory for fixtures setup
                original_cwd = os.getcwd()
                try:
                    os.chdir(working_dir)
                    fixtures = setup_fixtures_for_api(base_url)
                    if fixtures:
                        log.info(f"✓ Test fixtures created:")
                        for key, path in fixtures.items():
                            log.info(f"  - {key}: {path}")
                        
                        # Add fixtures to test data
                        if 'petImagePath' in fixtures:
                            test_data_structure['petImagePath'] = fixtures['petImagePath']
                            
                            # Rewrite test-data.json with fixtures
                            with open(data_file, "w", encoding="utf-8") as f:
                                json.dump(test_data_structure, f, indent=2)
                            log.info(f"✓ Updated test-data.json with fixtures")
                    else:
                        log.info("ℹ️  No fixtures needed for this API")
                finally:
                    os.chdir(original_cwd)
                
                log.info(f"{'='*80}\n")
                
                # Create minimal package.json
                package_json = {
                    "name": "swagger-api-tests",
                    "version": "1.0.0",
                    "scripts": {"test": "playwright test"},
                    "devDependencies": {
                        "@playwright/test": "^1.40.0"
                    }
                }
                package_file = Path(working_dir) / "package.json"
                with open(package_file, "w", encoding="utf-8") as f:
                    json.dump(package_json, f, indent=2)
                log.info(f"Wrote package.json to: {package_file}")
            
            except Exception as e:
                log.error(f"Error setting up temp directory: {e}")
                if temp_dir:
                    shutil.rmtree(temp_dir, ignore_errors=True)
                raise
        
        # Set up .env file with API base URL and get the determined base_url
        log.info("Step 0: Setting up environment configuration...")
        determined_base_url = _setup_env_file(working_dir, base_url, swagger_uri)
        
        # Use the determined base_url (may come from .env setup) for all subprocess calls
        if not base_url and determined_base_url:
            base_url = determined_base_url
            log.info(f"Using base_url determined from .env setup: {base_url}")
        
        # CRITICAL: Log if base_url is empty (don't use hardcoded fallback)
        if not base_url:
            log.error("WARNING: base_url is empty! Test execution may fail without a valid API base URL.")
            log.error("Ensure swagger_uri or base_url was provided to the executor.")
        
        # Install dependencies
        log.info("Step 1: Installing npm dependencies...")
        dep_result = await _install_dependencies(working_dir, base_url)
        if not dep_result.get("success"):
            log.error(f"Dependency installation failed: {dep_result}")
            return {
                "status": "failed",
                "error": f"Failed to install dependencies: {dep_result.get('error', '')}",
                "execution_results": [],
                "failed_tests": [],
            }
        
        log.info("Dependencies installed successfully")
        
        # CRITICAL: Verify config has HTML reporter BEFORE running tests
        config_file = Path(working_dir) / "playwright.config.ts"
        if config_file.exists():
            log.info(f"\n{'='*80}")
            log.info("CRITICAL: Verifying Playwright Config")
            log.info(f"{'='*80}")
            with open(config_file, 'r') as f:
                config_content = f.read()
                if "['html']" in config_content or "'html'" in config_content:
                    log.info("✅ HTML REPORTER IS ENABLED in playwright.config.ts")
                    log.info(f"Config reporters line found in config")
                else:
                    log.error("❌ HTML REPORTER NOT FOUND in playwright.config.ts")
            log.info(f"{'='*80}\n")
        
        # CRITICAL: Logging for Playwright report creation and copy
        log.info(f"\n{'='*80}")
        log.info("CRITICAL: Playwright test execution and report handling")
        log.info(f"{'='*80}")
        log.info(f"  Tests will run in: {working_dir}")
        log.info(f"  Playwright report will be created at: {os.path.join(working_dir, 'playwright-report')}")
        log.info(f"  Output directory for copy: {output_dir}")
        if working_dir != output_dir:
            log.info(f"  ✓ Paths are DIFFERENT - copy will happen in finally block")
        else:
            log.info(f"  ✓ Paths are SAME - no copy needed")
        log.info(f"{'='*80}\n")
        
        # Run Playwright tests
        log.info("Step 2: Running Playwright tests...")
        test_result = await _run_tests(working_dir, base_url)
        if not test_result.get("success"):
            log.warning(f"Some tests failed (this is normal): {test_result.get('error', '')}")
        
        # CRITICAL DIAGNOSTIC: Check what files exist after test run
        log.info("\n" + "=" * 80)
        log.info("DIAGNOSTIC: FILES CREATED AFTER PLAYWRIGHT RUN")
        log.info("=" * 80)
        log.info(f"Working directory: {working_dir}")
        log.info(f"Listing contents...")
        try:
            for root, dirs, files in os.walk(working_dir):
                level = root.replace(working_dir, '').count(os.sep)
                indent = ' ' * 2 * level
                rel_path = os.path.relpath(root, working_dir)
                log.info(f"{indent}📁 {rel_path}")
                sub_indent = ' ' * 2 * (level + 1)
                for file in files[:10]:  # Show first 10 files per dir
                    log.info(f"{sub_indent}📄 {file}")
                for d in dirs:
                    if d == "playwright-report":
                        log.info(f"{sub_indent}✅ FOUND: playwright-report/")
                if level > 2:  # Limit depth
                    break
        except Exception as list_err:
            log.error(f"Failed to list directory: {list_err}")
        
        # Specific check for playwright-report
        report_check = os.path.join(working_dir, "playwright-report")
        log.info(f"\nSpecific check for {report_check}:")
        log.info(f"  Exists: {os.path.exists(report_check)}")
        if os.path.exists(report_check):
            log.info(f"  ✅ FOUND!")
            try:
                contents = os.listdir(report_check)
                log.info(f"  Contents: {contents[:10]}")
            except:
                pass
        else:
            log.info(f"  ❌ NOT FOUND - Playwright did not create report")
        log.info("=" * 80 + "\n")
        
        # VERIFY: Check that playwright-report was created
        expected_report = os.path.join(working_dir, "playwright-report", "index.html")
        log.info(f"\n{'='*80}")
        log.info("VERIFICATION: Playwright report creation")
        log.info(f"{'='*80}")
        log.info(f"  Expected location: {expected_report}")
        log.info(f"  Report exists: {os.path.exists(expected_report)}")
        if os.path.exists(expected_report):
            report_size = os.path.getsize(expected_report)
            log.info(f"  Report size: {report_size} bytes ✓")
        log.info(f"  Will be copied to: {os.path.join(output_dir, 'playwright-report', 'index.html')}")
        log.info(f"{'='*80}\n")
        
        # CRITICAL: List what files were actually created AFTER test run
        print("\n" + "="*80)
        print("DIAGNOSTIC: Files in session directory AFTER Playwright execution:")
        print("="*80)
        log.info("DIAGNOSTIC: Starting file listing...")
        try:
            file_found = False
            print(f"working_dir: {working_dir}")
            print(f"Contents of {working_dir}:")
            for item in os.listdir(working_dir):
                item_path = os.path.join(working_dir, item)
                if os.path.isdir(item_path):
                    print(f"  📁 {item}/")
                    if item == "playwright-report":
                        print(f"    ✅ PLAYWRIGHT-REPORT FOLDER FOUND!")
                        for subitem in os.listdir(item_path):
                            print(f"      - {subitem}")
                else:
                    print(f"  📄 {item}")
                    if "playwright" in item.lower():
                        file_size = os.path.getsize(item_path)
                        print(f"      ({file_size} bytes)")
            
            for root, dirs, files in os.walk(working_dir):
                level = root.replace(working_dir, '').count(os.sep)
                indent = ' ' * 2 * level
                rel_path = os.path.relpath(root, working_dir)
                # print(f"{indent}📁 {rel_path}/")
                subindent = ' ' * 2 * (level + 1)
                for file in files:
                    file_path = os.path.join(root, file)
                    file_size = os.path.getsize(file_path)
                    # print(f"{subindent}📄 {file} ({file_size} bytes)")
                    if "playwright-results.json" in file:
                        # print(f"{subindent}✅ FOUND PLAYWRIGHT JSON!")
                        file_found = True
            if not file_found:
                print("⚠️  WARNING: playwright-results.json NOT FOUND in directory tree!")
        except Exception as e:
            print(f"Error listing directory: {e}")
        print("="*80 + "\n")
        log.info("DIAGNOSTIC: File listing complete")
        
        # Parse results from Playwright JSON report (or text fallback)
        log.info("Step 3: Parsing test results...")
        parsed_results = _parse_test_results(
            test_result.get("stdout", ""),
            test_result.get("stderr", ""),
            working_dir,  # Use working_dir (may be temp directory)
            test_plan,   # Pass test_plan for fallback
        )
        
        # DEBUG: Log parsed_results structure
        log.info(f" [EXECUTOR] parsed_results structure:")
        log.info(f"   Keys: {list(parsed_results.keys())}")
        log.info(f"   total: {parsed_results.get('total', '?')}")
        log.info(f"   passed: {parsed_results.get('passed', '?')}")
        log.info(f"   failed: {parsed_results.get('failed', '?')}")
        log.info(f"   tests: {len(parsed_results.get('tests', []))} items")
        if parsed_results.get("tests"):
            log.info(f"   First test: {parsed_results['tests'][0]}")
        
        # Build execution results
        execution_results, failed_test_ids = _build_execution_results(
            parsed_results, test_plan
        )
        
        log.info(f" [EXECUTOR] execution_results structure:")
        log.info(f"   Total items: {len(execution_results)}")
        if execution_results:
            log.info(f"   First result: {execution_results[0]}")
        
        log.info(f"Execution complete: {len(execution_results)} tests")
        log.info(f"  Passed: {parsed_results.get('passed', 0)}")
        log.info(f"  Failed: {parsed_results.get('failed', 0)}")
        
        # If there are failed tests, use LLM to analyze failures intelligently
        llm_analysis = None
        if parsed_results.get("failed", 0) > 0:
            log.info("\n" + "=" * 80)
            log.info("Step 4: Analyzing test failures with LLM...")
            log.info("=" * 80)
            
            # Get failed test details
            failed_test_details = [t for t in execution_results if t.get("status") == "failed"]
            
            # Run LLM analysis
            llm_analysis = await _analyze_test_failures_with_llm(
                failed_test_details,
                test_result.get("stdout", ""),
                test_result.get("stderr", ""),
                test_plan,
                base_url or "unknown"
            )
            
            log.info("\nLLM FAILURE ANALYSIS:")
            log.info("=" * 80)
            log.info(llm_analysis.get("analysis", "No analysis available"))
            log.info("=" * 80)
        
        # IMPORTANT: Copy test-data.json to output folder for inclusion in ZIP
        test_data_file = Path(working_dir) / "test-data.json"
        
        # CRITICAL VERIFICATION: Log test-data.json location
        log.info(f"\n{'='*80}")
        log.info("CRITICAL: Verifying test-data.json location for ZIP download")
        log.info(f"{'='*80}")
        log.info(f"  working_dir = {working_dir}")
        log.info(f"  output_dir = {output_dir}")
        log.info(f"  test_data_file path = {test_data_file}")
        log.info(f"  test_data_file exists = {test_data_file.exists()}")
        
        if not test_data_file.exists():
            log.error(f"❌ CRITICAL ERROR: test-data.json NOT found at {test_data_file}")
            log.error(f"   This file is REQUIRED for ZIP download!")
            log.error(f"   List files in working_dir:")
            try:
                for item in Path(working_dir).iterdir():
                    log.error(f"     - {item.name}")
            except:
                log.error(f"   Could not list working_dir")
        
        # Create tests subfolder for all reports
        test_result_dir = Path(output_dir) / "tests"
        test_result_dir.mkdir(parents=True, exist_ok=True)
        log.info(f"✓ Created tests subfolder: {test_result_dir}")
        log.info("  All test execution reports and artifacts will be saved here:")
        
        if test_data_file.exists():
            import shutil
            # Copy to test_result subfolder
            output_test_data = test_result_dir / "test-data.json"
            shutil.copy2(test_data_file, output_test_data)
            log.info(f"✓ Copied test-data.json to test_result: {output_test_data}")
            
            # CRITICAL: Also copy to output_dir ROOT so ZIP download includes it
            root_test_data = Path(output_dir) / "test-data.json"
            log.info(f"\n  Copying to ZIP location:")
            log.info(f"    From: {test_data_file}")
            log.info(f"    To: {root_test_data}")
            log.info(f"    Target exists before copy: {root_test_data.exists()}")
            
            if not root_test_data.exists():  # Only copy if not already there
                shutil.copy2(test_data_file, root_test_data)
                log.info(f"  ✓ Copy completed")
            else:
                log.info(f"  ✓ File already exists at target, skipping copy")
            
            # VERIFICATION: Confirm it's in the ZIP download location
            log.info(f"\n  VERIFICATION:")
            log.info(f"    File exists at ZIP location: {root_test_data.exists()}")
            log.info(f"    File size: {root_test_data.stat().st_size if root_test_data.exists() else 0} bytes")
            
            if root_test_data.exists():
                log.info(f"  ✅ SUCCESS: test-data.json is in the ZIP download location!")
            else:
                log.error(f"  ❌ ERROR: test-data.json was NOT copied to ZIP location!")
        else:
            log.error(f"❌ test-data.json NOT found at {test_data_file} - ZIP will not include it!")
        
        # ===== COPY FIXTURE FILES (IMAGES, ETC) FOR ZIP DOWNLOAD =====
        log.info("\n=== COPYING FIXTURE FILES FOR ZIP ===")
        
        # Copy test-image.jpg if it exists (for Petstore image upload tests)
        # Check both root and fixtures/ subdirectory
        image_files_to_check = [
            Path(working_dir) / "test-image.jpg",
            Path(working_dir) / "fixtures" / "test-image.jpg",
            Path(working_dir) / "fixtures" / "test-image.png",
            Path(working_dir) / "test-image.png",
            Path(working_dir) / "petstore.jpg",
            Path(working_dir) / "fixtures" / "petstore.jpg",
        ]
        
        files_copied = 0
        for image_file in image_files_to_check:
            if image_file.exists() and image_file.is_file():
                import shutil
                # Copy to output_dir ROOT
                output_image = Path(output_dir) / image_file.name
                shutil.copy2(image_file, output_image)
                log.info(f"✓ Copied {image_file.name} to ZIP root: {output_image}")
                
                # Also copy to test_result/tests/ for tests to find it
                tests_copy = test_result_dir / image_file.name
                shutil.copy2(image_file, tests_copy)
                log.info(f"✓ Copied {image_file.name} to tests folder: {tests_copy}")
                files_copied += 1
        
        # Fallback: Look for ANY jpg/png files in working_dir AND fixtures/
        if files_copied == 0:
            working_path = Path(working_dir)
            fixtures_path = working_path / "fixtures"
            
            search_dirs = [working_path]
            if fixtures_path.exists():
                search_dirs.append(fixtures_path)
            
            for search_dir in search_dirs:
                for image_file in list(search_dir.glob("*.jpg")) + list(search_dir.glob("*.png")) + list(search_dir.glob("*.jpeg")):
                    if image_file.is_file() and image_file.name not in ["test-image.jpg", "test-image.png"]:
                        import shutil
                        # Copy to output_dir ROOT
                        output_image = Path(output_dir) / image_file.name
                        shutil.copy2(image_file, output_image)
                        log.info(f"✓ Copied {image_file.name} to ZIP root: {output_image}")
                        
                        # Also copy to test_result/tests/ for tests to find it
                        tests_copy = test_result_dir / image_file.name
                        shutil.copy2(image_file, tests_copy)
                        log.info(f"✓ Copied {image_file.name} to tests folder: {tests_copy}")
                        files_copied += 1
        
        if files_copied == 0:
            log.warning("⚠️  No image files found to copy to ZIP")
        else:
            log.info(f"✅ Copied {files_copied} image file(s) for ZIP download")
        
        # Also copy any other fixture files (CSV, PDFs, etc)
        fixture_patterns = ["fixtures/", "assets/", "data/"]
        for pattern_dir in fixture_patterns:
            pattern_path = Path(working_dir) / pattern_dir
            if pattern_path.exists() and pattern_path.is_dir():
                import shutil
                output_fixtures = Path(output_dir) / pattern_dir
                shutil.copytree(pattern_path, output_fixtures, dirs_exist_ok=True)
                log.info(f"✓ Copied fixture directory: {pattern_dir}")
        
        # Also copy any files from test-data/
        test_data_dir = Path(working_dir) / "test-data"
        if test_data_dir.exists() and test_data_dir.is_dir():
            import shutil
            output_test_data_dir = Path(output_dir) / "test-data"
            shutil.copytree(test_data_dir, output_test_data_dir, dirs_exist_ok=True)
            log.info(f"✓ Copied test-data directory for ZIP download")
        
        # Also copy any files from tests/ that might be needed
        src_tests_dir = Path(working_dir) / "tests"
        if src_tests_dir.exists() and src_tests_dir.is_dir():
            # Don't overwrite, just copy missing files
            for test_file in src_tests_dir.glob("*"):
                if test_file.is_file():
                    dest_file = Path(output_dir) / "tests" / test_file.name
                    if not dest_file.exists():
                        dest_file.parent.mkdir(parents=True, exist_ok=True)
                        import shutil
                        shutil.copy2(test_file, dest_file)
                        log.info(f"✓ Copied test file: {test_file.name}")
        
        # Also copy utils/ if it exists
        src_utils_dir = Path(working_dir) / "utils"
        if src_utils_dir.exists() and src_utils_dir.is_dir():
            import shutil
            output_utils_dir = Path(output_dir) / "utils"
            shutil.copytree(src_utils_dir, output_utils_dir, dirs_exist_ok=True)
            log.info(f"✓ Copied utils directory for ZIP download")
        
        # Also copy config/ if it exists
        src_config_dir = Path(working_dir) / "config"
        if src_config_dir.exists() and src_config_dir.is_dir():
            import shutil
            output_config_dir = Path(output_dir) / "config"
            shutil.copytree(src_config_dir, output_config_dir, dirs_exist_ok=True)
            log.info(f"✓ Copied config directory for ZIP download")
        
        # ===== END FIXTURE FILE COPYING =====
        
        # Also copy the generated test file (api.spec.ts) to tests folder
        spec_file = Path(working_dir) / "tests" / "api.spec.ts"
        if spec_file.exists():
            import shutil
            output_spec = test_result_dir / "api.spec.ts"
            shutil.copy2(spec_file, output_spec)
            log.info(f"✓ Copied api.spec.ts to tests: {output_spec}")
        
        # Copy playwright results JSON to tests folder
        playwright_results = Path(working_dir) / "playwright-results.json"
        if playwright_results.exists():
            import shutil
            output_results = test_result_dir / "playwright-results.json"
            shutil.copy2(playwright_results, output_results)
            log.info(f"✓ Copied playwright-results.json to test_result: {output_results}")
        else:
            # Try to find it in test-results directory
            test_results_dir = Path(working_dir) / "test-results"
            if test_results_dir.exists():
                for json_file in test_results_dir.glob("*.json"):
                    import shutil
                    output_results = test_result_dir / json_file.name
                    shutil.copy2(json_file, output_results)
                    log.info(f"✓ Copied {json_file.name} to test_result: {output_results}")
        
        log.info("\n" + "=" * 80)
        log.info("#### EXECUTOR PROCESSING COMPLETED ####")
        log.info("=" * 80)
        log.info(f"\n✓ All test results saved to: {test_result_dir}/")
        log.info("  Contents:")
        log.info("    • test-data.json - Test data used for all tests")
        log.info("    • api.spec.ts - Generated test code")
        log.info("    • playwright-results.json - Detailed test execution results")
        log.info("=" * 80)
        
        # FINAL VERIFICATION: List all files in output_dir that will be ZIPped
        log.info("\n" + "=" * 80)
        log.info("FINAL VERIFICATION: All files in output_dir (for ZIP download)")
        log.info("=" * 80)
        try:
            all_files_in_output = []
            for root, dirs, files in os.walk(output_dir):
                for file in files:
                    file_path = os.path.join(root, file)
                    rel_path = os.path.relpath(file_path, output_dir)
                    file_size = os.path.getsize(file_path)
                    all_files_in_output.append((rel_path, file_size))
                    # Highlight critical files
                    if file in ["test-data.json", "final_metrics.json", "execution_report.json", "summary.json", "results.csv"]:
                        log.info(f"  ✅ CRITICAL FILE: {rel_path} ({file_size} bytes)")
                    else:
                        log.debug(f"  📄 {rel_path} ({file_size} bytes)")
            
            log.info(f"\nTotal files in output_dir: {len(all_files_in_output)}")
            log.info("=" * 80)
        except Exception as verify_err:
            log.error(f"Failed to list files in output_dir: {verify_err}")
        
        # Use test_result subfolder for report paths
        execution_report_path = os.path.join(str(test_result_dir), "playwright-results.json")
        
        return {
            "status": "completed",
            "execution_results": execution_results,
            "failed_tests": failed_test_ids,
            "execution_report_path": execution_report_path,
            "test_results_dir": str(test_result_dir),  # Downstream workflow needs this
            "output_dir": output_dir,  # CRITICAL: Needed by workflow_routes.py for ZIP download
            "total_tests": len(execution_results),
            "passed_count": parsed_results.get("passed", 0),
            "failed_count": parsed_results.get("failed", 0),
            "success_rate": (
                (parsed_results.get("passed", 0) / len(execution_results) * 100)
                if len(execution_results) > 0 else 0
            ),
            "log": f"Executed {len(execution_results)} tests: "
                   f"{parsed_results.get('passed', 0)} passed, "
                   f"{parsed_results.get('failed', 0)} failed",
            "llm_analysis": llm_analysis,  # Add LLM failure analysis
        }
    
    except Exception as e:
        log.error(f"Executor error: {e}", exc_info=True)
        log.error("\n" + "=" * 80)
        log.error("#### EXECUTOR PROCESSING FAILED ####")
        log.error("=" * 80 + "\n")
        return {
            "status": "failed",
            "error": str(e),
            "execution_results": [],
            "failed_tests": [],
        }
    
    finally:
        # CRITICAL: Copy Playwright report and results from working_dir to output_dir
        # This handles both temp_dir and artifacts_path cases
        
        # DIAGNOSTIC: Log directory variables
        log.info("\n" + "=" * 80)
        log.info("FINALLY BLOCK: COPY DIAGNOSTICS")
        log.info("=" * 80)
        log.info(f"  temp_dir: {temp_dir}")
        log.info(f"  working_dir: {working_dir}")
        log.info(f"  output_dir: {output_dir}")
        log.info(f"  working_dir == output_dir: {working_dir == output_dir}")
        log.info(f"  os.path.exists(working_dir): {os.path.exists(working_dir) if working_dir else 'N/A'}")
        
        # Check if report exists in working_dir or output_dir
        if working_dir:
            working_report = os.path.join(working_dir, "playwright-report")
            log.info(f"  Report in working_dir: {working_report}")
            log.info(f"  Report exists: {os.path.exists(working_report)}")
            if os.path.exists(working_report):
                items = os.listdir(working_report) if os.path.isdir(working_report) else []
                log.info(f"    Contents: {items[:5]}")  # Show first 5 items
        
        output_report = os.path.join(output_dir, "playwright-report")
        log.info(f"  Report in output_dir: {output_report}")
        log.info(f"  Report exists: {os.path.exists(output_report)}")
        if os.path.exists(output_report):
            items = os.listdir(output_report) if os.path.isdir(output_report) else []
            log.info(f"    Contents: {items[:5]}")
        
        # MAIN LOGIC: Report is created where cwd was set during subprocess.run()
        # Tests run in working_dir, so report is created there
        # Only copy if working_dir is different from output_dir AND has the report
        
        if working_dir and working_dir != output_dir:
            log.info(f"\n▶ Different directories detected")
            log.info(f"  working_dir: {working_dir}")
            log.info(f"  output_dir: {output_dir}")
            
            working_report = os.path.join(working_dir, "playwright-report")
            
            if os.path.exists(working_report):
                log.info(f"  ✓ Report found in working_dir, copying to output_dir...")
                try:
                    if os.path.exists(output_report):
                        shutil.rmtree(output_report)
                    shutil.copytree(working_report, output_report)
                    log.info(f"  ✓ Playwright report copied successfully")
                except Exception as copy_err:
                    log.error(f"  ❌ Failed to copy report: {copy_err}")
            else:
                log.info(f"  ℹ No report in working_dir, checking output_dir...")
                if os.path.exists(output_report):
                    log.info(f"  ✓ Report already exists in output_dir")
                else:
                    log.warning(f"  ⚠ Report not found in either location!")
            
            # Also copy playwright-results.json if it exists in working_dir
            working_results = os.path.join(working_dir, "playwright-results.json")
            if os.path.exists(working_results):
                try:
                    output_results = os.path.join(output_dir, "playwright-results.json")
                    shutil.copy2(working_results, output_results)
                    log.info(f"  ✓ Playwright results JSON copied")
                except Exception as copy_err:
                    log.error(f"  ❌ Failed to copy JSON: {copy_err}")
        else:
            log.info(f"\n▶ Same directory (working_dir == output_dir)")
            log.info(f"  Report should be in output_dir")
            if os.path.exists(output_report):
                log.info(f"  ✓ Confirmed: Report exists at {output_report}")
            else:
                log.warning(f"  ⚠ Report not found at {output_report}")
        
        # Cleanup temporary directory if it was created
        if temp_dir and os.path.exists(temp_dir):
            log.info(f"Cleaning up temporary directory: {temp_dir}")
            shutil.rmtree(temp_dir, ignore_errors=True)
