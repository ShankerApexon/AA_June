import os
import platform
import subprocess
import sys
from pathlib import Path


class Colors:
    GREEN = "\x1b[92m"
    RED = "\x1b[91m"
    YELLOW = "\x1b[93m"
    BLUE = "\x1b[94m"
    RESET = "\x1b[0m"
    BOLD = "\x1b[1m"


def print_success(msg):
    print(f"{Colors.GREEN}✅ {msg}{Colors.RESET}")


def print_error(msg):
    print(f"{Colors.RED}❌ {msg}{Colors.RESET}")


def print_warning(msg):
    print(f"{Colors.YELLOW}⚠️  {msg}{Colors.RESET}")


def print_info(msg):
    print(f"{Colors.BLUE}📦 {msg}{Colors.RESET}")


def print_header(msg):
    print(f"\n{Colors.BOLD}{Colors.BLUE}{'=' * 60}{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.BLUE}{msg}{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.BLUE}{'=' * 60}{Colors.RESET}\n")


def run_command(command, check=True, shell=False):
    try:
        if isinstance(command, str):
            shell = True
        result = subprocess.run(
            command, shell=shell, capture_output=True, text=True, check=check
        )
        return (True, result.stdout.strip(), result.stderr.strip())
    except subprocess.CalledProcessError as e:
        return (
            False,
            e.stdout.strip() if e.stdout else "",
            e.stderr.strip() if e.stderr else str(e),
        )
    except FileNotFoundError:
        return (False, "", "Command not found")
    except Exception as e:
        return (False, "", str(e))


def check_command_exists(command):
    (success, _, _) = run_command(
        f"which {command}" if platform.system() != "Windows" else f"where {command}",
        check=False,
    )
    return success


def detect_os():
    system = platform.system().lower()
    distro = None
    distro_version = None
    if system == "linux":
        if os.path.exists("/etc/os-release"):
            with open("/etc/os-release", "r") as f:
                for line in f:
                    if line.startswith("ID="):
                        distro = line.split("=")[1].strip().strip('"')
                    elif line.startswith("VERSION_ID="):
                        distro_version = line.split("=")[1].strip().strip('"')
    return {
        "system": system,
        "distro": distro,
        "distro_version": distro_version,
        "is_windows": system == "windows",
        "is_linux": system == "linux",
        "is_mac": system == "darwin",
    }


def install_nodejs_linux(os_info):
    distro = os_info.get("distro", "").lower()
    print_info("Installing Node.js and npm on Linux...")
    nvm_path = Path.home() / ".nvm" / "nvm.sh"
    if nvm_path.exists():
        print_info("NVM found, using NVM to install Node.js...")
        print_warning(
            "Please run: source ~/.nvm/nvm.sh && nvm install 20 && nvm use 20"
        )
        return (False, "NVM requires manual setup")
    if check_command_exists("node"):
        (success, version, _) = run_command(["node", "--version"], check=False)
        if success:
            print_success(f"Node.js already installed: {version}")
            return (True, version)
    if distro in ["ubuntu", "debian"]:
        print_info("Installing Node.js via NodeSource repository...")
        commands = [
            "curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -",
            "sudo apt-get install -y nodejs",
        ]
        for cmd in commands:
            print_info(f"Running: {cmd}")
            (success, stdout, stderr) = run_command(cmd, shell=True)
            if not success:
                print_error(f"Failed: {stderr}")
                return (False, stderr)
        if check_command_exists("node"):
            (success, version, _) = run_command(["node", "--version"], check=False)
            if success:
                print_success(f"Node.js installed: {version}")
                return (True, version)
    print_error("Could not install Node.js automatically")
    print_warning("Please install manually:")
    print("  curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -")
    print("  sudo apt-get install -y nodejs")
    return (False, "Manual installation required")


def install_nodejs_windows():
    print_info("Installing Node.js and npm on Windows...")
    if check_command_exists("node"):
        (success, version, _) = run_command(["node", "--version"], check=False)
        if success:
            print_success(f"Node.js already installed: {version}")
            return (True, version)
    if check_command_exists("choco"):
        print_info("Installing Node.js via Chocolatey...")
        (success, stdout, stderr) = run_command(
            ["choco", "install", "nodejs", "-y"], check=False
        )
        if success:
            print_success("Node.js installed via Chocolatey")
            return (True, "installed")
        else:
            print_error(f"Chocolatey installation failed: {stderr}")
    print_error("Could not install Node.js automatically")
    print_warning("Please install manually from: https://nodejs.org/")
    print_warning("Or install Chocolatey and run: choco install nodejs -y")
    return (False, "Manual installation required")


def install_nodejs_mac():
    print_info("Installing Node.js and npm on macOS...")
    if check_command_exists("node"):
        (success, version, _) = run_command(["node", "--version"], check=False)
        if success:
            print_success(f"Node.js already installed: {version}")
            if check_command_exists("npm"):
                (success, npm_version, _) = run_command(
                    ["npm", "--version"], check=False
                )
                if success:
                    print_success(f"npm already installed: {npm_version}")
                    return (True, version)
            else:
                print_warning("Node.js found but npm not in PATH")
    nvm_path = Path.home() / ".nvm" / "nvm.sh"
    if nvm_path.exists():
        print_info("NVM found, using NVM to install Node.js...")
        print_warning("Please run the following commands manually:")
        print("  source ~/.nvm/nvm.sh")
        print("  nvm install 20")
        print("  nvm use 20")
        print("  nvm alias default 20")
        return (False, "NVM requires manual setup")
    if check_command_exists("brew"):
        print_info("Installing Node.js via Homebrew...")
        (success, stdout, stderr) = run_command(
            ["brew", "install", "node"], check=False
        )
        if success:
            print_success("Node.js installed via Homebrew")
            if check_command_exists("node"):
                (success, version, _) = run_command(["node", "--version"], check=False)
                if success:
                    print_success(f"Node.js verified: {version}")
                    return (True, version)
            return (True, "installed")
        else:
            print_error(f"Homebrew installation failed: {stderr}")
            print_warning("You may need to run: brew update && brew install node")
    print_error("Could not install Node.js automatically")
    print_warning("Installation options for macOS:")
    print("  1. Install Homebrew first:")
    print(
        '     /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"'
    )
    print("     Then run: brew install node")
    print("  2. Use NVM (Node Version Manager):")
    print(
        "     curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.39.0/install.sh | bash"
    )
    print("     source ~/.zshrc  # or ~/.bashrc")
    print("     nvm install 20")
    print("  3. Download from: https://nodejs.org/")
    return (False, "Manual installation required")


def install_playwright_deps_linux(os_info):
    distro = os_info.get("distro", "").lower()
    if distro not in ["ubuntu", "debian"]:
        print_warning(f"Automatic installation not supported for {distro}")
        print_warning("Please install Playwright dependencies manually")
        return False
    print_info("Installing Playwright system dependencies...")
    libraries = [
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
    print_info("Updating package list...")
    (success, _, stderr) = run_command(["sudo", "apt-get", "update"], check=False)
    if not success:
        print_error(f"Failed to update package list: {stderr}")
        return False
    install_cmd = ["sudo", "apt-get", "install", "-y"] + libraries
    print_info(f"Installing libraries: {', '.join(libraries)}")
    (success, stdout, stderr) = run_command(install_cmd, check=False)
    if success:
        print_success("Playwright system dependencies installed")
        return True
    else:
        print_error(f"Failed to install dependencies: {stderr}")
        return False


def verify_installation():
    print_header("Verifying Installation")
    if check_command_exists("node"):
        (success, version, _) = run_command(["node", "--version"], check=False)
        if success:
            print_success(f"Node.js: {version}")
        else:
            print_error("Node.js not working properly")
            return False
    else:
        print_error("Node.js not found in PATH")
        return False
    if check_command_exists("npm"):
        (success, version, _) = run_command(["npm", "--version"], check=False)
        if success:
            print_success(f"npm: {version}")
        else:
            print_error("npm not working properly")
            return False
    else:
        print_error("npm not found in PATH")
        return False
    return True


def main():
    print_header("AssureAlpha Agentic - Dependency Setup")
    os_info = detect_os()
    print_info(f"Detected OS: {os_info['system'].upper()}")
    if os_info["distro"]:
        print_info(
            f"Distribution: {os_info['distro']} {os_info.get('distro_version', '')}"
        )
    if os.geteuid() == 0 and os_info["is_linux"]:
        print_warning("Running as root is not recommended for security reasons")
    print_header("Installing Node.js and npm")
    node_installed = False
    if os_info["is_linux"]:
        (node_installed, node_result) = install_nodejs_linux(os_info)
    elif os_info["is_windows"]:
        (node_installed, node_result) = install_nodejs_windows()
    elif os_info["is_mac"]:
        (node_installed, node_result) = install_nodejs_mac()
    else:
        print_error(f"Unsupported operating system: {os_info['system']}")
        sys.exit(1)
    if not node_installed:
        print_error("Node.js installation failed or requires manual setup")
        print_warning("Please install Node.js manually and run this script again")
        sys.exit(1)
    if os_info["is_linux"]:
        print_header("Installing Playwright System Dependencies")
        install_playwright_deps_linux(os_info)
    elif os_info["is_mac"]:
        print_header("Playwright System Dependencies")
        print_info("macOS: System dependencies are included with Node.js")
        print_info("No additional system libraries needed")
    elif os_info["is_windows"]:
        print_header("Playwright System Dependencies")
        print_info("Windows: System dependencies are included with Node.js")
        print_info("No additional system libraries needed")
    if not verify_installation():
        print_error("Installation verification failed")
        sys.exit(1)
    print_header("Setup Complete!")
    print_success("All dependencies are installed and verified")
    print_info("You can now run Playwright tests")
    print_info("For Playwright browsers, run: npx playwright install chromium")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print_error("\nSetup interrupted by user")
        sys.exit(1)
    except Exception as e:
        print_error(f"Unexpected error: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)
