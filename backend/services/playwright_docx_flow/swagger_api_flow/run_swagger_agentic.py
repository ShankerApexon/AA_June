#!/usr/bin/env python3
"""
Swagger API Agentic Workflow Runner

Executes the complete agentic workflow:
Parser -> Planner -> Generator -> Executor -> Healer -> Reporter

Example usage:
    python run_swagger_agentic.py \\
        --swagger-uri <YOUR_SWAGGER_SPEC_URL> \\
        --docx-path ./test_cases.docx \\
        --output-dir ./test-output \\
        --base-url <YOUR_API_BASE_URL>
"""

import asyncio
import argparse
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

# Add parent directories to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../..")))

from services.playwright_docx_flow.swagger_api_flow.swagger_agentic_orchestrator import (
    run_swagger_agentic_workflow,
    set_status_callback,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)

log = logging.getLogger("SwaggerAgenticRunner")


def _format_status(status: str) -> str:
    """Format status for display."""
    status_map = {
        "initialized": " Initializing",
        "parsing_complete": " Parsing complete",
        "planning_complete": " Planning complete",
        "generation_complete": " Generation complete",
        "execution_complete": " Execution complete",
        "healing_complete": " Healing complete",
        "completed": " Workflow completed",
        "failed": " Failed",
    }
    return status_map.get(status, status)


class WorkflowProgressTracker:
    """Track and display workflow progress."""
    
    def __init__(self):
        self.start_time = datetime.now()
        self.phase_times = {}
        self.last_phase = None
    
    def status_callback(self, agent: str, event: str, output: dict = None):
        """Called when agent status changes."""
        current_time = datetime.now()
        
        if event == "start":
            print(f"\nStarting: {agent}")
            self.last_phase = agent
        
        elif event == "complete":
            elapsed = (current_time - self.start_time).total_seconds()
            print(f" Completed: {agent} ({elapsed:.1f}s)")
            
            if output:
                for key, value in output.items():
                    if isinstance(value, (int, float, str)):
                        print(f"   └─ {key}: {value}")
        
        elif event == "failed":
            print(f" Failed: {agent}")
            if output and "error" in output:
                print(f"   └─ Error: {output['error']}")
    
    def print_summary(self, final_state: dict):
        """Print workflow summary."""
        print("\n" + "="*70)
        print("WORKFLOW SUMMARY")
        print("="*70)
        
        status = final_state.get("status", "unknown")
        print(f"Status: {_format_status(status)}")
        
        if status == "completed":
            metrics = final_state.get("final_metrics", {})
            print(f"\nTest Results:")
            print(f"  Total Tests:       {metrics.get('total_tests', 'N/A')}")
            print(f"  Passed:            {metrics.get('passed', 'N/A')}")
            print(f"  Failed:            {metrics.get('failed', 'N/A')}")
            print(f"  Healed by LLM:     {metrics.get('healed', 'N/A')}")
            print(f"  Permanent Failures: {metrics.get('permanent_failures', 'N/A')}")
            print(f"  Pass Rate:         {metrics.get('pass_rate', 'N/A'):.1f}%")
            
            report_path = final_state.get("final_report_path", "")
            if report_path and os.path.exists(report_path):
                print(f"\n Report: {report_path}")
                print(f"   Open in browser to view detailed results")
        
        elif status == "failed":
            error_msg = final_state.get("error_message", "Unknown error")
            print(f"\nError: {error_msg}")
        
        elapsed = (datetime.now() - self.start_time).total_seconds()
        print(f"\nTotal Time: {elapsed:.1f} seconds")
        print("="*70)


async def main():
    """Main entry point."""
    
    parser = argparse.ArgumentParser(
        description="Swagger API Agentic Test Workflow",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Run with Swagger API spec
  python run_swagger_agentic.py \\
    --swagger-uri <YOUR_SWAGGER_SPEC_URL> \\
    --docx-path ./test_cases.docx \\
    --output-dir ./test-output \\
    --base-url <YOUR_API_BASE_URL>
  
  # Run with local Swagger file
  python run_swagger_agentic.py \\
    --swagger-uri ./openapi.json \\
    --docx-path ./tests.docx \\
    --output-dir ./results
        """,
    )
    
    parser.add_argument(
        "--swagger-uri",
        required=True,
        help="URI to Swagger/OpenAPI specification (URL or file path)",
    )
    
    parser.add_argument(
        "--docx-path",
        required=True,
        help="Path to DOCX file with test case specifications",
    )
    
    parser.add_argument(
        "--output-dir",
        default="./swagger-test-output",
        help="Directory to save generated tests and reports (default: ./swagger-test-output)",
    )
    
    parser.add_argument(
        "--base-url",
        default="",
        help="Base URL for API endpoints (optional, can be inferred from Swagger)",
    )
    
    parser.add_argument(
        "--email",
        default="user@example.com",
        help="Email of workflow initiator (default: user@example.com)",
    )
    
    parser.add_argument(
        "--session-id",
        default=None,
        help="Optional session ID for tracking (will be auto-generated if not provided)",
    )
    
    args = parser.parse_args()
    
    # Validate inputs
    if not os.path.exists(args.docx_path):
        print(f" Error: DOCX file not found: {args.docx_path}")
        sys.exit(1)
    
    # Create output directory for state file storage
    Path(args.output_dir).mkdir(parents=True, exist_ok=True)
    
    print("\n" + "="*70)
    print("SWAGGER API AGENTIC TEST WORKFLOW")
    print("="*70)
    print(f"Swagger URI:    {args.swagger_uri}")
    print(f"Test Cases:     {args.docx_path}")
    print(f"Output Dir:     {args.output_dir}")
    print(f"Base URL:       {args.base_url or '(auto-detect)'}")
    print("="*70)
    
    # Setup progress tracking
    tracker = WorkflowProgressTracker()
    set_status_callback(tracker.status_callback)
    
    try:
        log.info("Starting workflow...")
        
        # Run workflow
        final_state = await run_swagger_agentic_workflow(
            swagger_uri=args.swagger_uri,
            docx_path=args.docx_path,
            output_dir=args.output_dir,
            base_url=args.base_url,
            email=args.email,
            session_id=args.session_id,
        )
        
        # Print summary
        tracker.print_summary(final_state)
        
        # Save final state to file in output_dir
        state_file = os.path.join(args.output_dir, "workflow_state.json")
        try:
            with open(state_file, "w", encoding="utf-8") as f:
                # Serialize state, handling non-serializable types
                serializable_state = {
                    k: v for k, v in final_state.items()
                    if isinstance(v, (str, int, float, bool, dict, list, type(None)))
                }
                json.dump(serializable_state, f, indent=2, default=str)
            log.info(f"Workflow state saved to {state_file}")
        except Exception as e:
            log.error(f"Failed to save state file: {e}")
            # Don't exit - workflow completed, just couldn't save state
        
        # Exit with appropriate code
        if final_state.get("status") == "completed":
            print("\n Workflow completed successfully!")
            sys.exit(0)
        else:
            print(f"\n Workflow failed: {final_state.get('error_message', 'Unknown error')}")
            sys.exit(1)
    
    except Exception as e:
        log.error(f"Workflow execution error: {e}", exc_info=True)
        print(f"\n Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
