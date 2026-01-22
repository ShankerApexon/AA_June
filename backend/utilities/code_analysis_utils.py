import os
import re
from typing import Any, Dict, Optional

from logger import putlog

log = putlog("CodeAnalysisUtils")


def analyze_project_structure(root_dir: str) -> Dict[str, Any]:
    analysis = {
        "files": {},
        "summary": {
            "total_classes": 0,
            "total_methods": 0,
            "total_test_cases": 0,
            "page_objects": [],
            "test_files": [],
            "reusable_methods": [],
        },
    }
    if not os.path.exists(root_dir):
        log.warning(f"Directory does not exist: {root_dir}")
        return analysis
    for root, _, files in os.walk(root_dir):
        for file in files:
            file_path = os.path.join(root, file)
            rel_path = os.path.relpath(file_path, root_dir)
            file_analysis = None
            if file.endswith((".ts", ".tsx")):
                file_analysis = analyze_typescript_file(file_path)
            elif file.endswith(".js"):
                file_analysis = analyze_javascript_file(file_path)
            elif file.endswith(".java"):
                file_analysis = analyze_java_file(file_path)
            if file_analysis:
                analysis["files"][rel_path] = file_analysis
                classes = file_analysis.get("classes", [])
                methods = file_analysis.get("methods", [])
                analysis["summary"]["total_classes"] += len(classes)
                analysis["summary"]["total_methods"] += len(methods)
                if "pages" in rel_path.lower() or any(
                    (cls.endswith("Page") for cls in classes)
                ):
                    for cls in classes:
                        analysis["summary"]["page_objects"].append(
                            {"name": cls, "file": rel_path, "methods": methods}
                        )
                if file_analysis.get("is_test_file"):
                    test_cases = file_analysis.get("test_cases", [])
                    analysis["summary"]["total_test_cases"] += len(test_cases)
                    analysis["summary"]["test_files"].append(
                        {"file": rel_path, "test_cases": test_cases}
                    )
                for method in methods:
                    if is_reusable_method(method):
                        analysis["summary"]["reusable_methods"].append(
                            {
                                "name": method,
                                "file": rel_path,
                                "class": classes[0] if classes else "global",
                            }
                        )
    log.info(
        f"Analysis complete: {analysis['summary']['total_classes']} classes, {analysis['summary']['total_methods']} methods, {analysis['summary']['total_test_cases']} test cases found"
    )
    return analysis


def is_reusable_method(method_name: str) -> bool:
    reusable_patterns = [
        "login",
        "logout",
        "click",
        "navigate",
        "fill",
        "enter",
        "select",
        "wait",
        "verify",
        "assert",
        "check",
        "goto",
        "open",
        "close",
        "submit",
        "clear",
        "type",
        "press",
        "hover",
        "scroll",
    ]
    method_lower = method_name.lower()
    return any((pattern in method_lower for pattern in reusable_patterns))


def analyze_typescript_file(file_path: str) -> Optional[Dict[str, Any]]:
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()
        result = {
            "classes": [],
            "methods": [],
            "test_cases": [],
            "is_test_file": False,
            "imports": [],
        }
        class_pattern = re.compile("(?:export\\s+)?(?:default\\s+)?class\\s+(\\w+)")
        result["classes"] = class_pattern.findall(content)
        method_pattern = re.compile(
            "(?:public|private|protected|async)?\\s*(\\w+)\\s*\\([^)]*\\)\\s*(?::\\s*[\\w<>]+)?\\s*\\{"
        )
        all_methods = method_pattern.findall(content)
        keywords = {
            "constructor",
            "if",
            "for",
            "while",
            "switch",
            "catch",
            "function",
            "export",
            "import",
        }
        result["methods"] = [m for m in all_methods if m not in keywords]
        if (
            re.search("from\\s+['\\\"]@playwright/test['\\\"]", content)
            or re.search("describe\\s*\\(", content)
            or re.search("test\\s*\\(", content)
        ):
            result["is_test_file"] = True
            test_pattern = re.compile("test\\s*\\(\\s*['\\\"]([^'\\\"]+)['\\\"]")
            result["test_cases"] = test_pattern.findall(content)
        import_pattern = re.compile("import\\s+.*?from\\s+['\\\"]([^'\\\"]+)['\\\"]")
        result["imports"] = import_pattern.findall(content)
        return (
            result
            if result["classes"] or result["methods"] or result["test_cases"]
            else None
        )
    except Exception as e:
        log.warning(f"Error analyzing TypeScript file {file_path}: {e}")
        return None


def analyze_javascript_file(file_path: str) -> Optional[Dict[str, Any]]:
    return analyze_typescript_file(file_path)


def analyze_java_file(file_path: str) -> Optional[Dict[str, Any]]:
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()
        result = {
            "classes": [],
            "methods": [],
            "test_cases": [],
            "is_test_file": False,
            "imports": [],
        }
        class_pattern = re.compile(
            "(?:public|protected|private)?\\s*(?:static)?\\s*class\\s+(\\w+)"
        )
        result["classes"] = class_pattern.findall(content)
        method_pattern = re.compile(
            "(?:public|protected|private)\\s+(?:static\\s+)?(?:\\w+(?:<.*?>)?\\s+)(\\w+)\\s*\\([^)]*\\)"
        )
        result["methods"] = method_pattern.findall(content)
        if re.search("@Test|@QAFTestStep", content):
            result["is_test_file"] = True
            test_pattern = re.compile("@Test[^}]*?public\\s+void\\s+(\\w+)\\s*\\(")
            result["test_cases"] = test_pattern.findall(content)
        import_pattern = re.compile("import\\s+([\\w.]+);")
        result["imports"] = import_pattern.findall(content)
        return (
            result
            if result["classes"] or result["methods"] or result["test_cases"]
            else None
        )
    except Exception as e:
        log.warning(f"Error analyzing Java file {file_path}: {e}")
        return None


def format_analysis_for_ai_prompt(analysis: Dict[str, Any]) -> str:
    if not analysis or not analysis.get("files"):
        return ""
    summary = analysis.get("summary", {})
    prompt_parts = [
        "\n" + "=" * 80,
        "EXISTING PROJECT STRUCTURE - DO NOT RECREATE THESE COMPONENTS",
        "=" * 80,
    ]
    prompt_parts.append("\nSUMMARY:")
    prompt_parts.append(f"- Total Classes: {summary.get('total_classes', 0)}")
    prompt_parts.append(f"- Total Methods: {summary.get('total_methods', 0)}")
    prompt_parts.append(f"- Total Test Cases: {summary.get('total_test_cases', 0)}")
    page_objects = summary.get("page_objects", [])
    if page_objects:
        prompt_parts.append("\nEXISTING PAGE OBJECTS (REUSE THESE):")
        for po in page_objects[:10]:
            methods = ", ".join(po.get("methods", [])[:15])
            prompt_parts.append(f"  - {po['name']} ({po['file']})")
            prompt_parts.append(f"    Methods: {methods}")
    reusable = summary.get("reusable_methods", [])
    if reusable:
        prompt_parts.append("\nREUSABLE METHODS ALREADY IMPLEMENTED:")
        method_groups = {}
        for method in reusable[:20]:
            class_name = method.get("class", "global")
            if class_name not in method_groups:
                method_groups[class_name] = []
            method_groups[class_name].append(method["name"])
        for class_name, methods in method_groups.items():
            prompt_parts.append(f"  - {class_name}: {', '.join(methods)}")
    test_files = summary.get("test_files", [])
    if test_files:
        prompt_parts.append("\nEXISTING TEST CASES:")
        for tf in test_files[:5]:
            test_cases = ", ".join(tf.get("test_cases", [])[:5])
            prompt_parts.append(f"  - {tf['file']}: {test_cases}")
    prompt_parts.extend(
        [
            "\n" + "-" * 80,
            "INSTRUCTIONS FOR NEW CODE GENERATION:",
            "1. ANALYZE the existing methods above before generating new code",
            "2. REUSE existing methods whenever possible - DO NOT duplicate them",
            "3. If a Page Object exists, ADD methods to it instead of creating a new class",
            "4. Only generate NEW methods that are not already implemented",
            "5. Match the coding style and patterns of existing code",
            "6. Import and call existing methods in your test cases",
            "-" * 80 + "\n",
        ]
    )
    return "\n".join(prompt_parts)
