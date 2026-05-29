import os
import xml.etree.ElementTree as ET
import shutil
from pathlib import Path
from typing import Dict

from logger import putlog
from services.test_executor.base_executor import BaseExecutor

log = putlog("MavenExecutor")


def _strip_env_path(value: str) -> str:
    value = (value or "").strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("\"", "'"):
        return value[1:-1]
    return value


def _maven_bin_to_home(mvn_bin: Path) -> Path:
    return mvn_bin.resolve().parent.parent


def _maven_distribution_complete(mvn_bin: Path) -> bool:
    try:
        home = _maven_bin_to_home(mvn_bin)
    except OSError:
        return False
    lib = home / "lib"
    if not lib.is_dir():
        return False
    try:
        return any(p.suffix.lower() == ".jar" for p in lib.iterdir())
    except OSError:
        return False


class MavenExecutor(BaseExecutor):

    def __init__(self, test_folder: str, framework: str):
        super().__init__(test_folder, framework)
        self.pom_file = self.test_folder / "pom.xml"
        self.flattened_pom_file = self.test_folder / ".flattened-pom.xml"
        self.test_results_xml = self.test_folder / "test-results.xml"

    def _resolve_mvn(self) -> str:
        backend_dir = Path(__file__).resolve().parents[2]
        bundled_bin = backend_dir / "tools" / "maven" / "apache-maven-3.9.6" / "bin"
        bundled_mvn_cmd = bundled_bin / "mvn.cmd"
        bundled_mvn = bundled_bin / "mvn"
        candidates: list[Path] = []
        mvn_cmd_env = _strip_env_path(os.environ.get("MVN_CMD", "") or "")
        if mvn_cmd_env:
            candidates.append(Path(mvn_cmd_env))
        maven_home = _strip_env_path(os.environ.get("MAVEN_HOME", "") or "")
        if maven_home:
            mh = Path(maven_home)
            if os.name == "nt":
                candidates.append(mh / "bin" / "mvn.cmd")
            candidates.append(mh / "bin" / "mvn")
        candidates.extend(
            [
                bundled_mvn_cmd,
                bundled_mvn,
                Path(shutil.which("mvn.cmd") or ""),
                Path(shutil.which("mvn") or ""),
            ]
        )
        seen: set[str] = set()
        for c in candidates:
            if not c or str(c) == "" or str(c) == ".":
                continue
            try:
                key = str(c.resolve())
            except OSError:
                key = str(c)
            if key in seen:
                continue
            seen.add(key)
            if c.exists() and _maven_distribution_complete(c):
                log.info("MavenExecutor resolved mvn=%s", key)
                return str(c)
        for c in (
            bundled_mvn_cmd,
            bundled_mvn,
            Path(shutil.which("mvn.cmd") or ""),
            Path(shutil.which("mvn") or ""),
        ):
            if c and str(c) and str(c) != "." and c.exists():
                log.warning(
                    "MavenExecutor incomplete Maven at %s (missing lib/*.jar). Set MAVEN_HOME or MVN_CMD to a full Apache Maven install.",
                    str(c),
                )
                return str(c)
        return "mvn.cmd" if os.name == "nt" else "mvn"

    def _resolve_qaf_fallback_mvn(self) -> str:
        explicit = (os.environ.get("QAF_FALLBACK_MVN_CMD") or "").strip()
        explicit = _strip_env_path(explicit)
        if explicit:
            p = Path(explicit)
            if p.exists() and _maven_distribution_complete(p):
                return explicit
        return ""

    def _build_command(self, mvn: str, pom_to_use: Path | None) -> list[str]:
        command: list[str] = [mvn]
        if pom_to_use:
            try:
                command.extend(["-f", str(pom_to_use.resolve())])
            except Exception:
                command.extend(["-f", str(pom_to_use)])
        command.extend(["test", "-DskipTests=false"])
        if self.framework == "qaf":
            driver_name = (
                os.environ.get("QAF_DRIVER_NAME")
                or os.environ.get("driver.name")
                or "chromeDriver"
            )
            command.append(f"-Ddriver.name={driver_name}")
        return command

    async def execute_tests(self) -> Dict[str, any]:
        # Prefer .flattened-pom.xml (self-contained, no parent) over pom.xml
        if self.flattened_pom_file.exists():
            pom_to_use = self.flattened_pom_file
        elif self.pom_file.exists():
            pom_to_use = self.pom_file
        else:
            pom_to_use = None
        if not pom_to_use:
            log.warning(
                "No pom.xml or .flattened-pom.xml found at %s",
                str(self.test_folder),
            )
            return {
                "success": False,
                "error": "No pom.xml or .flattened-pom.xml found",
                "summary": {},
            }
        mvn = self._resolve_mvn()
        command = self._build_command(mvn, pom_to_use if isinstance(pom_to_use, Path) else None)
        log.info(
            "MavenExecutor starting framework=%s cwd=%s mvn=%s pom=%s",
            self.framework,
            str(self.test_folder),
            mvn,
            str(pom_to_use) if pom_to_use else "",
        )
        log.info("MavenExecutor command=%s", " ".join(command))
        result = self.run_command(command, timeout=600)
        log_output = f"Command: {result.get('command', '')}\n"
        log_output += f"Return Code: {result.get('returncode', -1)}\n"
        log_output += f"Stdout:\n{result.get('stdout', '')}\n"
        log_output += f"Stderr:\n{result.get('stderr', '')}\n"
        self.save_log(log_output, "maven_execution.log")
        log.info(
            "MavenExecutor completed framework=%s success=%s returncode=%s log_file=%s",
            self.framework,
            bool(result.get("success")),
            result.get("returncode", -1),
            str(self.test_folder / "maven_execution.log"),
        )
        if result["success"]:
            test_results = self._find_test_results()
            log.info("MavenExecutor test_results_file=%s", test_results or "")
            parsed_results = self.parse_results(test_results) if test_results else {}
            if isinstance(parsed_results, dict):
                log.info(
                    "MavenExecutor parsed totals total=%s passed=%s failed=%s skipped=%s",
                    parsed_results.get("total"),
                    parsed_results.get("passed"),
                    parsed_results.get("failed"),
                    parsed_results.get("skipped"),
                )
            return {
                "success": True,
                "summary": parsed_results,
                "log_file": str(self.test_folder / "maven_execution.log"),
            }
        else:
            stdout = (result.get("stdout") or "").strip()
            stderr = (result.get("stderr") or "").strip()
            err_text = (result.get("error") or "").strip()
            # Filter out SLF4J warnings and bare ANSI codes from stderr
            stderr_filtered = "\n".join(
                line for line in stderr.splitlines()
                if line.strip() and not line.strip().startswith("SLF4J")
            ).strip()
            if not err_text:
                if "[ERROR]" in stdout or "BUILD FAILURE" in stdout:
                    # Extract only ERROR lines for a concise message
                    error_lines = [
                        line for line in stdout.splitlines()
                        if "[ERROR]" in line or "BUILD FAILURE" in line
                    ]
                    err_text = "\n".join(error_lines) if error_lines else stdout[-6000:]
                elif stderr_filtered:
                    err_text = stderr_filtered
                else:
                    err_text = stdout or "Maven build failed with return code 1"
            log.error("MavenExecutor failed error=%s", err_text[:2000])
            if self.framework == "qaf":
                fallback_mvn = self._resolve_qaf_fallback_mvn()
                if fallback_mvn:
                    log.info("MavenExecutor attempting QAF fallback mvn=%s", fallback_mvn)
                    fb_command = self._build_command(
                        fallback_mvn,
                        self.flattened_pom_file if self.flattened_pom_file.exists() else (pom_to_use if isinstance(pom_to_use, Path) else None),
                    )
                    log.info("MavenExecutor fallback command=%s", " ".join(fb_command))
                    fb_result = self.run_command(fb_command, timeout=600)
                    fb_log_output = f"Command: {fb_result.get('command', '')}\n"
                    fb_log_output += f"Return Code: {fb_result.get('returncode', -1)}\n"
                    fb_log_output += f"Stdout:\n{fb_result.get('stdout', '')}\n"
                    fb_log_output += f"Stderr:\n{fb_result.get('stderr', '')}\n"
                    self.save_log(fb_log_output, "maven_execution_fallback.log")
                    log.info(
                        "MavenExecutor fallback completed success=%s returncode=%s log_file=%s",
                        bool(fb_result.get("success")),
                        fb_result.get("returncode", -1),
                        str(self.test_folder / "maven_execution_fallback.log"),
                    )
                    if fb_result.get("success"):
                        test_results = self._find_test_results()
                        log.info("MavenExecutor fallback test_results_file=%s", test_results or "")
                        parsed_results = self.parse_results(test_results) if test_results else {}
                        if isinstance(parsed_results, dict):
                            log.info(
                                "MavenExecutor fallback parsed totals total=%s passed=%s failed=%s skipped=%s",
                                parsed_results.get("total"),
                                parsed_results.get("passed"),
                                parsed_results.get("failed"),
                                parsed_results.get("skipped"),
                            )
                        return {
                            "success": True,
                            "summary": parsed_results,
                            "log_file": str(self.test_folder / "maven_execution_fallback.log"),
                        }
                    fb_stdout = (fb_result.get("stdout") or "").strip()
                    fb_stderr = (fb_result.get("stderr") or "").strip()
                    fb_err = (fb_result.get("error") or "").strip()
                    if not fb_err:
                        if "[ERROR]" in fb_stdout:
                            tail = fb_stdout[-6000:] if len(fb_stdout) > 6000 else fb_stdout
                            fb_err = tail
                        elif fb_stderr:
                            fb_err = fb_stderr
                        else:
                            fb_err = fb_stdout or "Unknown error"
                    err_text = f"{err_text}\n\nQAF fallback attempt failed:\n{fb_err}"
                else:
                    log.info("MavenExecutor QAF fallback mvn not found (set QAF_FALLBACK_MVN_CMD to enable)")
            return {
                "success": False,
                "error": err_text,
                "summary": {},
            }

    def _find_test_results(self) -> str:
        possible_locations = [
            self.test_folder / "target" / "surefire-reports" / "TEST-*.xml",
            self.test_folder / "target" / "surefire-reports" / "test-results.xml",
            self.test_folder / "target" / "failsafe-reports" / "TEST-*.xml",
            self.test_folder / "target" / "failsafe-reports" / "failsafe-summary.xml",
            self.test_folder / "test-results.xml",
        ]
        for location in possible_locations:
            if "*" in str(location):
                import glob

                matches = glob.glob(str(location))
                if matches:
                    return matches[0]
            elif Path(location).exists():
                return str(location)
        return ""

    def parse_results(self, result_path: str) -> Dict[str, any]:
        if not result_path or not Path(result_path).exists():
            return {"total": 0, "passed": 0, "failed": 0, "skipped": 0, "tests": []}
        try:
            tree = ET.parse(result_path)
            root = tree.getroot()
            total = int(root.get("tests", 0))
            failures = int(root.get("failures", 0))
            errors = int(root.get("errors", 0))
            skipped = int(root.get("skipped", 0))
            passed = total - failures - errors - skipped
            tests = []
            for testcase in root.findall(".//testcase"):
                test_name = testcase.get("name", "")
                class_name = testcase.get("classname", "")
                status = "passed"
                if testcase.find("failure") is not None:
                    status = "failed"
                elif testcase.find("error") is not None:
                    status = "error"
                elif testcase.find("skipped") is not None:
                    status = "skipped"
                tests.append({"name": test_name, "class": class_name, "status": status})
            return {
                "total": total,
                "passed": passed,
                "failed": failures + errors,
                "skipped": skipped,
                "tests": tests,
                "result_file": result_path,
            }
        except Exception as e:
            log.error(f"Error parsing test results: {e}")
            return {
                "total": 0,
                "passed": 0,
                "failed": 0,
                "skipped": 0,
                "tests": [],
                "error": str(e),
            }
