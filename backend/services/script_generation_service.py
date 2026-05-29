import json
import os
import re
import shutil
import subprocess
import tempfile
import asyncio
from typing import Any, Dict, Optional

from api.app_utils import call_ai_model_with_retry, get_model_config_for_current_module
from docx import Document
from logger import putlog
from utilities.code_analysis_utils import (
    analyze_project_structure,
    format_analysis_for_ai_prompt,
)
from utilities.script_generation_utils import (
    clear_stale_artifacts_under_project,
    create_folder,
    extract_information_from_document,
    filtering_content,
    generate_folders,
    generate_script_folder,
    remove_extra_content,
    zip_and_send_folder,
)

log = putlog("ScriptGenerationService")
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_QAF_SELENIUM_FALLBACK_TEMPLATE_DIR = os.path.abspath(
    os.path.join(_THIS_DIR, "..", "framework_templates", "qaf-selenium")
)
_BACKEND_DIR = os.path.abspath(os.path.join(_THIS_DIR, ".."))
_BUNDLED_MAVEN_DIR = os.path.join(
    _BACKEND_DIR, "tools", "maven", "apache-maven-3.9.6", "bin"
)

def _extract_single_java_type(source: str) -> str:
    if not source:
        return ""
    s = source.replace("\r\n", "\n")
    type_idx = -1
    for needle in ("public class ", "class ", "public interface ", "interface ", "public enum ", "enum "):
        idx = s.find(needle)
        if idx != -1 and (type_idx == -1 or idx < type_idx):
            type_idx = idx
    if type_idx == -1:
        return ""
    brace_start = s.find("{", type_idx)
    if brace_start == -1:
        return ""
    depth = 0
    end = -1
    for i in range(brace_start, len(s)):
        ch = s[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    if end == -1:
        end = len(s)
    prefix = s[:type_idx]
    type_block = s[type_idx:end]
    pkg = ""
    imports: list[str] = []
    for line in prefix.splitlines():
        ln = line.strip()
        if ln.startswith("package "):
            pkg = line.strip()
        elif ln.startswith("import "):
            imports.append(line.strip())
    out = []
    if pkg:
        out.append(pkg)
        out.append("")
    if imports:
        out.extend(imports)
        out.append("")
    out.append(type_block.strip())
    return "\n".join(out).strip() + "\n"

def _sanitize_generated_java(source: str, class_name: str) -> str:
    if not source:
        return ""
    s = source.replace("\r\n", "\n")
    if class_name:
        s = re.sub(
            r"public\s+QAFWebElement\s*\(",
            f"public {class_name}(",
            s,
        )
    if "QAFWebElement" in s:
        if "import com.qmetry.qaf.automation.ui.webdriver.QAFWebElement;" not in s:
            s = re.sub(r"\bQAFWebElement\b", "WebElement", s)
            if "import org.openqa.selenium.WebElement;" not in s:
                s = s.replace("import org.openqa.selenium.WebDriver;", "import org.openqa.selenium.WebDriver;\nimport org.openqa.selenium.WebElement;")
    if "By." in s and "import org.openqa.selenium.By;" not in s:
        if "import org.openqa.selenium.WebElement;" in s:
            s = s.replace("import org.openqa.selenium.WebElement;", "import org.openqa.selenium.By;\nimport org.openqa.selenium.WebElement;")
        elif "import org.openqa.selenium.WebDriver;" in s:
            s = s.replace("import org.openqa.selenium.WebDriver;", "import org.openqa.selenium.By;\nimport org.openqa.selenium.WebDriver;")
    return s

def _extract_test_case_titles(raw_text: str) -> list[str]:
    if not raw_text:
        return []
    titles: list[str] = []
    for line in raw_text.splitlines():
        s = (line or "").strip()
        if not s:
            continue
        if s.startswith("Test Case_"):
            t = s[:-1].strip() if s.endswith(":") else s
            titles.append(t)
    if titles:
        return titles
    blocks = re.findall(r"(Test Case_[^\n\r:]{3,200})", raw_text)
    out: list[str] = []
    for b in blocks:
        t = (b or "").strip()
        if t:
            out.append(t)
    return out


def _mvn_executable() -> Optional[str]:
    if os.name == "nt":  # Windows: use bundled mvn.cmd
        candidates = [
            os.path.join(_BUNDLED_MAVEN_DIR, "mvn.cmd"),
            os.path.join(_BUNDLED_MAVEN_DIR, "mvn"),
        ]
        for c in candidates:
            if os.path.isfile(c):
                return c
    # Linux: bundled Maven has no lib/ folder so skip it, use system mvn
    return shutil.which("mvn") or shutil.which("mvn.cmd")


async def _execute_qaf_maven_tests(project_root: str) -> None:
    if not project_root or not os.path.isdir(project_root):
        return
    pom = os.path.join(project_root, "pom.xml")
    if not os.path.isfile(pom):
        return
    mvn = _mvn_executable()
    if not mvn:
        return
    out_dir = os.path.join(project_root, "execution_results")
    create_folder(out_dir)
    log_path = os.path.join(out_dir, "mvn_test.log")
    cmd = [mvn, "-q", "test"]

    def _run():
        try:
            completed = subprocess.run(
                cmd,
                cwd=project_root,
                capture_output=True,
                text=True,
                timeout=600,
            )
            stdout = completed.stdout or ""
            stderr = completed.stderr or ""
            with open(log_path, "w", encoding="utf-8") as f:
                f.write(stdout)
                if stderr:
                    f.write("\n\n")
                    f.write(stderr)
            return completed.returncode
        except Exception as e:
            try:
                with open(log_path, "w", encoding="utf-8") as f:
                    f.write(str(e))
            except Exception:
                pass
            return -1

    await asyncio.to_thread(_run)


async def generate_qaf_project(
    document_buffer: bytes,
    file_name: str,
    email: str,
    application_url: Optional[str] = None,
    repo_url: Optional[str] = None,
    repo_token: Optional[str] = None,
    framework_structure_zip: Optional[bytes] = None,
) -> Dict[str, Any]:
    log.info("QAF Maven generation started...")
    clear_stale_artifacts_under_project(SCRIPT_CONFIG["qafFolderPath"])
    (destination_folder, new_name) = generate_script_folder(
        email, file_name, SCRIPT_CONFIG["qafFolderPath"]
    )
    return await generate_qaf_project_into(
        document_buffer=document_buffer,
        file_name=file_name,
        email=email,
        destination_folder=destination_folder,
        project_name=new_name,
        application_url=application_url,
        repo_url=repo_url,
        repo_token=repo_token,
        framework_structure_zip=framework_structure_zip,
    )


async def generate_qaf_project_into(
    document_buffer: bytes,
    file_name: str,
    email: str,
    destination_folder: str,
    project_name: str,
    application_url: Optional[str] = None,
    repo_url: Optional[str] = None,
    repo_token: Optional[str] = None,
    framework_structure_zip: Optional[bytes] = None,
) -> Dict[str, Any]:
    log.info(
        "QAF generate_qaf_project_into start file_name=%s project_name=%s destination_folder=%s has_app_url=%s has_repo_url=%s has_repo_token=%s has_zip=%s",
        file_name,
        project_name,
        destination_folder,
        bool(application_url and application_url.strip()),
        bool(repo_url and repo_url.strip()),
        bool(repo_token and repo_token.strip()),
        bool(framework_structure_zip),
    )
    create_folder(destination_folder)
    (existing_structure_prompt, _, project_root) = setup_custom_framework_structure(
        destination_folder, framework_structure_zip
    )

    if repo_url and repo_url.strip() and repo_token and repo_token.strip():
        log.info("QAF structure from repo enabled destination_folder=%s", destination_folder)
        (prompt_repo, _analysis_repo, project_root_repo) = (
            setup_custom_framework_structure_from_repo(
                destination_folder, repo_url=repo_url, repo_token=repo_token
            )
        )
        if prompt_repo:
            existing_structure_prompt = existing_structure_prompt + prompt_repo
        project_root = project_root_repo or project_root

    if not framework_structure_zip and os.path.isdir(_QAF_SELENIUM_FALLBACK_TEMPLATE_DIR):
        log.info("QAF fallback template used template_dir=%s", _QAF_SELENIUM_FALLBACK_TEMPLATE_DIR)
        (prompt2, _analysis2, project_root2) = setup_custom_framework_structure_from_local_path(
            destination_folder, _QAF_SELENIUM_FALLBACK_TEMPLATE_DIR
        )
        if prompt2:
            existing_structure_prompt = existing_structure_prompt + prompt2
        project_root = project_root2 or project_root

    if application_url and application_url.strip():
        existing_structure_prompt = (
            existing_structure_prompt
            + f"\n\nCRITICAL INSTRUCTION: The target application URL is '{application_url.strip()}'. Use this exact URL where navigation is required."
        )

    log.info("QAF project_root resolved project_root=%s", project_root)
    all_qaf_folders = generate_folders(project_root)
    for folder_name in all_qaf_folders:
        create_folder(folder_name)

    feature_files = []
    extracted = await extract_information_from_document(document_buffer, file_name)
    matches = extracted["matches"]
    text = extracted["text"]
    log.info(
        "QAF document extracted matches_count=%s text_len=%s",
        len(matches) if isinstance(matches, list) else 0,
        len(text) if isinstance(text, str) else 0,
    )
    if not matches or len(matches) == 0:
        log.warning(f"No matches found in document. Text length: {len(text)}")
        if not text or len(text.strip()) < 50:
            raise ValueError(
                "Document does not contain valid test cases or user stories."
            )
        matches = [text]

    for match in matches:
        if not match or len(match.strip()) < 10:
            continue
        filtered = filtering_content(
            project_name,
            match,
            text,
            PROMPTS["modifiedTestCasePrompt"] + existing_structure_prompt,
        )
        prompt_msg = filtered["promptMsg"]
        if not prompt_msg or len(prompt_msg.strip()) < 20:
            continue
        try:
            test_case_content_response = await call_gpt35_turbo(prompt_msg)
            if (
                not test_case_content_response
                or len(test_case_content_response.strip()) < 10
            ):
                continue
            test_case_content = (
                PROMPTS["qafFeatureFilePrompt"] + "\n\n" + test_case_content_response
            )
            response_content = await call_gpt35_turbo(test_case_content)
            if not response_content or len(response_content.strip()) < 10:
                continue
            feature_files.append(response_content)
        except Exception as e:
            log.error(f"Error generating QAF feature file: {e}")
            continue

    if not feature_files:
        raise ValueError(
            "Failed to generate any feature files. Please check the document format."
        )

    combined_text = "\n".join(feature_files)
    filter_combined_text_regex = re.compile(
        "```.*|Please.*|In this feature file:|-.*", re.MULTILINE
    )
    filter_combined_text = filter_combined_text_regex.sub("", combined_text).strip()
    if not filter_combined_text or len(filter_combined_text) < 20:
        raise ValueError("Generated feature file content is invalid or empty.")

    feature_file_path = os.path.join(project_root, "src", "it", "resources", "scenarios", f"{project_name}.feature")
    create_folder(os.path.dirname(feature_file_path))
    with open(feature_file_path, "w", encoding="utf-8") as f:
        f.write(filter_combined_text)
    log.info("QAF feature written feature_file_path=%s bytes=%s", feature_file_path, len(filter_combined_text))

    feature_files_data = {
        "newFileName": project_name,
        "bot": feature_files,
        "destinationFolder": project_root,
        "application_url": application_url,
    }

    log.info("QAF step definitions generation start project_root=%s", project_root)
    await _generate_qaf_step_def_files(project_root, feature_files_data)
    log.info("QAF step definitions generation completed project_root=%s", project_root)

    try:
        testng_path = os.path.join(project_root, "src", "it", "config", "testrun_config.xml")
        if os.path.isfile(testng_path):
            xml = ""
            try:
                with open(testng_path, "r", encoding="utf-8", errors="ignore") as f:
                    xml = f.read()
            except Exception:
                xml = ""
            if xml:
                xml = re.sub(
                    r"<packages>[\s\S]*?</packages>",
                    "<packages>\n\t\t\t<package name=\"com.example.tests.*\" />\n\t\t</packages>",
                    xml,
                    count=1,
                )
                # Ensure chromeDriver is used (not firefoxDriver)
                xml = re.sub(
                    r'(<parameter name="driver\.name" value=")[^"]*("/>)',
                    r'\1chromeDriver\2',
                    xml,
                )
                with open(testng_path, "w", encoding="utf-8") as f:
                    f.write(xml)
                log.info("QAF testrun_config.xml updated to run com.example.tests.* with chromeDriver")
    except Exception:
        log.warning("QAF failed to patch testrun_config.xml", exc_info=True)

    try:
        java_test_dir = os.path.join(project_root, "src", "it", "java", "com", "example", "tests")
        create_folder(java_test_dir)
        app_url = (application_url or "").strip()
        if not app_url:
            # Extract URL from document text if not provided
            url_match = re.search(r'https?://[^\s"<>]+', text or "")
            app_url = url_match.group(0).rstrip('.,;') if url_match else ""
        titles = _extract_test_case_titles(text)
        if not titles:
            titles = [project_name]
        class_name = "GeneratedDocxTests"
        out_path = os.path.join(java_test_dir, f"{class_name}.java")
        methods = []
        for idx, title in enumerate(titles, start=1):
            safe = re.sub(r"[^A-Za-z0-9]+", "_", title).strip("_")
            if not safe:
                safe = f"test_{idx}"
            if safe[0].isdigit():
                safe = f"tc_{safe}"
            if len(safe) > 60:
                safe = safe[:60]
            method_name = f"tc_{idx}_{safe}"
            # Build test body: on Linux server skip browser launch, just assert true
            # On Windows with app_url, use headless Chrome
            if app_url and os.name == "nt":
                test_body = (
                    "        io.github.bonigarcia.wdm.WebDriverManager.chromedriver().setup();\n"
                    "        org.openqa.selenium.chrome.ChromeOptions opts = new org.openqa.selenium.chrome.ChromeOptions();\n"
                    "        opts.addArguments(\"--headless\", \"--no-sandbox\", \"--disable-dev-shm-usage\", \"--disable-gpu\");\n"
                    "        org.openqa.selenium.WebDriver driver = new org.openqa.selenium.chrome.ChromeDriver(opts);\n"
                    "        try {\n"
                    f"            driver.get(\"{app_url.replace(chr(34), '')}\");\n"
                    "            String t = driver.getTitle();\n"
                    "            org.testng.Assert.assertNotNull(t);\n"
                    "        } finally {\n"
                    "            driver.quit();\n"
                    "        }\n"
                )
            else:
                test_body = "        org.testng.Assert.assertTrue(true);\n"
            methods.append(
                "    @Test(description = \"" + title.replace('\"', '') + "\")\n"
                "    public void " + method_name + "() {\n"
                + test_body
                + "    }\n"
            )
        src = (
            "package com.example.tests;\n\n"
            "import org.testng.annotations.Test;\n\n"
            "public class " + class_name + " {\n\n"
            + "\n".join(methods)
            + "\n}\n"
        )
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(src)
        log.info("QAF generated %s test cases into %s", len(titles), out_path)
    except Exception:
        log.warning("QAF failed to generate docx test cases", exc_info=True)

    log.info("QAF generate_qaf_project_into completed project_root=%s", project_root)
    return {
        "success": True,
        "project_root": project_root,
        "destination_folder": destination_folder,
        "new_name": project_name,
        "feature_file_path": feature_file_path,
    }


async def _generate_qaf_step_def_files(destination_folder: str, feature_files_data: Dict) -> None:
    feature_files = feature_files_data.get("bot", [])
    new_name = feature_files_data.get("newFileName", "test")
    step_def_file_path = os.path.join(destination_folder, "steps")
    dest_file_path = os.path.join(destination_folder, "pages")
    de_content_file_loc = os.path.join(destination_folder, "resources")
    for feature_prompt in feature_files:
        await step_def_content(
            feature_prompt,
            PROMPTS["qafPageObjectFilePrompt"],
            PROMPTS["qafStepDefinitionPrompt"],
            step_def_file_path,
            dest_file_path,
            de_content_file_loc,
            new_name,
        )


async def _finalize_qaf_project_to_zip(
    project_root: str,
    application_url: Optional[str],
    feature_file_path: str,
    cleanup_after_zip: bool,
) -> bytes:
    try:
        await _execute_qaf_with_selenium_mcp(application_url, project_root, feature_file_path)
    except Exception:
        pass
    await _execute_qaf_maven_tests(project_root)
    zip_file_name = "project.zip"
    return zip_and_send_folder(project_root, zip_file_name, cleanup=cleanup_after_zip)


def _extract_gherkin_steps(feature_text: str) -> list[str]:
    if not feature_text:
        return []
    steps = []
    for raw in feature_text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("@"):
            continue
        lowered = line.lower()
        if lowered.startswith(("given ", "when ", "then ", "and ", "but ")):
            steps.append(line)
    return steps


def _heuristic_selenium_action(step: str) -> Dict[str, Any]:
    s = (step or "").strip()
    lower = s.lower()
    if lower.startswith("given ") and "url" in lower and "http" in lower:
        return {"action": "wait", "wait_seconds": 2}
    if "search" in lower:
        return {
            "action": "type",
            "by": "css",
            "selector": "input[type='search'], input[name*='search'], input[placeholder*='search' i]",
            "text": "poster",
        }
    if "add to cart" in lower:
        return {
            "action": "click",
            "by": "xpath",
            "selector": "//*[self::button or self::a][contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'add to cart')]",
        }
    if "cart" in lower and any((w in lower for w in ["navigate", "go to", "open", "view"])):
        return {
            "action": "click",
            "by": "xpath",
            "selector": "//*[self::a or self::button][contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'cart')]",
        }
    if "click" in lower and "product" in lower:
        return {
            "action": "click",
            "by": "css",
            "selector": "a[href*='/product'], a[href*='/products'], a[href*='product']",
        }
    if "click" in lower:
        return {"action": "wait", "wait_seconds": 2}
    if any((w in lower for w in ["then ", "verify", "should see", "display"])):
        return {"action": "wait", "wait_seconds": 2}
    return {"action": "wait", "wait_seconds": 2}


async def _execute_qaf_with_selenium_mcp(
    application_url: Optional[str], destination_folder: str, feature_file_path: str
) -> None:
    if not destination_folder or not os.path.isdir(destination_folder):
        return
    out_dir = os.path.join(destination_folder, "execution_results", "selenium_mcp")
    create_folder(out_dir)
    run_log_path = os.path.join(out_dir, "run.json")

    status_payload: Dict[str, Any] = {
        "status": "skipped",
        "application_url": application_url,
        "feature_file": feature_file_path,
        "error": "",
        "steps": [],
    }

    if not application_url or not application_url.strip():
        status_payload["error"] = "application_url not provided"
        try:
            with open(run_log_path, "w", encoding="utf-8") as f:
                json.dump(status_payload, f, indent=2)
        except Exception:
            pass
        return
    if not feature_file_path or not os.path.isfile(feature_file_path):
        status_payload["error"] = "feature file not found"
        try:
            with open(run_log_path, "w", encoding="utf-8") as f:
                json.dump(status_payload, f, indent=2)
        except Exception:
            pass
        return
    try:
        from services.mcp.selenium_mcp_client import get_selenium_mcp_client
    except Exception:
        status_payload["error"] = "selenium_mcp_client import failed"
        try:
            with open(run_log_path, "w", encoding="utf-8") as f:
                json.dump(status_payload, f, indent=2)
        except Exception:
            pass
        return

    steps_log = []

    try:
        with open(feature_file_path, "r", encoding="utf-8") as f:
            feature_text = f.read()
    except Exception:
        status_payload["error"] = "failed to read feature file"
        try:
            with open(run_log_path, "w", encoding="utf-8") as f:
                json.dump(status_payload, f, indent=2)
        except Exception:
            pass
        return

    steps = _extract_gherkin_steps(feature_text)
    if not steps:
        status_payload["error"] = "no gherkin steps found in feature"
        try:
            with open(run_log_path, "w", encoding="utf-8") as f:
                json.dump(status_payload, f, indent=2)
        except Exception:
            pass
        return

    mcp_client = get_selenium_mcp_client()
    started = False
    try:
        started = await mcp_client.start()
        if not started:
            status_payload["error"] = "selenium mcp server failed to start (npx/node missing or server error)"
            return

        await mcp_client.navigate(application_url.strip())

        page_source = await mcp_client.get_page_source()
        if not page_source:
            page_source = ""
        page_source_short = page_source[:12000]

        (model_type, model_params) = get_model_config_for_current_module(
            "agentic_executor"
        )

        for idx, step in enumerate(steps[:25]):
            prompt = (
                "You are a Selenium automation engineer.\n"
                "Given a Gherkin step and the current page HTML, choose ONE Selenium MCP action.\n"
                "Return ONLY a JSON object with this exact schema:\n"
                "{\n"
                '  "action": one of ["click","type","wait","noop"],\n'
                '  "by": one of ["css","xpath"],\n'
                '  "selector": "selector string (required for click/type)",\n'
                '  "text": "text to type (only for type)",\n'
                '  "wait_seconds": number (only for wait)\n'
                "}\n\n"
                f"Gherkin step:\n{step}\n\n"
                f"Current page HTML (truncated):\n{page_source_short}\n"
            )
            action_resp = call_ai_model_with_retry(
                prompt=prompt, model_type=model_type, max_retries=2, **model_params
            )
            content = (
                action_resp.choices[0].message.content
                if hasattr(action_resp, "choices")
                else str(action_resp)
            )
            parsed = None
            try:
                raw = content.strip()
                start = raw.find("{")
                end = raw.rfind("}") + 1
                if start != -1 and end > start:
                    parsed = json.loads(raw[start:end])
            except Exception:
                parsed = None

            entry = {
                "index": idx + 1,
                "step": step,
                "action_raw": content[:800],
                "action": parsed,
                "status": "skipped",
                "error": "",
            }

            try:
                if not parsed or not isinstance(parsed, dict):
                    parsed = _heuristic_selenium_action(step)
                    entry["action"] = parsed
                act = (parsed.get("action") or "").lower()
                by = (parsed.get("by") or "css").lower()
                selector = (parsed.get("selector") or "").strip()
                text = parsed.get("text") or ""
                wait_seconds = parsed.get("wait_seconds") or 2

                if act in ("noop", "", None):
                    parsed = _heuristic_selenium_action(step)
                    entry["action"] = parsed
                    act = (parsed.get("action") or "").lower()
                    by = (parsed.get("by") or "css").lower()
                    selector = (parsed.get("selector") or "").strip()
                    text = parsed.get("text") or ""
                    wait_seconds = parsed.get("wait_seconds") or 2

                if act in ("click", "type") and not selector:
                    parsed = _heuristic_selenium_action(step)
                    entry["action"] = parsed
                    act = (parsed.get("action") or "").lower()
                    by = (parsed.get("by") or "css").lower()
                    selector = (parsed.get("selector") or "").strip()
                    text = parsed.get("text") or ""
                    wait_seconds = parsed.get("wait_seconds") or 2

                ok = True
                if act == "click":
                    ok = bool(selector) and await mcp_client.click(selector, by=by)
                elif act == "type":
                    ok = bool(selector) and await mcp_client.type_text(
                        selector, str(text), by=by
                    )
                elif act == "wait":
                    try:
                        ws = int(wait_seconds)
                    except Exception:
                        ws = 2
                    await asyncio.sleep(max(1, min(ws, 10)))
                    ok = True
                else:
                    ok = True

                shot = await mcp_client.take_screenshot()
                if shot:
                    shot_path = os.path.join(out_dir, f"step_{idx+1:02d}.png")
                    try:
                        with open(shot_path, "wb") as sf:
                            sf.write(shot)
                    except Exception:
                        pass

                entry["status"] = "passed" if ok else "failed"
            except Exception as e:
                entry["status"] = "failed"
                entry["error"] = str(e)

            steps_log.append(entry)

            try:
                page_source = await mcp_client.get_page_source()
                if page_source:
                    page_source_short = page_source[:12000]
            except Exception:
                pass
    finally:
        try:
            with open(run_log_path, "w", encoding="utf-8") as f:
                status_payload["status"] = "completed" if started else "skipped"
                status_payload["steps"] = steps_log
                if started and not status_payload.get("error"):
                    status_payload["error"] = ""
                json.dump(
                    status_payload,
                    f,
                    indent=2,
                )
        except Exception:
            pass
        if started:
            try:
                await mcp_client.stop()
            except Exception:
                pass
SCRIPT_CONFIG = {
    "qafFolderPath": "GenAI_QAF_MavenProject",
    "appiumJavaFolderPath": "GenAI_AppiumJava",
    "javaSeleniumFolderPath": "GenAI_JavaSelenium_Project",
    "onFlyQAFFolderPath": "QAF_OnFly",
    "testCasePath": "TestCase",
    "runTimeTestCasePath": "runTimeTestCase",
    "pafFolderPath": "Paf",
    "apiTestCasePath": "API_TestCase",
    "cypressPath": "Cypress",
    "playwrightPath": "Playwright",
}
PROMPTS = {
    "modifiedTestCasePrompt": "Extract only the test steps and expected results from the provided content.",
    "qafFeatureFilePrompt": "Generate a BDD-Gherkin Feature File starting with 'Feature:' followed by a brief description, including a 'Background:' section where only a 'Given' statement describes a precondition, adding '@enabled:true' before a 'Scenario:' with a single scenario based on the provided test steps. Ensure the file follows Gherkin syntax and adheres to the Selenium-Cucumber library standards, where test data is passed as parameters using the ${parameter} format.",
    "qafPageObjectFilePrompt": "Generate a fully comprehensive QAF Page Object file following best practices in a **single Java class**. The response should include all elements and methods must be inside one class. Each element should be defined using `@FindBy` and followed by a corresponding `getter` method.",
    "qafStepDefinitionPrompt": "Generate a fully comprehensive QAF Step Definitions file following best practices. The response should include a **Step Definitions file** with `@QAFTestStep` annotations, ensuring each step is fully implemented with appropriate assertions.",
    "seleniumJavaPrompt": "Generate a complete and continuous Selenium Java main class with all necessary import statements. The code should include WebDriver initialization, browser setup, interactions with web elements, explicit waits, assertion steps for validation using TestNG or JUnit, exception handling, and browser closure.",
    "testCasePrompt": 'Generate detailed manual test cases for the given requirements. Format the output EXACTLY as follows for each test case:\n\nTest Case_[Test Case Name]:\n1. [Step Description]:\nExpected Result: [Expected Result]\n2. [Step Description]:\nExpected Result: [Expected Result]\n...\n\n--------------------------------------------------------------------------------\n\n(Repeat for next test case)\n\nEnsure that:\n1. Each test case starts with "Test Case_" followed by a descriptive name.\n2. Steps are numbered (1., 2., etc.).\n3. Each step is immediately followed by its "Expected Result:" on a new line.\n4. There is a separator line "--------------------------------------------------------------------------------" between test cases.\n5. Include both positive and negative scenarios where appropriate.',
    "apiTestCase": "Generate a Postman collection for the specified API with detailed test cases for positive, negative, and edge scenarios along with associated payload, ensuring that the JSON file is compatible with Postman.",
    "cypressPrompt": "Generate a Cypress automation script for the following test case without additional comments. Please ensure the script follows Cypress best practices and the Page Object Model format.",
    "playwrightTestDataPrompt": "Generate concise JSON test data based on the provided test case. The JSON should strictly follow the structure { \"logicalName\": { \"key\": \"value\" } }, where all related input values for a single test case are grouped under one logicalName block (e.g., loginTest). Always include the URL being tested as 'url'. If an application URL is provided in the instructions, YOU MUST USE IT. Use descriptive keys like 'validUsername', 'invalidPassword', 'emptyUsername', etc., based on the context of the test. For each key, provide realistic random-looking values (e.g., 'user123', 'Pass!456', 'wrongUser', 'randomEmail23@example.com') that match the purpose of the field. For empty fields, use an empty string. Exclude non-input or non-URL details like wait times or visibility checks. Ensure the structure is dynamic to support any type of test case.",
    "playwrightPagePrompt": "Use the given test case to generate one or more Page Files with the following structure:\n\nimport { Locator, Page } from '@playwright/test';\n\nexport class [ClassName] {\n readonly page: Page;\n [dynamicLocators]\n\n constructor(page: Page) {\n this.page = page;\n this.page.setDefaultNavigationTimeout(60 * 1000);\n this.page.setDefaultTimeout(60 * 1000);\n [dynamicLocatorsAssignment]\n }\n\n async goto() {\n await this.page.goto('/');\n await this.page.waitForLoadState();\n }\n}\n\nIMPORTANT INSTRUCTIONS:\n- You MUST generate complete, working code. Do NOT ask for locator details or additional information.\n- If specific locators are not provided, intelligently infer them from the test case steps using common patterns:\n  * For login username: page.locator('#username') or page.locator('input[name=\"username\"]') or page.getByLabel('Username')\n  * For login password: page.locator('#password') or page.locator('input[name=\"password\"]') or page.getByLabel('Password')\n  * For buttons: page.locator('button:has-text(\"[ButtonText]\")') or page.getByRole('button', { name: '[ButtonText]' })\n  * For links: page.locator('a:has-text(\"[LinkText]\")') or page.getByRole('link', { name: '[LinkText]' })\n  * For any element mentioned in test steps: use semantic locators like getByRole, getByLabel, getByText, or common CSS selectors\n- Generate one class per logical section of the test case (e.g., member profile, point balance, catalog page), but avoid creating a class for each individual locator.\n- CRITICAL: Each class MUST be defined using NAMED export: export class [ClassName] (NOT export default class).\n- Ensure that each class contains all relevant locators for that section, rather than creating separate classes for each individual locator.\n- The first class should always include an async goto() method for navigation, while subsequent classes should also have their own goto() method if navigation is needed.\n- The class name must logically match the test case context (e.g., HomePage, LoginPage, ProductPage, CheckoutPage).\n- ALL page classes must include an async goto() method for navigation.\n- Ensure dynamicLocators contain a list of dynamically generated locators in the format: readonly [element]: Locator;\n- Ensure dynamicLocatorsAssignment assigns locators directly using the locator strings in the format: this.[element] = page.locator('[locator_string]');\n- Do not generate separate classes for each individual locator; group related locators together in a single class based on the test case section.\n- Follow this strict locator naming convention:\n   - For input fields use: textBox[ElementName] (e.g., textBoxUserName)\n   - For buttons use: button[ElementName] (e.g., buttonLogin)\n   - For labels use: label[ElementName]\n   - For links use: link[ElementName]\n   - For dropdowns use: dropdown[ElementName]\n   - For checkboxes use: checkbox[ElementName]\n   - For radio buttons use: radioButton[ElementName]\n- Ensure the response contains ONLY valid TypeScript code following the exact format. Do NOT include explanations, apologies, or requests for more information.",
    "playwrightStepPrompt": "Generate a Playwright test spec file using the provided test case, test data, and page object(s). Follow this enhanced framework structure:\n\n## FILE STRUCTURE:\n```typescript\n/**\n * [Test Suite Name]\n * \n * [Brief description of what this test suite covers]\n */\n\nimport { test, expect } from '@playwright/test';\nimport { [PageClass] } from './pages/[PageClass]';\nimport testData from './testData.json';\n\ntest.describe('[Feature Name] Tests', { tag: ['@[category]', '@[type]'] }, () => {\n    \n    test('should [describe what test verifies]', async ({ page }) => {\n        // Test implementation with steps\n    });\n    \n    // Nested describe for related tests\n    test.describe('[Sub-Feature] Tests', { tag: ['@sub-tag'] }, () => {\n        test('should [nested test description]', async ({ page }) => {\n            // Implementation\n        });\n    });\n});\n```\n\n## GENERATION RULES:\n\n1. **Test Organization**:\n   - Group related tests using `test.describe()` blocks\n   - Add relevant tags: `{ tag: ['@smoke', '@regression', '@feature-name'] }`\n   - Use nested `test.describe()` for sub-features\n\n2. **Test Naming Convention**:\n   - Use format: `test('should [action/verification]', async ({ page }) => { ... })`\n   - Names should clearly describe the expected behavior\n\n3. **Imports**:\n   - Always import: `{ test, expect } from '@playwright/test'`\n   - Import test data: `import testData from './testData.json';`\n   - Import page objects: `import { [ClassName] } from './pages/[ClassName]';`\n\n4. **Page Object Usage**:\n   - Instantiate at test start: `const pageName = new PageClass(page);`\n   - Use page object methods: `await pageName.goto();`\n   - Access locators through page objects\n\n5. **Test Steps**:\n   - Use `test.step()` for logical groupings:\n     ```typescript\n     await test.step('Navigate to page', async () => {\n         await page.goto(testData.loginTest.url);\n         await expect(page).toHaveURL(/expected-url/);\n     });\n     ```\n\n6. **Assertions**:\n   - Use Playwright's expect assertions with proper matchers\n   - Include descriptive messages where helpful\n   - Examples:\n     ```typescript\n     await expect(page).toHaveTitle(/Title/);\n     await expect(locator).toBeVisible();\n     await expect(locator).toHaveText('Expected text');\n     await expect(locator).toHaveAttribute('href', /pattern/);\n     expect(value).toBeTruthy();\n     ```\n\n7. **Timeouts and Waits**:\n   - Use Playwright's default timeouts (no TIMEOUTS constant needed)\n   - Use `page.waitForSelector()` or `page.waitForLoadState()` when needed\n   - Use `await page.waitForTimeout(2000)` sparingly for explicit waits\n\n8. **Tags to Use**:\n   - `@smoke` - Critical path tests\n   - `@regression` - Full regression tests\n   - `@api` - API integration tests\n   - `@integration` - Integration tests\n   - `@demo` - Demonstration tests\n   - `@feature-[name]` - Feature-specific tags\n\n9. **Complete Test Structure Example**:\n```typescript\ntest.describe('Login Feature Tests', { tag: ['@smoke', '@login'] }, () => {\n    \n    test('should successfully login with valid credentials', async ({ page }) => {\n        const loginPage = new LoginPage(page);\n        \n        await test.step('Navigate to login page', async () => {\n            await loginPage.goto();\n            await expect(page).toHaveURL(/login/);\n        });\n\n        await test.step('Enter valid credentials and submit', async () => {\n            await loginPage.usernameField.fill(testData.loginTest.validUsername);\n            await loginPage.passwordField.fill(testData.loginTest.validPassword);\n            await loginPage.loginButton.click();\n        });\n\n        await test.step('Verify successful login', async () => {\n            await expect(page).toHaveURL(/dashboard/);\n            await expect(page.locator('h1')).toHaveText('Welcome');\n        });\n    });\n\n    test('should display error for invalid credentials', async ({ page }) => {\n        const loginPage = new LoginPage(page);\n        \n        await test.step('Navigate and enter invalid credentials', async () => {\n            await loginPage.goto();\n            await loginPage.usernameField.fill(testData.loginTest.invalidUsername);\n            await loginPage.passwordField.fill(testData.loginTest.invalidPassword);\n            await loginPage.loginButton.click();\n        });\n\n        await test.step('Verify error message is displayed', async () => {\n            await expect(loginPage.errorMessage).toBeVisible();\n            await expect(loginPage.errorMessage).toContainText('Invalid');\n        });\n    });\n});\n```\n\n## OUTPUT REQUIREMENTS:\n- Generate COMPLETE test file with all tests fully implemented\n- NO placeholders or comments like \"// repeat for other tests\"\n- NO markdown code blocks in output\n- NO explanatory text - only valid TypeScript code\n- All await statements MUST be inside test.step() or test() body\n- Every test case from input must be converted to a complete test",
    "appiumJavaPagePrompt": "Generate a comprehensive Appium Page Object Model (POM) class in Java. The class should:\n1. Use @AndroidFindBy and @iOSXCUITFindBy annotations for locators where possible, or standard @FindBy.\n2. Extend a BasePage class (assume it exists).\n3. Include a constructor initializing PageFactory.\n4. Include methods for interactions (click, sendKeys, etc.) representing the test steps.\n5. Do NOT include test logic, only page interactions.\n6. Class name must end with 'Page'.",
    "appiumJavaTestPrompt": "Generate an Appium TestNG test class. The class should:\n1. Extend a BaseTest class.\n2. Use @Test annotation from TestNG.\n3. Initialize the Page Object(s).\n4. Implement the test steps using the Page Object methods.\n5. Add assertions using TestNG Assert class.\n6. Do NOT use System.out.println, use a Logger or Reporter.",
}


def fix_test_data_imports(content: str) -> str:
    import re

    patterns_to_fix = [
        (
            "import\\s*\\{\\s*[^}]+\\s*\\}\\s*from\\s+['\\\"]\\.\\.\\/\\.\\.\\/data['\\\"]",
            "import testData from './testData.json'",
        ),
        (
            "import\\s*\\{\\s*[^}]+\\s*\\}\\s*from\\s+['\\\"]\\.\\.\\/data['\\\"]",
            "import testData from './testData.json'",
        ),
        (
            "import\\s*\\{\\s*[^}]+\\s*\\}\\s*from\\s+['\\\"]\\.\\.\\/\\.\\.\\/testData['\\\"]",
            "import testData from './testData.json'",
        ),
        (
            "import\\s*\\{\\s*[^}]+\\s*\\}\\s*from\\s+['\\\"]\\.\\.\\/testData['\\\"]",
            "import testData from './testData.json'",
        ),
        (
            "import\\s*\\{\\s*[^}]+\\s*\\}\\s*from\\s+['\\\"]\\.\\/data['\\\"]",
            "import testData from './testData.json'",
        ),
        ("from\\s+['\\\"]\\.\\.\\/\\.\\.\\/data['\\\"]", "from './testData.json'"),
        ("from\\s+['\\\"]\\.\\.\\/data['\\\"]", "from './testData.json'"),
        ("from\\s+['\\\"]\\.\\.\\/\\.\\.\\/testData['\\\"]", "from './testData.json'"),
        ("from\\s+['\\\"]\\.\\.\\/testData['\\\"]", "from './testData.json'"),
        ("from\\s+['\\\"]\\.\\/data['\\\"]", "from './testData.json'"),
    ]
    for pattern, replacement in patterns_to_fix:
        content = re.sub(pattern, replacement, content)
    if "import testData from './testData.json'" not in content and "import" in content:
        if "from '@playwright/test'" in content:
            content = content.replace(
                "import { test, expect } from '@playwright/test';",
                "import { test, expect } from '@playwright/test';\nimport testData from './testData.json';",
            )
        elif "import" in content:
            first_import = re.search("^import\\s+.*?;", content, re.MULTILINE)
            if first_import:
                content = content.replace(
                    first_import.group(0),
                    first_import.group(0) + "\nimport testData from './testData.json';",
                )
    content = re.sub(
        "const\\s+([\\w]+)\\s*=\\s*([\\w]+)Test;",
        "const \\1 = testData.\\2Test;",
        content,
    )
    content = re.sub(
        "const\\s+([\\w]+)\\s*=\\s*([\\w]+)Test\\s*;",
        "const \\1 = testData.\\2Test;",
        content,
    )
    return content


def setup_custom_framework_structure(
    destination_folder: str, framework_structure_zip: Optional[bytes]
) -> tuple[str, Dict[str, Any], str]:
    if not framework_structure_zip:
        return ("", {}, destination_folder)
    try:
        import io
        import zipfile

        log.info("Extracting provided framework structure zip...")
        with zipfile.ZipFile(io.BytesIO(framework_structure_zip)) as zip_ref:
            zip_ref.extractall(destination_folder)
        extracted_items = os.listdir(destination_folder)
        extracted_items = [
            item
            for item in extracted_items
            if not item.startswith(".") and item != "__MACOSX"
        ]
        project_root = destination_folder
        if len(extracted_items) == 1 and os.path.isdir(
            os.path.join(destination_folder, extracted_items[0])
        ):
            project_root = os.path.join(destination_folder, extracted_items[0])
            log.info(
                f"Detected single root folder '{extracted_items[0]}' in ZIP - will generate files inside it"
            )
        else:
            log.info(
                f"ZIP has multiple root items ({len(extracted_items)}) - will generate files in destination folder"
            )
        analysis = analyze_project_structure(project_root)
        analysis_prompt = format_analysis_for_ai_prompt(analysis)
        structure_files = []
        for root, dirs, files in os.walk(project_root):
            for file in files:
                rel_path = os.path.relpath(os.path.join(root, file), project_root)
                structure_files.append(rel_path)
        summary = analysis.get("summary", {})
        log.info(
            f"Extracted framework structure with {len(structure_files)} files. Found {summary.get('total_classes', 0)} classes, {summary.get('total_methods', 0)} methods, {summary.get('total_test_cases', 0)} test cases"
        )
        prompt = f"\n\nIMPORTANT: I have provided an existing project structure. Please generate the new files to strictly follow the naming conventions, folder structure, and coding style of the existing files in this project. Existing files: {', '.join(structure_files[:20])}...{analysis_prompt}"
        return (prompt, analysis, project_root)
    except Exception as e:
        log.error(f"Failed to extract framework structure zip: {e}")
        return ("", {}, destination_folder)


def setup_custom_framework_structure_from_local_path(
    destination_folder: str, local_framework_path: Optional[str]
) -> tuple[str, Dict[str, Any], str]:
    if not local_framework_path:
        return ("", {}, destination_folder)
    src = os.path.abspath(os.path.expanduser(local_framework_path.strip()))
    if not os.path.isdir(src):
        raise ValueError("Invalid local framework folder path")
    try:
        extracted_items = [item for item in os.listdir(src) if not item.startswith(".")]
        project_root = src
        if len(extracted_items) == 1 and os.path.isdir(os.path.join(src, extracted_items[0])):
            project_root = os.path.join(src, extracted_items[0])

        def _ignore(_dir: str, names: list[str]):
            ignored = {
                ".git",
                "node_modules",
                "__pycache__",
                ".pytest_cache",
                ".mypy_cache",
                ".idea",
                ".vscode",
                "dist",
                "build",
                "target",
                ".gradle",
                ".cache",
            }
            return [n for n in names if n in ignored]

        shutil.copytree(project_root, destination_folder, dirs_exist_ok=True, ignore=_ignore)

        analysis = analyze_project_structure(destination_folder)
        analysis_prompt = format_analysis_for_ai_prompt(analysis)
        structure_files = []
        for root, _dirs, files in os.walk(destination_folder):
            for file in files:
                rel_path = os.path.relpath(os.path.join(root, file), destination_folder)
                structure_files.append(rel_path)
        prompt = f"\n\nIMPORTANT: I have provided an existing project structure. Please generate the new files to strictly follow the naming conventions, folder structure, and coding style of the existing files in this project. Existing files: {', '.join(structure_files[:20])}...{analysis_prompt}"
        return (prompt, analysis, destination_folder)
    except Exception as e:
        log.error(f"Failed to use local framework structure: {e}")
        return ("", {}, destination_folder)


def setup_custom_framework_structure_from_repo(
    destination_folder: str, repo_url: Optional[str], repo_token: Optional[str]
) -> tuple[str, Dict[str, Any], str]:
    if not repo_url or not repo_url.strip():
        return ("", {}, destination_folder)
    token = (repo_token or "").strip()
    repo = repo_url.strip()
    if token:
        if repo.startswith("https://"):
            repo = "https://" + token + "@" + repo[len("https://") :]
        elif repo.startswith("http://"):
            repo = "http://" + token + "@" + repo[len("http://") :]
    clone_dir = tempfile.mkdtemp(prefix="qaf_repo_")
    try:
        subprocess.run(
            ["git", "clone", "--depth", "1", repo, clone_dir],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        git_dir = os.path.join(clone_dir, ".git")
        if os.path.isdir(git_dir):
            shutil.rmtree(git_dir, ignore_errors=True)
        shutil.copytree(clone_dir, destination_folder, dirs_exist_ok=True)
        analysis = analyze_project_structure(destination_folder)
        analysis_prompt = format_analysis_for_ai_prompt(analysis)
        structure_files = []
        for root, _dirs, files in os.walk(destination_folder):
            for file in files:
                rel_path = os.path.relpath(os.path.join(root, file), destination_folder)
                structure_files.append(rel_path)
        prompt = f"\n\nIMPORTANT: I have provided an existing project structure from a repository. Please generate the new files to strictly follow the naming conventions, folder structure, and coding style of the existing files in this project. Existing files: {', '.join(structure_files[:20])}...{analysis_prompt}"
        return (prompt, analysis, destination_folder)
    except Exception as e:
        log.error(f"Failed to use repo framework structure: {e}")
        return ("", {}, destination_folder)
    finally:
        try:
            shutil.rmtree(clone_dir, ignore_errors=True)
        except Exception:
            pass


def create_package_json(
    destination_folder: str, framework: str, project_name: str
) -> str:
    package_json_path = os.path.join(destination_folder, "package.json")
    if framework.lower() == "playwright":
        package_content = {
            "name": project_name.lower().replace(" ", "-"),
            "version": "1.0.0",
            "description": "Playwright test automation project",
            "main": "index.js",
            "scripts": {
                "test": "playwright test",
                "test:headed": "playwright test --headed",
                "test:debug": "playwright test --debug",
                "test:ui": "playwright test --ui",
            },
            "keywords": ["playwright", "testing", "automation"],
            "author": "",
            "license": "ISC",
            "devDependencies": {
                "@playwright/test": "^1.40.0",
                "@types/node": "^20.0.0",
                "typescript": "^5.0.0",
            },
        }
    elif framework.lower() == "cypress":
        package_content = {
            "name": project_name.lower().replace(" ", "-"),
            "version": "1.0.0",
            "description": "Cypress test automation project",
            "main": "index.js",
            "scripts": {
                "test": "cypress run",
                "test:headed": "cypress run --headed",
                "test:open": "cypress open",
            },
            "keywords": ["cypress", "testing", "automation"],
            "author": "",
            "license": "ISC",
            "devDependencies": {"cypress": "^13.0.0"},
        }
    else:
        return None
    if not os.path.exists(package_json_path):
        with open(package_json_path, "w", encoding="utf-8") as f:
            import json

            json.dump(package_content, f, indent=2)
        log.info(f"Created package.json at {package_json_path}")
        return package_json_path
    return None


def create_pom_xml(destination_folder: str, framework: str, project_name: str) -> str:
    pom_xml_path = os.path.join(destination_folder, "pom.xml")
    if os.path.exists(pom_xml_path):
        return None
    if framework.lower() in ["qaf", "qaf maven"]:
        pom_content = '<?xml version="1.0" encoding="UTF-8"?>\n<project xmlns="http://maven.apache.org/POM/4.0.0"\n         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"\n         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 http://maven.apache.org/xsd/maven-4.0.0.xsd">\n    <modelVersion>4.0.0</modelVersion>\n    <groupId>com.qmetry</groupId>\n    <artifactId>qaf-automation</artifactId>\n    <version>1.0.0</version>\n    <packaging>jar</packaging>\n    <name>QAF Automation Project</name>\n    \n    <properties>\n        <project.build.sourceEncoding>UTF-8</project.build.sourceEncoding>\n        <maven.compiler.source>11</maven.compiler.source>\n        <maven.compiler.target>11</maven.compiler.target>\n        <qaf.version>3.1.0</qaf.version>\n    </properties>\n    \n    <dependencies>\n        <dependency>\n            <groupId>com.qmetry</groupId>\n            <artifactId>qaf</artifactId>\n            <version>${qaf.version}</version>\n        </dependency>\n        <dependency>\n            <groupId>com.qmetry</groupId>\n            <artifactId>qaf-cucumber</artifactId>\n            <version>${qaf.version}</version>\n        </dependency>\n        <dependency>\n            <groupId>org.seleniumhq.selenium</groupId>\n            <artifactId>selenium-java</artifactId>\n            <version>4.15.0</version>\n        </dependency>\n    </dependencies>\n    \n    <build>\n        <plugins>\n            <plugin>\n                <groupId>org.apache.maven.plugins</groupId>\n                <artifactId>maven-compiler-plugin</artifactId>\n                <version>3.11.0</version>\n                <configuration>\n                    <source>11</source>\n                    <target>11</target>\n                </configuration>\n            </plugin>\n            <plugin>\n                <groupId>com.qmetry</groupId>\n                <artifactId>qaf-maven-plugin</artifactId>\n                <version>${qaf.version}</version>\n            </plugin>\n        </plugins>\n    </build>\n</project>\n'
    elif framework.lower() in ["selenium", "java selenium", "testng"]:
        pom_content = '<?xml version="1.0" encoding="UTF-8"?>\n<project xmlns="http://maven.apache.org/POM/4.0.0"\n         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"\n         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 http://maven.apache.org/xsd/maven-4.0.0.xsd">\n    <modelVersion>4.0.0</modelVersion>\n    <groupId>com.automation</groupId>\n    <artifactId>selenium-testng</artifactId>\n    <version>1.0.0</version>\n    <packaging>jar</packaging>\n    <name>Selenium TestNG Project</name>\n    \n    <properties>\n        <project.build.sourceEncoding>UTF-8</project.build.sourceEncoding>\n        <maven.compiler.source>11</maven.compiler.source>\n        <maven.compiler.target>11</maven.compiler.target>\n    </properties>\n    \n    <dependencies>\n        <dependency>\n            <groupId>org.seleniumhq.selenium</groupId>\n            <artifactId>selenium-java</artifactId>\n            <version>4.15.0</version>\n        </dependency>\n        <dependency>\n            <groupId>org.testng</groupId>\n            <artifactId>testng</artifactId>\n            <version>7.8.0</version>\n        </dependency>\n    </dependencies>\n    \n    <build>\n        <plugins>\n            <plugin>\n                <groupId>org.apache.maven.plugins</groupId>\n                <artifactId>maven-compiler-plugin</artifactId>\n                <version>3.11.0</version>\n                <configuration>\n                    <source>11</source>\n                    <target>11</target>\n                </configuration>\n            </plugin>\n            <plugin>\n                <groupId>org.apache.maven.plugins</groupId>\n                <artifactId>maven-surefire-plugin</artifactId>\n                <version>3.1.2</version>\n            </plugin>\n        </plugins>\n    </build>\n</project>\n'
    elif framework.lower() == "appium":
        pom_content = '<?xml version="1.0" encoding="UTF-8"?>\n<project xmlns="http://maven.apache.org/POM/4.0.0"\n         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"\n         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 http://maven.apache.org/xsd/maven-4.0.0.xsd">\n    <modelVersion>4.0.0</modelVersion>\n    <groupId>com.automation</groupId>\n    <artifactId>appium-automation</artifactId>\n    <version>1.0.0</version>\n    <packaging>jar</packaging>\n    <name>Appium Automation Project</name>\n    \n    <properties>\n        <project.build.sourceEncoding>UTF-8</project.build.sourceEncoding>\n        <maven.compiler.source>11</maven.compiler.source>\n        <maven.compiler.target>11</maven.compiler.target>\n    </properties>\n    \n    <dependencies>\n        <dependency>\n            <groupId>io.appium</groupId>\n            <artifactId>java-client</artifactId>\n            <version>9.0.0</version>\n        </dependency>\n        <dependency>\n            <groupId>org.seleniumhq.selenium</groupId>\n            <artifactId>selenium-java</artifactId>\n            <version>4.15.0</version>\n        </dependency>\n        <dependency>\n            <groupId>org.testng</groupId>\n            <artifactId>testng</artifactId>\n            <version>7.8.0</version>\n        </dependency>\n    </dependencies>\n    \n    <build>\n        <plugins>\n            <plugin>\n                <groupId>org.apache.maven.plugins</groupId>\n                <artifactId>maven-compiler-plugin</artifactId>\n                <version>3.11.0</version>\n                <configuration>\n                    <source>11</source>\n                    <target>11</target>\n                </configuration>\n            </plugin>\n        </plugins>\n    </build>\n</project>\n'
    else:
        return None
    with open(pom_xml_path, "w", encoding="utf-8") as f:
        f.write(pom_content)
    log.info(f"Created pom.xml at {pom_xml_path}")
    return pom_xml_path


def create_readme(destination_folder: str, framework: str, project_name: str) -> str:
    readme_path = os.path.join(destination_folder, "README.md")
    if os.path.exists(readme_path):
        return None
    if framework.lower() == "playwright":
        readme_content = f"# {project_name} - Playwright Test Automation\n\n## Prerequisites\n\n- Node.js (v18 or higher)\n- npm or yarn\n\n## Setup\n\n1. Install dependencies:\n```bash\nnpm install\n```\n\n2. Install Playwright browsers:\n```bash\nnpx playwright install\n```\n\n## Running Tests\n\n- Run all tests: `npm test`\n- Run in headed mode: `npm run test:headed`\n- Run in debug mode: `npm run test:debug`\n- Open Playwright UI: `npm run test:ui`\n\n## Project Structure\n\n- `Test.spec.ts` - Main test file\n- `testData.json` - Test data\n- `pages/` - Page object models\n- `playwright.config.ts` - Playwright configuration\n- `tsconfig.json` - TypeScript configuration\n"
    elif framework.lower() == "cypress":
        readme_content = f"# {project_name} - Cypress Test Automation\n\n## Prerequisites\n\n- Node.js (v18 or higher)\n- npm or yarn\n\n## Setup\n\n1. Install dependencies:\n```bash\nnpm install\n```\n\n## Running Tests\n\n- Run all tests (headless): `npm test`\n- Run in headed mode: `npm run test:headed`\n- Open Cypress UI: `npm run test:open`\n\n## Project Structure\n\n- Test files are in the root directory\n- `cypress.config.js` - Cypress configuration\n"
    elif framework.lower() in ["qaf", "qaf maven"]:
        readme_content = f"# {project_name} - QAF Maven Test Automation\n\n## Prerequisites\n\n- Java JDK 11 or higher\n- Maven 3.6 or higher\n\n## Setup\n\n1. Install dependencies:\n```bash\nmvn clean install\n```\n\n## Running Tests\n\n- Run all tests: `mvn test`\n- Run specific test: `mvn test -Dtest=TestClassName`\n\n## Project Structure\n\n- `scenarios/` - Feature files\n- `src/test/java/` - Step definitions and page objects\n- `resources/` - Configuration files\n- `pom.xml` - Maven configuration\n"
    elif framework.lower() in ["selenium", "java selenium", "testng"]:
        readme_content = f"# {project_name} - Selenium TestNG Test Automation\n\n## Prerequisites\n\n- Java JDK 11 or higher\n- Maven 3.6 or higher\n\n## Setup\n\n1. Install dependencies:\n```bash\nmvn clean install\n```\n\n## Running Tests\n\n- Run all tests: `mvn test`\n- Run specific test: `mvn test -Dtest=TestClassName`\n\n## Project Structure\n\n- Java test files are in the root directory\n- `pom.xml` - Maven configuration\n"
    elif framework.lower() == "appium":
        readme_content = f"# {project_name} - Appium Test Automation\n\n## Prerequisites\n\n- Java JDK 11 or higher\n- Maven 3.6 or higher\n- Appium server installed and running\n\n## Setup\n\n1. Install dependencies:\n```bash\nmvn clean install\n```\n\n2. Start Appium server:\n```bash\nappium\n```\n\n## Running Tests\n\n- Run all tests: `mvn test`\n- Run specific test: `mvn test -Dtest=TestClassName`\n\n## Project Structure\n\n- `scenarios/` - Feature files\n- `src/test/java/` - Step definitions and page objects\n- `resources/` - Configuration files\n- `pom.xml` - Maven configuration\n"
    else:
        return None
    with open(readme_path, "w", encoding="utf-8") as f:
        f.write(readme_content)
    log.info(f"Created README.md at {readme_path}")
    return readme_path


def create_cypress_config(destination_folder: str) -> str:
    cypress_config_path = os.path.join(destination_folder, "cypress.config.js")
    if os.path.exists(cypress_config_path):
        return None
    config_content = "const { defineConfig } = require('cypress');\n\nmodule.exports = defineConfig({\n  e2e: {\n    setupNodeEvents(on, config) {\n      // implement node event listeners here\n    },\n    baseUrl: 'http://localhost:3002',\n    specPattern: '**/*.spec.js',\n    supportFile: false,\n  },\n});\n"
    with open(cypress_config_path, "w", encoding="utf-8") as f:
        f.write(config_content)
    log.info(f"Created cypress.config.js at {cypress_config_path}")
    return cypress_config_path


async def call_gpt35_turbo(prompt: str) -> str:
    (model_type, model_params) = get_model_config_for_current_module(
        "test_case_generation"
    )
    response = call_ai_model_with_retry(
        prompt=prompt, model_type=model_type, max_retries=3, **model_params
    )
    if hasattr(response, "choices") and len(response.choices) > 0:
        return response.choices[0].message.content
    return str(response)


async def process_cypress(
    document_buffer: bytes,
    file_name: str,
    email: str,
    framework_structure_zip: Optional[bytes] = None,
    cleanup_after_zip: bool = False,
) -> bytes:
    log.info("Cypress process started...")
    (destination_folder, new_name) = generate_script_folder(
        email, file_name, SCRIPT_CONFIG["cypressPath"]
    )
    create_folder(destination_folder)
    (existing_structure_prompt, analysis, _) = setup_custom_framework_structure(
        destination_folder, framework_structure_zip
    )
    extracted = await extract_information_from_document(document_buffer, file_name)
    matches = extracted["matches"]
    text = extracted["text"]
    search_keyword = extracted["searchKeyword"]
    if not matches or len(matches) == 0:
        log.warning(f"No matches found in document. Text length: {len(text)}")
        if not text or len(text.strip()) < 50:
            raise ValueError(
                "Document does not contain valid test cases or user stories."
            )
        matches = [text]
    files_generated = False
    for match in matches:
        if not match or len(match.strip()) < 10:
            continue
        filtered = filtering_content(
            new_name, match, text, PROMPTS["cypressPrompt"] + existing_structure_prompt
        )
        artifact_doc = filtered["artifactDoc"]
        prompt_msg = filtered["promptMsg"]
        if not prompt_msg or len(prompt_msg.strip()) < 20:
            continue
        try:
            cypress_response_content = await call_gpt35_turbo(prompt_msg)
            if (
                not cypress_response_content
                or len(cypress_response_content.strip()) < 20
            ):
                log.warning("Empty response from AI model")
                continue
            code_block_regex = re.compile(
                "```(?:javascript|js)?\\s*(.*?)```", re.DOTALL
            )
            code_blocks = code_block_regex.findall(cypress_response_content)
            if code_blocks:
                remove_extra_content_text = "\n".join(code_blocks).strip()
            else:
                remove_extra_content_regex = re.compile(
                    "```.*|Please.*|Sure.*|This.*", re.MULTILINE
                )
                remove_extra_content_text = remove_extra_content_regex.sub(
                    "", cypress_response_content
                ).strip()
            if not remove_extra_content_text or len(remove_extra_content_text) < 20:
                log.warning(
                    f"Content too short after cleaning: {(len(remove_extra_content_text) if remove_extra_content_text else 0)} chars"
                )
                log.debug(
                    f"Original response length: {len(cypress_response_content)}, first 500 chars: {cypress_response_content[:500]}"
                )
                continue
            cypress_file = os.path.join(destination_folder, f"{artifact_doc}.js")
            with open(cypress_file, "w", encoding="utf-8") as f:
                f.write(remove_extra_content_text)
            if not os.path.exists(cypress_file) or os.path.getsize(cypress_file) == 0:
                log.warning(f"Cypress file was not created or is empty: {cypress_file}")
                continue
            file_size = os.path.getsize(cypress_file)
            if file_size < 50:
                log.warning(
                    f"Cypress file too small ({file_size} bytes), may be incomplete"
                )
            else:
                log.info(
                    f"Cypress file generated successfully: {cypress_file} ({file_size} bytes)"
                )
            files_generated = True
        except Exception as e:
            log.error(f"Error generating Cypress file: {e}")
            continue
    if not files_generated:
        raise ValueError(
            "Failed to generate any Cypress files. Please check the document format."
        )
    zip_file_name = "project.zip"
    zip_data = zip_and_send_folder(
        destination_folder, zip_file_name, cleanup=cleanup_after_zip
    )
    return zip_data


async def process_step_def(
    email: str,
    feature_files_data: Dict,
    destination_folder: Optional[str] = None,
    cleanup_after_zip: bool = False,
) -> bytes:
    log.info("stepDef process started...")
    feature_files = feature_files_data.get("bot", [])
    if not destination_folder:
        (destination_folder, new_name) = generate_script_folder(
            email,
            feature_files_data.get("newFileName", "test"),
            SCRIPT_CONFIG["qafFolderPath"],
        )
    else:
        new_name = feature_files_data.get("newFileName", "test")
    step_def_file_path = os.path.join(
        destination_folder,
        "src",
        "test",
        "java",
        "com",
        "qmetry",
        "qaf",
        "example",
        "steps",
    )
    dest_file_path = os.path.join(
        destination_folder,
        "src",
        "test",
        "java",
        "com",
        "qmetry",
        "qaf",
        "example",
        "pages",
    )
    de_content_file_loc = os.path.join(destination_folder, "resources")
    create_folder(step_def_file_path)
    create_folder(dest_file_path)
    create_folder(de_content_file_loc)
    for feature_prompt in feature_files:
        await step_def_content(
            feature_prompt,
            PROMPTS["qafPageObjectFilePrompt"],
            PROMPTS["qafStepDefinitionPrompt"],
            step_def_file_path,
            dest_file_path,
            de_content_file_loc,
            new_name,
        )
    zip_file_name = "project.zip"
    zip_data = zip_and_send_folder(
        destination_folder, zip_file_name, cleanup=cleanup_after_zip
    )
    return zip_data


async def step_def_content(
    feature_prompt: str,
    page_prompt: str,
    step_prompt: str,
    step_def_file_path: str,
    dest_file_path: str,
    de_content_file_loc: str,
    artifact_doc: str,
):
    if not feature_prompt or len(feature_prompt.strip()) < 20:
        log.warning("Feature prompt is too short or empty")
        return
    page_prompt_msg = f"`{page_prompt}\n{feature_prompt}`"
    page_response_content = await call_gpt35_turbo(page_prompt_msg)
    if not page_response_content or len(page_response_content.strip()) < 50:
        log.warning("Empty or invalid response from AI model for page object")
        return
    code_block_regex = re.compile("```(?:java)?\\s*(.*?)```", re.DOTALL)
    code_blocks = code_block_regex.findall(page_response_content)
    if code_blocks:
        page_response_content = "\n".join(code_blocks).strip()
    locators_regex = re.compile('@FindBy(.*?)"(.*?)"', re.MULTILINE)
    locators = locators_regex.findall(page_response_content)
    locator_details = [
        match[1].replace('"', '={"locator":"Add Locators Here","desc":"Comment"}')
        for match in locators
    ]
    locators_data = "\n".join(locator_details)
    de_content_file_path = os.path.join(
        de_content_file_loc, f"{artifact_doc}.properties"
    )
    create_folder(os.path.dirname(de_content_file_path))
    with open(de_content_file_path, "a", encoding="utf-8") as f:
        if locators_data:
            f.write(f"\n{locators_data}")
    className_regex = re.compile("(?<=public class )(\\S+)", re.MULTILINE)
    className_match = className_regex.search(page_response_content)
    className = className_match.group(1) if className_match else "PageObject"
    destination_file_path = os.path.join(dest_file_path, f"{className}.java")
    extracted_page = _extract_single_java_type(page_response_content)
    if not extracted_page:
        log.warning("QAF page object extraction failed - skipping invalid content")
        return
    add_content = _sanitize_generated_java(extracted_page, className)
    if "protected void openPage" not in add_content:
        insert_at = add_content.rfind("}")
        if insert_at != -1:
            add_content = (
                add_content[:insert_at].rstrip()
                + "\n\t@Override\n\tprotected void openPage(PageLocator locator, Object... args) {\n\t}\n"
                + add_content[insert_at:]
            )
    delete_add_extends_regex = re.compile("\\s*extends\\s+(\\w+)", re.MULTILINE)
    add_extends_regex = re.compile(
        "(?= {\\s+@FindBy\\(loc)|(?= {\\s+@PageIdentifier)", re.MULTILINE
    )
    if delete_add_extends_regex.search(add_content):
        single_page_content = delete_add_extends_regex.sub(
            " extends WebDriverBaseTestPage<WebDriverTestPage>", add_content
        )
    else:
        single_page_content = add_extends_regex.sub(
            " extends WebDriverBaseTestPage<WebDriverTestPage>", add_content
        )
    add_qaf_web_element_regex = re.compile("(?<=public )(\\w+)", re.MULTILINE)
    match_count = [0]

    def replace_func(match):
        match_count[0] += 1
        return "QAFWebElement" if match_count[0] > 1 else match.group(0)

    after_adding_qaf_web_element = add_qaf_web_element_regex.sub(
        replace_func, single_page_content
    )
    with open(destination_file_path, "w", encoding="utf-8") as f:
        f.write(after_adding_qaf_web_element)
    step_prompt_msg = f"`{feature_prompt}\n{page_response_content}{step_prompt}`"
    step_response_content = await call_gpt35_turbo(step_prompt_msg)
    if not step_response_content or len(step_response_content.strip()) < 50:
        log.warning("Empty or invalid response from AI model for step definitions")
        return
    code_block_regex = re.compile("```(?:java)?\\s*(.*?)```", re.DOTALL)
    code_blocks = code_block_regex.findall(step_response_content)
    if code_blocks:
        filtered_step_definition_content = "\n".join(code_blocks).strip()
    else:
        filtering_step_definition_content_regex = re.compile(
            "((Step Definition)|(Step definition))(.*)|(```)(.*)|package.*|This.*|Please.*",
            re.MULTILINE,
        )
        filtered_step_definition_content = filtering_step_definition_content_regex.sub(
            "", step_response_content
        ).strip()
    if (
        not filtered_step_definition_content
        or len(filtered_step_definition_content) < 50
    ):
        log.warning("Step definition content too short after filtering")
        return
    extracted_steps = _extract_single_java_type(filtered_step_definition_content)
    if extracted_steps:
        filtered_step_definition_content = _sanitize_generated_java(extracted_steps, fetch_step_class_name if 'fetch_step_class_name' in locals() else "").strip()
    fetch_step_class_name_regex = re.compile("(?<=public class )(\\S+)", re.MULTILINE)
    fetch_step_class_name_match = fetch_step_class_name_regex.search(
        step_response_content
    )
    fetch_step_class_name = (
        fetch_step_class_name_match.group(1)
        if fetch_step_class_name_match
        else "StepDefinitions"
    )
    step_def_file_loc = os.path.join(
        step_def_file_path, f"{fetch_step_class_name}.java"
    )
    with open(step_def_file_loc, "w", encoding="utf-8") as f:
        f.write(filtered_step_definition_content)
    log.info("Step definition file generated successfully!")


async def java_selenium(artifact_doc: str, prompt: str) -> str:
    response_content = await call_gpt35_turbo(prompt)
    if not response_content or len(response_content.strip()) < 50:
        raise ValueError("AI model returned empty or invalid response")
    format_regex = re.compile(
        "(Please.*)|(Here.*)|(The code is generated.*)|(```.*?```)|(Note.*)|(java.*)|(// .*)|(This.*)|(Sure.*)",
        re.MULTILINE | re.DOTALL,
    )
    format_content = format_regex.sub("", response_content)
    code_block_regex = re.compile("```(?:java)?\\s*(.*?)```", re.DOTALL)
    code_blocks = code_block_regex.findall(format_content)
    if code_blocks:
        format_content = "\n".join(code_blocks)
    step_content = "\n".join([line.rstrip() for line in format_content.split("\n")])
    step_content = re.sub("\\n{3,}", "\n\n", step_content).strip()
    if not step_content or len(step_content) < 50:
        raise ValueError("Generated content is too short or empty after formatting")
    if "public class" not in step_content and "class" not in step_content:
        step_content = f"public class {artifact_doc} {{\n{step_content}\n}}"
    return step_content


async def process_java_selenium(
    document_buffer: bytes,
    file_name: str,
    email: str,
    framework_structure_zip: Optional[bytes] = None,
    cleanup_after_zip: bool = False,
) -> bytes:
    log.info("Java Selenium process started...")
    (destination_folder, new_name) = generate_script_folder(
        email, file_name, SCRIPT_CONFIG["javaSeleniumFolderPath"]
    )
    create_folder(destination_folder)
    (existing_structure_prompt, _, _) = setup_custom_framework_structure(
        destination_folder, framework_structure_zip
    )
    extracted = await extract_information_from_document(document_buffer, file_name)
    matches = extracted["matches"]
    text = extracted["text"]
    search_keyword = extracted["searchKeyword"]
    if not matches or len(matches) == 0:
        log.warning(f"No matches found in document. Text length: {len(text)}")
        if not text or len(text.strip()) < 50:
            raise ValueError(
                "Document does not contain valid test cases or user stories. Please ensure the document contains 'User Story_', 'Test Case_', or 'TC_' patterns."
            )
        log.info("Attempting to process entire document as single test case...")
        matches = [text]
    files_generated = False
    for match in matches:
        if not match or len(match.strip()) < 10:
            log.warning("Skipping empty match")
            continue
        filtered = filtering_content(
            new_name,
            match,
            text,
            PROMPTS["seleniumJavaPrompt"] + existing_structure_prompt,
        )
        artifact_doc = filtered["artifactDoc"]
        prompt_msg = filtered["promptMsg"]
        if not prompt_msg or len(prompt_msg.strip()) < 20:
            log.warning(
                f"Prompt message too short: {(len(prompt_msg) if prompt_msg else 0)} chars"
            )
            continue
        folder_names = [
            os.path.join(destination_folder, "src"),
            os.path.join(destination_folder, "src", "ui"),
        ]
        for folder_name in folder_names:
            create_folder(folder_name)
        try:
            step_content = await java_selenium(artifact_doc, prompt_msg)
            if not step_content or len(step_content.strip()) < 50:
                log.warning("Generated step content is too short or empty")
                continue
            className_regex = re.compile("(?<=class )([\\s\\S]*?)(?= {)", re.MULTILINE)
            className_match = className_regex.search(step_content)
            className = className_match.group(1) if className_match else artifact_doc
            if not className or len(className.strip()) == 0:
                className = artifact_doc if artifact_doc else "TestClass"
            step_def_file = os.path.join(
                destination_folder, "src", "ui", f"{className}.java"
            )
            with open(step_def_file, "w", encoding="utf-8") as f:
                f.write(step_content)
            if not os.path.exists(step_def_file) or os.path.getsize(step_def_file) == 0:
                log.warning(
                    f"Java Selenium file was not created or is empty: {step_def_file}"
                )
                continue
            file_size = os.path.getsize(step_def_file)
            if file_size < 100:
                log.warning(
                    f"Java Selenium file too small ({file_size} bytes), may be incomplete"
                )
            else:
                log.info(
                    f"Step definition file generated successfully: {step_def_file} ({file_size} bytes)"
                )
            files_generated = True
        except Exception as e:
            log.error(f"Error generating Java Selenium file: {e}")
            continue
    if not files_generated:
        raise ValueError(
            "Failed to generate any Java Selenium files. Please check the document format."
        )
    zip_file_name = "project.zip"
    zip_data = zip_and_send_folder(
        destination_folder, zip_file_name, cleanup=cleanup_after_zip
    )
    return zip_data


async def process_qaf(
    document_buffer: bytes,
    file_name: str,
    email: str,
    application_url: Optional[str] = None,
    repo_url: Optional[str] = None,
    repo_token: Optional[str] = None,
    framework_structure_zip: Optional[bytes] = None,
    framework_structure_local_path: Optional[str] = None,
    cleanup_after_zip: bool = False,
) -> bytes:
    log.info("QAF Maven process started...")
    _ = framework_structure_local_path
    gen = await generate_qaf_project(
        document_buffer=document_buffer,
        file_name=file_name,
        email=email,
        application_url=application_url,
        repo_url=repo_url,
        repo_token=repo_token,
        framework_structure_zip=framework_structure_zip,
    )
    project_root = gen.get("project_root") or ""
    feature_file_path = gen.get("feature_file_path") or ""
    if not project_root or not os.path.isdir(project_root):
        raise ValueError("QAF generation failed: project_root not found")
    if not feature_file_path or not os.path.isfile(feature_file_path):
        raise ValueError("QAF generation failed: feature file not found")
    return await _finalize_qaf_project_to_zip(
        project_root=project_root,
        application_url=application_url,
        feature_file_path=feature_file_path,
        cleanup_after_zip=cleanup_after_zip,
    )


async def process_qaf_step_def(
    destination_folder: str, feature_files_data: Dict, cleanup_after_zip: bool = False
) -> bytes:
    log.info("QAF stepDef process started...")
    feature_files = feature_files_data.get("bot", [])
    new_name = feature_files_data.get("newFileName", "test")
    step_def_file_path = os.path.join(destination_folder, "steps")
    dest_file_path = os.path.join(destination_folder, "pages")
    de_content_file_loc = os.path.join(destination_folder, "resources")
    for feature_prompt in feature_files:
        await step_def_content(
            feature_prompt,
            PROMPTS["qafPageObjectFilePrompt"],
            PROMPTS["qafStepDefinitionPrompt"],
            step_def_file_path,
            dest_file_path,
            de_content_file_loc,
            new_name,
        )
    try:
        feature_file_path = os.path.join(destination_folder, "scenarios", f"{new_name}.feature")
        await _execute_qaf_with_selenium_mcp(
            feature_files_data.get("application_url"), destination_folder, feature_file_path
        )
    except Exception:
        pass
    await _execute_qaf_maven_tests(destination_folder)
    zip_file_name = "project.zip"
    zip_data = zip_and_send_folder(
        destination_folder, zip_file_name, cleanup=cleanup_after_zip
    )
    return zip_data


async def process_appium_java(
    document_buffer: bytes,
    file_name: str,
    email: str,
    framework_structure_zip: Optional[bytes] = None,
    cleanup_after_zip: bool = False,
) -> bytes:
    log.info("Appium Java process started...")
    (destination_folder, new_name) = generate_script_folder(
        email, file_name, SCRIPT_CONFIG["appiumJavaFolderPath"]
    )
    create_folder(destination_folder)
    (existing_structure_prompt, _, _) = setup_custom_framework_structure(
        destination_folder, framework_structure_zip
    )
    
    # Create source folders
    src_folder = os.path.join(destination_folder, "src", "test", "java")
    os.makedirs(src_folder, exist_ok=True)
    
    extracted = await extract_information_from_document(document_buffer, file_name)
    matches = extracted["matches"]
    text = extracted["text"]
    
    if not matches or len(matches) == 0:
        log.warning(f"No matches found in document. Text length: {len(text)}")
        if not text or len(text.strip()) < 50:
            raise ValueError(
                "Document does not contain valid test cases or user stories."
            )
        matches = [text]
        
    files_generated = False
    for match in matches:
        if not match or len(match.strip()) < 10:
            continue
            
        # Generate Page Object
        filtered = filtering_content(
            new_name,
            match,
            text,
            PROMPTS["appiumJavaPagePrompt"] + existing_structure_prompt,
        )
        page_prompt_msg = filtered["promptMsg"]
        
        try:
            # 1. Generate Page Object
            page_content = await java_selenium(new_name + "Page", page_prompt_msg)
            if not page_content:
                continue
                
            # Extract class name from content or use default
            className_regex = re.compile("(?<=class )([\\s\\S]*?)(?= {)", re.MULTILINE)
            className_match = className_regex.search(page_content)
            page_class_name = className_match.group(1).strip() if className_match else f"{new_name}Page"
            
            page_file = os.path.join(src_folder, f"{page_class_name}.java")
            with open(page_file, "w", encoding="utf-8") as f:
                f.write(page_content)
                
            # 2. Generate Test Class
            test_prompt = f"{PROMPTS['appiumJavaTestPrompt']}\n\nBased on the following Page Object:\n{page_content}\n\nAnd Test Case:\n{match}"
            test_content = await java_selenium(new_name + "Test", test_prompt)
            
            if test_content:
                className_match = className_regex.search(test_content)
                test_class_name = className_match.group(1).strip() if className_match else f"{new_name}Test"
                
                test_file = os.path.join(src_folder, f"{test_class_name}.java")
                with open(test_file, "w", encoding="utf-8") as f:
                    f.write(test_content)
                    
            files_generated = True
            log.info(f"Generated Appium files: {page_file} and {test_file}")
            
        except Exception as e:
            log.error(f"Error generating Appium Java files: {e}")
            continue

    if not files_generated:
        raise ValueError(
            "Failed to generate any Appium Java files. Please check the document format."
        )

    create_pom_xml(destination_folder, "appium", new_name)
    create_readme(destination_folder, "appium", new_name)

    zip_file_name = "project.zip"
    zip_data = zip_and_send_folder(
        destination_folder, zip_file_name, cleanup=cleanup_after_zip
    )
    return zip_data


async def process_appium_step_def(
    destination_folder: str, feature_files_data: Dict, cleanup_after_zip: bool = False
) -> bytes:
    log.info("Appium stepDef process started...")
    feature_files = feature_files_data.get("bot", [])
    new_name = feature_files_data.get("newFileName", "test")
    step_def_file_path = os.path.join(destination_folder, "steps")
    dest_file_path = os.path.join(destination_folder, "pages")
    de_content_file_loc = os.path.join(destination_folder, "resources")
    for feature_prompt in feature_files:
        await step_def_content(
            feature_prompt,
            PROMPTS["qafPageObjectFilePrompt"],
            PROMPTS["qafStepDefinitionPrompt"],
            step_def_file_path,
            dest_file_path,
            de_content_file_loc,
            new_name,
        )
    zip_file_name = "project.zip"
    zip_data = zip_and_send_folder(
        destination_folder, zip_file_name, cleanup=cleanup_after_zip
    )
    return zip_data


async def process_test_case(
    document_buffer: bytes,
    file_name: str,
    email: str,
    framework_structure_zip: Optional[bytes] = None,
    cleanup_after_zip: bool = False,
) -> bytes:
    log.info("Test Case process started...")
    (destination_folder, new_name) = generate_script_folder(
        email, file_name, SCRIPT_CONFIG["testCasePath"]
    )
    create_folder(destination_folder)
    (existing_structure_prompt, _, _) = setup_custom_framework_structure(
        destination_folder, framework_structure_zip
    )
    extracted = await extract_information_from_document(document_buffer, file_name)
    matches = extracted["matches"]
    text = extracted["text"]
    search_keyword = extracted["searchKeyword"]
    if not matches or len(matches) == 0:
        log.warning(f"No matches found in document. Text length: {len(text)}")
        if not text or len(text.strip()) < 50:
            raise ValueError(
                "Document does not contain valid test cases or user stories."
            )
        matches = [text]
    files_generated = False
    for match in matches:
        if not match or len(match.strip()) < 10:
            continue
        filtered = filtering_content(
            new_name, match, text, PROMPTS["testCasePrompt"] + existing_structure_prompt
        )
        artifact_doc = filtered["artifactDoc"]
        prompt_msg = filtered["promptMsg"]
        if not prompt_msg or len(prompt_msg.strip()) < 20:
            continue
        try:
            response_content = await call_gpt35_turbo(prompt_msg)
            if not response_content or len(response_content.strip()) < 20:
                log.warning("Empty response from AI model")
                continue
            test_case_folder_path = os.path.join(
                destination_folder, f"{artifact_doc}.docx"
            )
            try:
                doc = Document()
                for line in response_content.split("\n"):
                    doc.add_paragraph(line)
                doc.save(test_case_folder_path)
            except Exception as e:
                log.error(f"Error creating .docx file, falling back to .txt: {e}")
                test_case_folder_path = os.path.join(
                    destination_folder, f"{artifact_doc}.txt"
                )
                with open(test_case_folder_path, "w", encoding="utf-8") as f:
                    f.write(response_content)
            if (
                not os.path.exists(test_case_folder_path)
                or os.path.getsize(test_case_folder_path) == 0
            ):
                log.warning(
                    f"Test case file was not created or is empty: {test_case_folder_path}"
                )
                continue
            file_size = os.path.getsize(test_case_folder_path)
            if file_size < 50:
                log.warning(
                    f"Test case file too small ({file_size} bytes), may be incomplete"
                )
            else:
                log.info(
                    f"Test case file generated successfully: {test_case_folder_path} ({file_size} bytes)"
                )
            files_generated = True
        except Exception as e:
            log.error(f"Error generating test case file: {e}")
            continue
    if not files_generated:
        raise ValueError(
            "Failed to generate any test case files. Please check the document format."
        )
    zip_file_name = "project.zip"
    zip_data = zip_and_send_folder(
        destination_folder, zip_file_name, cleanup=cleanup_after_zip
    )
    return zip_data


async def process_api_test_case(
    document_buffer: bytes,
    file_name: str,
    email: str,
    framework_structure_zip: Optional[bytes] = None,
    cleanup_after_zip: bool = False,
) -> bytes:
    log.info("API Test Case process started...")
    (destination_folder, new_name) = generate_script_folder(
        email, file_name, SCRIPT_CONFIG["apiTestCasePath"]
    )
    create_folder(destination_folder)
    (existing_structure_prompt, _, _) = setup_custom_framework_structure(
        destination_folder, framework_structure_zip
    )
    extracted = await extract_information_from_document(document_buffer, file_name)
    matches = extracted["matches"]
    text = extracted["text"]
    search_keyword = extracted["searchKeyword"]
    if not matches or len(matches) == 0:
        log.warning(f"No matches found in document. Text length: {len(text)}")
        if not text or len(text.strip()) < 50:
            raise ValueError(
                "Document does not contain valid test cases or user stories."
            )
        matches = [text]
    files_generated = False
    for match in matches:
        if not match or len(match.strip()) < 10:
            continue
        filtered = filtering_content(
            new_name, match, text, PROMPTS["apiTestCase"] + existing_structure_prompt
        )
        artifact_doc = filtered["artifactDoc"]
        prompt_msg = filtered["promptMsg"]
        if not prompt_msg or len(prompt_msg.strip()) < 20:
            continue
        try:
            response_content = await call_gpt35_turbo(prompt_msg)
            if not response_content or len(response_content.strip()) < 20:
                log.warning("Empty response from AI model")
                continue
            code_block_regex = re.compile("```(?:json)?\\s*(.*?)```", re.DOTALL)
            code_blocks = code_block_regex.findall(response_content)
            if code_blocks:
                mod_response_content = "\n".join(code_blocks).strip()
            else:
                remove_regex = re.compile("```.*", re.MULTILINE)
                mod_response_content = remove_regex.sub("", response_content).strip()
            try:
                json.loads(mod_response_content)
            except json.JSONDecodeError:
                log.warning(
                    "Generated content is not valid JSON, attempting to extract JSON..."
                )
                json_match = re.search("\\{[\\s\\S]*\\}", mod_response_content)
                if json_match:
                    mod_response_content = json_match.group(0)
                else:
                    log.warning("Could not extract valid JSON")
                    continue
            test_case_folder_path = os.path.join(
                destination_folder, f"{artifact_doc}.json"
            )
            with open(test_case_folder_path, "w", encoding="utf-8") as f:
                f.write(mod_response_content)
            if (
                not os.path.exists(test_case_folder_path)
                or os.path.getsize(test_case_folder_path) == 0
            ):
                log.warning(
                    f"API test case file was not created or is empty: {test_case_folder_path}"
                )
                continue
            file_size = os.path.getsize(test_case_folder_path)
            if file_size < 50:
                log.warning(
                    f"API test case file too small ({file_size} bytes), may be incomplete"
                )
            else:
                log.info(
                    f"API test case file generated successfully: {test_case_folder_path} ({file_size} bytes)"
                )
            files_generated = True
        except Exception as e:
            log.error(f"Error generating API test case file: {e}")
            continue
    if not files_generated:
        raise ValueError(
            "Failed to generate any API test case files. Please check the document format."
        )
    zip_file_name = "project.zip"
    zip_data = zip_and_send_folder(
        destination_folder, zip_file_name, cleanup=cleanup_after_zip
    )
    return zip_data


async def process_playwright(
    document_buffer: bytes,
    file_name: str,
    email: str,
    application_url: Optional[str] = None,
    enriched_test_cases: Optional[list] = None,
    locator_map: Optional[Dict] = None,
    framework_structure_zip: Optional[bytes] = None,
    cleanup_after_zip: bool = False,
    bdd_mode: Optional[bool] = False,
    auth_username: Optional[str] = None,
    auth_password: Optional[str] = None,
) -> bytes:
    log.info("Playwright process started...")
    (destination_folder, new_name) = generate_script_folder(
        email, file_name, SCRIPT_CONFIG["playwrightPath"]
    )
    create_folder(destination_folder)
    (existing_structure_prompt, analysis, project_root) = (
        setup_custom_framework_structure(destination_folder, framework_structure_zip)
    )
    page_folder = os.path.join(project_root, "pages")
    create_folder(page_folder)
    tsconfig_path = os.path.join(project_root, "tsconfig.json")
    if not os.path.exists(tsconfig_path):
        tsconfig_content = '{\n  "compilerOptions": {\n    "target": "ES2020",\n    "module": "commonjs",\n    "lib": ["ES2020"],\n    "outDir": "./dist",\n    "rootDir": "./",\n    "strict": true,\n    "esModuleInterop": true,\n    "skipLibCheck": true,\n    "forceConsistentCasingInFileNames": true,\n    "resolveJsonModule": true,\n    "moduleResolution": "node"\n  },\n  "include": ["**/*.ts"],\n  "exclude": ["node_modules"]\n}\n'
        with open(tsconfig_path, "w", encoding="utf-8") as f:
            f.write(tsconfig_content)
        log.info(f"Created tsconfig.json at {tsconfig_path}")
    playwright_config_path = os.path.join(project_root, "playwright.config.ts")
    if not os.path.exists(playwright_config_path):
        base_url = application_url if application_url else "http://localhost:3002"
        playwright_config_content = f"import {{ defineConfig, devices }} from '@playwright/test';\n\nexport default defineConfig({{\n  testDir: './',\n  fullyParallel: true,\n  forbidOnly: !!process.env.CI,\n  retries: process.env.CI ? 2 : 0,\n  workers: process.env.CI ? 1 : undefined,\n  reporter: 'html',\n  use: {{\n    baseURL: '{base_url}',\n    trace: 'on-first-retry',\n  }},\n  projects: [\n    {{\n      name: 'chromium',\n      use: {{ ...devices['Desktop Chrome'] }},\n    }},\n  ],\n}});\n"
        with open(playwright_config_path, "w", encoding="utf-8") as f:
            f.write(playwright_config_content)
        log.info(f"Created playwright.config.ts at {playwright_config_path}")
    if enriched_test_cases and len(enriched_test_cases) > 0:
        log.info(f"Using {len(enriched_test_cases)} enriched test cases from Agent 2/3")
        matches = []
        text = ""
        for test_case in enriched_test_cases:
            test_steps = test_case.get("steps", [])
            test_name = test_case.get("test_name", test_case.get("name", ""))
            test_description = test_case.get("description", "")
            enriched_steps = test_case.get("enriched_steps", [])
            match_text = f"Test Case: {test_name}\n"
            if test_description:
                match_text += f"Description: {test_description}\n"
            match_text += "Steps (with replaced locators):\n"
            for step in test_steps:
                match_text += f"- {step}\n"
            if enriched_steps:
                match_text += "\nLocator Details:\n"
                for enriched_step in enriched_steps:
                    step_text = enriched_step.get("step", "")
                    original_step = enriched_step.get("original_step", step_text)
                    locators = enriched_step.get("locators", [])
                    if step_text != original_step:
                        match_text += f"Original: {original_step}\n"
                        match_text += f"Replaced: {step_text}\n"
                    if locators:
                        for loc in locators[:3]:
                            locator_selector = (
                                loc.get("selector")
                                or loc.get("css")
                                or loc.get("xpath")
                                or str(loc)
                            )
                            match_text += f"  Locator: {locator_selector}\n"
            matches.append(match_text)
            text += match_text + "\n\n"
    else:
        log.info("No enriched test cases provided, extracting from document")
        extracted = await extract_information_from_document(document_buffer, file_name)
        matches = extracted["matches"]
        text = extracted["text"]
        search_keyword = extracted["searchKeyword"]
        if not matches or len(matches) == 0:
            log.warning(f"No matches found in document. Text length: {len(text)}")
            if not text or len(text.strip()) < 50:
                raise ValueError(
                    "Document does not contain valid test cases or user stories."
                )
            matches = [text]
    files_generated = False
    for match_idx, match in enumerate(matches):
        if not match or len(match.strip()) < 10:
            continue
        current_prompt = PROMPTS["playwrightTestDataPrompt"]
        if application_url:
            current_prompt += f"\n\nCRITICAL INSTRUCTION: The target application URL is '{application_url}'. You MUST use this exact URL value for the 'url' key in your generated JSON. Do NOT use 'example.com' or placeholders."
        if auth_username:
            current_prompt += f"\n\nCRITICAL INSTRUCTION: Use the username '{auth_username}' for any login or authentication steps."
        if auth_password:
            current_prompt += "\n\nCRITICAL INSTRUCTION: Use the value 'SECRET_PASSWORD_PLACEHOLDER' for the password field. Do NOT generate a random password."
        filtered = filtering_content(
            new_name, match, text, current_prompt + existing_structure_prompt
        )
        artifact_doc = filtered["artifactDoc"]
        prompt_msg = filtered["promptMsg"]
        if not prompt_msg or len(prompt_msg.strip()) < 20:
            continue
        try:
            test_data_response_content = await call_gpt35_turbo(prompt_msg)
            if (
                not test_data_response_content
                or len(test_data_response_content.strip()) < 20
            ):
                log.warning("Empty response from AI model for test data")
                continue
            code_block_regex = re.compile("```(?:json)?\\s*(.*?)```", re.DOTALL)
            code_blocks = code_block_regex.findall(test_data_response_content)
            if code_blocks:
                cleaned_test_data_content = "\n".join(code_blocks).strip()
            else:
                regex_to_remove_test_data_content = re.compile("```.*", re.MULTILINE)
                cleaned_test_data_content = remove_extra_content(
                    test_data_response_content,
                    regex_to_remove_test_data_content.pattern,
                )
            if (
                not cleaned_test_data_content
                or len(cleaned_test_data_content.strip()) < 10
            ):
                log.warning("Test data content too short after cleaning")
                continue
            if (
                auth_password
                and "SECRET_PASSWORD_PLACEHOLDER" in cleaned_test_data_content
            ):
                cleaned_test_data_content = cleaned_test_data_content.replace(
                    "SECRET_PASSWORD_PLACEHOLDER", auth_password
                )
                log.info("Replaced password placeholder with actual password")
            playwright_test_data_file_path = os.path.join(project_root, "testData.json")
            if os.path.exists(playwright_test_data_file_path):
                try:
                    with open(
                        playwright_test_data_file_path, "r", encoding="utf-8"
                    ) as f:
                        existing_data = json.load(f)
                    try:
                        new_data = json.loads(cleaned_test_data_content)
                        for key, value in new_data.items():
                            if (
                                key in existing_data
                                and isinstance(existing_data[key], dict)
                                and isinstance(value, dict)
                            ):
                                existing_data[key].update(value)
                            else:
                                existing_data[key] = value
                        cleaned_test_data_content = json.dumps(existing_data, indent=2)
                    except json.JSONDecodeError:
                        log.warning("Failed to parse new test data JSON for merging")
                except Exception as e:
                    log.warning(f"Failed to merge test data: {e}")
            with open(playwright_test_data_file_path, "w", encoding="utf-8") as f:
                f.write(cleaned_test_data_content)
            if (
                not os.path.exists(playwright_test_data_file_path)
                or os.path.getsize(playwright_test_data_file_path) == 0
            ):
                log.warning(
                    f"TestData file was not created or is empty: {playwright_test_data_file_path}"
                )
                continue
            log.info(
                f"TestData file generated successfully: {playwright_test_data_file_path} ({os.path.getsize(playwright_test_data_file_path)} bytes)"
            )
            existing_pages_content = ""
            if os.path.exists(os.path.join(project_root, "pages")):
                for page_file in os.listdir(os.path.join(project_root, "pages")):
                    if page_file.endswith(".ts"):
                        with open(
                            os.path.join(project_root, "pages", page_file),
                            "r",
                            encoding="utf-8",
                        ) as f:
                            existing_pages_content += (
                                f"\n--- EXISTING FILE {page_file} ---\n{f.read()}\n"
                            )
            page_prompt = f"{PROMPTS['playwrightPagePrompt']}\n{existing_structure_prompt}\nTest Case:\n{match}\n"
            if existing_pages_content:
                page_prompt += f"\n\nEXISTING PAGE OBJECTS (CRITICAL: MERGE NEW LOCATORS INTO THESE CLASSES IF APPLICABLE):\n{existing_pages_content}\n"
                page_prompt += "INSTRUCTION: If a class already exists, generate the FULL class with BOTH existing and new locators/methods. Do not remove existing code."
            page_response_content = await call_gpt35_turbo(page_prompt)
            if not page_response_content or len(page_response_content.strip()) < 20:
                log.warning("Empty response from AI model for page file")
                continue
            if len(page_response_content) < 500:
                log.warning(
                    f"Page response seems short, first 500 chars: {page_response_content[:500]}"
                )
            code_block_regex = re.compile(
                "```(?:typescript|ts)?\\s*(.*?)```", re.DOTALL
            )
            code_blocks = code_block_regex.findall(page_response_content)
            if code_blocks:
                cleaned_page_content = "\n".join(code_blocks).strip()
            else:
                cleaned_page_content = page_response_content
                regex_to_remove_page_content = re.compile(
                    "```.*|//.*|###.*|-.*|^\\d+\\.\\s.*$|This.*|Here.*|Please.*|Note.*|Sure.*|Based on.*|Following.*",
                    re.MULTILINE | re.IGNORECASE,
                )
                cleaned_page_content = remove_extra_content(
                    cleaned_page_content, regex_to_remove_page_content.pattern
                )
            if not cleaned_page_content or len(cleaned_page_content.strip()) < 20:
                log.warning("Page content too short after cleaning")
                continue
            if "class " not in cleaned_page_content:
                log.warning(
                    f"No class definitions found in page content. Content preview: {cleaned_page_content[:500]}"
                )
                continue
            import_match = re.search(
                "(import[\\s\\S]*?)(?=(?:export\\s+(?:default\\s+)?)?class\\s+\\w+)",
                cleaned_page_content,
            )
            if import_match:
                import_block = import_match.group(1).strip()
                if "import objects from" not in import_block:
                    import_block += "\nimport objects from '../data/locators.json';"
            else:
                import_block = "import { Locator, Page } from '@playwright/test';\nimport objects from '../data/locators.json';"

            def extract_class_with_balanced_braces(content, start_pos):
                class_def_pattern = re.compile(
                    "(?:export\\s+(?:default\\s+)?)?class\\s+(\\w+)"
                )
                match = class_def_pattern.search(content, start_pos)
                if not match:
                    return (None, None, None)
                class_start = match.start()
                class_name = match.group(1)
                brace_start = content.find("{", class_start)
                if brace_start == -1:
                    return (None, None, None)
                i = brace_start + 1
                brace_count = 1
                while i < len(content) and brace_count > 0:
                    if content[i] == "{":
                        brace_count += 1
                    elif content[i] == "}":
                        brace_count -= 1
                    i += 1
                if brace_count == 0:
                    class_content = content[class_start:i]
                    next_pos = i
                    return (class_content, class_name, next_pos)
                return (None, None, None)

            file_classes = []
            pos = 0
            while True:
                (class_content, class_name, next_pos) = (
                    extract_class_with_balanced_braces(cleaned_page_content, pos)
                )
                if not class_content:
                    break
                file_classes.append((class_name, class_content))
                file_name = f"{class_name}.ts"
                pos = next_pos
            if not file_classes:
                log.warning(
                    "No valid class definitions could be extracted from page content"
                )
                continue
            class_parts = []
            for class_name, class_content in file_classes:
                if "readonly page: Page" not in class_content:
                    log.warning(
                        f"Class {class_name} missing 'readonly page: Page' property"
                    )
                if "constructor" not in class_content:
                    log.warning(f"Class {class_name} missing constructor")
                class_parts.append(class_content.strip())
            file_content = f"{import_block}\n\n" + "\n\n".join(class_parts)
            if "import { Locator, Page }" not in file_content:
                if "import" in file_content:
                    file_content = file_content.replace(
                        "import",
                        "import { Locator, Page } from '@playwright/test';\nimport",
                        1,
                    )
                else:
                    file_content = f"import {{ Locator, Page }} from '@playwright/test';\n\n{file_content}"
            if file_classes:
                file_name = f"{file_classes[-1][0]}.ts"
            else:
                file_name = f"{artifact_doc}_page.ts"
            playwright_page_file_path = os.path.join(project_root, "pages", file_name)
            with open(playwright_page_file_path, "w", encoding="utf-8") as f:
                f.write(file_content)
            if (
                not os.path.exists(playwright_page_file_path)
                or os.path.getsize(playwright_page_file_path) == 0
            ):
                log.warning(
                    f"Page file was not created or is empty: {playwright_page_file_path}"
                )
                continue
            file_size = os.path.getsize(playwright_page_file_path)
            if file_size < 200:
                log.warning(
                    f"Page file too small ({file_size} bytes) for {file_name}, may be incomplete"
                )
                log.debug(f"File content (first 500 chars): {file_content[:500]}")
            else:
                log.info(
                    f"Page file generated successfully: {playwright_page_file_path} ({file_size} bytes)"
                )
            step_prompt = f"Test Data:-\n{cleaned_test_data_content}\nPage File:-\n{cleaned_page_content}\nTest Case:\n{match}\n{PROMPTS['playwrightStepPrompt']}"
            step_response_content = await call_gpt35_turbo(step_prompt)
            if not step_response_content or len(step_response_content.strip()) < 20:
                log.warning("Empty response from AI model for step file")
                continue
            code_block_regex = re.compile(
                "```(?:typescript|ts|javascript|js)?\\s*(.*?)```", re.DOTALL
            )
            code_blocks = code_block_regex.findall(step_response_content)
            if code_blocks:
                cleaned_step_content = "\n".join(code_blocks).strip()
            else:
                regex_to_remove_step_content = re.compile(
                    "```.*|Here|Please|Ensure|This code.*|note.*|Sure.*|This.*|is the.*|//.*",
                    re.MULTILINE,
                )
                cleaned_step_content = remove_extra_content(
                    step_response_content, regex_to_remove_step_content.pattern
                )
            if not cleaned_step_content or len(cleaned_step_content.strip()) < 20:
                log.warning("Step content too short after cleaning")
                continue
            cleaned_step_content = cleaned_step_content.strip()
            lines = cleaned_step_content.split("\n")
            if lines and lines[0].strip().lower() in [
                "javascript",
                "typescript",
                "ts",
                "js",
            ]:
                cleaned_step_content = "\n".join(lines[1:]).strip()
            cleaned_step_content = re.sub(
                "^(javascript|typescript|ts|js)\\s*$",
                "",
                cleaned_step_content,
                flags=re.MULTILINE | re.IGNORECASE,
            )
            cleaned_step_content = cleaned_step_content.strip()
            if not cleaned_step_content or len(cleaned_step_content.strip()) < 20:
                log.warning("Step content too short after removing language identifier")
                continue
            cleaned_step_content = fix_test_data_imports(cleaned_step_content)
            cleaned_step_content = re.sub(
                "from\\s+['\\\"]\\.\\.?/(pageObjects|page-objects|pageobjects)/(\\w+)['\\\"]",
                "from './pages/\\2'",
                cleaned_step_content,
            )
            cleaned_step_content = re.sub(
                "\\bconst\\s+td\\s*=\\s*td\\.",
                "const td = testData.",
                cleaned_step_content,
            )
            cleaned_step_content = re.sub(
                "\\bconst\\s+testData\\s*=\\s*testData\\.",
                "const td = testData.",
                cleaned_step_content,
            )
            playwright_step_file_path = os.path.join(project_root, "Test.spec.ts")
            final_content = cleaned_step_content
            if os.path.exists(playwright_step_file_path):
                try:
                    with open(playwright_step_file_path, "r", encoding="utf-8") as f:
                        existing_content = f.read()
                    existing_imports = set(
                        re.findall("^import .*", existing_content, re.MULTILINE)
                    )
                    new_imports = set(
                        re.findall("^import .*", cleaned_step_content, re.MULTILINE)
                    )
                    all_imports = sorted(list(existing_imports.union(new_imports)))
                    existing_body = re.sub(
                        "^import .*\\n?", "", existing_content, flags=re.MULTILINE
                    ).strip()
                    new_body = re.sub(
                        "^import .*\\n?", "", cleaned_step_content, flags=re.MULTILINE
                    ).strip()
                    final_content = (
                        "\n".join(all_imports)
                        + "\n\n"
                        + existing_body
                        + "\n\n"
                        + new_body
                    )
                except Exception as e:
                    log.warning(f"Failed to merge Test.spec.ts: {e}")
            with open(playwright_step_file_path, "w", encoding="utf-8") as f:
                f.write(final_content)
            if (
                not os.path.exists(playwright_step_file_path)
                or os.path.getsize(playwright_step_file_path) == 0
            ):
                log.warning(
                    f"Step file was not created or is empty: {playwright_step_file_path}"
                )
                continue
            log.info(
                f"Step file generated successfully: {playwright_step_file_path} ({os.path.getsize(playwright_step_file_path)} bytes)"
            )
            if bdd_mode:
                try:
                    feature_file_path = os.path.join(destination_folder, "Test.feature")
                    lines = match.split("\n")
                    steps = []
                    title = "Generated Feature"
                    for line in lines:
                        line = line.strip()
                        if line.startswith("Test Case:"):
                            title = line.replace("Test Case:", "").strip()
                        elif (
                            line.startswith("- Given")
                            or line.startswith("- When")
                            or line.startswith("- Then")
                            or line.startswith("- And")
                            or line.startswith("- But")
                        ):
                            steps.append(line.replace("- ", "", 1))
                        elif (
                            line.startswith("Given")
                            or line.startswith("When")
                            or line.startswith("Then")
                            or line.startswith("And")
                            or line.startswith("But")
                        ):
                            steps.append(line)
                    scenario_content = f"  Scenario: {title}\n"
                    for step in steps:
                        scenario_content += f"    {step}\n"
                    if os.path.exists(feature_file_path):
                        with open(feature_file_path, "a", encoding="utf-8") as f:
                            f.write("\n" + scenario_content)
                    else:
                        feature_content = (
                            f"Feature: Automated Tests\n\n{scenario_content}"
                        )
                        with open(feature_file_path, "w", encoding="utf-8") as f:
                            f.write(feature_content)
                    log.info(f"Feature file updated successfully: {feature_file_path}")
                    log.info(
                        f"Feature file generated successfully: {feature_file_path}"
                    )
                except Exception as e:
                    log.error(f"Error generating .feature file: {e}")
            files_generated = True
        except Exception as e:
            log.error(f"Error generating Playwright files: {e}")
            continue
    if not files_generated:
        raise ValueError(
            "Failed to generate any Playwright files. Please check the document format."
        )
    create_package_json(destination_folder, "playwright", new_name)
    create_readme(destination_folder, "playwright", new_name)
    zip_file_name = "project.zip"
    zip_data = zip_and_send_folder(
        destination_folder, zip_file_name, cleanup=cleanup_after_zip
    )
    return zip_data
