import os
import zipfile
from pathlib import Path
from typing import Optional

from services.playwright_docx_flow.utils.pw_logger import get_logger

log = get_logger("ZipUtils")

EXCLUDED_DIRS = {"node_modules", ".git", "__pycache__", ".cache"}
EXCLUDED_FILE_EXTENSIONS = {".zip"}  # Exclude zip files to prevent nested zips


def create_zip(
    source_dir: str,
    zip_name: str,
    output_dir: Optional[str] = None,
) -> str:
    source_path = Path(source_dir)
    if not source_path.exists():
        raise FileNotFoundError(f"Source directory not found: {source_dir}")

    dest_dir = Path(output_dir) if output_dir else source_path
    dest_dir.mkdir(parents=True, exist_ok=True)

    if not zip_name.endswith(".zip"):
        zip_name = f"{zip_name}.zip"

    zip_path = dest_dir / zip_name
    log.info(f"Creating ZIP: {zip_path}")

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(source_path):
            dirs[:] = [d for d in dirs if d not in EXCLUDED_DIRS]
            for file_name in files:
                file_path = Path(root) / file_name
                
                # Skip the zip file being created
                if file_path == zip_path:
                    continue
                
                # Skip files with excluded extensions (e.g., .zip files)
                if file_path.suffix in EXCLUDED_FILE_EXTENSIONS:
                    log.debug(f"Excluding file from ZIP: {file_name}")
                    continue
                
                arcname = file_path.relative_to(source_path)
                zf.write(file_path, arcname=str(arcname))

    log.info(f"ZIP created: {zip_path} ({zip_path.stat().st_size} bytes)")
    return str(zip_path)
