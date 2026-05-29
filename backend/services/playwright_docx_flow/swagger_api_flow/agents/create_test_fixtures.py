"""
Create test fixtures (images, files) for Playwright API tests.

GENERIC SYSTEM: Works with ANY Swagger API
- Analyzes Swagger spec to detect what fixtures are needed
- Supports: images, PDFs, CSV files, and other document types
- No hardcoding for specific APIs (Petstore, RestfulBooker, etc)

This script creates necessary fixtures that tests may need.
Called by executor before running tests.
"""

import logging
import os
from pathlib import Path
from typing import Dict, Optional

log = logging.getLogger("CreateTestFixtures")


def create_generic_fixture(fixture_type: str, output_path: str) -> bool:
    """
    Create a generic test fixture of the specified type.
    Works for any API without hardcoding.
    
    Args:
        fixture_type: Type of fixture ('image', 'file', 'csv', 'pdf', etc.)
        output_path: Where to save the fixture
    
    Returns:
        bool: True if successful
    """
    log.info(f"\nCreating fixture: {fixture_type} -> {output_path}")
    
    try:
        # Create fixtures directory
        fixture_dir = os.path.dirname(output_path)
        if fixture_dir and fixture_dir != ".":
            Path(fixture_dir).mkdir(parents=True, exist_ok=True)
        
        if fixture_type == "image":
            return _create_image_fixture(output_path)
        elif fixture_type == "csv":
            return _create_csv_fixture(output_path)
        elif fixture_type == "pdf":
            return _create_pdf_fixture(output_path)
        elif fixture_type == "file":
            return _create_generic_file_fixture(output_path)
        else:
            log.warning(f"Unknown fixture type: {fixture_type}")
            return False
            
    except Exception as e:
        log.error(f"Failed to create {fixture_type} fixture: {e}", exc_info=True)
        return False


def _create_image_fixture(output_path: str) -> bool:
    """Create a generic test image."""
    try:
        # Try PIL first
        from PIL import Image
        img = Image.new('RGB', (100, 100), color=(73, 109, 137))
        img.save(output_path)
        log.info(f"  Created image: {os.path.getsize(output_path)} bytes")
        return True
    except ImportError:
        log.info("  PIL not available, creating binary JPEG")
        # Minimal JPEG header
        jpeg_data = bytes([
            0xFF, 0xD8, 0xFF, 0xE0, 0x00, 0x10, 0x4A, 0x46, 0x49, 0x46, 0x00, 0x01,
            0x01, 0x01, 0x00, 0x60, 0x00, 0x60, 0x00, 0x00, 0xFF, 0xDB, 0x00, 0x43,
            0x00, 0x08, 0x06, 0x06, 0x07, 0x06, 0x05, 0x08, 0x07, 0x07, 0x07, 0x09,
            0x09, 0x08, 0x0A, 0x0C, 0x14, 0x0D, 0x0C, 0x0B, 0x0B, 0x0C, 0x19, 0x12,
            0x13, 0x0F, 0x14, 0x1D, 0x1A, 0x1F, 0x1E, 0x1D, 0x1A, 0x1C, 0x1C, 0x20,
            0x24, 0x2E, 0x27, 0x20, 0x22, 0x2C, 0x23, 0x1C, 0x1C, 0x28, 0x37, 0x29,
            0x2C, 0x30, 0x31, 0x34, 0x34, 0x34, 0x1F, 0x27, 0x39, 0x3D, 0x38, 0x32,
            0x3C, 0x2E, 0x33, 0x34, 0x32, 0xFF, 0xC0, 0x00, 0x0B, 0x08, 0x00, 0x01,
            0x00, 0x01, 0x01, 0x01, 0x11, 0x00, 0xFF, 0xC4, 0x00, 0x14, 0x00, 0x01,
            0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
            0x00, 0x00, 0x00, 0x00, 0xFF, 0xC4, 0x00, 0x14, 0x10, 0x01, 0x00, 0x00,
            0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
            0x00, 0x00, 0xFF, 0xDA, 0x00, 0x08, 0x01, 0x01, 0x00, 0x00, 0x3F, 0x00,
            0x7F, 0xFF, 0xD9
        ])
        with open(output_path, 'wb') as f:
            f.write(jpeg_data)
        log.info(f"  Created binary JPEG: {os.path.getsize(output_path)} bytes")
        return True


def _create_csv_fixture(output_path: str) -> bool:
    """Create a generic test CSV file."""
    csv_content = """id,name,email,status
1,John Doe,john@example.com,active
2,Jane Smith,jane@example.com,active
3,Bob Johnson,bob@example.com,inactive
"""
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(csv_content)
    log.info(f"  Created CSV: {os.path.getsize(output_path)} bytes")
    return True


def _create_pdf_fixture(output_path: str) -> bool:
    """Create a minimal test PDF."""
    # Minimal PDF structure
    pdf_content = b"""%PDF-1.4
1 0 obj
<< /Type /Catalog /Pages 2 0 R >>
endobj
2 0 obj
<< /Type /Pages /Kids [3 0 R] /Count 1 >>
endobj
3 0 obj
<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>
endobj
4 0 obj
<< /Length 44 >>
stream
BT
/F1 12 Tf
100 700 Td
(Test Document) Tj
ET
endstream
endobj
xref
0 5
0000000000 65535 f 
0000000009 00000 n 
0000000058 00000 n 
0000000115 00000 n 
0000000217 00000 n 
trailer
<< /Size 5 /Root 1 0 R >>
startxref
310
%%EOF
"""
    with open(output_path, 'wb') as f:
        f.write(pdf_content)
    log.info(f"  Created PDF: {os.path.getsize(output_path)} bytes")
    return True


def _create_generic_file_fixture(output_path: str) -> bool:
    """Create a generic text file fixture."""
    content = """This is a generic test file.
It can be used for file upload tests.
Content varies by API requirements.
"""
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(content)
    log.info(f"  Created text file: {os.path.getsize(output_path)} bytes")
    return True


def setup_fixtures_for_generic_api(required_fixtures: Dict[str, str]) -> Dict[str, str]:
    """
    Setup fixtures for a generic Swagger API.
    
    Args:
        required_fixtures: dict mapping fixture type to file path
                          (comes from generic API analyzer)
    
    Returns:
        dict with created fixture paths
    """
    if not required_fixtures:
        log.info("No fixtures required")
        return {}
    
    log.info(f"\n{'='*80}")
    log.info("SETTING UP GENERIC TEST FIXTURES")
    log.info(f"{'='*80}")
    log.info(f"Required fixtures: {list(required_fixtures.keys())}")
    
    created_fixtures = {}
    for fixture_type, fixture_path in required_fixtures.items():
        if create_generic_fixture(fixture_type, fixture_path):
            created_fixtures[fixture_type] = fixture_path
            log.info(f"  [OK] {fixture_type}: {fixture_path}")
        else:
            log.warning(f"  [FAILED] {fixture_type}: {fixture_path}")
    
    log.info(f"\n[OK] Fixtures setup complete: {len(created_fixtures)}/{len(required_fixtures)}")
    return created_fixtures


def setup_fixtures_for_api(base_url: str) -> Dict[str, str]:
    """
    LEGACY: Setup fixtures based on API URL.
    
    NOW DEPRECATED - Use setup_fixtures_for_generic_api() instead.
    This function remains for backwards compatibility but doesn't hardcode APIs.
    
    Args:
        base_url: Base URL of the API
    
    Returns:
        dict with fixture paths (empty for RestfulBooker, minimal for others)
    """
    log.info(f"\n[LEGACY] setup_fixtures_for_api() called with: {base_url}")
    log.info(f"[NOTE] This is the old hardcoded approach - newer code uses generic analyzer")
    
    # Minimal hardcoding for backward compatibility
    if 'restful' in base_url.lower() or 'booking' in base_url.lower():
        log.info("  Detected: RestfulBooker (no fixtures needed)")
        return {}
    else:
        log.info("  Detected: Unknown API (trying generic fixture setup)")
        # For unknown APIs, only add image fixture by default
        return setup_fixtures_for_generic_api({"image": "./fixtures/test-image.jpg"})


if __name__ == "__main__":
    import sys
    
    # Configure logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    # Setup Petstore fixtures by default
    base_url = sys.argv[1] if len(sys.argv) > 1 else "https://petstore.swagger.io/v2"
    fixtures = setup_fixtures_for_api(base_url)
    
    print("\n✅ Fixtures setup complete:")
    for key, path in fixtures.items():
        print(f"   {key}: {path}")
