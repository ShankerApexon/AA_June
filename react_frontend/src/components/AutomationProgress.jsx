import React, { useEffect, useRef, useState } from 'react'
import { API_BASE_URL } from '../config'
import QafAutomationProgress from './QafAutomationProgress'
import logger from '../utils/logger'

const StatCard = ({ label, value, color }) => (
  <div className={`bg-${color}-50 border border-${color}-200 rounded-lg p-4`}>
    <div className={`text-3xl font-bold text-${color}-600`}>{value}</div>
    <div className="text-sm text-gray-600">{label}</div>
  </div>
)

const PLAYWRIGHT_PASS_STATUSES = new Set(['passed', 'expected'])
const PLAYWRIGHT_FAIL_STATUSES = new Set(['failed', 'error', 'unexpected', 'timedout', 'timeout', 'interrupted'])
const PLAYWRIGHT_SKIP_STATUSES = new Set(['skipped'])

const normalizeResultStatus = (status) => String(status || '').toLowerCase().replace(/[\s_-]/g, '').trim()
const normalizeResultName = (test) => String(test?.name || test?.test_name || '').toLowerCase().trim()

/** When /status returns disk_cache, report may be a Playwright stub while JMeter data lives under agent_details. */
function mergeJmeterReportFromAgentDetails(report, agentDetails) {
  const r = report && typeof report === 'object' ? { ...report } : {}
  const ad = agentDetails && typeof agentDetails === 'object' ? agentDetails : {}
  const execD = ad.test_executor || {}
  const repD = ad.test_reporter || {}
  const genD = ad.test_generator || {}
  if (r.jtl_file || r.performance_metrics) return r
  if (!execD.jtl_file && !repD.performance_metrics) return r
  return {
    ...r,
    jtl_file: execD.jtl_file,
    jtl_filename: execD.jtl_filename,
    html_report_dir: execD.html_report_dir,
    html_report_index: execD.html_report_index,
    performance_metrics: repD.performance_metrics || {},
    bottlenecks: repD.bottlenecks ?? r.bottlenecks,
    insights: repD.insights ?? r.insights,
    analysis_report: repD.analysis_report || r.analysis_report,
    test_count: genD.test_count ?? r.test_count,
  }
}

function enrichReportFromAgentDetails(report, agentDetails) {
  const r = report && typeof report === 'object' ? { ...report } : {}
  const ad = agentDetails && typeof agentDetails === 'object' ? agentDetails : {}
  const rep = ad.test_reporter || ad.reporter || {}
  const exec = ad.test_executor || ad.script_evaluator || {}
  const fm = rep.final_metrics
  const reportRows = Array.isArray(r.execution_results) ? r.execution_results.length : 0
  const reportTotal = typeof r.total_tests === 'number' && !Number.isNaN(r.total_tests) ? r.total_tests : 0
  const looksWeak = reportRows === 0 && reportTotal === 0
  if (fm && typeof fm === 'object') {
    const fmRows = Array.isArray(fm.execution_results) ? fm.execution_results.length : 0
    const fmTotal = typeof fm.total_tests === 'number' && !Number.isNaN(fm.total_tests) ? fm.total_tests : 0
    if (looksWeak || fmRows > reportRows || fmTotal > reportTotal) {
      for (const k of ['total_tests', 'passed', 'failed', 'healed', 'initial_failures']) {
        if (typeof fm[k] === 'number' && !Number.isNaN(fm[k])) r[k] = fm[k]
      }
      if (Array.isArray(fm.execution_results) && fm.execution_results.length) r.execution_results = fm.execution_results
      if (Array.isArray(fm.healed_tests)) r.healed_tests = fm.healed_tests
    }
  }
  if (!Array.isArray(r.execution_results) || r.execution_results.length === 0) {
    if (Array.isArray(rep.execution_results) && rep.execution_results.length) r.execution_results = rep.execution_results
    else if (Array.isArray(exec.execution_results) && exec.execution_results.length) r.execution_results = exec.execution_results
  }
  if (!Array.isArray(r.healed_tests)) r.healed_tests = []
  if (r.healed_tests.length === 0 && Array.isArray(rep.healed_tests) && rep.healed_tests.length) r.healed_tests = rep.healed_tests
  const summary = exec.summary || {}
  const weakNums =
    typeof r.total_tests !== 'number' ||
    Number.isNaN(r.total_tests) ||
    r.total_tests === 0 ||
    typeof r.passed !== 'number' ||
    Number.isNaN(r.passed)
  if (weakNums) {
    const t = exec.total_tests ?? summary.total
    const p = exec.passed ?? summary.passed
    const f = exec.failed ?? summary.failed
    if (typeof t === 'number' && !Number.isNaN(t) && t > 0) r.total_tests = t
    if (typeof p === 'number' && !Number.isNaN(p)) r.passed = p
    if (typeof f === 'number' && !Number.isNaN(f)) r.failed = f
  }
  if (typeof r.healed !== 'number' || Number.isNaN(r.healed)) {
    r.healed = Array.isArray(r.healed_tests) ? r.healed_tests.length : 0
  }
  return r
}

// ===== Agent Configuration Factory =====
const getAgentConfigByFramework = (framework = 'playwright') => {
  // Determine if this is an API-based workflow
  const isApiWorkflow = ['swagger', 'swagger_api', 'swagger_playwright', 'cypress_api'].includes(framework)

  if (framework === 'qaf') {
    return {
      ui_reader: {
        name: 'UI Reader',
        description: 'Parses document and extracts test case information',
        icon: '</>',
        color: 'bg-blue-100',
      },
      test_generator: {
        name: 'Generator',
        description: 'Generates QAF feature files and step definitions',
        icon: '</>',
        color: 'bg-green-100',
      },
      test_executor: {
        name: 'Script Evaluator',
        description: 'Runs Maven/Selenium tests and collects results',
        icon: '</>',
        color: 'bg-orange-100',
      },
      test_healer: {
        name: 'Healer',
        description: 'Fixes failing locators and retries execution',
        icon: '</>',
        color: 'bg-yellow-100',
      },
      test_reporter: {
        name: 'Reporter',
        description: 'Generates test report and packages artifacts',
        icon: '</>',
        color: 'bg-indigo-100',
      },
    }
  }

  // HAR-based JMeter workflow (HAR file → JMeter)
  if (framework === 'jmeter_har') {
    return {
      test_generator: {
        name: 'HAR to JMX Generator',
        description: 'Parsing HAR file and generating JMeter test scripts',
        icon: '</>',
        color: 'bg-green-100',
      },
      test_executor: {
        name: 'Test Executor',
        description: 'Running JMeter tests and collecting performance metrics',
        icon: '</>',
        color: 'bg-orange-100',
      },
      test_reporter: {
        name: 'Performance Reporter',
        description: 'Analyzing results and generating performance insights',
        icon: '</>',
        color: 'bg-indigo-100',
      },
    }
  }

  // Manual Perf workflow (DOCX steps -> HAR -> JMeter)
  if (framework === 'jmeter_manual') {
    return {
      test_planner: {
        name: 'HAR Creator',
        description: 'Converts scenario steps from DOCX into HAR',
        icon: '</>',
        color: 'bg-blue-100',
      },
      test_generator: {
        name: 'HAR to JMX Generator',
        description: 'Parsing HAR file and generating JMeter test scripts',
        icon: '</>',
        color: 'bg-green-100',
      },
      test_executor: {
        name: 'Test Executor',
        description: 'Running JMeter tests and collecting performance metrics',
        icon: '</>',
        color: 'bg-orange-100',
      },
      test_reporter: {
        name: 'Performance Reporter',
        description: 'Analyzing results and generating performance insights',
        icon: '</>',
        color: 'bg-indigo-100',
      },
    }
  }

  // Swagger-based JMeter workflow (Swagger → JMeter)
  if (framework === 'jmeter') {
    return {
      test_planner: {
        name: 'Swagger Parser & Planner',
        description: 'Parsing Swagger spec and planning performance test scenarios',
        icon: '</>',
        color: 'bg-blue-100',
      },
      test_generator: {
        name: 'JMeter Generator',
        description: 'Generating JMeter test scripts with LLM-enhanced assertions',
        icon: '</>',
        color: 'bg-green-100',
      },
      test_executor: {
        name: 'Test Executor',
        description: 'Running JMeter tests and collecting performance metrics',
        icon: '</>',
        color: 'bg-orange-100',
      },
      test_reporter: {
        name: 'Performance Reporter',
        description: 'Analyzing results and generating performance insights',
        icon: '</>',
        color: 'bg-indigo-100',
      },
    }
  }

  if (isApiWorkflow) {
    // API workflow agents (Playwright/Swagger)
    return {
      test_planner: {
        name: 'Planner',
        description: 'Parsing and planning API test cases',
        icon: '</>',
        color: 'bg-blue-100',
      },
      test_generator: {
        name: 'Generator',
        description: 'Generates API test scripts',
        icon: '</>',
        color: 'bg-green-100',
      },
      test_executor: {
        name: 'Executor',
        description: 'Executes and evaluates test scripts',
        icon: '</>',
        color: 'bg-orange-100',
      },
      test_healer: {
        name: 'Healer',
        description: 'Attempts automated fixes for failing tests',
        icon: '</>',
        color: 'bg-yellow-100',
      },
      test_reporter: {
        name: 'Reporter',
        description: 'Generates comprehensive test reports',
        icon: '</>',
        color: 'bg-indigo-100',
      },
    }
  }

  // UI automation workflow agents
  return {
    ui_reader: {
      name: 'UI Reader',
      description: 'Scans application URL and extracts UI locators',
      icon: '</>',
      color: 'bg-blue-100',
    },
    generator: {
      name: 'Generator',
      description: 'Generates test scripts',
      icon: '</>',
      color: 'bg-green-100',
    },
    script_evaluator: {
      name: 'Script Evaluator',
      description: 'Evaluates and validates generated scripts',
      icon: '</>',
      color: 'bg-orange-100',
    },
    healer: {
      name: 'Healer',
      description: 'Attempts automated fixes for failing tests',
      icon: '</>',
      color: 'bg-yellow-100',
    },
    reporter: {
      name: 'Reporter',
      description: 'Generates comprehensive test reports',
      icon: '</>',
      color: 'bg-indigo-100',
    },
  }
}

// ===== Agent Name Mapping =====
const mapBackendAgentName = (backendAgentName, isApiWorkflow = false) => {
  if (isApiWorkflow) {
    // API workflow mapping - backend uses test_planner, test_generator, etc.
    return backendAgentName
  }

  // UI workflow mapping - backend uses ui_reader, generator, etc.
  return backendAgentName
}

function AutomationProgressRouter({ sessionId, email, onComplete, framework = 'playwright' }) {
  const fw = String(framework || 'playwright').toLowerCase()
  if (fw === 'qaf') {
    return (
      <QafAutomationProgress
        sessionId={sessionId}
        email={email}
        onComplete={onComplete}
      />
    )
  }
  return (
    <DefaultAutomationProgress
      sessionId={sessionId}
      email={email}
      onComplete={onComplete}
      framework={fw}
    />
  )
}

const DefaultAutomationProgress = ({ sessionId, email, onComplete, framework = 'playwright' }) => {
  const [progress, setProgress] = useState(0)
  const [status, setStatus] = useState('initialized')
  const normalizedFramework = String(framework || 'playwright').toLowerCase()
  const isApiWorkflow = ['api', 'swagger', 'swagger_api', 'swagger_playwright', 'cypress_api'].includes(normalizedFramework)
  const isJmeterWorkflow = normalizedFramework === 'jmeter' || normalizedFramework === 'jmeter_har' || normalizedFramework === 'jmeter_manual'
  const isQafWorkflow = normalizedFramework === 'qaf'
  const agentConfig = getAgentConfigByFramework(normalizedFramework)
  const agentKeys = Object.keys(agentConfig)

  const [agents, setAgents] = useState(() => {
    const initialAgents = {}
    agentKeys.forEach(key => {
      initialAgents[key] = { status: 'idle', details: '' }
    })
    return initialAgents
  })
  const [reportData, setReportData] = useState({})  // Store report data separately
  const [downloadBusy, setDownloadBusy] = useState(false)
  const pollTimeoutRef = useRef(null)
  const isCompletedRef = useRef(false)
  const pollCountRef = useRef(0)
  const maxPollsRef = useRef(900)
  const startTimeRef = useRef(null)
  const maxPollingDuration = 1800000
  const onCompleteRef = useRef(onComplete)

  useEffect(() => {
    onCompleteRef.current = onComplete
  }, [onComplete])

  const getAgentDetails = (agentKey, agentDetails, ctx = {}) => {
    if (!agentDetails) return ''
    const { finalReport, reporterCompleted, workflowStatus, isJmeterWorkflow: ctxJmeter } = ctx
    const jmeterCtx = ctxJmeter === true

    switch (agentKey) {
      case 'ui_reader':
        if (agentDetails.file_name) {
          return `Document parsed: ${agentDetails.file_name}`
        }
        const locatorCount = agentDetails.locator_map ? Object.keys(agentDetails.locator_map).length : 0
        return locatorCount > 0 ? `Extracted ${locatorCount} locators` : 'Document parsing complete'
      
      case 'test_planner':
        // JMeter workflow: show endpoint count or test count
        const testCount = agentDetails.total_tests || agentDetails.execution_order_sample?.length || 0
        const jmxFile = agentDetails.jmx_file || agentDetails.jmx_filename
        if (jmxFile) {
          return `Parsed Swagger spec - ${testCount} endpoints planned`
        }
        return testCount > 0 ? `Planned ${testCount} test cases` : 'Test planning complete'
      
      case 'generator':
      case 'test_generator':
        // JMeter workflow: show JMX generation details
        const jmxCount = agentDetails.test_count || 0
        if (jmxCount > 0) {
          return `Generated ${jmxCount} Test Scripts`
        }
        // QAF: show project generation info
        if (agentDetails.project_root || agentDetails.feature_file_path) {
          const featurePath = agentDetails.feature_file_path || ''
          const featureName = featurePath ? featurePath.split(/[\/\\]/).pop() : ''
          return featureName ? `Feature file generated: ${featureName}` : 'QAF project generated successfully'
        }
        const generatedCount = agentDetails.test_file ? 1 : 0
        return generatedCount > 0 ? `Generated ${agentDetails.test_count || 1} test scripts` : 'Code generation complete'
      
      case 'script_evaluator':
      case 'test_executor': {
        const useFinal =
          agentKey === 'test_executor' &&
          !jmeterCtx &&
          finalReport &&
          (reporterCompleted || workflowStatus === 'completed')
        if (useFinal) {
          const t = finalReport.total_tests
          const p = finalReport.passed
          const f = finalReport.failed
          const h = finalReport.healed
          const hasT = typeof t === 'number' && !Number.isNaN(t)
          const hasP = typeof p === 'number' && !Number.isNaN(p)
          const hasF = typeof f === 'number' && !Number.isNaN(f)
          const hasH = typeof h === 'number' && !Number.isNaN(h)
          if (hasT && hasP && hasF) {
            return `Executed: ${p} passed, ${f} failed out of ${t}`
          }
        }
        // QAF stores results under summary
        const summary = agentDetails.summary || {}
        const totalTests = agentDetails.total_tests || summary.total || 0
        const passedTests = agentDetails.passed || summary.passed || 0
        const failedTests = agentDetails.failed || summary.failed || 0
        if (totalTests > 0) {
          return `Executed: ${passedTests} passed, ${failedTests} failed out of ${totalTests}`
        }
        // Fallback: derive from execution_results in agentDetails
        const execResults = agentDetails.execution_results || []
        if (execResults.length > 0) {
          const ep = execResults.filter(r => r.status === 'passed').length
          const ef = execResults.filter(r => r.status !== 'passed').length
          return `Executed: ${ep} passed, ${ef} failed out of ${execResults.length}`
        }
        const errors = agentDetails.errors || []
        if (errors.length > 0) {
          return `Found ${errors.length} issues during execution`
        }
        return 'Test execution complete'
      }
      
      case 'healer':
      case 'test_healer': {
        if (agentDetails.skipped) return 'No failures - skipped healing'
        const healerHealedList = Array.isArray(agentDetails.healed_tests) ? agentDetails.healed_tests : []
        const healerPermList = Array.isArray(agentDetails.permanent_failures) ? agentDetails.permanent_failures : []
        const fr = finalReport
        const repDone = reporterCompleted || workflowStatus === 'completed'
        let healedCount
        let permFailCount
        if (!jmeterCtx && repDone && fr) {
          healedCount =
            typeof fr.healed === 'number' && !Number.isNaN(fr.healed)
              ? fr.healed
              : (typeof agentDetails.healed_count === 'number'
                  ? agentDetails.healed_count
                  : healerHealedList.length)
          permFailCount =
            typeof fr.failed === 'number' && !Number.isNaN(fr.failed)
              ? fr.failed
              : (typeof agentDetails.permanent_fail_count === 'number'
                  ? agentDetails.permanent_fail_count
                  : healerPermList.length)
        } else {
          healedCount = healerHealedList.length
            ? healerHealedList.length
            : (typeof agentDetails.healed_count === 'number'
                ? agentDetails.healed_count
                : (agentDetails.healed || 0))
          permFailCount = healerPermList.length
            ? healerPermList.length
            : (typeof agentDetails.permanent_fail_count === 'number'
                ? agentDetails.permanent_fail_count
                : (typeof agentDetails.permanent_failures === 'number' ? agentDetails.permanent_failures : 0))
        }
        if (healedCount > 0 || permFailCount > 0) {
          return `Healing complete: ${healedCount} fixed, ${permFailCount} permanent`
        }
        return 'Healing process complete'
      }
      
      case 'reporter':
      case 'test_reporter': {
        // QAF stores final metrics under final_metrics
        const finalMetrics = agentDetails.final_metrics || agentDetails.report || agentDetails.metrics || {}
        const reportTotal = finalMetrics.total_tests || 0
        const reportPassed = finalMetrics.passed || 0
        const reportHealed = finalMetrics.healed || 0
        if (reportTotal > 0) {
          return `Report ready: ${reportPassed}/${reportTotal} tests passed (${reportHealed} healed)`
        }
        // Fallback: check execution_results directly on agentDetails
        const repExecResults = agentDetails.execution_results || []
        if (repExecResults.length > 0) {
          const rp = repExecResults.filter(r => r.status === 'passed').length
          return `Report ready: ${rp}/${repExecResults.length} tests passed`
        }
        return 'Test reports generated'
      }
      
      default:
        return 'Successfully completed'
    }
  }

  const getRunningDetails = (agentKey) => {
    switch (agentKey) {
      case 'ui_reader':
        return normalizedFramework === 'qaf' ? 'Parsing document and extracting test cases...' : 'Scanning application UI...'
      case 'test_planner':
        return 'Parsing and planning API tests...'
      case 'generator':
      case 'test_generator':
        return normalizedFramework === 'qaf'
          ? 'Generating QAF feature files and step definitions...'
          : 'Generating test scripts...'
      case 'script_evaluator':
      case 'test_executor':
        return normalizedFramework === 'qaf'
          ? 'Running Maven/Selenium tests...'
          : 'Executing scripts...'
      case 'healer':
      case 'test_healer':
        return 'Healing failing tests...'
      case 'reporter':
      case 'test_reporter':
        return 'Generating test reports...'
      default:
        return 'Processing...'
    }
  }

  const openAllureReport = () => {
    const allureUrl = `${API_BASE_URL}/api/workflow/allure-report/`
    window.open(allureUrl, '_blank')
  }

  const downloadWorkflowResults = async () => {
    const token = localStorage.getItem('assurealpha_token')
    if (!token) {
      alert('Please sign in again to download results.')
      return
    }
    setDownloadBusy(true)
    try {
      const response = await fetch(
        `${API_BASE_URL}/api/workflow/download/${sessionId}?email=${encodeURIComponent(email)}`,
        {
          headers: { Authorization: `Bearer ${token}` },
          credentials: 'include',
        }
      )
      if (!response.ok) {
        const errorData = await response.json().catch(() => ({ detail: 'Download failed' }))
        throw new Error(
          typeof errorData.detail === 'string'
            ? errorData.detail
            : errorData.detail?.[0]?.msg || `HTTP ${response.status}`
        )
      }

      let downloadFilename = 'workflow_results.zip'
      const contentDisposition = response.headers.get('Content-Disposition')
      if (contentDisposition) {
        const filenameMatch = contentDisposition.match(/filename[^;=\n]*=((['"]).*?\2|[^;\n]*)/)
        if (filenameMatch && filenameMatch[1]) {
          downloadFilename = filenameMatch[1].replace(/['"]/g, '')
        }
      }

      const blob = await response.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = downloadFilename.endsWith('.zip')
        ? downloadFilename
        : `${downloadFilename.replace(/\.zip$/i, '')}.zip`
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      URL.revokeObjectURL(url)
    } catch (err) {
      logger.error('Download results failed', { error: String(err) }, { component: 'AutomationProgress.jsx', action: 'downloadResults' })
      alert(err?.message || 'Download failed')
    } finally {
      setDownloadBusy(false)
    }
  }

  useEffect(() => {
    if (!sessionId || !email) {
      logger.warn('AutomationProgress: Missing sessionId or email, stopping', { sessionId, email }, { component: 'AutomationProgress.jsx', action: 'pollEffect' })
      isCompletedRef.current = true
      pollCountRef.current = maxPollsRef.current + 1
      if (pollTimeoutRef.current) {
        clearTimeout(pollTimeoutRef.current)
        pollTimeoutRef.current = null
      }
      return
    }

    const checkSessionId = () => {
      if (!sessionId) {
        logger.warn('AutomationProgress: SessionId became null, stopping polling', null, { component: 'AutomationProgress.jsx', action: 'checkSessionId' })
        isCompletedRef.current = true
        pollCountRef.current = maxPollsRef.current + 1
        if (pollTimeoutRef.current) {
          clearTimeout(pollTimeoutRef.current)
          pollTimeoutRef.current = null
        }
        return true
      }
      return false
    }

    isCompletedRef.current = false
    pollCountRef.current = 0
    startTimeRef.current = Date.now()
    if (pollTimeoutRef.current) {
      clearTimeout(pollTimeoutRef.current)
      pollTimeoutRef.current = null
    }

    logger.info('AutomationProgress: Starting polling', { sessionId, email }, { component: 'AutomationProgress.jsx', action: 'pollEffect' })

    let isMounted = true

    const processData = (data) => {
      if (!isMounted || isCompletedRef.current) return

      const adPoll = data.agent_details || {}
      const agentPerfMetrics = adPoll.test_reporter?.performance_metrics
      const hasAgentPerfMetrics = !!(agentPerfMetrics && Object.keys(agentPerfMetrics).length > 0)
      const hasJmeterInAgents = !!(adPoll.test_executor?.jtl_file || hasAgentPerfMetrics)
      const hasQafResults = !!(data.report?.execution_results?.length > 0 || data.report?.total_tests > 0)
      const repPoll = adPoll.test_reporter || adPoll.reporter || {}
      const execPoll = adPoll.test_executor || adPoll.script_evaluator || {}
      const hasAgentReportHints = !!(
        repPoll.final_metrics ||
        (repPoll.execution_results?.length > 0) ||
        (execPoll.execution_results?.length > 0) ||
        execPoll.summary ||
        typeof execPoll.total_tests === 'number'
      )
      if (data.report || hasJmeterInAgents || hasQafResults || hasAgentReportHints) {
        const mergedReport = (data.status === 'completed' || hasAgentPerfMetrics)
          ? mergeJmeterReportFromAgentDetails(data.report || {}, data.agent_details)
          : (data.report || {})
        setReportData(enrichReportFromAgentDetails(mergedReport, data.agent_details))
      }

      const currentStatus = data.status || 'initialized'
      const hasAgentsData = data.agents && Object.keys(data.agents).length > 0
      const statusLooksLikeAgentRunning =
        currentStatus === 'running' ||
        (typeof currentStatus === 'string' && currentStatus.endsWith('_running'))

      if (currentStatus === 'not_found' || (!hasAgentsData && !statusLooksLikeAgentRunning)) {
        setStatus('initialized')
        setProgress(0)
        const initialAgents = {}
        agentKeys.forEach(key => {
          initialAgents[key] = { status: 'idle', details: 'Waiting for workflow to start...' }
        })
        setAgents(initialAgents)
        return
      }

      if (statusLooksLikeAgentRunning && !hasAgentsData) {
        const initialAgents = {}
        agentKeys.forEach((key, index) => {
          if (index === 0) {
            initialAgents[key] = { status: 'running', details: getRunningDetails(key) }
          } else {
            initialAgents[key] = { status: 'idle', details: 'Waiting for execution...' }
          }
        })
        setAgents(initialAgents)
        const incrementalProgress = Math.min(5 + (pollCountRef.current % 10), 15)
        setProgress(incrementalProgress)
        return
      }

      if (currentStatus === 'not_found') {
        isCompletedRef.current = true
        pollCountRef.current = maxPollsRef.current + 1
        if (pollTimeoutRef.current) { clearTimeout(pollTimeoutRef.current); pollTimeoutRef.current = null }
        const cb = onCompleteRef.current
        if (cb) cb()
        return
      }

      setStatus(currentStatus)

      const reporterCompleted =
        data.agents?.reporter?.completed || data.agents?.test_reporter?.completed || false
      const detailsCtx = {
        finalReport: data.report,
        reporterCompleted,
        workflowStatus: currentStatus,
        isJmeterWorkflow,
      }

      const totalAgents = Object.keys(agentConfig).length
      const agentKeysLocal = Object.keys(agentConfig)
      let runningAgent = data.current_agent || null

      if (!runningAgent) {
        if (currentStatus.endsWith('_running')) {
          runningAgent = currentStatus.replace('_running', '')
        } else if (currentStatus === 'initialized') {
          runningAgent = agentKeysLocal[0] || 'ui_reader'
        }
      }

      let completedCount = 0
      const updatedAgents = {}

      agentKeysLocal.forEach((agentKey) => {
        const agentData = data.agents?.[agentKey]
        const agentDetails = data.agent_details?.[agentKey]
        const isCompleted = agentData?.completed || agentData?.status === 'completed'
        const isFailed = agentData?.failed || agentData?.status === 'failed'
        const isRunning =
          !isCompleted &&
          !isFailed &&
          (agentData?.running === true ||
            agentData?.status === 'running' ||
            (runningAgent === agentKey && currentStatus.endsWith('_running')))

        if (isFailed) {
          updatedAgents[agentKey] = {
            status: 'failed',
            details: agentData?.error || agentDetails?.error || 'Execution failed',
            summary: { error: agentData?.error || agentDetails?.error }
          }
        } else if (isCompleted) {
          updatedAgents[agentKey] = {
            status: 'completed',
            details: getAgentDetails(agentKey, agentDetails, detailsCtx),
            summary: agentDetails
          }
          completedCount++
        } else if (isRunning) {
          updatedAgents[agentKey] = {
            status: 'running',
            details: getRunningDetails(agentKey),
          }
        } else {
          updatedAgents[agentKey] = {
            status: 'idle',
            details: 'Waiting for execution...',
          }
        }
      })

      setAgents(updatedAgents)

      let progressValue = 0
      if (currentStatus === 'completed') {
        progressValue = 100
      } else if (runningAgent) {
        const runningIndex = agentKeysLocal.indexOf(runningAgent)
        const completedProgress = (completedCount / totalAgents) * 100
        const runningAgentProgress = ((runningIndex + 0.5) / totalAgents) * 100
        progressValue = Math.min(Math.round(Math.max(completedProgress, runningAgentProgress)), 95)
      } else if (completedCount > 0) {
        progressValue = Math.round((completedCount / totalAgents) * 100)
      } else if (statusLooksLikeAgentRunning) {
        progressValue = Math.min(5 + (pollCountRef.current % 10), 15)
      } else if (currentStatus === 'initialized' || currentStatus.startsWith('ui_reader') || currentStatus.startsWith('generator') || currentStatus.startsWith('script_evaluator') || currentStatus.startsWith('reporter') || currentStatus.startsWith('test_planner') || currentStatus.startsWith('test_generator') || currentStatus.startsWith('test_executor') || currentStatus.startsWith('test_healer') || currentStatus.startsWith('test_reporter')) {
        progressValue = 5
      }
      setProgress(progressValue)

      const allAgentsCompleted = completedCount >= totalAgents && !runningAgent
      const ad = data.agent_details || {}
      const reportPerf = data.report?.performance_metrics
      const adPerf = ad.test_reporter?.performance_metrics
      const hasReportPerf = !!(reportPerf && Object.keys(reportPerf).length > 0)
      const hasAdPerf = !!(adPerf && Object.keys(adPerf).length > 0)
      const hasAnyPerf = hasReportPerf || hasAdPerf
      const hasAnyJtl = !!(data.report?.jtl_file || ad.test_executor?.jtl_file)
      const jmeterReadyToStop = !isJmeterWorkflow || hasAnyPerf || (data.status === 'completed' && hasAnyJtl)

      const hasAgentFailure = Object.values(data.agents || {}).some((agent) => {
        if (!agent || typeof agent !== 'object') return false
        if (agent.status === 'failed') return true
        const out = agent.output
        return typeof out === 'object' && out && out.status === 'failed'
      })

      const qafReadyToStop = !isQafWorkflow || data.status === 'completed' || data.status === 'failed'
      const workflowFailed = data.status === 'failed' || hasAgentFailure
      const shouldStop = (data.status === 'completed' && jmeterReadyToStop && qafReadyToStop) ||
        workflowFailed ||
        data.status === 'not_found' ||
        (reporterCompleted && jmeterReadyToStop && qafReadyToStop && !workflowFailed) ||
        (allAgentsCompleted && jmeterReadyToStop && qafReadyToStop && !workflowFailed) ||
        ((completedCount >= totalAgents && !runningAgent && pollCountRef.current > 3) && jmeterReadyToStop && qafReadyToStop && !workflowFailed)

      if (shouldStop) {
        isCompletedRef.current = true
        pollCountRef.current = maxPollsRef.current + 1
        if (pollTimeoutRef.current) { clearTimeout(pollTimeoutRef.current); pollTimeoutRef.current = null }
        const terminalStatus = workflowFailed ? 'failed' : 'completed'
        setStatus(terminalStatus)
        setProgress(100)
        if (terminalStatus === 'completed') {
          const cb = onCompleteRef.current
          if (cb) cb()
        }
        return
      }

      if (currentStatus === 'initialized' && pollCountRef.current > 10 && completedCount === 0) {
        setProgress(Math.min(10 + (pollCountRef.current % 10), 20))
      }
    }

    const pollStatus = async () => {
      if (checkSessionId()) return
      if (!isMounted || isCompletedRef.current) return

      pollCountRef.current += 1
      const elapsedTime = Date.now() - (startTimeRef.current || Date.now())

      if (pollCountRef.current > maxPollsRef.current) {
        isCompletedRef.current = true
        if (pollTimeoutRef.current) { clearTimeout(pollTimeoutRef.current); pollTimeoutRef.current = null }
        const cb = onCompleteRef.current
        if (cb) cb()
        return
      }

      if (elapsedTime > maxPollingDuration) {
        isCompletedRef.current = true
        if (pollTimeoutRef.current) { clearTimeout(pollTimeoutRef.current); pollTimeoutRef.current = null }
        const cb = onCompleteRef.current
        if (cb) cb()
        return
      }

      try {
        const response = await fetch(
          `${API_BASE_URL}/api/workflow/status/${sessionId}?email=${encodeURIComponent(email)}`,
          {
            headers: {
              Authorization: `Bearer ${localStorage.getItem('assurealpha_token')}`,
            },
            credentials: 'include',
          }
        )

        if (!response.ok) {
          let errorData = {}
          try { errorData = await response.json() } catch (e) {}

          if (errorData.detail && typeof errorData.detail === 'string' && errorData.detail.includes("Workflow still in progress")) {
            const initialAgents = {}
            agentKeys.forEach((key, index) => {
              initialAgents[key] = index === 0
                ? { status: 'running', details: getRunningDetails(key) }
                : { status: 'idle', details: 'Waiting for execution...' }
            })
            setAgents(initialAgents)
            setStatus('running')
            setProgress(Math.min(5 + (pollCountRef.current % 10), 15))
          } else if (response.status === 404 && errorData.detail && typeof errorData.detail === 'string' && errorData.detail.includes("Workflow session not found")) {
            const initialAgents = {}
            agentKeys.forEach((key, index) => {
              initialAgents[key] = index === 0
                ? { status: 'running', details: getRunningDetails(key) }
                : { status: 'idle', details: 'Waiting for execution...' }
            })
            setAgents(initialAgents)
            setStatus('running')
            setProgress(Math.min(5 + (pollCountRef.current % 10), 15))
          } else if (response.status === 404 && pollCountRef.current > 10) {
            isCompletedRef.current = true
            if (pollTimeoutRef.current) { clearTimeout(pollTimeoutRef.current); pollTimeoutRef.current = null }
            const cb = onCompleteRef.current
            if (cb) cb()
            return
          } else if (response.status >= 500) {
            isCompletedRef.current = true
            if (pollTimeoutRef.current) { clearTimeout(pollTimeoutRef.current); pollTimeoutRef.current = null }
            const cb = onCompleteRef.current
            if (cb) cb()
            return
          }

          if (isMounted && !isCompletedRef.current) {
            pollTimeoutRef.current = setTimeout(pollStatus, 2000)
          }
          return
        }

        const data = await response.json()
        processData(data)
      } catch (error) {
        logger.error('Error polling status', { error: String(error) }, { component: 'AutomationProgress.jsx', action: 'pollStatus' })
        if (checkSessionId()) return
      }

      if (isMounted && !isCompletedRef.current && sessionId) {
        pollTimeoutRef.current = setTimeout(pollStatus, 2000)
      }
    }

    let liveWs = null
    let wsReconnectTimeout = null

    const connectWs = () => {
      if (!isMounted || isCompletedRef.current) return
      try {
        const baseUrl = API_BASE_URL || `${window.location.protocol}//${window.location.host}`
        const wsUrl = `${baseUrl.replace(/^http/, 'ws')}/api/workflow/ws/${sessionId}?email=${encodeURIComponent(email)}`
        liveWs = new WebSocket(wsUrl)
        liveWs.onmessage = (event) => {
          try {
            const msg = JSON.parse(event.data)
            if (msg.type === 'pong') return
            processData(msg)
          } catch (e) {}
        }
        liveWs.onerror = () => {
          liveWs = null
        }
        liveWs.onclose = () => {
          liveWs = null
          if (isMounted && !isCompletedRef.current) {
            if (!pollTimeoutRef.current) {
              pollTimeoutRef.current = setTimeout(pollStatus, 2000)
            }
            wsReconnectTimeout = setTimeout(connectWs, 3000)
          }
        }
      } catch (e) {
        if (isMounted && !isCompletedRef.current && !pollTimeoutRef.current) {
          pollTimeoutRef.current = setTimeout(pollStatus, 2000)
        }
      }
    }

    connectWs()
    pollStatus()

    return () => {
      isMounted = false
      isCompletedRef.current = true
      pollCountRef.current = maxPollsRef.current + 1
      if (pollTimeoutRef.current) {
        clearTimeout(pollTimeoutRef.current)
        pollTimeoutRef.current = null
      }
      if (wsReconnectTimeout) {
        clearTimeout(wsReconnectTimeout)
        wsReconnectTimeout = null
      }
      if (liveWs) {
        liveWs.close()
        liveWs = null
      }
    }
  }, [sessionId, email])

  if (!sessionId || !email) {
    return null
  }

  const getSubtitle = () => {
    if (status === 'initialized' && progress === 0) {
      return 'Waiting to start workflow...'
    }
    if (status === 'completed') {
      return 'Workflow completed successfully!'
    }
    return 'Executing test cases...'
  }

  return (
    <div className="bg-white rounded-lg shadow-md p-6 mb-6 w-full">
      <h3 className="text-2xl font-bold text-gray-800 mb-2">Automation Progress</h3>
      <p className="text-gray-600 mb-4">{getSubtitle()}</p>

      <div className="mb-6">
        <div className="w-full bg-gray-200 rounded-full h-4 mb-2">
          <div
            className="bg-blue-600 h-4 rounded-full transition-all duration-500"
            style={{ width: `${progress}%` }}
          ></div>
        </div>
        <div className="text-sm text-gray-600 text-right">{progress}%</div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-6 p-2">
        {Object.entries(agentConfig).map(([agentKey, config]) => {
          let agentStatus = agents[agentKey]?.status || 'idle'
          const agentDetails = agents[agentKey]?.details || ''
          const isRunning = agentStatus === 'running'
          const isFailed = agentStatus === 'failed'
          const isCompleted = agentStatus === 'completed'
          const showFullAgentName = isJmeterWorkflow

          return (
            <div
              key={agentKey}
              className={`flex flex-col h-[160px] overflow-hidden rounded-lg p-3 pt-4 border-2 transition-all duration-300 ${isRunning
                ? 'border-blue-500 bg-blue-50 shadow-lg ring-2 ring-blue-300 ring-opacity-50 animate-pulse'
                : isCompleted
                  ? `${config.color} border-green-500`
                  : isFailed
                    ? `${config.color} border-red-500 bg-red-50`
                    : `${config.color} border-gray-300`
                }`}
            >
              <div className="flex items-center justify-between mb-2 gap-2">
                <div className="flex items-center gap-2 min-w-0">
                  {config.icon ? <span className="text-2xl flex-shrink-0">{config.icon}</span> : null}
                  <div className="min-w-0">
                    <div className={`font-semibold text-gray-800 ${showFullAgentName ? 'text-sm leading-tight break-words' : 'truncate'}`}>{config.name}</div>
                    <div className="text-xs text-gray-600 leading-tight line-clamp-2">{config.description}</div>
                  </div>
                </div>
                <div className="flex-shrink-0 flex items-center gap-1">
                  {isRunning && (
                    <div className="flex items-center gap-1">
                      <svg className="w-5 h-5 text-blue-500 animate-spin" fill="none" viewBox="0 0 24 24">
                        <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"></circle>
                        <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
                      </svg>
                      <span className="text-xs font-medium text-blue-600">running</span>
                    </div>
                  )}
                  {isCompleted && (
                    <span className="inline-flex items-center px-3 py-1 rounded-full text-xs font-semibold bg-green-100 text-green-800">
                      Completed
                    </span>
                  )}
                  {isFailed && (
                    <svg className="w-6 h-6 text-red-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                    </svg>
                  )}
                  {agentStatus === 'idle' && (
                    <svg className="w-6 h-6 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" />
                    </svg>
                  )}
                </div>
              </div>
              <p className={`text-sm leading-tight ${isFailed ? 'text-red-600' : 'text-gray-700'}`}>
                {agentDetails || (isRunning ? getRunningDetails(agentKey) : agentStatus !== 'completed' && agentStatus !== 'failed' ? (isQafWorkflow && agentKey === 'test_healer' ? 'Waiting for failures to heal...' : 'Waiting for execution...') : '')}
              </p>
            </div>
          )
        })}
      </div>

      {/* Report Card Section */}
      {(status === 'completed' || status === 'failed') && (
        <div className="mt-8 p-6 bg-gradient-to-br from-blue-50 to-indigo-50 rounded-lg border-2 border-blue-200 w-full">
          <h3 className="text-2xl font-bold text-gray-800 mb-6">Test Execution Report</h3>
          
          {(() => {
            const report = reportData
            
            // Detect JMeter workflow (has jtl_file or performance_metrics)
            const isJMeterWorkflow = !!(report.jtl_file || report.performance_metrics)
            // Do not offer ZIP download while any agent is still running (same as pre–fetch-button behavior)
            const anyAgentRunning = agentKeys.some((key) => agents[key]?.status === 'running')
            const showJmeterDownload = isJMeterWorkflow && !anyAgentRunning
            
            if (isJMeterWorkflow) {
              // JMeter workflow - show performance metrics
              const perfMetrics = report.performance_metrics || {}
              const hasPerfMetrics = Object.keys(perfMetrics).length > 0
              if (!hasPerfMetrics) {
                return (
                  <div className="bg-white rounded-lg p-5 border border-gray-200 shadow-sm text-gray-700">
                    Finalizing performance metrics. Download is available once backend finishes report hydration.
                  </div>
                )
              }
              const totalTests = perfMetrics.total_requests || report.test_count || 0
              const failedTests = perfMetrics.failed_requests || 0
              const passedTests = totalTests - failedTests  // Calculate successful requests
              const avgResponseTime = perfMetrics.avg_response_time || perfMetrics.avg || 0
              const throughput = perfMetrics.throughput || 0
              const virtualUsers =
                perfMetrics.virtual_users != null && perfMetrics.virtual_users !== ''
                  ? perfMetrics.virtual_users
                  : null
              const rampUpSec =
                perfMetrics.ramp_up_seconds != null && perfMetrics.ramp_up_seconds !== ''
                  ? perfMetrics.ramp_up_seconds
                  : null
              
              return (
                <>
                  <div className="grid grid-cols-2 md:grid-cols-3 gap-4 mb-6">
                    <div className="bg-white rounded-lg p-5 border-l-4 border-blue-500 shadow-sm">
                      <div className="text-3xl font-bold text-blue-600">{totalTests}</div>
                      <div className="text-sm font-medium text-gray-700 mt-1">Total Requests</div>
                    </div>
                    <div className="bg-white rounded-lg p-5 border-l-4 border-green-500 shadow-sm">
                      <div className="text-3xl font-bold text-green-600">{passedTests}</div>
                      <div className="text-sm font-medium text-gray-700 mt-1">Successful</div>
                    </div>
                    <div className="bg-white rounded-lg p-5 border-l-4 border-red-500 shadow-sm">
                      <div className="text-3xl font-bold text-red-600">{failedTests}</div>
                      <div className="text-sm font-medium text-gray-700 mt-1">Failed</div>
                    </div>
                    <div className="bg-white rounded-lg p-5 border-l-4 border-purple-500 shadow-sm">
                      <div className="text-3xl font-bold text-purple-600">{Math.round(avgResponseTime)}ms</div>
                      <div className="text-sm font-medium text-gray-700 mt-1">Avg Response</div>
                    </div>
                    <div className="bg-white rounded-lg p-5 border-l-4 border-teal-500 shadow-sm">
                      <div className="text-3xl font-bold text-teal-600">
                        {virtualUsers != null ? virtualUsers : '—'}
                      </div>
                      <div className="text-sm font-medium text-gray-700 mt-1">Virtual users</div>
                    </div>
                    <div className="bg-white rounded-lg p-5 border-l-4 border-amber-500 shadow-sm">
                      <div className="text-3xl font-bold text-amber-600">
                        {rampUpSec != null ? `${rampUpSec}s` : '—'}
                      </div>
                      <div className="text-sm font-medium text-gray-700 mt-1">Ramp-up</div>
                    </div>
                  </div>
                  
                  {/* Performance Metrics Details */}
                  <div className="bg-white rounded-lg p-5 border border-gray-200 shadow-sm">
                    <div className="flex justify-between items-center mb-3">
                      <h4 className="text-lg font-semibold text-gray-800">Performance Metrics</h4>
                      {showJmeterDownload && (
                      <button
                        type="button"
                        disabled={downloadBusy}
                        onClick={downloadWorkflowResults}
                        className="px-4 py-2 bg-blue-600 text-white rounded-md hover:bg-blue-700 transition-colors flex items-center gap-2 text-sm font-medium shadow-sm disabled:opacity-60 disabled:cursor-not-allowed"
                      >
                        <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
                        </svg>
                        {downloadBusy ? 'Downloading…' : 'Download Results'}
                      </button>
                      )}
                    </div>
                    <div className="grid grid-cols-2 gap-3 text-sm">
                      <div><span className="font-medium text-gray-700">Virtual users:</span> <span className="text-teal-600 font-semibold">{virtualUsers != null ? virtualUsers : '—'}</span></div>
                      <div><span className="font-medium text-gray-700">Ramp-up:</span> <span className="text-amber-600 font-semibold">{rampUpSec != null ? `${rampUpSec} s` : '—'}</span></div>
                      <div><span className="font-medium text-gray-700">Success Rate:</span> <span className="text-green-600 font-semibold">{perfMetrics.success_rate || 0}%</span></div>
                      <div><span className="font-medium text-gray-700">Throughput:</span> <span className="text-blue-600 font-semibold">{throughput.toFixed(2)} req/sec</span></div>
                      <div><span className="font-medium text-gray-700">Min Response:</span> <span className="text-gray-600">{Math.round(perfMetrics.min_response_time || perfMetrics.min || 0)}ms</span></div>
                      <div><span className="font-medium text-gray-700">Max Response:</span> <span className="text-gray-600">{Math.round(perfMetrics.max_response_time || perfMetrics.max || 0)}ms</span></div>
                      <div><span className="font-medium text-gray-700">Median (50th):</span> <span className="text-gray-600">{Math.round(perfMetrics.median_response_time || perfMetrics.median || perfMetrics.p_50 || 0)}ms</span></div>
                      <div><span className="font-medium text-gray-700">95th Percentile:</span> <span className="text-orange-600 font-semibold">{Math.round(perfMetrics.p_95 || perfMetrics.p95 || 0)}ms</span></div>
                    </div>
                  </div>
                </>
              )
            }
            
            // Playwright workflow - show test execution results
            const executionResults = report.execution_results || []
            const healedTestsList = report.healed_tests || []
            const permanentFailuresList = Array.isArray(report.permanent_failures)
              ? report.permanent_failures
              : []
            const healedTestNames = new Set()
            healedTestsList.forEach(test => {
              const testName = normalizeResultName(test)
              if (testName) healedTestNames.add(testName)
            })

            let inferredPassed = 0
            let inferredFailed = 0
            let inferredSkipped = 0
            executionResults.forEach((result) => {
              const rawStatus = normalizeResultStatus(result.status)
              if (PLAYWRIGHT_PASS_STATUSES.has(rawStatus)) inferredPassed += 1
              else if (PLAYWRIGHT_FAIL_STATUSES.has(rawStatus)) inferredFailed += 1
              else if (PLAYWRIGHT_SKIP_STATUSES.has(rawStatus)) inferredSkipped += 1
              else inferredFailed += 1
            })

            const inferredTotal = executionResults.length
            const inferredHealed = healedTestsList.length
            const inferredSum = inferredPassed + inferredFailed + inferredSkipped
            const num = (v, fallback) =>
              typeof v === 'number' && !Number.isNaN(v) ? v : fallback
            const permanentFailureCount = permanentFailuresList.length
            let totalTests = num(report.total_tests, inferredTotal)
            let passedTests = num(report.passed, inferredPassed)
            let failedTests = num(report.failed, inferredFailed)
            const healedTests = num(report.healed, inferredHealed)
            if (inferredTotal > 0 && inferredSum === inferredTotal) {
              totalTests = inferredTotal
              passedTests = inferredPassed
              failedTests = inferredFailed
            }
            if (permanentFailureCount > 0) {
              failedTests = permanentFailureCount
              passedTests = Math.max(0, totalTests - failedTests)
            }
            
            return (
              <>
                <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
                  <div className="bg-white rounded-lg p-5 border-l-4 border-blue-500 shadow-sm">
                    <div className="text-3xl font-bold text-blue-600">{totalTests}</div>
                    <div className="text-sm font-medium text-gray-700 mt-1">Total Tests</div>
                  </div>
                  <div className="bg-white rounded-lg p-5 border-l-4 border-green-500 shadow-sm">
                    <div className="text-3xl font-bold text-green-600">{passedTests}</div>
                    <div className="text-sm font-medium text-gray-700 mt-1">Passed</div>
                  </div>
                  <div className="bg-white rounded-lg p-5 border-l-4 border-red-500 shadow-sm">
                    <div className="text-3xl font-bold text-red-600">{failedTests}</div>
                    <div className="text-sm font-medium text-gray-700 mt-1">Failed</div>
                  </div>
                  <div className="bg-white rounded-lg p-5 border-l-4 border-yellow-500 shadow-sm">
                    <div className="text-3xl font-bold text-yellow-600">{healedTests}</div>
                    <div className="text-sm font-medium text-gray-700 mt-1">Healed</div>
                  </div>
                </div>

                {/* Individual Test Results Table */}
                {executionResults && executionResults.length > 0 && (
                  <div className="mb-6 bg-white rounded-lg overflow-hidden border border-gray-200 shadow-sm">
                    <div className="px-6 py-4 bg-gray-50 border-b border-gray-200">
                      <h4 className="text-lg font-semibold text-gray-800">Individual Test Results</h4>
                      <p className="text-sm text-gray-600 mt-1">Detailed execution results for each test case</p>
                    </div>
                    <div className="overflow-x-auto">
                      <table className="w-full">
                        <tbody className="bg-white divide-y divide-gray-200">
                          {executionResults.map((result, index) => {
                            const sanitizeTestName = (name) => {
                              if (!name) return name
                              let cleaned = name
                              const replacements = {
                                'â€"': '-',
                                'â€–': '-',
                                'â€™': "'",
                                'â€œ': '"',
                                'â€': '',
                                'â': '',
                                '\u201c': '"',
                                '\u201d': '"',
                                '\u2018': "'",
                                '\u2019': "'",
                                '\u2013': '-',
                                '\u2014': '-',
                              }
                              for (const [from, to] of Object.entries(replacements)) {
                                cleaned = cleaned.replaceAll(from, to)
                              }
                              cleaned = cleaned.replace(/[""'']/g, '')
                              return cleaned.trim()
                            }
                            
                            const rawTestName = sanitizeTestName(result.test_name || result.name || `Test ${index + 1}`)
                            
                            // Check if test name already has TC prefix (from executor)
                            const tcPrefixMatch = rawTestName.match(/^TC_\d{3}\s+(.+)$/)
                            const hasExistingTC = tcPrefixMatch !== null
                            const displayTestName = hasExistingTC ? rawTestName : `TC_${String(index + 1).padStart(3, '0')} ${rawTestName}`
                            
                            // Match against raw name (without TC prefix) since healedTestNames uses backend names
                            const rawNameNormalized = rawTestName.toLowerCase().trim()
                            const isHealed = healedTestNames.has(rawNameNormalized) || healedTestNames.has(displayTestName.toLowerCase().trim())
                            const rawStatus = normalizeResultStatus(result.status)
                            let testStatus = rawStatus
                            if (!PLAYWRIGHT_PASS_STATUSES.has(testStatus) && !PLAYWRIGHT_FAIL_STATUSES.has(testStatus) && !PLAYWRIGHT_SKIP_STATUSES.has(testStatus)) {
                              testStatus = 'failed'
                            }
                            
                            const isPassedStatus = PLAYWRIGHT_PASS_STATUSES.has(testStatus)
                            const isFailedStatus = PLAYWRIGHT_FAIL_STATUSES.has(testStatus)
                            const statusBgColor = isPassedStatus ? 'bg-green-100' : 
                                                isFailedStatus ? 'bg-red-100' : 'bg-yellow-100'
                            const statusTextColor = isPassedStatus ? 'text-green-700' : 
                                                  isFailedStatus ? 'text-red-700' : 'text-yellow-700'
                            const statusLabel = isHealed && isPassedStatus
                              ? 'Healed'
                              : (isFailedStatus ? 'Failed' : testStatus.charAt(0).toUpperCase() + testStatus.slice(1))
                            
                            return (
                              <tr key={index} className={isPassedStatus ? 'bg-green-50' : isFailedStatus ? 'bg-red-50' : 'bg-yellow-50'}>
                                <td className="px-6 py-4 text-sm font-medium text-gray-900">
                                  {displayTestName}
                                </td>
                                <td className="px-6 py-4 whitespace-nowrap text-center">
                                  <span className={`px-3 py-1 rounded-full text-xs font-semibold ${statusBgColor} ${statusTextColor}`}>
                                    {statusLabel}
                                  </span>
                                </td>
                              </tr>
                            )
                          })}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
                
                {/* Action Buttons for Cypress/Playwright */}
                {/* Only show Allure Report button for Cypress API workflows */}
                {normalizedFramework === 'cypress_api' && (
                  <div className="flex gap-3 mt-6">
                    <button
                      type="button"
                      onClick={openAllureReport}
                      className="px-4 py-2 bg-purple-600 text-white rounded-md hover:bg-purple-700 transition-colors flex items-center gap-2 text-sm font-medium shadow-sm"
                    >
                      <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14" />
                      </svg>
                      View Allure Report
                    </button>
                  </div>
                )}
              </>
            )
          })()}
        </div>
      )}
    </div>
  )
}

export default AutomationProgressRouter
