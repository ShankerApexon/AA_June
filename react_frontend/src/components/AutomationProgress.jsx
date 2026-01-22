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
    agent1: { status: 'idle', details: '' },
    agent2: { status: 'idle', details: '' },
    agent3: { status: 'idle', details: '' },
    agent4: { status: 'idle', details: '' },
    agent5: { status: 'idle', details: '' },
  })
  const pollTimeoutRef = useRef(null)
  const isCompletedRef = useRef(false)
  const pollCountRef = useRef(0)
  const maxPollsRef = useRef(300)
  const startTimeRef = useRef(null)
  const maxPollingDuration = 600000

  const agentConfig = {
    agent1: {
      name: 'URL Crawler Agent',
      description: 'Crawls webpage and discovers all links',
      icon: '⭐',
      color: 'bg-blue-100',
    },
    agent2: {
      name: 'Test Scenario Agent',
      description: 'Processes uploads or discovers user journeys',
      icon: '📄',
      color: 'bg-purple-100',
    },
    agent3: {
      name: 'Test Generator Agent',
      description: 'Creates test cases with proper locators',
      icon: '</>',
      color: 'bg-green-100',
    },
    agent4: {
      name: 'Test Runner Agent',
      description: 'Executes the generated test cases',
      icon: '▶',
      color: 'bg-orange-100',
    },
    agent5: {
      name: 'Results Agent',
      description: 'Generates comprehensive test reports',
      icon: '📊',
      color: 'bg-indigo-100',
    },
  }

  const getAgentDetails = (agentKey, agentDetails) => {
    if (!agentDetails) return ''

    switch (agentKey) {
      case 'agent1':
        const links = agentDetails.urls?.length || agentDetails.discovered_urls?.length || 0
        return links > 0 ? `Found ${links} links` : 'Processing completed'
      case 'agent2':
        const scenarios = agentDetails.scenarios?.length || agentDetails.test_scenarios?.length || 0
        return scenarios > 0 ? `Found ${scenarios} scenarios` : 'Processing completed'
      case 'agent3':
        const testCases = agentDetails.test_cases?.length || agentDetails.generated_tests?.length || 0
        return testCases > 0 ? `Generated ${testCases} test cases` : 'Processing completed'
      case 'agent4':
        const summary = agentDetails.summary || {}
        const stats = summary.stats || {}

        const passed = summary.passed !== undefined ? summary.passed : (stats.expected || 0)
        const failed = summary.failed !== undefined ? summary.failed : (stats.unexpected || 0)
        const total = passed + failed

        if (total > 0 || summary.passed !== undefined) {
          return `Executed ${total} tests: ${passed} passed, ${failed} failed`
        }
        return 'Running tests with Playwright...'
      case 'agent5':
        return 'Generating test reports...'
      default:
        return 'Processing completed'
    }
  }

  const getRunningDetails = (agentKey) => {
    switch (agentKey) {
      case 'agent1':
        return 'Crawling webpage...'
      case 'agent2':
        return 'Processing test scenarios...'
      case 'agent3':
        return 'Generating test cases...'
      case 'agent4':
        return 'Running tests with Playwright...'
      case 'agent5':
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
            agent1: { status: 'idle', details: 'Waiting for workflow to start...' },
            agent2: { status: 'idle', details: 'Waiting for execution...' },
            agent3: { status: 'idle', details: 'Waiting for execution...' },
            agent4: { status: 'idle', details: 'Waiting for execution...' },
            agent5: { status: 'idle', details: 'Waiting for execution...' },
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
            runningAgent = 'agent1'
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
        } else if (currentStatus === 'initialized' || currentStatus.startsWith('agent')) {
          progressValue = 5
        }

        console.log('Progress calculation:', { completedCount, runningAgent, progressValue, currentStatus, pollCount: pollCountRef.current, agent5Completed: data.agents?.agent5?.completed })
        setProgress(progressValue)

        const agent5Completed = data.agents?.agent5?.completed || false
        const allAgentsCompleted = completedCount >= totalAgents && !runningAgent

        const shouldStop = data.status === 'completed' ||
          data.status === 'failed' ||
          data.status === 'not_found' ||
          agent5Completed ||
          allAgentsCompleted ||
          (completedCount >= 4 && !runningAgent && pollCountRef.current > 3)

        if (shouldStop) {
          console.log('AutomationProgress: Workflow should stop, stopping polling', {
            status: data.status,
            agent5Completed,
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

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {Object.entries(agentConfig).map(([agentKey, config]) => {
          let agentStatus = agents[agentKey]?.status || 'idle'

          // Special handling for Agent 4: If tests failed, show status as failed even if workflow step completed
          if (agentKey === 'agent4' && agentStatus === 'completed') {
            const agentDetails = agents[agentKey] || {}
            const summary = agentDetails.summary || {}
            const executionResult = summary.execution_result || {}
            const nestedSummary = summary.summary || executionResult.summary || {}

            // Check for failures in various locations
            const stats = summary.stats || nestedSummary.stats || {}
            const failedCount = (summary.failed !== undefined ? summary.failed : 0) ||
              (stats.unexpected || 0) ||
              (stats.failed || 0)

            if (failedCount > 0) {
              agentStatus = 'failed'
            }
          }

          const agentDetails = agents[agentKey]?.details || ''

          return (
            <div
              key={agentKey}
              className={`${config.color} rounded-lg p-4 border-2 ${agentStatus === 'running'
                ? 'border-blue-500'
                : agentStatus === 'completed'
                  ? 'border-green-500'
                  : agentStatus === 'failed'
                    ? 'border-red-500'
                    : 'border-gray-300'
                }`}
            >
              <div className="flex items-center justify-between mb-2">
                <div className="flex items-center gap-2">
                  <span className="text-2xl">{config.icon}</span>
                  <div>
                    <div className="font-semibold text-gray-800">{config.name}</div>
                    <div className="text-xs text-gray-600">{config.description}</div>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  {getStatusIcon(agentStatus)}
                  <span className="text-sm font-medium text-gray-700">
                    {getStatusText(agentStatus)}
                  </span>
                </div>
              </div>
              {agentDetails && (
                <div className="text-xs text-gray-600 mt-2">{agentDetails}</div>
              )}
            </div>
          )
        })}
      </div>

      {/* Detailed Test Results Section */}
      {status === 'completed' && (agents.agent4?.status === 'completed' || agents.agent4?.status === 'failed') && agents.agent4?.summary && (
        <div className="mt-6 border-t pt-6">
          <h4 className="text-xl font-bold text-gray-800 mb-4">Test Runner Agent Execution Results</h4>
          {(() => {
            const agentOutput = agents.agent4.summary || {}
            const executionResult = agentOutput.execution_result || {}
            const nestedSummary = agentOutput.summary || executionResult.summary || {}

            // Try to get stats and tests from multiple locations
            const stats = agentOutput.stats || nestedSummary.stats || {}
            const tests = agentOutput.tests || nestedSummary.tests || []
            const failedTests = agentOutput.failed_tests || []
            const errorRaw = agentOutput.error || executionResult.error || ''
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


            // Check if execution actually failed
            const executionFailed = agentOutput.success === false
            const hasError = error && error.trim().length > 0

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

