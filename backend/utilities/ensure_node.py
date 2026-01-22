import logging
import os
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("NodeSetup")


def is_node_installed():
    try:
        subprocess.run(
            ["node", "--version"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
        return True
    except (FileNotFoundError, subprocess.CalledProcessError):
        return False


def setup_node_environment():
    if is_node_installed():
        logger.info("Node.js is already installed.")
        return
    logger.info(
        "Node.js not found in PATH. Attempting to setup local Node.js environment..."
    )
    if sys.platform != "linux":
        logger.warning(
            f"Auto-installation of Node.js is only supported on Linux (Current: {sys.platform}). Please install Node.js manually."
        )
        return
    base_dir = Path(__file__).parent.parent
    bin_dir = base_dir / "bin"
    node_version = "v20.10.0"
    node_dist = f"node-{node_version}-linux-x64"
    node_tar = f"{node_dist}.tar.xz"
    node_url = f"https://nodejs.org/dist/{node_version}/{node_tar}"
    install_dir = bin_dir / "node_install"
    node_bin_path = install_dir / node_dist / "bin"
    bin_dir.mkdir(exist_ok=True)
    if node_bin_path.exists() and (node_bin_path / "node").exists():
        logger.info("Found cached local Node.js installation.")
    else:
        tar_path = bin_dir / node_tar
        if not tar_path.exists():
            logger.info(f"Downloading Node.js from {node_url}...")
            try:
                urllib.request.urlretrieve(node_url, tar_path)
            except Exception as e:
                logger.error(f"Failed to download Node.js: {e}")
                return
        logger.info("Extracting Node.js...")
        try:
            with tarfile.open(tar_path) as tf:
                tf.extractall(path=install_dir)
        except Exception as e:
            logger.error(f"Failed to extract Node.js: {e}")
            return
    current_path = os.environ.get("PATH", "")
    new_path = f"{node_bin_path}:{current_path}"
    os.environ["PATH"] = new_path
    if is_node_installed():
        logger.info(f"Node.js setup successful! Added {node_bin_path} to PATH.")
        try:
            v = subprocess.check_output(["node", "--version"]).decode().strip()
            logger.info(f"Node Version: {v}")
        except:
            pass
    else:
        logger.error(
            "Node.js setup failed - could not executable 'node' even after path update."
        )


if __name__ == "__main__":
    setup_node_environment()
