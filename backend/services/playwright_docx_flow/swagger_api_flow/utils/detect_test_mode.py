"""
Detect whether DOCX contains BASIC CRUD or CHAINING CRUD tests.

BASIC CRUD: Independent test cases separated by dividers
- Each test case is isolated
- No dependencies between tests
- Format: "Test Case – TestName" followed by numbered steps

CHAINING CRUD: Sequential test steps with dependencies
- Tests depend on each other (e.g., create pet → use petId in subsequent tests)
- Table format with "Test Case Details" section
- Format: Numbered sequential steps (1-8) that reference previous steps
"""

import logging
from pathlib import Path
from typing import Tuple
from docx import Document

log = logging.getLogger("DetectTestMode")


def _detect_from_docx(docx_path: str) -> str:
    """
    Analyze DOCX structure to detect BASIC_CRUD or CHAINING_CRUD mode.
    
    Returns: "basic_crud" | "chaining_crud" | "unknown"
    """
    try:
        if not docx_path or not Path(docx_path).exists():
            log.warning(f"DOCX file not found: {docx_path}")
            return "unknown"
        
        doc = Document(docx_path)
        
        # ─────────────────────────────────────────────────────────────────────
        # DETECT CHAINING CRUD (Table-based with sequential steps)
        # ─────────────────────────────────────────────────────────────────────
        
        # Key indicators for chaining:
        # 1. Has tables (often "Test Case Details")
        # 2. Has numbered sequential test steps (1, 2, 3, 4...)
        # 3. Contains phrases like "Execute step 1", "use petId from step"
        # 4. Has "Test Steps" section with sequential ordering
        
        all_text = "\n".join([p.text for p in doc.paragraphs])
        
        # Indicator 1: Check for tables
        has_tables = len(doc.tables) > 0
        log.info(f"  Document has {len(doc.tables)} table(s)")
        
        if has_tables:
            # Check table content for indicators
            table_text = ""
            for table in doc.tables:
                for row in table.rows:
                    for cell in row.cells:
                        table_text += cell.text.lower() + " "
            
            # Chaining indicators in tables
            chaining_indicators_in_table = [
                "test case details",
                "endpoint",  # Fixed structure with endpoints
                "test steps",
                "expected result",
            ]
            
            has_chaining_indicators = any(indicator in table_text for indicator in chaining_indicators_in_table)
            if has_chaining_indicators:
                log.info(" ✓ Found chaining indicators in table (Test Case Details structure)")
        
        # Indicator 2: Check for sequential numbered steps that flow together
        sequential_pattern = "Execute"  # Chaining uses "Execute step X"
        has_sequential = sequential_pattern.lower() in all_text.lower()
        
        log.info(f"  Has 'Execute' keyword: {has_sequential}")
        
        # Indicator 3: Check for phrases that indicate data chaining
        chaining_flow_phrases = [
            "execute post",  # Create
            "capture the pet",  # Capture ID
            "retrieve pets filtered",  # Search with created pet
            "based on",  # Using data from previous step
            "petid from",  # Reuse ID
            "/pet/{petid}",  # ID in path = uses captured ID
        ]
        
        chaining_phrases_count = sum(
            1 for phrase in chaining_flow_phrases 
            if phrase.lower() in all_text.lower()
        )
        
        log.info(f"  Found {chaining_phrases_count}/{len(chaining_flow_phrases)} chaining flow phrases")
        
        # ─────────────────────────────────────────────────────────────────────
        # DETECT BASIC CRUD (Independent test cases separated by dividers)
        # ─────────────────────────────────────────────────────────────────────
        
        # Key indicators for basic CRUD:
        # 1. Multiple "Test Case –" headings
        # 2. Tests separated by dashes/dividers
        # 3. Each test is independent (no "capture", "reuse", "from previous")
        # 4. No sequential ordering
        
        test_case_markers = all_text.count("Test Case –")
        divider_markers = all_text.count("-" * 20)  # Long separator lines
        
        log.info(f"  Found {test_case_markers} 'Test Case –' markers")
        log.info(f"  Found {divider_markers} divider lines")
        
        basic_crud_indicators = [
            test_case_markers > 3,  # Multiple independent test cases
            divider_markers > 2,    # Tests separated by dividers
            "Test Case –" in all_text,  # Marker format
        ]
        
        basic_crud_count = sum(basic_crud_indicators)
        
        # ─────────────────────────────────────────────────────────────────────
        # DECISION LOGIC
        # ─────────────────────────────────────────────────────────────────────
        
        log.info(f"\n{'='*80}")
        log.info("TEST MODE DETECTION ANALYSIS")
        log.info(f"{'='*80}")
        log.info(f"CHAINING CRUD indicators: {chaining_phrases_count} flow phrases")
        log.info(f"BASIC CRUD indicators: {basic_crud_count} out of 3")
        log.info(f"  - Multiple test cases: {test_case_markers > 3}")
        log.info(f"  - Divider lines: {divider_markers > 2}")
        log.info(f"  - Test Case markers: {'Test Case –' in all_text}")
        
        # Priority: If has chaining flow phrases + sequential structure = CHAINING
        if chaining_phrases_count >= 2 and (has_sequential or has_tables):
            log.info(f"{'='*80}")
            log.info("✓ DETECTED: CHAINING_CRUD")
            log.info("  Reason: Sequential 'Execute' steps with chaining flow phrases")
            log.info(f"{'='*80}\n")
            return "chaining_crud"
        
        # If has multiple independent test cases = BASIC CRUD
        if basic_crud_count >= 2:
            log.info(f"{'='*80}")
            log.info("✓ DETECTED: BASIC_CRUD")
            log.info("  Reason: Multiple independent test cases separated by dividers")
            log.info(f"{'='*80}\n")
            return "basic_crud"
        
        # Fallback: If has table structure with endpoints = CHAINING
        if has_tables and "endpoint" in table_text:
            log.info(f"{'='*80}")
            log.info("✓ DETECTED: CHAINING_CRUD (Table structure)")
            log.info("  Reason: Table-based 'Test Case Details' with endpoints structure")
            log.info(f"{'='*80}\n")
            return "chaining_crud"
        
        # Default: Assume BASIC_CRUD if unclear
        log.info(f"{'='*80}")
        log.info("⚠️  DEFAULT: BASIC_CRUD (unclear indicators)")
        log.info(f"{'='*80}\n")
        return "basic_crud"
        
    except Exception as e:
        log.error(f"Error detecting test mode: {e}", exc_info=True)
        return "unknown"


def detect_test_execution_mode(docx_path: str) -> str:
    """
    Public API to detect test execution mode from DOCX.
    
    Returns:
        "basic_crud" - Independent test cases, no chaining needed
        "chaining_crud" - Sequential test steps with data dependencies
        "unknown" - Could not determine mode
    """
    log.info(f"\n{'='*80}")
    log.info("DETECTING TEST EXECUTION MODE")
    log.info(f"{'='*80}")
    log.info(f"DOCX file: {docx_path}")
    
    mode = _detect_from_docx(docx_path)
    
    log.info(f"FINAL MODE: {mode.upper()}")
    
    return mode
