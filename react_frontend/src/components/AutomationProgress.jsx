import { useEffect, useRef, useState } from 'react'
import { API_BASE_URL } from '../config'

const StatCard = ({ label, value, color }) => (
  <div className={`bg-${color}-50 border border-${color}-200 rounded-lg p-4`}>
    <div className={`text-3xl font-bold text-${color}-600`}>{value}</div>
    <div className="text-sm text-gray-600">{label}</div>
  </div>
)

const AutomationProgress = ({ sessionId, email, onComplete }) => {
  const [progress, setProgress] = useState(0)
  const [status, setStatus] = useState('initialized')
  const [agents, setAgents] = useState({
    ui_reader: { status: 'idle', details: '' },
    generator: { status: 'idle', details: '' },
    script_evaluator: { status: 'idle', details: '' },
    healer: { status: 'idle', details: '' },
    reporter: { status: 'idle', details: '' },
  })
  const pollTimeoutRef = useRef(null)
  const isCompletedRef = useRef(false)
  const pollCountRef = useRef(0)
  const maxPollsRef = useRef(900)
  const startTimeRef = useRef(null)
  const maxPollingDuration = 1800000

  const agentConfig = {
    ui_reader: {
      name: 'UI Reader',
      description: 'Scans application URL and extracts UI locators',
      icon: '</>',
      color: 'bg-blue-100',
    },
    generator: {
      name: 'Generator',
      description: 'Generates Playwright test scripts',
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

  const getAgentDetails = (agentKey, agentDetails) => {
    if (!agentDetails) return ''

    switch (agentKey) {
      case 'ui_reader':
        const locatorCount = agentDetails.locator_map ? Object.keys(agentDetails.locator_map).length : 0
        return locatorCount > 0 ? `Extracted ${locatorCount} locators` : 'Processing completed'
      case 'generator':
        const destinationFolder = agentDetails.destination_folder
        return destinationFolder ? 'Test scripts generated' : 'Processing completed'
      case 'script_evaluator':
        const errors = agentDetails.errors || []
        const evaluationDetails = agentDetails.evaluation_details || {}
        if (errors.length > 0) {
          return `Found ${errors.length} issues`
        }
        if (evaluationDetails.stdout || evaluationDetails.stderr) {
          return 'Tests executed successfully'
        }
        return 'Evaluating scripts...'
      case 'healer':
        if (agentDetails.skipped) return 'Skipped - no failures found'
        const healedCount = agentDetails.healed_tests ? agentDetails.healed_tests.length : 0
        return healedCount > 0 ? `Healed ${healedCount} tests` : 'Healing completed'
      case 'reporter':
        const report = agentDetails.report || {}
        const stats = report.statistics || {}
        if (stats.total_tests !== undefined) {
          return `Report generated: ${stats.passed || 0} passed, ${stats.failed || 0} failed`
        }
        return 'Generating test reports...'
      default:
        return 'Processing completed'
    }
  }

  const getRunningDetails = (agentKey) => {
    switch (agentKey) {
      case 'ui_reader':
        return 'Scanning application UI...'
      case 'generator':
        return 'Generating test scripts...'
      case 'script_evaluator':
        return 'Evaluating scripts...'
      case 'healer':
        return 'Healing failing tests...'
      case 'reporter':
        return 'Generating reports...'
      default:
        return 'Processing...'
    }
  }

  useEffect(() => {
    if (!sessionId || !email) {
      console.log('AutomationProgress: Missing sessionId or email, stopping', { sessionId, email })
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
        console.log('AutomationProgress: SessionId became null, stopping polling')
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

    console.log('AutomationProgress: Starting polling', { sessionId, email })

    let isMounted = true

    const pollStatus = async () => {
      if (checkSessionId()) {
        return
      }

      if (!isMounted || isCompletedRef.current) {
        console.log('AutomationProgress: Polling stopped', { isMounted, isCompleted: isCompletedRef.current })
        return
      }

      pollCountRef.current += 1
      const elapsedTime = Date.now() - (startTimeRef.current || Date.now())

      if (pollCountRef.current > maxPollsRef.current) {
        console.log('AutomationProgress: Max polls reached, forcing stop', { pollCount: pollCountRef.current })
        isCompletedRef.current = true
        if (pollTimeoutRef.current) {
          clearTimeout(pollTimeoutRef.current)
          pollTimeoutRef.current = null
        }
        if (onComplete) {
          onComplete()
        }
        return
      }

      if (elapsedTime > maxPollingDuration) {
        console.log('AutomationProgress: Max polling duration reached, forcing stop', { elapsedTime })
        isCompletedRef.current = true
        if (pollTimeoutRef.current) {
          clearTimeout(pollTimeoutRef.current)
          pollTimeoutRef.current = null
        }
        if (onComplete) {
          onComplete()
        }
        return
      }

      try {
        const response = await fetch(
          `${API_BASE_URL}/api/workflow/status/${sessionId}?email=${encodeURIComponent(email)}`,
          { credentials: 'include' }
        )

        if (!response.ok) {
          console.error('Failed to fetch status', response.status)
          if (response.status === 404 || response.status >= 500) {
            console.log('AutomationProgress: Workflow not found or server error, stopping polling')
            isCompletedRef.current = true
            if (pollTimeoutRef.current) {
              clearTimeout(pollTimeoutRef.current)
              pollTimeoutRef.current = null
            }
            if (onComplete) {
              onComplete()
            }
            return
          }
          if (isMounted && !isCompletedRef.current) {
            pollTimeoutRef.current = setTimeout(pollStatus, 5000)
          }
          return
        }

        const data = await response.json()
        if (!isMounted || isCompletedRef.current) {
          return
        }

        console.log('Status data received:', data)

        const currentStatus = data.status || 'initialized'

        if (currentStatus === 'not_found' || !data.agents) {
          setStatus('initialized')
          setProgress(0)
          setAgents({
            ui_reader: { status: 'idle', details: 'Waiting for workflow to start...' },
            generator: { status: 'idle', details: 'Waiting for execution...' },
            script_evaluator: { status: 'idle', details: 'Waiting for execution...' },
            healer: { status: 'idle', details: 'Waiting for execution...' },
            reporter: { status: 'idle', details: 'Waiting for execution...' },
          })
          if (isMounted && !isCompletedRef.current && sessionId) {
            pollTimeoutRef.current = setTimeout(pollStatus, 2000)
          }
          return
        }

        if (currentStatus === 'not_found') {
          console.log('AutomationProgress: Workflow not found, stopping polling')
          isCompletedRef.current = true
          if (pollTimeoutRef.current) {
            clearTimeout(pollTimeoutRef.current)
            pollTimeoutRef.current = null
          }
          if (onComplete) {
            onComplete()
          }
          return
        }

        setStatus(currentStatus)

        const totalAgents = Object.keys(agentConfig).length
        const agentKeys = Object.keys(agentConfig)
        let runningAgent = data.current_agent || null

        if (!runningAgent) {
          if (currentStatus.endsWith('_running')) {
            runningAgent = currentStatus.replace('_running', '')
          } else if (currentStatus === 'initialized') {
            runningAgent = 'ui_reader'
          }
        }

        let completedCount = 0
        const updatedAgents = {}

        agentKeys.forEach((agentKey, index) => {
          const agentData = data.agents?.[agentKey]
          const agentDetails = data.agent_details?.[agentKey]

          if (agentData?.failed) {
            updatedAgents[agentKey] = {
              status: 'failed',
              details: agentData.error || 'Execution failed',
              summary: { error: agentData.error }
            }
          } else if (agentData?.completed) {
            let status = 'completed'
            // Check if the agent execution was actually successful
            if (agentDetails && agentDetails.success === false) {
              status = 'failed'
            }

            updatedAgents[agentKey] = {
              status: status,
              details: getAgentDetails(agentKey, agentDetails),
              summary: agentDetails // Store the full details/summary
            }
            completedCount++
          } else if (runningAgent === agentKey) {
            updatedAgents[agentKey] = {
              status: 'running',
              details: getRunningDetails(agentKey),
            }
          } else {
            const isBeforeRunning = runningAgent && agentKeys.indexOf(agentKey) < agentKeys.indexOf(runningAgent)
            const hasCompletedBefore = agentKeys.slice(0, index).some(key => data.agents?.[key]?.completed)

            if (hasCompletedBefore || isBeforeRunning) {
              updatedAgents[agentKey] = {
                status: 'idle',
                details: 'Waiting for execution...',
              }
            } else {
              updatedAgents[agentKey] = {
                status: 'idle',
                details: 'Waiting for execution...',
              }
            }
          }
        })

        setAgents(updatedAgents)

        let progressValue = 0
        if (currentStatus === 'completed') {
          progressValue = 100
        } else if (runningAgent) {
          const runningIndex = agentKeys.indexOf(runningAgent)
          const completedProgress = (completedCount / totalAgents) * 100
          const runningAgentProgress = ((runningIndex + 0.5) / totalAgents) * 100
          progressValue = Math.min(Math.round(Math.max(completedProgress, runningAgentProgress)), 95)
        } else if (completedCount > 0) {
          progressValue = Math.round((completedCount / totalAgents) * 100)
        } else if (currentStatus === 'initialized' || currentStatus.startsWith('ui_reader') || currentStatus.startsWith('generator') || currentStatus.startsWith('script_evaluator') || currentStatus.startsWith('reporter')) {
          progressValue = 5
        }

        console.log('Progress calculation:', { completedCount, runningAgent, progressValue, currentStatus, pollCount: pollCountRef.current, reporterCompleted: data.agents?.reporter?.completed })
        setProgress(progressValue)

        const reporterCompleted = data.agents?.reporter?.completed || false
        const allAgentsCompleted = completedCount >= totalAgents && !runningAgent

        const shouldStop = data.status === 'completed' ||
          data.status === 'failed' ||
          data.status === 'not_found' ||
          reporterCompleted ||
          allAgentsCompleted ||
          (completedCount >= 5 && !runningAgent && pollCountRef.current > 3)

        if (shouldStop) {
          console.log('AutomationProgress: Workflow should stop, stopping polling', {
            status: data.status,
            reporterCompleted,
            allAgentsCompleted,
            completedCount,
            totalAgents,
            runningAgent,
            pollCount: pollCountRef.current
          })
          isCompletedRef.current = true
          pollCountRef.current = maxPollsRef.current + 1
          if (pollTimeoutRef.current) {
            clearTimeout(pollTimeoutRef.current)
            pollTimeoutRef.current = null
          }
          setStatus('completed')
          setProgress(100)
          if (onComplete) {
            onComplete()
          }
          return
        }

        if (currentStatus === 'initialized' && pollCountRef.current > 10 && completedCount === 0) {
          console.log('AutomationProgress: Workflow stuck in initialized state, stopping polling')
          isCompletedRef.current = true
          if (pollTimeoutRef.current) {
            clearTimeout(pollTimeoutRef.current)
            pollTimeoutRef.current = null
          }
          if (onComplete) {
            onComplete()
          }
          return
        }

        if (checkSessionId()) {
          return
        }

        if (isMounted && !isCompletedRef.current && sessionId) {
          pollTimeoutRef.current = setTimeout(pollStatus, 2000)
        } else {
          console.log('AutomationProgress: Not scheduling next poll', { isMounted, isCompleted: isCompletedRef.current, hasSessionId: !!sessionId })
        }
      } catch (error) {
        console.error('Error polling status:', error)
        if (checkSessionId()) {
          return
        }
        if (isMounted && !isCompletedRef.current) {
          pollTimeoutRef.current = setTimeout(pollStatus, 5000)
        }
      }
    }

    pollStatus()

    return () => {
      console.log('AutomationProgress: Cleanup - stopping polling', { sessionId })
      isMounted = false
      isCompletedRef.current = true
      pollCountRef.current = maxPollsRef.current + 1
      if (pollTimeoutRef.current) {
        clearTimeout(pollTimeoutRef.current)
        pollTimeoutRef.current = null
      }
    }
  }, [sessionId, email, onComplete])

  const getStatusIcon = (agentStatus) => {
    switch (agentStatus) {
      case 'completed':
        return (
          <svg className="w-6 h-6 text-green-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
          </svg>
        )
      case 'failed':
        return (
          <svg className="w-6 h-6 text-red-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
          </svg>
        )
      case 'running':
        return (
          <div className="w-6 h-6 border-2 border-blue-600 border-t-transparent rounded-full animate-spin"></div>
        )
      case 'idle':
        return (
          <svg className="w-6 h-6 text-yellow-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" />
          </svg>
        )
      default:
        return null
    }
  }

  const getStatusText = (agentStatus) => {
    switch (agentStatus) {
      case 'completed':
        return 'completed'
      case 'failed':
        return 'failed'
      case 'running':
        return 'running'
      case 'idle':
        return 'idle'
      default:
        return 'idle'
    }
  }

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

          if (agentKey === 'script_evaluator' && agentStatus === 'completed') {
            const agentDetails = agents[agentKey] || {}
            const errors = agentDetails.summary?.errors || agentDetails.summary?.error || []
            if (errors && errors.length > 0) {
              agentStatus = 'failed'
            }
          }

          const agentDetails = agents[agentKey]?.details || ''
          const isRunning = agentStatus === 'running'

          return (
            <div
              key={agentKey}
              className={`flex flex-col h-[160px] overflow-hidden rounded-lg p-3 pt-4 border-2 transition-all duration-300 ${isRunning
                ? 'border-blue-500 bg-blue-50 shadow-lg ring-2 ring-blue-300 ring-opacity-50 animate-pulse'
                : agentStatus === 'completed'
                  ? `${config.color} border-green-500`
                  : agentStatus === 'failed'
                    ? `${config.color} border-red-500 bg-red-50`
                    : `${config.color} border-gray-300`
                }`}
            >
              <div className="flex items-center justify-between mb-2 gap-2">
                <div className="flex items-center gap-2 min-w-0">
                  <span className="text-2xl flex-shrink-0">{config.icon}</span>
                  <div className="min-w-0">
                    <div className="font-semibold text-gray-800 truncate">{config.name}</div>
                    <div className="text-xs text-gray-600 leading-tight line-clamp-2" title={config.description}>{config.description}</div>
                  </div>
                </div>
                <div className="flex items-center gap-1 flex-shrink-0">
                  {getStatusIcon(agentStatus)}
                  <span className="text-sm font-medium text-gray-700 whitespace-nowrap">
                    {getStatusText(agentStatus)}
                  </span>
                </div>
              </div>

              <div className="transition-all duration-500 mt-auto">
                {isRunning ? (
                  <div className="mt-2 p-2 bg-blue-100 rounded border border-blue-200">
                    <div className="flex items-center gap-3 text-blue-800 font-mono text-sm mb-1">
                      <div className="relative flex h-3 w-3 flex-shrink-0">
                        <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-blue-400 opacity-75"></span>
                        <span className="relative inline-flex rounded-full h-3 w-3 bg-blue-500"></span>
                      </div>
                      <span className="font-bold truncate">{agentDetails || 'Processing...'}</span>
                    </div>
                    <div className="w-full bg-blue-200 h-1.5 rounded-full overflow-hidden">
                      <div
                        className="bg-blue-600 h-full rounded-full"
                        style={{
                          animation: 'indeterminate 1.5s infinite linear',
                          width: '30%',
                          transformOrigin: '0% 50%',
                        }}
                      >
                      </div>
                    </div>
                  </div>
                ) : (
                  agentDetails && (
                    <div className="text-xs text-gray-600 mt-2 transition-opacity duration-300 line-clamp-3 break-words overflow-hidden">
                      {agentDetails}
                    </div>
                  )
                )}
              </div>
            </div>
          )
        })}
      </div>

      {/* Detailed Test Results Section */}
      {status === 'completed' && (agents.script_evaluator?.status === 'completed' || agents.script_evaluator?.status === 'failed') && (agents.script_evaluator?.summary || agents.reporter?.summary) && (
        <div className="mt-6 border-t pt-6">
          <h4 className="text-xl font-bold text-gray-800 mb-4">
            {agents.reporter?.status === 'completed' ? 'Final Test Execution Results' : 'Script Evaluator Execution Results'}
          </h4>
          {(() => {
            const agentOutput = (agents.reporter?.status === 'completed' && agents.reporter.summary?.tests) ? agents.reporter.summary : (agents.script_evaluator?.summary || {})
            const executionResult = agentOutput.execution_result || {}
            // for reporter, statistics is under report.statistics
            const nestedSummary = agentOutput.report?.statistics || agentOutput.summary || executionResult.summary || {}
            const evaluationDetails = agentOutput.evaluation_details || {}

            const stats = agentOutput.stats || nestedSummary.stats || nestedSummary || {}
            const tests = agentOutput.tests || nestedSummary.tests || []
            const failedTests = agentOutput.failed_tests || []
            const errors = agentOutput.errors || []
            const errorRaw = agentOutput.error || executionResult.error || evaluationDetails.stderr || ''
            // Extract error message if it's an object
            const error = typeof errorRaw === 'string'
              ? errorRaw
              : errorRaw?.message || errorRaw?.error?.message || (errorRaw ? JSON.stringify(errorRaw) : '')

            // Calculate counts from various sources
            // Playwright stats structure: { expected, unexpected, skipped, flaky }
            let passed = 0
            let failed = 0
            let skipped = 0

            // Try direct properties first
            if (agentOutput.passed !== undefined) passed = agentOutput.passed
            else if (nestedSummary.passed !== undefined) passed = nestedSummary.passed
            else if (stats.expected !== undefined) passed = stats.expected
            else if (tests.length > 0) {
              // Count from tests array
              passed = tests.filter(t => t.status === 'passed' || t.status === 'expected').length
            }

            if (agentOutput.failed !== undefined) failed = agentOutput.failed
            else if (nestedSummary.failed !== undefined) failed = nestedSummary.failed
            else if (stats.unexpected !== undefined) failed = stats.unexpected
            else if (failedTests.length > 0) failed = failedTests.length
            else if (tests.length > 0) {
              // Count from tests array
              failed = tests.filter(t => t.status === 'failed' || t.status === 'unexpected' || t.status === 'error').length
            }

            if (agentOutput.skipped !== undefined) skipped = agentOutput.skipped
            else if (nestedSummary.skipped !== undefined) skipped = nestedSummary.skipped
            else if (stats.skipped !== undefined) skipped = stats.skipped
            else if (tests.length > 0) {
              // Count from tests array
              skipped = tests.filter(t => t.status === 'skipped').length
            }

            const total = passed + failed + skipped


            const executionFailed = agentOutput.success === false || (errors && errors.length > 0)
            const hasError = error && error.trim().length > 0 || (errors && errors.length > 0)

            // Combine tests from summary and failed_tests for display
            let allTests = [...tests]
            if (failedTests.length > 0 && tests.length === 0) {
              // If we only have failed_tests, use those
              allTests = failedTests.map(ft => ({
                name: ft.name || ft.title || 'Unknown Test',
                status: ft.status || 'failed',
                duration: ft.duration || 0,
                error: ft.error || ft.message || ''
              }))
            }

            return (
              <>
                {executionFailed && (
                  <div className="bg-orange-50 border border-orange-200 rounded-lg p-4 mb-4">
                    <div className="flex items-start gap-3">
                      <svg className="w-6 h-6 text-orange-600 flex-shrink-0 mt-0.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
                      </svg>
                      <div className="flex-1">
                        <div className="font-semibold text-orange-800 mb-1">Test Execution Failed</div>
                        <p className="text-sm text-orange-700">
                          {hasError ? error : 'The test execution did not complete successfully. Tests may have been interrupted or failed to run.'}
                        </p>
                        {agentOutput.test_folder && (
                          <div className="text-xs text-orange-600 mt-2">
                            Test folder: <code className="bg-orange-100 px-1.5 py-0.5 rounded">{agentOutput.test_folder}</code>
                          </div>
                        )}
                      </div>
                    </div>
                  </div>
                )}

                {/* <div className="grid grid-cols-3 gap-4 mb-6">
                  <div className="bg-green-50 border border-green-200 rounded-lg p-4">
                    <div className="text-3xl font-bold text-green-600">{passed}</div>
                    <div className="text-sm text-gray-600">Passed</div>
                  </div>
                  <div className="bg-red-50 border border-red-200 rounded-lg p-4">
                    <div className="text-3xl font-bold text-red-600">{failed}</div>
                    <div className="text-sm text-gray-600">Failed</div>
                  </div>
                  <div className="bg-gray-50 border border-gray-200 rounded-lg p-4">
                    <div className="text-3xl font-bold text-gray-600">{skipped}</div>
                    <div className="text-sm text-gray-600">Skipped</div>
                  </div>
                </div> */}
                <div className="grid grid-cols-3 gap-4 mb-6">
                  <StatCard label="Passed" value={passed} color="green" />
                  <StatCard label="Failed" value={failed} color="red" />
                  <StatCard label="Skipped" value={skipped} color="gray" />
                </div>
                {error && (
                  <div className="bg-yellow-50 border border-yellow-200 rounded-lg p-4 mb-4">
                    <div className="font-semibold text-yellow-700 mb-1">Note:</div>
                    <p className="text-sm text-yellow-600">{error}</p>
                  </div>
                )}

                {allTests.length > 0 && (
                  <div className="space-y-2">
                    <h5 className="font-semibold text-gray-700 mb-3">Individual Test Cases:</h5>
                    {allTests.map((test, index) => {
                      const isPassed = test.status === 'passed' || test.status === 'expected'
                      const isFailed = test.status === 'failed' || test.status === 'unexpected' || test.status === 'error'
                      const isSkipped = test.status === 'skipped'

                      return (
                        <div
                          key={index}
                          className={`p-3 rounded-lg border ${isPassed
                            ? 'bg-green-50 border-green-200'
                            : isFailed
                              ? 'bg-red-50 border-red-200'
                              : 'bg-gray-50 border-gray-200'
                            }`}
                        >
                          <div className="flex items-start justify-between">
                            <div className="flex-1">
                              <div className="flex items-center gap-2">
                                {isPassed && (
                                  <svg className="w-5 h-5 text-green-600 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
                                  </svg>
                                )}
                                {isFailed && (
                                  <svg className="w-5 h-5 text-red-600 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                                  </svg>
                                )}
                                {isSkipped && (
                                  <svg className="w-5 h-5 text-gray-600 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                                  </svg>
                                )}
                                <span className="font-medium text-gray-800">{test.name || `Test ${index + 1}`}</span>
                              </div>
                              {test.duration && (
                                <div className="text-xs text-gray-500 mt-1 ml-7">
                                  Duration: {(test.duration / 1000).toFixed(2)}s
                                </div>
                              )}
                              {test.error && (
                                <div className="text-xs text-red-500 mt-1 ml-7 max-w-xl truncate">
                                  Error: {typeof test.error === 'string'
                                    ? test.error
                                    : test.error?.message || test.error?.error?.message || JSON.stringify(test.error)}
                                </div>
                              )}
                            </div>
                            <div>
                              <span
                                className={`px-2 py-1 rounded text-xs font-medium ${isPassed
                                  ? 'bg-green-100 text-green-800'
                                  : isFailed
                                    ? 'bg-red-100 text-red-800'
                                    : 'bg-gray-100 text-gray-800'
                                  }`}
                              >
                                {test.status}
                              </span>
                            </div>
                          </div>
                        </div>
                      )
                    })}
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

export default AutomationProgress

