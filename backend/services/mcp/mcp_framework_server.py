from typing import Dict, Optional

from logger import putlog
from services.script_generation_service import (
    process_api_test_case,
    process_appium_java,
    process_cypress,
    process_java_selenium,
    process_qaf,
    process_test_case,
)

log = putlog("MCPFrameworkServer")


class MCPFrameworkServer:

    def __init__(self):
        self.supported_frameworks = {
            "playwright": self._generate_playwright,
            "cypress": self._generate_cypress,
            "selenium": self._generate_selenium,
            "qaf": self._generate_qaf,
            "appium": self._generate_appium,
            "manual": self._generate_manual,
            "api": self._generate_api,
        }

    async def generate_files(
        self,
        framework: str,
        document_buffer: bytes,
        file_name: str,
        email: str,
        application_url: Optional[str] = None,
        enriched_test_cases: Optional[list] = None,
        locator_map: Optional[Dict] = None,
        framework_structure_zip: Optional[bytes] = None,
        bdd_mode: Optional[bool] = False,
        auth_username: Optional[str] = None,
        auth_password: Optional[str] = None,
    ) -> Dict:
        framework_lower = framework.lower()
        if framework_lower not in self.supported_frameworks:
            raise ValueError(
                f"Unsupported framework: {framework}. Supported frameworks: {', '.join(self.supported_frameworks.keys())}"
            )
        log.info(f"MCP Framework Server: Generating files for {framework_lower}")
        generator = self.supported_frameworks[framework_lower]
        result = await generator(
            document_buffer,
            file_name,
            email,
            application_url,
            enriched_test_cases,
            locator_map,
            framework_structure_zip,
            bdd_mode,
            auth_username,
            auth_password,
        )
        log.info(
            f"MCP Framework Server: Successfully generated files for {framework_lower}"
        )
        return result

    async def _generate_playwright(
        self,
        document_buffer: bytes,
        file_name: str,
        email: str,
        application_url: Optional[str] = None,
        enriched_test_cases: Optional[list] = None,
        locator_map: Optional[Dict] = None,
        framework_structure_zip: Optional[bytes] = None,
        bdd_mode: Optional[bool] = False,
        auth_username: Optional[str] = None,
        auth_password: Optional[str] = None,
    ) -> Dict:
        log.info("MCP: Generating Playwright test files (MCP mode)")
        try:
            from services.mcp.mcp_playwright_generator import (
                generate_playwright_tests_with_mcp,
            )

            result = await generate_playwright_tests_with_mcp(
                document_buffer=document_buffer,
                file_name=file_name,
                email=email,
                application_url=application_url,
                enriched_test_cases=enriched_test_cases,
                locator_map=locator_map,
                framework_structure_zip=framework_structure_zip,
                auth_username=auth_username,
                auth_password=auth_password,
                cleanup_after_zip=False,
                bdd_mode=bdd_mode,
            )
            log.info("MCP Playwright generation completed")
            return result
        except Exception as e:
            log.error(f"MCP generation failed: {e}, falling back to static")
            from services.script_generation_service import (
                SCRIPT_CONFIG,
                process_playwright,
            )
            from utilities.script_generation_utils import generate_script_folder

            (destination_folder, new_name) = generate_script_folder(
                email, file_name, SCRIPT_CONFIG["playwrightPath"]
            )
            result = await process_playwright(
                document_buffer=document_buffer,
                file_name=file_name,
                email=email,
                application_url=application_url,
                enriched_test_cases=enriched_test_cases,
                locator_map=locator_map,
                framework_structure_zip=framework_structure_zip,
                bdd_mode=bdd_mode,
                auth_username=auth_username,
                auth_password=auth_password,
            )
            return {
                "success": True,
                "destination_folder": destination_folder,
                "zip_data": result,
            }

    async def _generate_cypress(
        self,
        document_buffer: bytes,
        file_name: str,
        email: str,
        application_url: Optional[str] = None,
        enriched_test_cases: Optional[list] = None,
        locator_map: Optional[Dict] = None,
        framework_structure_zip: Optional[bytes] = None,
        bdd_mode: Optional[bool] = False,
        auth_username: Optional[str] = None,
        auth_password: Optional[str] = None,
        **kwargs,
    ) -> Dict:
        from services.script_generation_service import SCRIPT_CONFIG
        from utilities.script_generation_utils import generate_script_folder

        log.info("MCP: Generating Cypress test files (MCP mode)")
        (destination_folder, new_name) = generate_script_folder(
            email, file_name, SCRIPT_CONFIG["cypressPath"]
        )
        if application_url:
            try:
                from services.mcp.cypress_mcp_client import get_cypress_mcp_client

                mcp_client = get_cypress_mcp_client()
                mcp_started = await mcp_client.start()
                if mcp_started:
                    log.info(
                        f"Cypress MCP started, discovering elements for: {application_url}"
                    )
                    elements = await mcp_client.discover_elements(application_url)
                    if elements:
                        log.info("Discovered elements via MCP")
                        if locator_map is None:
                            locator_map = {}
                        if isinstance(elements, dict):
                            locator_map.update(elements)
                    await mcp_client.stop()
            except Exception as e:
                log.warning(
                    f"Cypress MCP exploration failed: {e}, continuing with static generation"
                )
        result = await process_cypress(
            document_buffer, file_name, email, framework_structure_zip
        )
        return {
            "success": True,
            "destination_folder": destination_folder,
            "zip_data": result,
        }

    async def _generate_selenium(
        self,
        document_buffer: bytes,
        file_name: str,
        email: str,
        application_url: Optional[str] = None,
        enriched_test_cases: Optional[list] = None,
        locator_map: Optional[Dict] = None,
        framework_structure_zip: Optional[bytes] = None,
        bdd_mode: Optional[bool] = False,
        auth_username: Optional[str] = None,
        auth_password: Optional[str] = None,
        **kwargs,
    ) -> Dict:
        from services.script_generation_service import SCRIPT_CONFIG
        from utilities.script_generation_utils import generate_script_folder

        log.info("MCP: Generating Selenium TestNG test files (MCP mode)")
        (destination_folder, new_name) = generate_script_folder(
            email, file_name, SCRIPT_CONFIG["javaSeleniumFolderPath"]
        )
        if application_url:
            try:
                from services.mcp.selenium_mcp_client import get_selenium_mcp_client

                mcp_client = get_selenium_mcp_client()
                mcp_started = await mcp_client.start()
                if mcp_started:
                    log.info(f"Selenium MCP started, exploring: {application_url}")
                    nav_success = await mcp_client.navigate(application_url)
                    if nav_success:
                        log.info("Navigation successful, getting page source...")
                        page_source = await mcp_client.get_page_source()
                        if page_source:
                            log.info(f"Got page source ({len(page_source)} chars)")
                    await mcp_client.stop()
            except Exception as e:
                log.warning(
                    f"Selenium MCP exploration failed: {e}, continuing with static generation"
                )
        result = await process_java_selenium(
            document_buffer, file_name, email, framework_structure_zip
        )
        return {
            "success": True,
            "destination_folder": destination_folder,
            "zip_data": result,
        }

    async def _generate_qaf(
        self,
        document_buffer: bytes,
        file_name: str,
        email: str,
        application_url: Optional[str] = None,
        enriched_test_cases: Optional[list] = None,
        locator_map: Optional[Dict] = None,
        framework_structure_zip: Optional[bytes] = None,
        bdd_mode: Optional[bool] = False,
        auth_username: Optional[str] = None,
        auth_password: Optional[str] = None,
        **kwargs,
    ) -> Dict:
        from services.script_generation_service import SCRIPT_CONFIG
        from utilities.script_generation_utils import generate_script_folder

        log.info("MCP: Generating QAF Maven test files")
        (destination_folder, new_name) = generate_script_folder(
            email, file_name, SCRIPT_CONFIG["qafFolderPath"]
        )
        result = await process_qaf(
            document_buffer=document_buffer,
            file_name=file_name,
            email=email,
            application_url=application_url,
            framework_structure_zip=framework_structure_zip,
        )
        return {
            "success": True,
            "destination_folder": destination_folder,
            "zip_data": result,
        }

    async def _generate_appium(
        self,
        document_buffer: bytes,
        file_name: str,
        email: str,
        application_url: Optional[str] = None,
        enriched_test_cases: Optional[list] = None,
        locator_map: Optional[Dict] = None,
        framework_structure_zip: Optional[bytes] = None,
        bdd_mode: Optional[bool] = False,
        auth_username: Optional[str] = None,
        auth_password: Optional[str] = None,
        **kwargs,
    ) -> Dict:
        from services.script_generation_service import SCRIPT_CONFIG
        from utilities.script_generation_utils import generate_script_folder

        log.info("MCP: Generating Appium Java test files (MCP mode)")
        (destination_folder, new_name) = generate_script_folder(
            email, file_name, SCRIPT_CONFIG["appiumJavaFolderPath"]
        )
        try:
            from services.mcp.appium_mcp_client import get_appium_mcp_client

            mcp_client = get_appium_mcp_client()
            mcp_started = await mcp_client.start()
            if mcp_started:
                log.info("Appium MCP started, getting device info...")
                device_info = await mcp_client.get_device_info()
                if device_info:
                    log.info(f"Device info: {device_info}")
                tools = await mcp_client.list_tools()
                if tools:
                    log.info(f"Appium MCP tools available: {len(tools)}")
                await mcp_client.stop()
        except Exception as e:
            log.warning(
                f"Appium MCP exploration failed: {e}, continuing with static generation"
            )
        result = await process_appium_java(
            document_buffer, file_name, email, framework_structure_zip
        )
        return {
            "success": True,
            "destination_folder": destination_folder,
            "zip_data": result,
        }

    async def _generate_manual(
        self,
        document_buffer: bytes,
        file_name: str,
        email: str,
        application_url: Optional[str] = None,
        enriched_test_cases: Optional[list] = None,
        locator_map: Optional[Dict] = None,
        framework_structure_zip: Optional[bytes] = None,
        bdd_mode: Optional[bool] = False,
        auth_username: Optional[str] = None,
        auth_password: Optional[str] = None,
        **kwargs,
    ) -> Dict:
        from services.script_generation_service import SCRIPT_CONFIG
        from utilities.script_generation_utils import generate_script_folder

        log.info("MCP: Generating Manual Test Case files (MCP mode)")
        (destination_folder, new_name) = generate_script_folder(
            email, file_name, SCRIPT_CONFIG["testCasePath"]
        )
        try:
            from services.mcp.manual_test_case_mcp_client import (
                get_manual_test_case_mcp_client,
            )

            mcp_client = get_manual_test_case_mcp_client()
            mcp_started = await mcp_client.start()
            if mcp_started:
                log.info("Manual Test Case MCP started")
                tools = await mcp_client.list_tools()
                if tools:
                    log.info(f"Manual Test Case MCP tools available: {len(tools)}")
                template = await mcp_client.get_template("standard")
                if template:
                    log.info("Got test case template from MCP")
                await mcp_client.stop()
        except Exception as e:
            log.warning(
                f"Manual Test Case MCP failed: {e}, continuing with static generation"
            )
        result = await process_test_case(document_buffer, file_name, email)
        return {
            "success": True,
            "destination_folder": destination_folder,
            "zip_data": result,
        }

    async def _generate_api(
        self,
        document_buffer: bytes,
        file_name: str,
        email: str,
        application_url: Optional[str] = None,
        enriched_test_cases: Optional[list] = None,
        locator_map: Optional[Dict] = None,
        framework_structure_zip: Optional[bytes] = None,
        bdd_mode: Optional[bool] = False,
        auth_username: Optional[str] = None,
        auth_password: Optional[str] = None,
        **kwargs,
    ) -> Dict:
        from services.script_generation_service import SCRIPT_CONFIG
        from utilities.script_generation_utils import generate_script_folder

        log.info("MCP: Generating API Test Case files (MCP mode)")
        (destination_folder, new_name) = generate_script_folder(
            email, file_name, SCRIPT_CONFIG["apiTestCasePath"]
        )
        try:
            from services.mcp.api_test_case_mcp_client import (
                get_api_test_case_mcp_client,
            )

            mcp_client = get_api_test_case_mcp_client()
            mcp_started = await mcp_client.start()
            if mcp_started:
                log.info("API Test Case MCP started")
                tools = await mcp_client.list_tools()
                if tools:
                    log.info(f"API Test Case MCP tools available: {len(tools)}")
                if application_url and (
                    "openapi" in application_url.lower()
                    or "swagger" in application_url.lower()
                ):
                    spec = await mcp_client.import_openapi(url=application_url)
                    if spec:
                        log.info(
                            f"Imported OpenAPI spec: {spec.get('title', 'Unknown')}"
                        )
                await mcp_client.stop()
        except Exception as e:
            log.warning(
                f"API Test Case MCP failed: {e}, continuing with static generation"
            )
        result = await process_api_test_case(document_buffer, file_name, email)
        return {
            "success": True,
            "destination_folder": destination_folder,
            "zip_data": result,
        }


_mcp_framework_server_instance: Optional[MCPFrameworkServer] = None


def get_mcp_framework_server() -> MCPFrameworkServer:
    global _mcp_framework_server_instance
    if _mcp_framework_server_instance is None:
        _mcp_framework_server_instance = MCPFrameworkServer()
    return _mcp_framework_server_instance
