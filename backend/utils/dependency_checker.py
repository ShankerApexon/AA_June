import os
import platform
import subprocess
from typing import Dict, List, Tuple

from logger import putlog

log = putlog("DependencyChecker")


class DependencyChecker:

    def __init__(self):
        self.system = platform.system().lower()
        self.is_linux = self.system == "linux"
        self.is_windows = self.system == "windows"
        self.is_mac = self.system == "darwin"
        self.is_container = self._detect_container()
        self.is_azure_app_service = self._detect_azure_app_service()

    def _detect_container(self) -> bool:
        if os.path.exists("/.dockerenv"):
            return True
        try:
            with open("/proc/self/cgroup", "r") as f:
                content = f.read()
                if (
                    "docker" in content
                    or "kubepods" in content
                    or "containerd" in content
                ):
                    return True
        except Exception:
            pass
        return False

    def _detect_azure_app_service(self) -> bool:
        azure_indicators = [
            "WEBSITE_SITE_NAME",
            "WEBSITE_INSTANCE_ID",
            "APPSETTING_WEBSITE_SITE_NAME",
            "WEBSITE_RESOURCE_GROUP",
        ]
        return any((os.environ.get(var) for var in azure_indicators))

    def check_nodejs(self) -> Tuple[bool, str, str]:
        try:
            result = subprocess.run(
                ["node", "--version"], capture_output=True, text=True, timeout=10
            )
            if result.returncode == 0:
                version = result.stdout.strip()
                return (True, version, "")
            else:
                return (False, "", result.stderr.strip() or "Node.js not found")
        except FileNotFoundError:
            return (False, "", "Node.js is not installed or not in PATH")
        except Exception as e:
            return (False, "", f"Error checking Node.js: {str(e)}")

    def check_npm(self) -> Tuple[bool, str, str]:
        try:
            command = (
                ["npm.cmd", "--version"] if self.is_windows else ["npm", "--version"]
            )
            result = subprocess.run(command, capture_output=True, text=True, timeout=10)
            if result.returncode == 0:
                version = result.stdout.strip()
                return (True, version, "")
            else:
                if self.is_windows:
                    result = subprocess.run(
                        ["npm", "--version"], capture_output=True, text=True, timeout=10
                    )
                    if result.returncode == 0:
                        version = result.stdout.strip()
                        return (True, version, "")
                return (False, "", result.stderr.strip() or "npm not found")
        except FileNotFoundError:
            return (False, "", "npm is not installed or not in PATH")
        except Exception as e:
            return (False, "", f"Error checking npm: {str(e)}")

    def check_playwright_system_deps(self) -> Tuple[bool, List[str], str]:
        if not self.is_linux:
            return (True, [], "")
        required_libs = [
            "libnss3",
            "libnspr4",
            "libatk1.0-0",
            "libatk-bridge2.0-0",
            "libcups2",
            "libdrm2",
            "libdbus-1-3",
            "libxkbcommon0",
            "libxcomposite1",
            "libxdamage1",
            "libxfixes3",
            "libxrandr2",
            "libgbm1",
            "libasound2",
        ]
        missing = []
        try:
            result = subprocess.run(
                ["which", "dpkg"], capture_output=True, text=True, timeout=5
            )
            if result.returncode != 0:
                log.warning("dpkg not found, skipping detailed library check")
                return (True, [], "")
            for lib in required_libs:
                result = subprocess.run(
                    ["dpkg", "-l", lib], capture_output=True, text=True, timeout=5
                )
                if result.returncode != 0:
                    missing.append(lib)
            if missing:
                return (
                    False,
                    missing,
                    f"Missing system libraries: {', '.join(missing)}",
                )
            return (True, [], "")
        except Exception as e:
            log.warning(f"Could not check system dependencies: {e}")
            return (True, [], "")

    def get_installation_instructions(self) -> Dict[str, str]:
        instructions = {"nodejs_npm": "", "system_deps": "", "setup_script": ""}
        distro = ""
        if self.is_linux:
            try:
                if os.path.exists("/etc/os-release"):
                    with open("/etc/os-release", "r") as f:
                        for line in f:
                            if line.startswith("ID="):
                                distro = line.split("=")[1].strip().strip('"').lower()
                                break
            except Exception:
                pass
        if self.is_linux:
            if distro in ["ubuntu", "debian"]:
                if self.is_container or self.is_azure_app_service:
                    instructions["nodejs_npm"] = (
                        '# Install Node.js and npm in Container/Azure App Service (no sudo):\n# Use NVM (Node Version Manager) - works without sudo:\nexport NVM_DIR="$HOME/.nvm"\ncurl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.39.0/install.sh | bash\nsource ~/.nvm/nvm.sh\nnvm install 20\nnvm use 20\nnvm alias default 20\n\n# Add to ~/.bashrc to persist:\necho \'export NVM_DIR="$HOME/.nvm"\' >> ~/.bashrc\necho \'[ -s "$NVM_DIR/nvm.sh" ] && \\. "$NVM_DIR/nvm.sh"\' >> ~/.bashrc\necho \'[ -s "$NVM_DIR/bash_completion" ] && \\. "$NVM_DIR/bash_completion"\' >> ~/.bashrc'
                    )
                else:
                    instructions["nodejs_npm"] = (
                        "# Install Node.js and npm on Ubuntu/Debian:\ncurl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -\nsudo apt-get install -y nodejs\n\n# Or use nvm (recommended):\ncurl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.39.0/install.sh | bash\nsource ~/.bashrc\nnvm install 20\nnvm use 20"
                    )
                if self.is_container or self.is_azure_app_service:
                    instructions["system_deps"] = (
                        "# In containers/Azure App Service:\n# System dependencies may need to be pre-installed in the Docker image.\n# If you have sudo access, run:\n#   sudo apt-get update && sudo apt-get install -y libnss3 libnspr4 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 libdbus-1-3 libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libgbm1 libasound2\n# Otherwise, these need to be included in your Dockerfile or Azure App Service configuration."
                    )
                else:
                    instructions["system_deps"] = (
                        "# Install Playwright system dependencies on Ubuntu/Debian:\nsudo apt-get update\nsudo apt-get install -y \\\n    libnss3 \\\n    libnspr4 \\\n    libatk1.0-0 \\\n    libatk-bridge2.0-0 \\\n    libcups2 \\\n    libdrm2 \\\n    libdbus-1-3 \\\n    libxkbcommon0 \\\n    libxcomposite1 \\\n    libxdamage1 \\\n    libxfixes3 \\\n    libxrandr2 \\\n    libgbm1 \\\n    libasound2"
                    )
            else:
                instructions["nodejs_npm"] = (
                    f"# Install Node.js and npm on {distro or 'Linux'}:\n# Use nvm (recommended):\ncurl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.39.0/install.sh | bash\nsource ~/.bashrc\nnvm install 20\nnvm use 20\n\n# Or download from: https://nodejs.org/"
                )
                instructions["system_deps"] = (
                    f"# Please refer to {distro or 'your distribution'} documentation for installing system libraries"
                )
            instructions["setup_script"] = (
                "python3 backend/scripts/setup_dependencies.py"
            )
        elif self.is_windows:
            instructions["nodejs_npm"] = (
                "# Install Node.js and npm on Windows:\n# Option 1: Download and install from: https://nodejs.org/\n# Option 2: Use Chocolatey:\nchoco install nodejs -y\n\n# Option 3: Use winget:\nwinget install OpenJS.NodeJS"
            )
            instructions["system_deps"] = (
                "System dependencies are typically included with Node.js on Windows"
            )
            instructions["setup_script"] = (
                "python backend\\scripts\\setup_dependencies.py"
            )
        elif self.is_mac:
            instructions["nodejs_npm"] = (
                "# Install Node.js and npm on macOS:\n\n# Option 1: Using Homebrew (recommended):\nbrew install node\n\n# Option 2: Using NVM (Node Version Manager):\ncurl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.39.0/install.sh | bash\nsource ~/.zshrc  # or ~/.bashrc\nnvm install 20\nnvm use 20\n\n# Option 3: Download installer from: https://nodejs.org/"
            )
            instructions["system_deps"] = (
                "System dependencies are included with Node.js on macOS. No additional installation needed."
            )
            instructions["setup_script"] = (
                "python3 backend/scripts/setup_dependencies.py"
            )
            instructions["setup_script"] = (
                "python3 backend/scripts/setup_dependencies.py"
            )
        return instructions

    def check_all(self) -> Dict[str, any]:
        (node_available, node_version, node_error) = self.check_nodejs()
        (npm_available, npm_version, npm_error) = self.check_npm()
        (deps_available, missing_deps, deps_error) = self.check_playwright_system_deps()
        all_ok = node_available and npm_available and deps_available
        instructions = self.get_installation_instructions()
        result = {
            "all_ok": all_ok,
            "nodejs": {
                "available": node_available,
                "version": node_version,
                "error": node_error,
            },
            "npm": {
                "available": npm_available,
                "version": npm_version,
                "error": npm_error,
            },
            "system_dependencies": {
                "available": deps_available,
                "missing": missing_deps,
                "error": deps_error,
            },
            "instructions": instructions,
            "system": self.system,
        }
        return result

    def get_detailed_error_message(self) -> str:
        check_result = self.check_all()
        if check_result["all_ok"]:
            return ""
        errors = []
        if not check_result["nodejs"]["available"]:
            errors.append(f"❌ Node.js: {check_result['nodejs']['error']}")
        if not check_result["npm"]["available"]:
            errors.append(f"❌ npm: {check_result['npm']['error']}")
        if not check_result["system_dependencies"]["available"]:
            errors.append(
                f"❌ System Dependencies: {check_result['system_dependencies']['error']}"
            )
        error_msg = "\n".join(errors)
        error_msg += "\n\n📋 Installation Instructions:\n"
        error_msg += "=" * 60 + "\n"
        if self.is_container or self.is_azure_app_service:
            error_msg += "\n🐳 CONTAINER/AZURE APP SERVICE DETECTED:\n"
            error_msg += (
                "   You're running in a container environment without sudo access.\n"
            )
            error_msg += (
                "\n⚡ QUICK FIX - Install Node.js using NVM (no sudo needed):\n"
            )
            error_msg += '   export NVM_DIR="$HOME/.nvm"\n'
            error_msg += "   curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.39.0/install.sh | bash\n"
            error_msg += "   source ~/.nvm/nvm.sh\n"
            error_msg += "   nvm install 20\n"
            error_msg += "   nvm use 20\n"
            error_msg += "\n   To persist, add to ~/.bashrc:\n"
            error_msg += "   echo 'export NVM_DIR=\"$HOME/.nvm\"' >> ~/.bashrc\n"
            error_msg += '   echo \'[ -s "$NVM_DIR/nvm.sh" ] && \\. "$NVM_DIR/nvm.sh"\' >> ~/.bashrc\n'
            error_msg += "\n   Note: System dependencies need to be pre-installed in Dockerfile\n"
            error_msg += "   or Azure App Service configuration.\n"
        else:
            if check_result["instructions"].get("setup_script"):
                error_msg += "\n🚀 QUICK FIX - Run this command on the server:\n"
                error_msg += f"   {check_result['instructions']['setup_script']}\n"
                error_msg += "\n   This will automatically detect your OS and install all dependencies.\n"
                error_msg += "\n   For Linux servers, you may need sudo:\n"
                error_msg += f"   sudo {check_result['instructions']['setup_script']}\n"
            if self.is_linux:
                error_msg += "\n⚡ ONE-LINER (Linux - Ubuntu/Debian):\n"
                error_msg += "   curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash - && "
                error_msg += "sudo apt-get install -y nodejs && "
                error_msg += "sudo apt-get update && sudo apt-get install -y libnss3 libnspr4 libatk1.0-0 "
                error_msg += (
                    "libatk-bridge2.0-0 libcups2 libdrm2 libdbus-1-3 libxkbcommon0 "
                )
                error_msg += "libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libgbm1 libasound2\n"
        if (
            not check_result["nodejs"]["available"]
            or not check_result["npm"]["available"]
        ):
            error_msg += "\n🔧 Manual Installation - Node.js and npm:\n"
            error_msg += check_result["instructions"]["nodejs_npm"]
            error_msg += "\n"
        if not check_result["system_dependencies"]["available"]:
            error_msg += "\n🔧 Manual Installation - System Dependencies:\n"
            error_msg += check_result["instructions"]["system_deps"]
            error_msg += "\n"
        error_msg += "\n" + "=" * 60
        return error_msg

    def get_concise_error_message(self) -> str:
        check_result = self.check_all()
        if check_result["all_ok"]:
            return ""
        missing = []
        if not check_result["nodejs"]["available"]:
            missing.append("Node.js")
        if not check_result["npm"]["available"]:
            missing.append("npm")
        if not check_result["system_dependencies"]["available"]:
            missing.append("System Dependencies")
        error_msg = f"Missing dependencies: {', '.join(missing)}"
        if check_result["instructions"].get("setup_script"):
            error_msg += f"\n\nQuick fix: Run '{check_result['instructions']['setup_script']}' on the server"
        return error_msg


def get_dependency_checker() -> DependencyChecker:
    return DependencyChecker()
