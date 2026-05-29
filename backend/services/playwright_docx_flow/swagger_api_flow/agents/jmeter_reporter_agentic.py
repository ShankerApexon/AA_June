"""
JMeter Reporter Agent

Analyzes JMeter test results (.jtl files) and generates performance insights.
Implements analysis logic for server deployment without MCP dependencies.

Workflow:
1. Parse .jtl results file (CSV or XML format)
2. Calculate performance metrics (avg, median, percentiles)
3. Identify performance bottlenecks
4. Generate actionable insights and recommendations
5. Create summary report
"""

import logging
import csv
import xml.etree.ElementTree as ET
import os
import subprocess
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime
from collections import defaultdict
import statistics

log = logging.getLogger("JMeterReporter")


def _load_config_from_jmx(jmx_path: Path) -> Tuple[Optional[int], Optional[int]]:
    """Read num_threads and ramp_time from the first ThreadGroup in a JMX file."""
    try:
        tree = ET.parse(jmx_path)
        for tg in tree.iter("ThreadGroup"):
            num_threads: Optional[int] = None
            ramp_time: Optional[int] = None
            for child in tg:
                prop_name = child.get("name") or ""
                if prop_name not in ("ThreadGroup.num_threads", "ThreadGroup.ramp_time"):
                    continue
                text = (child.text or "").strip()
                if text.isdigit():
                    val = int(text)
                    if prop_name == "ThreadGroup.num_threads":
                        num_threads = val
                    else:
                        ramp_time = val
            if num_threads is not None or ramp_time is not None:
                return num_threads, ramp_time
    except Exception as e:
        log.warning("Could not read thread group from JMX %s: %s", jmx_path, e)
    return None, None


def _jmeter_html_report_dir_from_jtl(jtl_path: Path) -> Optional[Path]:
    """Resolve expected HTML report folder from JTL path."""
    stem = jtl_path.stem
    marker = "_results_"
    if marker not in stem:
        return None
    return jtl_path.parent / stem.replace(marker, "_report_", 1)


def patch_jmeter_dashboard_sample_to_threads_labels(jtl_file: str) -> None:
    """
    JMeter's HTML dashboard (index.html + content/js/dashboard.js) labels the
    statistics count column as '#Samples'. Rewrite to '#Threads' for all HTML/JS
    under the report output tree.
    """
    report_root = _jmeter_html_report_dir_from_jtl(Path(jtl_file))
    if not report_root:
        return
    exts = {".html", ".js"}
    for path in report_root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in exts:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        new = text.replace("#Samples", "#Threads").replace("#samples", "#threads")
        if new != text:
            try:
                path.write_text(new, encoding="utf-8")
                log.info("Patched dashboard label (Samples→Threads) in %s", path)
            except OSError as exc:
                log.warning("Could not write patched report file %s: %s", path, exc)


def _parse_jtl_csv(jtl_file: Path) -> List[Dict[str, Any]]:
    """Parse JTL file in CSV format."""
    samples = []
    
    with open(jtl_file, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                samples.append({
                    'timestamp': int(row.get('timeStamp', 0)),
                    'elapsed': int(row.get('elapsed', 0)),
                    'label': row.get('label', ''),
                    'threadName': row.get('threadName', ''),
                    'responseCode': row.get('responseCode', ''),
                    'success': row.get('success', 'true').lower() == 'true',
                    'bytes': int(row.get('bytes', 0)),
                    'grpThreads': int(row.get('grpThreads', 0)),
                    'allThreads': int(row.get('allThreads', 0)),
                    'latency': int(row.get('Latency', 0)),
                    'connect': int(row.get('Connect', 0)),
                    'url': row.get('URL', ''),
                })
            except (ValueError, KeyError) as e:
                log.warning(f"Skipping invalid row: {e}")
                continue
    
    return samples


def _parse_jtl_xml(jtl_file: Path) -> List[Dict[str, Any]]:
    """Parse JTL file in XML format."""
    samples = []
    
    tree = ET.parse(jtl_file)
    root = tree.getroot()
    
    for sample in root.findall('.//httpSample') + root.findall('.//sample'):
        try:
            samples.append({
                'timestamp': int(sample.get('t', 0)),
                'elapsed': int(sample.get('t', 0)),
                'label': sample.get('lb', ''),
                'threadName': sample.get('tn', ''),
                'responseCode': sample.get('rc', ''),
                'success': sample.get('s', 'true') == 'true',
                'bytes': int(sample.get('by', 0)),
                'latency': int(sample.get('lt', 0)),
                'connect': int(sample.get('ct', 0)),
                'url': sample.get('url', ''),
            })
        except (ValueError, TypeError) as e:
            log.warning(f"Skipping invalid XML sample: {e}")
            continue
    
    return samples


def _collapse_to_final_attempts(samples: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Keep only the final attempt per (threadName, label, url) tuple.

    This collapses retry-generated duplicates in JTL so reporting reflects
    terminal outcome rather than every retry attempt.
    """
    if not samples:
        return []

    latest_by_key: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    idx_by_key: Dict[Tuple[str, str, str], int] = {}
    for idx, sample in enumerate(samples):
        key = (
            str(sample.get("threadName", "")),
            str(sample.get("label", "")),
            str(sample.get("url", "")),
        )
        prev = latest_by_key.get(key)
        if prev is None:
            latest_by_key[key] = sample
            idx_by_key[key] = idx
            continue
        prev_ts = int(prev.get("timestamp", 0))
        cur_ts = int(sample.get("timestamp", 0))
        # Prefer newer timestamp; on tie keep later row.
        if cur_ts > prev_ts or (cur_ts == prev_ts and idx >= idx_by_key[key]):
            latest_by_key[key] = sample
            idx_by_key[key] = idx

    collapsed = list(latest_by_key.values())
    collapsed.sort(key=lambda s: int(s.get("timestamp", 0)))
    return collapsed


def _resolve_jmeter_executable() -> Optional[Path]:
    """Resolve JMeter executable path from JMETER_HOME."""
    jmeter_home = os.environ.get("JMETER_HOME", "").strip()
    if not jmeter_home:
        return None
    exe_name = "jmeter.bat" if os.name == "nt" else "jmeter"
    exe_path = Path(jmeter_home) / "bin" / exe_name
    return exe_path if exe_path.exists() else None


def _write_filtered_jtl_csv(source_jtl: Path, samples: List[Dict[str, Any]]) -> Path:
    """Write final-attempt-only samples to a filtered JTL CSV file."""
    filtered_jtl = source_jtl.with_name(f"{source_jtl.stem}_final.jtl")
    fieldnames = [
        "timeStamp", "elapsed", "label", "responseCode", "responseMessage", "threadName",
        "dataType", "success", "failureMessage", "bytes", "sentBytes", "grpThreads",
        "allThreads", "URL", "Latency", "IdleTime", "Connect",
    ]
    with open(filtered_jtl, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for s in samples:
            writer.writerow({
                "timeStamp": int(s.get("timestamp", 0)),
                "elapsed": int(s.get("elapsed", 0)),
                "label": s.get("label", ""),
                "responseCode": s.get("responseCode", ""),
                "responseMessage": "",
                "threadName": s.get("threadName", ""),
                "dataType": "text",
                "success": "true" if s.get("success", False) else "false",
                "failureMessage": "",
                "bytes": int(s.get("bytes", 0)),
                "sentBytes": 0,
                "grpThreads": int(s.get("grpThreads", 0)),
                "allThreads": int(s.get("allThreads", 0)),
                "URL": s.get("url", ""),
                "Latency": int(s.get("latency", 0)),
                "IdleTime": 0,
                "Connect": int(s.get("connect", 0)),
            })
    return filtered_jtl


def _generate_filtered_html_report(filtered_jtl: Path) -> Tuple[Optional[str], Optional[str]]:
    """
    Generate JMeter HTML report from filtered JTL.

    Returns:
        (html_report_dir, html_report_index) or (None, None) if unavailable.
    """
    jmeter_exe = _resolve_jmeter_executable()
    if not jmeter_exe:
        log.warning("JMETER_HOME/jmeter executable not found; skipping filtered HTML regeneration")
        return None, None

    report_dir = _jmeter_html_report_dir_from_jtl(filtered_jtl)
    if report_dir is None:
        report_dir = filtered_jtl.parent / f"{filtered_jtl.stem}_report"
    if report_dir.exists():
        # JMeter requires empty/non-existing output dir for -o
        for p in sorted(report_dir.rglob("*"), reverse=True):
            if p.is_file():
                p.unlink(missing_ok=True)
            elif p.is_dir():
                p.rmdir()
        report_dir.rmdir()

    cmd = [str(jmeter_exe), "-g", str(filtered_jtl), "-o", str(report_dir)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if proc.returncode != 0:
            log.warning("Filtered HTML regeneration failed (code %s): %s", proc.returncode, (proc.stderr or proc.stdout)[:500])
            return None, None
    except Exception as exc:
        log.warning("Filtered HTML regeneration error: %s", exc)
        return None, None

    report_index = report_dir / "index.html"
    if report_index.exists():
        return str(report_dir), str(report_index)
    return None, None


def _calculate_percentile(values: List[float], percentile: int) -> float:
    """Calculate percentile value."""
    if not values:
        return 0.0
    sorted_values = sorted(values)
    index = (percentile / 100.0) * (len(sorted_values) - 1)
    lower = int(index)
    upper = lower + 1
    if upper >= len(sorted_values):
        return sorted_values[-1]
    weight = index - lower
    return sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight


def _analyze_metrics(samples: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Calculate comprehensive performance metrics."""
    if not samples:
        return {
            "total_requests": 0,
            "failed_requests": 0,
            "success_rate": 0.0,
            "error_rate": 0.0,
        }
    
    # Overall metrics
    total_requests = len(samples)
    failed_requests = sum(1 for s in samples if not s['success'])
    success_rate = ((total_requests - failed_requests) / total_requests) * 100
    
    # Response time metrics (only successful requests)
    successful_times = [s['elapsed'] for s in samples if s['success']]
    
    if successful_times:
        avg_response_time = statistics.mean(successful_times)
        median_response_time = statistics.median(successful_times)
        min_response_time = min(successful_times)
        max_response_time = max(successful_times)
        p_90 = _calculate_percentile(successful_times, 90)
        p_95 = _calculate_percentile(successful_times, 95)
        p_99 = _calculate_percentile(successful_times, 99)
        std_dev = statistics.stdev(successful_times) if len(successful_times) > 1 else 0
    else:
        avg_response_time = median_response_time = min_response_time = max_response_time = 0
        p_90 = p_95 = p_99 = std_dev = 0
    
    # Endpoint-specific metrics
    endpoint_metrics = defaultdict(lambda: {
        'count': 0,
        'errors': 0,
        'times': [],
    })
    
    for sample in samples:
        label = sample['label']
        endpoint_metrics[label]['count'] += 1
        if not sample['success']:
            endpoint_metrics[label]['errors'] += 1
        else:
            endpoint_metrics[label]['times'].append(sample['elapsed'])
    
    # Calculate per-endpoint stats
    endpoint_stats = {}
    for label, metrics in endpoint_metrics.items():
        times = metrics['times']
        endpoint_stats[label] = {
            'total_requests': metrics['count'],
            'failed_requests': metrics['errors'],
            'error_rate': (metrics['errors'] / metrics['count']) * 100,
            'avg_response_time': statistics.mean(times) if times else 0,
            'median_response_time': statistics.median(times) if times else 0,
            'p_95': _calculate_percentile(times, 95) if times else 0,
        }
    
    # Throughput calculation
    if samples:
        time_span = (max(s['timestamp'] for s in samples) - min(s['timestamp'] for s in samples)) / 1000.0  # Convert to seconds
        throughput = total_requests / time_span if time_span > 0 else 0
    else:
        throughput = 0
    
    return {
        "total_requests": total_requests,
        "failed_requests": failed_requests,
        "success_rate": round(success_rate, 2),
        "error_rate": round(100 - success_rate, 2),
        "avg_response_time": round(avg_response_time, 2),
        "median_response_time": round(median_response_time, 2),
        "min_response_time": round(min_response_time, 2),
        "max_response_time": round(max_response_time, 2),
        "p_90": round(p_90, 2),
        "p_95": round(p_95, 2),
        "p_99": round(p_99, 2),
        "std_dev": round(std_dev, 2),
        "throughput": round(throughput, 2),
        "endpoint_stats": endpoint_stats,
    }


def _identify_bottlenecks(metrics: Dict[str, Any]) -> List[Dict[str, str]]:
    """Identify performance bottlenecks."""
    bottlenecks = []
    
    # Check overall error rate
    if metrics['error_rate'] > 5.0:
        bottlenecks.append({
            "type": "high_error_rate",
            "severity": "critical" if metrics['error_rate'] > 10 else "warning",
            "description": f"High error rate: {metrics['error_rate']}%",
            "recommendation": "Investigate failed requests and server logs for root cause"
        })
    
    # Check response time
    if metrics['avg_response_time'] > 5000:
        bottlenecks.append({
            "type": "slow_response",
            "severity": "critical" if metrics['avg_response_time'] > 10000 else "warning",
            "description": f"Slow average response time: {metrics['avg_response_time']}ms",
            "recommendation": "Optimize database queries, add caching, or scale infrastructure"
        })
    
    # Check response time variability
    if metrics['std_dev'] > 2000:
        bottlenecks.append({
            "type": "high_variability",
            "severity": "warning",
            "description": f"High response time variability (std dev: {metrics['std_dev']}ms)",
            "recommendation": "Investigate inconsistent performance - check for resource contention or intermittent issues"
        })
    
    # Check endpoint-specific issues
    for label, stats in metrics.get('endpoint_stats', {}).items():
        if stats['error_rate'] > 10:
            bottlenecks.append({
                "type": "endpoint_errors",
                "severity": "critical",
                "description": f"Endpoint '{label}' has {stats['error_rate']:.1f}% error rate",
                "recommendation": f"Focus on fixing errors in '{label}' endpoint"
            })
        
        if stats['avg_response_time'] > 5000:
            bottlenecks.append({
                "type": "slow_endpoint",
                "severity": "warning",
                "description": f"Endpoint '{label}' is slow (avg: {stats['avg_response_time']:.0f}ms)",
                "recommendation": f"Optimize '{label}' endpoint performance"
            })
    
    return bottlenecks


def _generate_insights(metrics: Dict[str, Any], bottlenecks: List[Dict[str, str]]) -> List[str]:
    """Generate actionable performance insights."""
    insights = []
    
    # Performance summary
    if metrics['success_rate'] >= 99:
        insights.append("✅ Excellent reliability - 99%+ success rate")
    elif metrics['success_rate'] >= 95:
        insights.append("⚠️ Good reliability but room for improvement")
    else:
        insights.append("❌ Poor reliability - needs immediate attention")
    
    # Response time assessment
    if metrics['avg_response_time'] < 1000:
        insights.append("✅ Excellent response times (< 1 second)")
    elif metrics['avg_response_time'] < 3000:
        insights.append("⚠️ Acceptable response times but could be faster")
    else:
        insights.append("❌ Slow response times - users may experience poor performance")
    
    # Throughput insight
    if metrics['throughput'] > 0:
        insights.append(f"📊 System throughput: {metrics['throughput']:.1f} requests/second")
    
    # Top recommendations
    if bottlenecks:
        critical_issues = [b for b in bottlenecks if b['severity'] == 'critical']
        if critical_issues:
            insights.append(f"🚨 {len(critical_issues)} critical issues require immediate attention")
        
        # Add top 3 recommendations
        for bottleneck in bottlenecks[:3]:
            insights.append(f"💡 {bottleneck['recommendation']}")
    else:
        insights.append("✅ No significant performance bottlenecks detected")
    
    return insights


async def process_jmeter_reporter(
    jtl_file: str,
    output_dir: str,
    jmx_file: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Analyze JMeter test results and generate performance report.
    
    Args:
        jtl_file: Path to JMeter results file (.jtl)
        output_dir: Directory to save report
        jmx_file: Optional executed test plan path (ThreadGroup users / ramp-up)
    
    Returns:
        Dictionary containing:
        - status: "success" or "failed"
        - metrics: Performance metrics dictionary
        - bottlenecks: List of identified issues
        - insights: List of actionable recommendations
        - report_file: Path to generated report
        - error: Error message if failed
    """
    log.info("\n" + "=" * 80)
    log.info("JMETER REPORTER - Starting")
    log.info("=" * 80)
    
    try:
        # Validate JTL file
        jtl_path = Path(jtl_file)
        if not jtl_path.exists():
            raise FileNotFoundError(f"JTL file not found: {jtl_file}")
        
        log.info(f"Analyzing results: {jtl_file}")
        
        print(f"\n{'='*80}")
        print(f"📊 JMeter Reporter - Analyzing Results")
        print(f"{'='*80}")
        print(f"📄 Results File: {jtl_path.name}")
        print(f"{'='*80}\n")
        
        # Parse JTL file (try CSV first, then XML)
        samples = []
        try:
            samples = _parse_jtl_csv(jtl_path)
            log.info(f"Parsed {len(samples)} samples from CSV format")
        except Exception as csv_error:
            log.info(f"CSV parsing failed: {csv_error}, trying XML format")
            try:
                samples = _parse_jtl_xml(jtl_path)
                log.info(f"Parsed {len(samples)} samples from XML format")
            except Exception as xml_error:
                raise ValueError(f"Failed to parse JTL file. CSV error: {csv_error}, XML error: {xml_error}")
        
        if not samples:
            log.warning("No samples found in JTL file")
            return {
                "status": "failed",
                "error": "No test results found in JTL file - test may not have executed properly"
            }
        
        print(f"✅ Parsed {len(samples)} raw test samples")
        final_samples = _collapse_to_final_attempts(samples)
        print(f"✅ Using {len(final_samples)} final-attempt samples for analysis\n")
        
        # Calculate metrics
        print("📈 Calculating performance metrics...")
        metrics = _analyze_metrics(final_samples)
        filtered_jtl = _write_filtered_jtl_csv(jtl_path, final_samples)
        filtered_html_dir, filtered_html_index = _generate_filtered_html_report(filtered_jtl)

        vu: Optional[int] = None
        ramp: Optional[int] = None
        if jmx_file:
            jmx_path = Path(jmx_file)
            if jmx_path.is_file():
                vu, ramp = _load_config_from_jmx(jmx_path)
        if vu is None:
            threads_from_jtl = [
                s["grpThreads"] for s in final_samples
                if isinstance(s.get("grpThreads"), int) and s["grpThreads"] > 0
            ]
            if threads_from_jtl:
                vu = max(threads_from_jtl)
        if vu is not None:
            metrics["virtual_users"] = vu
        if ramp is not None:
            metrics["ramp_up_seconds"] = ramp
        
        # Identify bottlenecks
        print("🔍 Identifying performance bottlenecks...")
        bottlenecks = _identify_bottlenecks(metrics)
        
        # Generate insights
        print("💡 Generating performance insights...\n")
        insights = _generate_insights(metrics, bottlenecks)
        
        # Print summary
        print(f"{'='*80}")
        print(f"📊 PERFORMANCE TEST RESULTS")
        print(f"{'='*80}")
        print(f"Total Requests:     {metrics['total_requests']:,}")
        print(f"Success Rate:       {metrics['success_rate']}%")
        print(f"Avg Response Time:  {metrics['avg_response_time']}ms")
        print(f"Median Response:    {metrics['median_response_time']}ms")
        print(f"95th Percentile:    {metrics['p_95']}ms")
        print(f"99th Percentile:    {metrics['p_99']}ms")
        print(f"Throughput:         {metrics['throughput']} req/sec")
        if metrics.get("virtual_users") is not None:
            print(f"Virtual users:      {metrics['virtual_users']}")
        if metrics.get("ramp_up_seconds") is not None:
            print(f"Ramp-up:            {metrics['ramp_up_seconds']} sec")
        print(f"{'='*80}\n")
        
        if bottlenecks:
            print(f"🚨 PERFORMANCE ISSUES DETECTED ({len(bottlenecks)})")
            print(f"{'='*80}")
            for i, bottleneck in enumerate(bottlenecks[:5], 1):
                severity_icon = "🔴" if bottleneck['severity'] == 'critical' else "🟡"
                print(f"{i}. {severity_icon} {bottleneck['description']}")
                print(f"   → {bottleneck['recommendation']}\n")
        
        print(f"💡 KEY INSIGHTS")
        print(f"{'='*80}")
        for insight in insights:
            print(f"  {insight}")
        print(f"{'='*80}\n")
        
        # Save detailed report
        report_dir = Path(output_dir) / "jmeter_reports"
        report_dir.mkdir(parents=True, exist_ok=True)
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        report_file = report_dir / f"performance_analysis_{timestamp}.txt"
        
        with open(report_file, 'w', encoding='utf-8') as f:
            f.write("="*80 + "\n")
            f.write("JMETER PERFORMANCE TEST ANALYSIS\n")
            f.write("="*80 + "\n\n")
            f.write(f"Test File: {jtl_path.name}\n")
            f.write(f"Analysis Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
            
            f.write("="*80 + "\n")
            f.write("PERFORMANCE METRICS\n")
            f.write("="*80 + "\n")
            for key, value in metrics.items():
                if key != 'endpoint_stats':
                    f.write(f"{key}: {value}\n")
            
            f.write("\n" + "="*80 + "\n")
            f.write("PERFORMANCE BOTTLENECKS\n")
            f.write("="*80 + "\n")
            for bottleneck in bottlenecks:
                f.write(f"\n[{bottleneck['severity'].upper()}] {bottleneck['description']}\n")
                f.write(f"Recommendation: {bottleneck['recommendation']}\n")
            
            f.write("\n" + "="*80 + "\n")
            f.write("INSIGHTS\n")
            f.write("="*80 + "\n")
            for insight in insights:
                f.write(f"{insight}\n")
            
            f.write("\n" + "="*80 + "\n")
            f.write("ENDPOINT STATISTICS\n")
            f.write("="*80 + "\n")
            for label, stats in metrics.get('endpoint_stats', {}).items():
                f.write(f"\n{label}:\n")
                for key, value in stats.items():
                    f.write(f"  {key}: {value}\n")
        
        log.info(f"Report saved to: {report_file}")
        
        log.info("\n" + "=" * 80)
        log.info("JMETER REPORTER - Complete")
        log.info(f"  Analyzed: {metrics['total_requests']} requests")
        log.info(f"  Success Rate: {metrics['success_rate']}%")
        log.info(f"  Bottlenecks: {len(bottlenecks)}")
        log.info("=" * 80)

        patch_jmeter_dashboard_sample_to_threads_labels(jtl_file)
        if filtered_jtl:
            patch_jmeter_dashboard_sample_to_threads_labels(str(filtered_jtl))
        
        return {
            "status": "success",
            "metrics": metrics,
            "bottlenecks": bottlenecks,
            "insights": insights,
            "report_file": str(report_file),
            "samples_analyzed_raw": len(samples),
            "samples_analyzed_final": len(final_samples),
            "filtered_jtl_file": str(filtered_jtl),
            "html_report_dir": filtered_html_dir,
            "html_report_index": filtered_html_index,
        }
    
    except FileNotFoundError as e:
        log.error(f"File not found: {e}")
        return {
            "status": "failed",
            "error": str(e),
        }
    
    except Exception as e:
        log.error(f"Analysis failed: {e}", exc_info=True)
        return {
            "status": "failed",
            "error": str(e),
        }
