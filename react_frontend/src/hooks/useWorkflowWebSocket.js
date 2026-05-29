import { useCallback, useEffect, useRef, useState } from 'react'
import { API_BASE_URL } from '../config'
import logger from '../utils/logger'

const AGENT_KEYS = ['ui_reader', 'generator', 'script_evaluator', 'healer', 'reporter']

const getAgentDetails = (agentKey, agentDetails) => {
  if (!agentDetails) return ''
  switch (agentKey) {
    case 'ui_reader':
      return agentDetails.locator_map && Object.keys(agentDetails.locator_map).length > 0
        ? `Extracted ${Object.keys(agentDetails.locator_map).length} locators`
        : 'Processing completed'
    case 'generator':
      return agentDetails.destination_folder ? 'Test scripts generated' : 'Processing completed'
    case 'script_evaluator':
      if (agentDetails.errors?.length > 0) return `Found ${agentDetails.errors.length} issues`
      if (agentDetails.evaluation_details?.stdout || agentDetails.evaluation_details?.stderr) return 'Tests executed successfully'
      return 'Evaluating scripts...'
    case 'healer':
      if (agentDetails.skipped) return 'Skipped - no failures found'
      const healedCount = agentDetails.healed_tests?.length || 0
      const permFailCount = agentDetails.permanent_failures?.length || 0
      if (healedCount > 0 && permFailCount > 0) return `Healed ${healedCount} tests, ${permFailCount} failed to heal`
      if (healedCount > 0) return `Healed ${healedCount} tests`
      if (permFailCount > 0) return `${permFailCount} tests failed to heal`
      return 'No failures to heal'
    case 'reporter':
      const stats = agentDetails.report?.statistics || {}
      if (stats.total_tests !== undefined) return `Report generated: ${stats.passed || 0} passed, ${stats.failed || 0} failed`
      return 'Generating test reports...'
    default:
      return 'Processing completed'
  }
}

const getRunningDetails = (agentKey) => {
  switch (agentKey) {
    case 'ui_reader': return 'Scanning application UI...'
    case 'generator': return 'Generating test scripts...'
    case 'script_evaluator': return 'Evaluating scripts...'
    case 'healer': return 'Healing failing tests...'
    case 'reporter': return 'Generating reports...'
    default: return 'Processing...'
  }
}

const transformPayload = (data) => {
  const currentStatus = data.status || 'initialized'
  const totalAgents = AGENT_KEYS.length
  let runningAgent = data.current_agent || null
  if (!runningAgent) {
    if (currentStatus.endsWith('_running')) runningAgent = currentStatus.replace('_running', '')
    else if (currentStatus === 'initialized') runningAgent = 'ui_reader'
  }
  let completedCount = 0
  const updatedAgents = {}
  AGENT_KEYS.forEach((agentKey, index) => {
    const agentData = data.agents?.[agentKey]
    const agentDetails = data.agent_details?.[agentKey]
    if (agentData?.failed) {
      updatedAgents[agentKey] = { status: 'failed', details: agentData.error || 'Execution failed', summary: { error: agentData.error } }
    } else if (agentData?.completed) {
      const status = agentDetails && agentDetails.success === false ? 'failed' : 'completed'
      updatedAgents[agentKey] = { status, details: getAgentDetails(agentKey, agentDetails), summary: agentDetails }
      completedCount++
    } else if (runningAgent === agentKey) {
      updatedAgents[agentKey] = { status: 'running', details: getRunningDetails(agentKey) }
    } else {
      updatedAgents[agentKey] = { status: 'idle', details: 'Waiting for execution...' }
    }
  })
  let progressValue = 0
  if (currentStatus === 'completed') progressValue = 100
  else if (runningAgent) {
    const runningIndex = AGENT_KEYS.indexOf(runningAgent)
    const completedProgress = (completedCount / totalAgents) * 100
    const runningAgentProgress = ((runningIndex + 0.5) / totalAgents) * 100
    progressValue = Math.min(Math.round(Math.max(completedProgress, runningAgentProgress)), 95)
  } else if (completedCount > 0) progressValue = Math.round((completedCount / totalAgents) * 100)
  else if (['initialized', 'ui_reader', 'generator', 'script_evaluator', 'reporter'].some(s => currentStatus === s || currentStatus.startsWith(s))) progressValue = 5
  const reporterCompleted = data.agents?.reporter?.completed || false
  const allAgentsCompleted = completedCount >= totalAgents && !runningAgent
  const shouldComplete = data.status === 'completed' || data.status === 'failed' || data.status === 'not_found' || reporterCompleted || allAgentsCompleted || (completedCount >= 5 && !runningAgent)
  return { status: currentStatus, progress: progressValue, agents: updatedAgents, shouldComplete }
}

const getAuthHeaders = () => {
  const token = localStorage.getItem('assurealpha_token')
  return token ? { Authorization: `Bearer ${token}` } : {}
}

export function useWorkflowWebSocket(sessionId, email, onComplete) {
  const [status, setStatus] = useState('initialized')
  const [progress, setProgress] = useState(0)
  const [agents, setAgents] = useState({
    ui_reader: { status: 'idle', details: '' },
    generator: { status: 'idle', details: '' },
    script_evaluator: { status: 'idle', details: '' },
    healer: { status: 'idle', details: '' },
    reporter: { status: 'idle', details: '' },
  })
  const [isConnected, setIsConnected] = useState(false)
  const [error, setError] = useState(null)
  const wsRef = useRef(null)
  const reconnectTimeoutRef = useRef(null)
  const pingIntervalRef = useRef(null)
  const idleTimeoutRef = useRef(null)
  const onCompleteRef = useRef(onComplete)
  const completedRef = useRef(false)
  const applyPayloadRef = useRef(null)
  onCompleteRef.current = onComplete

  const applyPayload = useCallback((data) => {
    const result = transformPayload(data)
    setStatus(result.status)
    setProgress(result.progress)
    setAgents(result.agents)
    if (result.shouldComplete && !completedRef.current) {
      completedRef.current = true
      setStatus('completed')
      setProgress(100)
      onCompleteRef.current?.()
    }
  }, [])
  applyPayloadRef.current = applyPayload

  const fetchFallback = useCallback(async () => {
    if (!sessionId || !email) return
    try {
      const res = await fetch(`${API_BASE_URL}/api/workflow/status/${sessionId}?email=${encodeURIComponent(email)}`, { headers: getAuthHeaders(), credentials: 'include' })
      if (res.ok) {
        const data = await res.json()
        applyPayloadRef.current?.(data)
      }
    } catch (err) {
      logger.error('Workflow status fetch failed', { error: String(err), sessionId }, { component: 'useWorkflowWebSocket.js', action: 'fetchFallback' })
      setError(err)
    }
  }, [sessionId, email])

  const connect = useCallback(() => {
    if (!sessionId || !email || completedRef.current) return
    if (wsRef.current?.readyState === WebSocket.OPEN) return
    const wsUrl = `${API_BASE_URL.replace(/^http/, 'ws')}/api/workflow/ws/${sessionId}?email=${encodeURIComponent(email)}`
    setError(null)
    try {
      const ws = new WebSocket(wsUrl)
      wsRef.current = ws
      ws.onopen = () => {
        logger.info('Workflow WebSocket connected', { sessionId }, { component: 'useWorkflowWebSocket.js', action: 'connect' })
        setIsConnected(true)
        if (idleTimeoutRef.current) clearTimeout(idleTimeoutRef.current)
        idleTimeoutRef.current = setTimeout(() => {
          if (!completedRef.current) fetchFallback()
        }, 60000)
        pingIntervalRef.current = setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) ws.send('ping')
        }, 25000)
      }
      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data)
          if (data.type === 'pong') return
          if (idleTimeoutRef.current) {
            clearTimeout(idleTimeoutRef.current)
            idleTimeoutRef.current = null
          }
          applyPayloadRef.current?.(data)
        } catch (err) {
          logger.error('Workflow WebSocket message parse error', { error: String(err), sessionId }, { component: 'useWorkflowWebSocket.js', action: 'onmessage' })
          setError(err)
        }
      }
      ws.onerror = () => {
        logger.error('Workflow WebSocket error', { sessionId }, { component: 'useWorkflowWebSocket.js', action: 'onerror' })
        setError(new Error('WebSocket error'))
      }
      ws.onclose = () => {
        logger.info('Workflow WebSocket closed', { sessionId }, { component: 'useWorkflowWebSocket.js', action: 'onclose' })
        setIsConnected(false)
        if (pingIntervalRef.current) {
          clearInterval(pingIntervalRef.current)
          pingIntervalRef.current = null
        }
        if (idleTimeoutRef.current) {
          clearTimeout(idleTimeoutRef.current)
          idleTimeoutRef.current = null
        }
        wsRef.current = null
        if (!completedRef.current && sessionId && email) {
          logger.info('Workflow WebSocket reconnecting', { sessionId }, { component: 'useWorkflowWebSocket.js', action: 'reconnect' })
          const tid = setTimeout(() => connect(), 3000)
          reconnectTimeoutRef.current = tid
        }
      }
    } catch (err) {
      logger.error('Workflow WebSocket connection failed, falling back to HTTP poll', { error: String(err), sessionId }, { component: 'useWorkflowWebSocket.js', action: 'connect' })
      setError(err)
      fetchFallback()
    }
  }, [sessionId, email, fetchFallback])

  useEffect(() => {
    if (!sessionId || !email) return
    completedRef.current = false
    connect()
    return () => {
      if (reconnectTimeoutRef.current) clearTimeout(reconnectTimeoutRef.current)
      if (pingIntervalRef.current) clearInterval(pingIntervalRef.current)
      if (idleTimeoutRef.current) clearTimeout(idleTimeoutRef.current)
      if (wsRef.current) {
        wsRef.current.close()
        wsRef.current = null
      }
      setIsConnected(false)
    }
  }, [sessionId, email, connect])

  return { status, progress, agents, isConnected, error }
}
