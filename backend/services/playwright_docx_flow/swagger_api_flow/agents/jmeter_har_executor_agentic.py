"""
JMeter HAR Executor Agent

Executes JMeter .jmx test files generated from HAR data.
Uses JMeter's non-GUI mode for server deployment compatibility.

Same logic as regular JMeter executor - accepts any .jmx file.

Workflow:
1. Validates JMX file exists
2. Executes JMeter in non-GUI mode
3. Generates .jtl results file
4. Creates JMeter HTML dashboard
5. Returns execution status and results paths
"""

import logging
import os
import subprocess
from pathlib import Path
from typing import Dict, Any, List
from datetime import datetime
import shutil
import asyncio

log = logging.getLogger("JMeterHARExecutor")


def _get_jmeter_command() -> List[str]:
    """
    Get JMeter command to execute.
    On Windows, launches Java directly to avoid .bat detachment issues.
    
    Returns:
        List of command arguments
    
    Raises:
        FileNotFoundError: If JMeter is not found
    """
    # Try environment variable first
    jmeter_home_str = os.getenv("JMETER_HOME")
    
    if jmeter_home_str:
        jmeter_home = Path(jmeter_home_str)
        log.info(f"JMETER_HOME environment variable found: {jmeter_home}")
        
        if os.name == "nt":
            # Windows: use jmeter.bat
            log.info("Windows OS detected - using jmeter.bat")
            jmeter_bat = jmeter_home / "bin" / "jmeter.bat"
            
            log.info(f"Checking for jmeter.bat: {jmeter_bat}")
            if jmeter_bat.exists():
                log.info(f"✓ Found JMeter at: {jmeter_bat}")
                return [str(jmeter_bat)]
            else:
                log.error(f"jmeter.bat not found at: {jmeter_bat}")
        else:
            # Linux: use jmeter shell script
            jmeter_bin = jmeter_home / "bin" / "jmeter"
            log.info(f"Linux/Unix OS detected - checking for jmeter script: {jmeter_bin}")
            if jmeter_bin.exists():
                log.info(f"✓ Found JMeter at: {jmeter_bin}")
                return [str(jmeter_bin)]
            else:
                log.warning(f"JMeter script not found at: {jmeter_bin}")
    
    # Try common installation paths (fallback)
    log.warning("JMETER_HOME not set or invalid, trying common installation paths...")
    
    if os.name == "nt":
        # Windows: Try common JMETER_HOME locations
        log.info("Checking common Windows installation paths...")
        common_homes = [
            Path("C:/apache-jmeter-5.6.3"),
            Path("C:/apache-jmeter"),
            Path("C:/Program Files/apache-jmeter"),
        ]
        for home in common_homes:
            log.info(f"  Trying: {home}")
            jmeter_bat = home / "bin" / "jmeter.bat"
            if jmeter_bat.exists():
                log.info(f"✓ Found JMeter at: {jmeter_bat}")
                return [str(jmeter_bat)]
            else:
                log.info(f"  ✗ Not found: {jmeter_bat}")
    else:
        # Linux: Try common paths
        log.info("Checking common Linux installation paths...")
        common_bins = [
            "/opt/jmeter/bin/jmeter",
            "/usr/local/jmeter/bin/jmeter",
            "/usr/local/apache-jmeter/bin/jmeter",
        ]
        for path in common_bins:
            log.info(f"  Trying: {path}")
            if Path(path).exists():
                log.info(f"✓ Found JMeter at: {path}")
                return [path]
            else:
                log.info(f"  ✗ Not found: {path}")
    
    log.error("❌ JMeter not found in any location!")
    log.error("Please set JMETER_HOME environment variable or install JMeter.")
    raise FileNotFoundError(
        "JMeter not found. Please set JMETER_HOME environment variable "
        "or install JMeter in a standard location."
    )


async def process_jmeter_executor(
    jmx_file: str,
    output_dir: str,
    test_name: str = "performance_test",
) -> Dict[str, Any]:
    """
    Execute JMeter test and generate results.
    
    Args:
        jmx_file: Path to the .jmx test file
        output_dir: Directory to save results
        test_name: Name for the test (used in filenames)
    
    Returns:
        Dictionary containing:
        - status: "success" or "failed"
        - jtl_file: Path to results file (.jtl)
        - html_report_dir: Path to HTML dashboard directory
        - execution_log: JMeter execution output
        - error: Error message if failed
    """
    log.info("\n" + "=" * 80)
    log.info("JMETER EXECUTOR - Starting")
    log.info("=" * 80)
    
    try:
        # Validate JMX file
        jmx_path = Path(jmx_file)
        if not jmx_path.exists():
            raise FileNotFoundError(f"JMX file not found: {jmx_file}")
        
        if not jmx_path.suffix == ".jmx":
            raise ValueError(f"Invalid file type: {jmx_path.suffix}. Expected .jmx")
        
        log.info(f"Input JMX file: {jmx_file}")
        log.info(f"Output directory: {output_dir}")
        
        # Get JMeter command  (list of args: [java, -jar, path] or [jmeter])
        jmeter_cmd = _get_jmeter_command()
        
        # Create output directories
        results_dir = Path(output_dir) / "jmeter_results"
        results_dir.mkdir(parents=True, exist_ok=True)
        
        # Generate unique filenames with timestamp
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        jtl_filename = f"{test_name}_results_{timestamp}.jtl"
        jtl_file = results_dir / jtl_filename
        
        # HTML report directory
        html_report_dir = results_dir / f"{test_name}_report_{timestamp}"
        html_report_dir.mkdir(parents=True, exist_ok=True)
        
        log.info(f"Results will be saved to: {jtl_file}")
        log.info(f"HTML report will be generated at: {html_report_dir}")
        
        # Build full JMeter command
        cmd = jmeter_cmd + [
            "-n",  # Non-GUI mode
            "-t", str(jmx_path),  # Test plan
            "-l", str(jtl_file),  # Results log file
            "-e",  # Generate report dashboard after load test
            "-o", str(html_report_dir),  # Output folder for report dashboard
        ]
        
        log.info(f"Executing JMeter command: {' '.join(cmd)}")
        
        print(f"\n{'='*80}")
        print(f"🚀 JMeter Executor Starting")
        print(f"{'='*80}")
        print(f"📄 Test Plan: {jmx_path.name}")
        print(f"📊 Results: {jtl_filename}")
        print(f"📈 HTML Report: {html_report_dir.name}")
        print(f"{'='*80}\n")
        
        # Execute JMeter asynchronously (works consistently on Windows and Linux)
        log.info("=" * 80)
        log.info("Starting JMeter process with async subprocess...")
        log.info(f"Command: {' '.join(cmd[:3])}... [JMeter args follow]")
        log.info("=" * 80)
        
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        
        print("📝 JMeter Execution Log:")
        log.info(f"✓ JMeter process started successfully (PID: {process.pid})")
        log.info(f"Waiting for JMeter to complete (timeout: 15 minutes)...")
        
        # Wait for process with timeout and capture output
        try:
            log.info("Calling process.communicate() to wait for completion...")
            stdout, stderr = await asyncio.wait_for(
                process.communicate(),
                timeout=900.0  # 15 minutes max (increased for local testing)
            )
            
            log.info(f"✓ process.communicate() returned!")
            log.info(f"  Return code: {process.returncode}")
            log.info(f"  Stdout length: {len(stdout)} bytes")
            log.info(f"  Stderr length: {len(stderr)} bytes")
            
            # Process output
            execution_log = []
            output_lines = stdout.decode('utf-8', errors='ignore').split('\n')
            log.info(f"Processing {len(output_lines)} lines of stdout...")
            
            for line in output_lines:
                line_str = line.strip()
                if line_str:
                    execution_log.append(line_str)
                    # Print important lines
                    if any(kw in line_str for kw in ["summary", "Creating", "Generating", "Err:", "FAILED", "finished"]):
                        print(f"   {line_str}")
            
            # Also capture stderr
            error_lines = stderr.decode('utf-8', errors='ignore').split('\n')
            if any(line.strip() for line in error_lines):
                log.info(f"Processing {len(error_lines)} lines of stderr...")
            
            for line in error_lines:
                line_str = line.strip()
                if line_str:
                    execution_log.append(f"STDERR: {line_str}")
                    if "error" in line_str.lower() or "exception" in line_str.lower():
                        print(f"   [ERROR] {line_str}")
                        log.error(f"JMeter stderr: {line_str}")
            
            return_code = process.returncode
            log.info(f"✓ JMeter process completed with return code {return_code}")
            
        except asyncio.TimeoutError:
            log.error("❌ JMeter execution timed out after 15 minutes")
            log.error(f"Process status - PID: {process.pid}, returncode: {process.returncode}")
            process.kill()
            await process.wait()
            log.error("Process killed due to timeout")
            return {
                "status": "failed",
                "error": "JMeter execution timed out (exceeded 15 minutes)",
                "execution_log": "Timed out waiting for completion",
            }
        
        if return_code != 0:
            error_msg = f"JMeter execution failed with return code {return_code}"
            log.error("=" * 80)
            log.error(f"❌ {error_msg}")
            log.error("=" * 80)
            log.error(f"Execution log preview (last 20 lines):")
            for line in execution_log[-20:]:
                log.error(f"  {line}")
            
            print(f"\n❌ JMeter execution failed!")
            print(f"Return code: {return_code}")
            
            return {
                "status": "failed",
                "error": error_msg,
                "execution_log": "\n".join(execution_log),
                "return_code": return_code,
            }
        
        # Verify results file was created
        log.info("=" * 80)
        log.info("Verifying JMeter output files...")
        log.info(f"Checking for JTL file: {jtl_file}")
        
        if not jtl_file.exists():
            log.error(f"❌ JTL file not created: {jtl_file}")
            log.error("This usually means JMeter failed to run tests properly")
            return {
                "status": "failed",
                "error": "Results file (.jtl) was not generated",
                "execution_log": "\n".join(execution_log),
            }
        
        # Check file size
        jtl_size = jtl_file.stat().st_size
        log.info(f"✓ JTL file exists: {jtl_file}")
        log.info(f"  File size: {jtl_size:,} bytes")
        
        if jtl_size == 0:
            log.warning("⚠️  JTL file is empty - no test results recorded")
            log.warning("This may indicate test execution issues")
        else:
            log.info(f"✓ JTL file contains data ({jtl_size:,} bytes)")
        
        # Check HTML report directory
        if html_report_dir.exists():
            report_files = list(html_report_dir.glob("*"))
            log.info(f"✓ HTML report directory exists: {html_report_dir}")
            log.info(f"  Contains {len(report_files)} files/folders")
        else:
            log.warning(f"⚠️  HTML report directory not created: {html_report_dir}")
        
        log.info("=" * 80)
        
        print(f"\n{'='*80}")
        print(f"✅ JMeter Execution Complete")
        print(f"{'='*80}")
        print(f"📊 Results File: {jtl_file}")
        print(f"   Size: {jtl_size:,} bytes")
        print(f"📈 HTML Report: {html_report_dir}")
        print(f"{'='*80}\n")
        
        log.info("\n" + "=" * 80)
        log.info("#### JMETER EXECUTOR - SUCCESSFUL COMPLETION ####")
        log.info("=" * 80)
        log.info(f"✓ JTL file: {jtl_file} ({jtl_size:,} bytes)")
        log.info(f"✓ HTML report: {html_report_dir}")
        log.info(f"✓ Execution log: {len(execution_log)} lines captured")
        log.info(f"✓ Return code: {return_code}")
        log.info("=" * 80 + "\n")
        
        result = {
            "status": "success",
            "jtl_file": str(jtl_file),
            "jtl_filename": jtl_filename,
            "html_report_dir": str(html_report_dir),
            "html_report_index": str(html_report_dir / "index.html"),
            "execution_log": "\n".join(execution_log),
            "file_size": jtl_size,
        }
        
        log.info(f"Returning result with status: {result['status']}")
        log.info(f"Result keys: {list(result.keys())}")
        
        return result
    
    except FileNotFoundError as e:
        log.error(f"❌ FileNotFoundError: {e}")
        return {
            "status": "failed",
            "error": str(e),
        }
    
    except Exception as e:
        log.error(f"❌ Unexpected error in JMeter executor: {e}", exc_info=True)
        return {
            "status": "failed",
            "error": f"Unexpected error: {str(e)}",
        }
    
    except Exception as e:
        log.error(f"Execution failed: {e}", exc_info=True)
        return {
            "status": "failed",
            "error": str(e),
        }


# Wrapper function for HAR workflow orchestrator compatibility
async def jmeter_har_executor_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """Wrapper for HAR workflow orchestrator."""
    jmx_file = state.get("jmx_file", "")
    output_dir = state.get("output_dir", "")
    test_name = "har_performance_test"
    
    return await process_jmeter_executor(jmx_file, output_dir, test_name)
