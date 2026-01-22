import os
import sys
from typing import Dict

from logger import putlog
from utilities.script_generation_utils import zip_and_send_folder

log = putlog("Agent5ResultDownloader")


def validate_test_folder(test_folder: str, framework: str) -> Dict:
    warnings = []
    framework_lower = framework.lower() if framework else ""
    if not os.path.isdir(test_folder):
        return {
            "valid": False,
            "warnings": [f"Test folder is not a directory: {test_folder}"],
        }
    required_files = []
    expected_files = []
    if framework_lower == "playwright":
        required_files = ["playwright.config.ts"]
        expected_files = ["Test.spec.ts", "package.json", "pages"]
    elif framework_lower == "cypress":
        required_files = ["cypress.config.js"]
        expected_files = ["cypress", "package.json"]
    elif framework_lower in ["qaf", "qaf maven", "selenium", "java selenium", "testng"]:
        required_files = ["pom.xml"]
        expected_files = ["src", "pom.xml"]
    elif framework_lower == "appium":
        required_files = ["pom.xml"]
        expected_files = ["src", "pom.xml"]
    for req_file in required_files:
        file_path = os.path.join(test_folder, req_file)
        if not os.path.exists(file_path):
            warnings.append(f"Required file missing: {req_file}")
    for exp_file in expected_files:
        file_path = os.path.join(test_folder, exp_file)
        if not os.path.exists(file_path):
            warnings.append(f"Expected file/directory missing: {exp_file}")
    try:
        files = os.listdir(test_folder)
        if not files:
            warnings.append("Test folder is empty")
        elif len(files) < 2:
            warnings.append(
                f"Test folder has very few files ({len(files)}), may be incomplete"
            )
    except Exception as e:
        warnings.append(f"Could not list test folder contents: {e}")
    return {
        "valid": len([w for w in warnings if "Required" in w]) == 0,
        "warnings": warnings,
    }


async def process_agent5(
    agent4_output: Dict, agent3_output: Dict, framework: str, file_name: str = None
) -> bytes:
    print("   Packaging results for download...")
    sys.stdout.flush()
    log.info("Agent 5: Result Downloader started")
    try:
        test_folder = agent4_output.get("test_folder", "")
        locator_map = agent3_output.get("locator_map", {})
        print(f"   Test folder: {test_folder}")
        sys.stdout.flush()
        if not test_folder or not os.path.exists(test_folder):
            error_msg = f"Test folder does not exist: {test_folder}"
            print(f"   ERROR: {error_msg}")
            sys.stdout.flush()
            raise ValueError(error_msg)
        validation_result = validate_test_folder(test_folder, framework)
        if not validation_result["valid"]:
            log.warning(
                f"Test folder validation issues: {validation_result['warnings']}"
            )
            for warning in validation_result["warnings"]:
                print(f"   WARNING: {warning}", flush=True)
        locator_map_file = os.path.join(test_folder, "locator_map.json")
        import json

        print("   Saving locator map...")
        sys.stdout.flush()
        if not locator_map or not locator_map.get("page", {}).get("locators"):
            print(
                "   WARNING: Locator map is empty. This may occur if no application URL was provided or scraping failed."
            )
            sys.stdout.flush()
            log.warning("Locator map is empty - no locators were extracted")
        with open(locator_map_file, "w", encoding="utf-8") as f:
            json.dump(
                (
                    locator_map
                    if locator_map
                    else {
                        "page": {
                            "url": "",
                            "title": "",
                            "locators": [],
                            "labels": [],
                            "form_fields": [],
                            "navigation_elements": [],
                            "apis": [],
                        },
                        "note": "No locators were extracted. This may occur if no valid application URL was provided or if the scraper failed to extract data.",
                    }
                ),
                f,
                indent=2,
            )
        print(f"   Locator map saved: {locator_map_file}")
        sys.stdout.flush()
        log.info(f"Saved locator map to {locator_map_file}")
        from services.script_generation_service import (
            create_cypress_config,
            create_package_json,
            create_pom_xml,
            create_readme,
        )

        framework_lower = framework.lower() if framework else ""
        project_name = os.path.basename(test_folder)
        if framework_lower == "playwright":
            create_package_json(test_folder, "playwright", project_name)
            create_readme(test_folder, "playwright", project_name)
        elif framework_lower == "cypress":
            create_package_json(test_folder, "cypress", project_name)
            create_cypress_config(test_folder)
            create_readme(test_folder, "cypress", project_name)
        elif framework_lower in ["qaf", "qaf maven"]:
            create_pom_xml(test_folder, "qaf", project_name)
            create_readme(test_folder, "qaf", project_name)
        elif framework_lower in ["selenium", "java selenium", "testng"]:
            create_pom_xml(test_folder, "selenium", project_name)
            create_readme(test_folder, "selenium", project_name)
        elif framework_lower == "appium":
            create_pom_xml(test_folder, "appium", project_name)
            create_readme(test_folder, "appium", project_name)
        print("   Creating ZIP archive...")
        sys.stdout.flush()
        if file_name:
            base_name = (
                os.path.splitext(file_name)[0] if "." in file_name else file_name
            )
            zip_file_name = f"{base_name}.zip"
        else:
            zip_file_name = "test_suite.zip"
        zip_data = zip_and_send_folder(test_folder, zip_file_name)
        print(f"   Agent 5 completed: ZIP created ({len(zip_data)} bytes)")
        sys.stdout.flush()
        log.info(
            f"Agent 5 completed. Created ZIP file: {zip_file_name} ({len(zip_data)} bytes)"
        )
        return zip_data
    except Exception as e:
        print(f"   ERROR: Agent 5 error: {str(e)}")
        sys.stdout.flush()
        log.error(f"Error in Agent 5: {e}")
        raise
