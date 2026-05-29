import React, { useEffect, useRef, useState } from 'react'
import { API_BASE_URL } from '../config'
import logger from '../utils/logger'

const QAF_AGENT_KEYS = [
  'ui_reader',
  'test_generator',
  'test_executor',
  'test_healer',
  'test_reporter',
]

const QAF_AGENT_CONFIG = {
  ui_reader: {
    name: 'UI Reader',
    description: 'Parses document and extracts test cases',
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

const PASS = new Set(['passed', 'expected', 'success'])

function enrichQafReport(report, agentDetails) {
  const r = report && typeof report === 'object' ? { ...report } : {}
  const rep = agentDetails?.test_reporter || {}
  const exec = agentDetails?.test_executor || {}
  const fm = rep.final_metrics
  if (fm && typeof fm === 'object') {
    for (const k of ['total_tests', 'passed', 'failed', 'healed']) {
      if (typeof fm[k] === 'number' && !Number.isNaN(fm[k])) r[k] = fm[k]
    }
    if (Array.isArray(fm.execution_results) && fm.execution_results.length) {
      r.execution_results = fm.execution_results
    }
    if (Array.isArray(fm.healed_tests)) r.healed_tests = fm.healed_tests
  }
  const summary = exec.summary || {}
  if (typeof r.total_tests !== 'number' || r.total_tests === 0) {
    const t = summary.total
    const p = summary.passed
    const f = summary.failed
    if (typeof t === 'number' && t > 0) r.total_tests = t
    if (typeof p === 'number') r.passed = p
    if (typeof f === 'number') r.failed = f
  }
  if (!Array.isArray(r.healed_tests)) r.healed_tests = rep.healed_tests || []
  if (typeof r.healed !== 'number') r.healed = r.healed_tests.length
  return r
}

function getRunningDetails(agentKey) {
  switch (agentKey) {
    case 'ui_reader':
      return 'Parsing document and extracting test cases...'
    case 'test_generator':
      return 'Generating QAF feature files and step definitions...'
    case 'test_executor':
      return 'Running Maven/Selenium tests...'
    case 'test_healer':
      return 'Healing failing tests...'
    case 'test_reporter':
      return 'Generating test reports...'
    default:
      return 'Processing...'
  }
}

function getAgentDetails(agentKey, agentDetails, finalReport, workflowStatus) {
  if (!agentDetails) return ''
  switch (agentKey) {
    case 'ui_reader':
      return agentDetails.file_name
        ? `Document parsed: ${agentDetails.file_name}`
        : 'Document parsing complete'
    case 'test_generator': {
      const featurePath = agentDetails.feature_file_path || ''
      const featureName = featurePath ? featurePath.split(/[/\\]/).pop() : ''
      if (featureName) return `Feature file generated: ${featureName}`
      if (agentDetails.project_root) return 'QAF project generated successfully'
      return 'Code generation complete'
    }
    case 'test_executor': {
      const summary = agentDetails.summary || {}
      const total = summary.total || 0
      const passed = summary.passed || 0
      const failed = summary.failed || 0
      if (total > 0) return `Executed: ${passed} passed, ${failed} failed out of ${total}`
      if (workflowStatus === 'completed' && finalReport?.total_tests) {
        return `Executed: ${finalReport.passed} passed, ${finalReport.failed} failed out of ${finalReport.total_tests}`
      }
      return 'Test execution complete'
    }
    case 'test_healer':
      if (agentDetails.skipped) return 'No failures - skipped healing'
      if (typeof agentDetails.healed_count === 'number') {
        return `Healed ${agentDetails.healed_count} test(s)`
      }
      return 'Healing complete'
    case 'test_reporter':
      if (finalReport?.total_tests) {
        return `Report ready: ${finalReport.passed}/${finalReport.total_tests} tests passed`
      }
      return 'Test reports generated'
    default:
      return 'Successfully completed'
  }
}

const QafAutomationProgress = ({ sessionId, email, onComplete }) => {
  const [progress, setProgress] = useState(0)
  const [status, setStatus] = useState('initialized')
  const [agents, setAgents] = useState(() => {
    const initial = {}
    QAF_AGENT_KEYS.forEach((key) => {
      initial[key] = { status: 'idle', details: 'Waiting for execution...' }
    })
    return initial
  })
  const [reportData, setReportData] = useState({})
  const pollTimeoutRef = useRef(null)
  const isCompletedRef = useRef(false)
  const onCompleteCalledRef = useRef(false)
  const pollCountRef = useRef(0)
  const maxPollsRef = useRef(900)
  const startTimeRef = useRef(null)
  const onCompleteRef = useRef(onComplete)
  onCompleteRef.current = onComplete

  const triggerCompleteOnce = () => {
    if (onCompleteCalledRef.current) return
    onCompleteCalledRef.current = true
    onCompleteRef.current?.()
  }

  useEffect(() => {
    if (!sessionId || !email) return undefined

    isCompletedRef.current = false
    onCompleteCalledRef.current = false
    pollCountRef.current = 0
    startTimeRef.current = Date.now()
    if (pollTimeoutRef.current) {
      clearTimeout(pollTimeoutRef.current)
      pollTimeoutRef.current = null
    }

    let isMounted = true

    const processData = (data) => {
      if (!isMounted || isCompletedRef.current) return
      if (data.framework && String(data.framework).toLowerCase() !== 'qaf') return

      const ad = data.agent_details || {}
      const rep = ad.test_reporter || {}
      const hasReport =
        data.report?.execution_results?.length > 0 ||
        data.report?.total_tests > 0 ||
        rep.final_metrics
      if (hasReport) {
        setReportData(enrichQafReport(data.report || {}, ad))
      }

      const currentStatus = data.status || 'initialized'
      const backendAgents = data.agents || {}
      const hasAgentsData = Object.keys(backendAgents).length > 0
      const statusIsAgentRunning =
        typeof currentStatus === 'string' && currentStatus.endsWith('_running')

      if (currentStatus === 'not_found') {
        isCompletedRef.current = true
        pollCountRef.current = maxPollsRef.current + 1
        return
      }

      if (!hasAgentsData && currentStatus === 'initialized' && !statusIsAgentRunning) {
        setStatus('initialized')
        setProgress(0)
        const initial = {}
        QAF_AGENT_KEYS.forEach((key, idx) => {
          initial[key] = {
            status: idx === 0 ? 'running' : 'idle',
            details: idx === 0 ? getRunningDetails(key) : 'Waiting for execution...',
          }
        })
        setAgents(initial)
        return
      }

      setStatus(currentStatus)

      let runningAgent = data.current_agent || null
      if (!runningAgent && statusIsAgentRunning) {
        runningAgent = currentStatus.replace('_running', '')
      }
      if (!runningAgent && currentStatus === 'initialized') {
        runningAgent = 'ui_reader'
      }

      let completedCount = 0
      const updated = {}
      const finalReport = data.report || reportData

      QAF_AGENT_KEYS.forEach((agentKey) => {
        const agentData = backendAgents[agentKey]
        const agentDetails = ad[agentKey]
        const isCompleted = agentData?.completed === true || agentData?.status === 'completed'
        const isFailed = agentData?.failed === true || agentData?.status === 'failed'
        const isRunning =
          !isCompleted &&
          !isFailed &&
          (agentData?.running === true ||
            agentData?.status === 'running' ||
            runningAgent === agentKey)

        if (isFailed) {
          updated[agentKey] = {
            status: 'failed',
            details: agentData?.error || agentDetails?.error || 'Execution failed',
          }
        } else if (isCompleted) {
          updated[agentKey] = {
            status: 'completed',
            details: getAgentDetails(agentKey, agentDetails, finalReport, currentStatus),
          }
          completedCount += 1
        } else if (isRunning) {
          updated[agentKey] = { status: 'running', details: getRunningDetails(agentKey) }
        } else {
          updated[agentKey] = { status: 'idle', details: 'Waiting for execution...' }
        }
      })

      setAgents(updated)

      const totalAgents = QAF_AGENT_KEYS.length
      let progressValue = 0
      if (currentStatus === 'completed' || currentStatus === 'failed') {
        progressValue = 100
      } else if (runningAgent) {
        const idx = QAF_AGENT_KEYS.indexOf(runningAgent)
        const base = (completedCount / totalAgents) * 100
        const runSlice = idx >= 0 ? ((idx + 0.5) / totalAgents) * 100 : base
        progressValue = Math.min(Math.round(Math.max(base, runSlice)), 95)
      } else if (completedCount > 0) {
        progressValue = Math.round((completedCount / totalAgents) * 100)
      } else if (statusIsAgentRunning) {
        progressValue = 10
      }
      setProgress(progressValue)

      const reporterDone = backendAgents.test_reporter?.completed === true
      const allDone = completedCount >= totalAgents && !runningAgent
      const shouldStop =
        currentStatus === 'completed' ||
        currentStatus === 'failed' ||
        (reporterDone && currentStatus !== 'initialized') ||
        (allDone && pollCountRef.current > 2)

      if (shouldStop) {
        isCompletedRef.current = true
        pollCountRef.current = maxPollsRef.current + 1
        if (pollTimeoutRef.current) {
          clearTimeout(pollTimeoutRef.current)
          pollTimeoutRef.current = null
        }
        setStatus(currentStatus === 'failed' ? 'failed' : 'completed')
        setProgress(100)
        if (currentStatus !== 'failed') triggerCompleteOnce()
      }
    }

    const pollStatus = async () => {
      if (!isMounted || isCompletedRef.current) return
      pollCountRef.current += 1
      if (pollCountRef.current > maxPollsRef.current) {
        isCompletedRef.current = true
        triggerCompleteOnce()
        return
      }
      try {
        const response = await fetch(
          `${API_BASE_URL}/api/workflow/status/${sessionId}?email=${encodeURIComponent(email)}`,
          {
            headers: { Authorization: `Bearer ${localStorage.getItem('assurealpha_token')}` },
            credentials: 'include',
          }
        )
        if (response.ok) {
          const data = await response.json()
          processData(data)
        } else if (response.status === 404 && pollCountRef.current <= 15) {
          setProgress(Math.min(5 + pollCountRef.current, 15))
        }
      } catch (e) {
        logger.error('QAF status poll error', { error: String(e) }, { component: 'QafAutomationProgress.jsx', action: 'pollStatus' })
      }
      if (isMounted && !isCompletedRef.current) {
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
        liveWs.onclose = () => {
          liveWs = null
          if (isMounted && !isCompletedRef.current) {
            if (!pollTimeoutRef.current) pollTimeoutRef.current = setTimeout(pollStatus, 2000)
            wsReconnectTimeout = setTimeout(connectWs, 3000)
          }
        }
      } catch (e) {
        if (!pollTimeoutRef.current) pollTimeoutRef.current = setTimeout(pollStatus, 2000)
      }
    }

    connectWs()
    pollStatus()

    return () => {
      isMounted = false
      isCompletedRef.current = true
      if (pollTimeoutRef.current) clearTimeout(pollTimeoutRef.current)
      if (wsReconnectTimeout) clearTimeout(wsReconnectTimeout)
      if (liveWs) liveWs.close()
    }
  }, [sessionId, email])

  if (!sessionId || !email) return null

  const report = reportData
  const executionResults = report.execution_results || []

  return (
    <div className="bg-white rounded-lg shadow-md p-6 mb-6 w-full">
      <h3 className="text-2xl font-bold text-gray-800 mb-2">QAF-Selenium Automation Progress</h3>
      <p className="text-gray-600 mb-4">
        {status === 'completed'
          ? 'Workflow completed successfully!'
          : status === 'failed'
            ? 'Workflow failed'
            : 'Executing QAF test workflow...'}
      </p>

      <div className="mb-6">
        <div className="w-full bg-gray-200 rounded-full h-4 mb-2">
          <div
            className="bg-blue-600 h-4 rounded-full transition-all duration-500"
            style={{ width: `${progress}%` }}
          />
        </div>
        <div className="text-sm text-gray-600 text-right">{progress}%</div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-6 p-2">
        {QAF_AGENT_KEYS.map((agentKey) => {
          const config = QAF_AGENT_CONFIG[agentKey]
          const agentStatus = agents[agentKey]?.status || 'idle'
          const agentDetails = agents[agentKey]?.details || ''
          const isRunning = agentStatus === 'running'
          const isFailed = agentStatus === 'failed'
          const isCompleted = agentStatus === 'completed'

          return (
            <div
              key={agentKey}
              className={`flex flex-col h-[160px] overflow-hidden rounded-lg p-3 pt-4 border-2 transition-all duration-300 ${
                isRunning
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
                  <span className="text-2xl flex-shrink-0">{config.icon}</span>
                  <div className="min-w-0">
                    <div className="font-semibold text-gray-800 truncate">{config.name}</div>
                    <div className="text-xs text-gray-600 leading-tight line-clamp-2">{config.description}</div>
                  </div>
                </div>
                <div className="flex-shrink-0">
                  {isRunning && (
                    <span className="text-xs font-medium text-blue-600">running</span>
                  )}
                  {isCompleted && (
                    <span className="inline-flex px-3 py-1 rounded-full text-xs font-semibold bg-green-100 text-green-800">
                      Completed
                    </span>
                  )}
                  {agentStatus === 'idle' && (
                    <span className="text-xs text-gray-400">waiting</span>
                  )}
                </div>
              </div>
              <p className={`text-sm leading-tight ${isFailed ? 'text-red-600' : 'text-gray-700'}`}>
                {agentDetails || (isRunning ? getRunningDetails(agentKey) : 'Waiting for execution...')}
              </p>
            </div>
          )
        })}
      </div>

      {(status === 'completed' || status === 'failed') && (
        <div className="mt-8 p-6 bg-gradient-to-br from-blue-50 to-indigo-50 rounded-lg border-2 border-blue-200 w-full">
          <h3 className="text-2xl font-bold text-gray-800 mb-6">Test Execution Report</h3>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
            <div className="bg-white rounded-lg p-5 border-l-4 border-blue-500 shadow-sm">
              <div className="text-3xl font-bold text-blue-600">{report.total_tests || executionResults.length || 0}</div>
              
              <div className="text-sm font-medium text-gray-700 mt-1">Total Tests</div>
            </div>
            <div className="bg-white rounded-lg p-5 border-l-4 border-green-500 shadow-sm">
              <div className="text-3xl font-bold text-green-600">{report.passed ?? 0}</div>
              <div className="text-sm font-medium text-gray-700 mt-1">Passed</div>
            </div>
            <div className="bg-white rounded-lg p-5 border-l-4 border-red-500 shadow-sm">
              <div className="text-3xl font-bold text-red-600">{report.failed ?? 0}</div>
              <div className="text-sm font-medium text-gray-700 mt-1">Failed</div>
            </div>
            <div className="bg-white rounded-lg p-5 border-l-4 border-yellow-500 shadow-sm">
              <div className="text-3xl font-bold text-yellow-600">{report.healed ?? 0}</div>
              <div className="text-sm font-medium text-gray-700 mt-1">Healed</div>
            </div>
          </div>
          {executionResults.length > 0 && (
            <div className="mb-6 bg-white rounded-lg overflow-hidden border border-gray-200 shadow-sm">
              <div className="px-6 py-4 bg-gray-50 border-b border-gray-200">
                <h4 className="text-lg font-semibold text-gray-800">Individual Test Results</h4>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full">
                  <tbody className="bg-white divide-y divide-gray-200">
                    {executionResults.map((result, index) => {
                      const name = result.test_name || result.name || `Test ${index + 1}`
                      const st = String(result.status || '').toLowerCase()
                      const passed = PASS.has(st)
                      return (
                        <tr key={index} className={passed ? 'bg-green-50' : 'bg-red-50'}>
                          <td className="px-6 py-4 text-sm font-medium text-gray-900">{name}</td>
                          <td className="px-6 py-4 text-center">
                            <span
                              className={`px-3 py-1 rounded-full text-xs font-semibold ${
                                passed ? 'bg-green-100 text-green-700' : 'bg-red-100 text-red-700'
                              }`}
                            >
                              {passed ? 'Passed' : 'Failed'}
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
        </div>
      )}
    </div>
  )
}

export default QafAutomationProgress
