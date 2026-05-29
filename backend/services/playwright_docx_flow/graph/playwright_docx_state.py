from typing import Any, Dict, List, Optional, TypedDict


class PlaywrightDocxState(TypedDict):
    docx_file_path: str
    application_url: str
    base_url: str
    input_filename: str
    output_dir: str

    # Authentication credentials (not stored, only used during execution)
    auth_username: Optional[str]
    auth_password: Optional[str]

    test_cases: List[Dict[str, Any]]
    generated_scripts: List[str]
    planned_tests: List[Dict[str, Any]]

    execution_results: List[Dict[str, Any]]
    failed_tests: List[Dict[str, Any]]
    healed_tests: List[Dict[str, Any]]
    retry_tracker: Dict[str, int]
    initial_failure_count: int
    permanent_failures: List[Dict[str, Any]]

    report_path: str
    zip_path: str
    execution_summary: Dict[str, Any]

    status: str
    error: Optional[str]
    current_node: str
    evaluator_mcp_notes: Optional[str]
