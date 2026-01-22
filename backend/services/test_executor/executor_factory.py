from typing import Optional

from logger import putlog
from services.test_executor.base_executor import BaseExecutor

log = putlog("ExecutorFactory")


def create_executor(framework: str, test_folder: str) -> Optional[BaseExecutor]:
    framework_lower = framework.lower()
    if framework_lower in ["qaf", "qaf maven", "maven"]:
        from services.test_executor.maven_executor import MavenExecutor

        return MavenExecutor(test_folder, framework)
    elif framework_lower in ["selenium", "java selenium", "testng"]:
        from services.test_executor.maven_executor import MavenExecutor

        return MavenExecutor(test_folder, framework)
    elif framework_lower in ["cypress"]:
        from services.test_executor.cypress_executor import CypressExecutor

        return CypressExecutor(test_folder, framework)
    elif framework_lower in ["playwright"]:
        from services.test_executor.playwright_executor import PlaywrightExecutor

        return PlaywrightExecutor(test_folder, framework)
    elif framework_lower in ["appium"]:
        from services.test_executor.maven_executor import MavenExecutor

        return MavenExecutor(test_folder, framework)
    else:
        log.error(f"Unknown framework: {framework}")
        return None
