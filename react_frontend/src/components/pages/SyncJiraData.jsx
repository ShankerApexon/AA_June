import { AlertCircle, CheckCircle, Database, Info, Loader, RefreshCw, Trash2 } from 'lucide-react'
import React, { useEffect, useState } from 'react'
import { apiService } from '../../services/api'
import Toast from '../Toast'
import logger from '../../utils/logger'

function SyncJiraData() {
  const [jiraConfig, setJiraConfig] = useState(null)
  const [availableProjects, setAvailableProjects] = useState([])
  const [availableIndices, setAvailableIndices] = useState([])
  const [projectKey, setProjectKey] = useState('')
  const [indexName, setIndexName] = useState('')
  const [pullMode, setPullMode] = useState('all')
  const [loading, setLoading] = useState(false)
  const [loadingIndices, setLoadingIndices] = useState(false)
  const [pulling, setPulling] = useState(false)
  const [clearing, setClearing] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [toast, setToast] = useState({ message: '', type: '', show: false })
  const [result, setResult] = useState(null)
  const [clearConfirm, setClearConfirm] = useState('')
  const [showClearSection, setShowClearSection] = useState(false)
  const [pulledProjectIndexKeys, setPulledProjectIndexKeys] = useState(new Set())

  useEffect(() => {
    logger.info('SyncJiraData page loaded', null, { component: 'SyncJiraData.jsx', action: 'mount' })
    loadJiraConfig()
    loadAvailableProjects()
    loadAvailableIndices()
  }, [])

  const loadJiraConfig = async () => {
    try {
      const config = await apiService.getJiraConfig()
      setJiraConfig(config.active_instance)
    } catch (err) {
      logger.error('Failed to load Jira config:', { error: String(err) }, { component: 'SyncJiraData.jsx' })
    }
  }

  const loadAvailableProjects = async () => {
    setLoading(true)
    try {
      const response = await apiService.getJiraProjects()
      setAvailableProjects(response.projects || [])
    } catch (err) {
      logger.error('Failed to load projects:', { error: String(err) }, { component: 'SyncJiraData.jsx' })
      logger.warn('[UI] ERROR', { message: String('Failed to load available projects') }, { component: 'SyncJiraData.jsx' })
      setError('Failed to load available projects')
    } finally {
      setLoading(false)
    }
  }

const loadAvailableIndices = async () => {
  setLoadingIndices(true)
  try {
    const response = await apiService.getAvailableIndexes()
    if (response.success && response.indexes) {
      setAvailableIndices(response.indexes)  // ← store full objects

      const defaultIndexResponse = await apiService.getDefaultIndex()
      const defaultIdx = defaultIndexResponse.success && defaultIndexResponse.default_index
        ? defaultIndexResponse.default_index
        : null

      const names = response.indexes.map(i => i.name || i)
      if (defaultIdx && names.includes(defaultIdx)) {
        setIndexName(defaultIdx)
      } else if (response.indexes.length > 0) {
        setIndexName(response.indexes[0].name || response.indexes[0])
      }
    }
    } catch (err) {
      logger.error('Failed to load indices:', { error: String(err) }, { component: 'SyncJiraData.jsx' })
      logger.warn('[UI] ERROR', { message: String('Failed to load available indices') }, { component: 'SyncJiraData.jsx' })
      setError('Failed to load available indices')
    } finally {
      setLoadingIndices(false)
    }
  }

  const handlePull = async () => {
    logger.info('Pulling Jira data', null, { component: 'SyncJiraData.jsx', action: 'handlePull' })
    if (!projectKey.trim()) {
      setError('Please select or enter a Jira project key')
      logger.error('[UI] ERROR', { message: String('Please select or enter a Jira project key') }, { component: 'SyncJiraData.jsx' })
      setToast({ message: 'Please select or enter a Jira project key', type: 'error', show: true })
      return
    }

    if (!indexName.trim()) {
      setError('Please select or enter an index name')
      logger.error('[UI] ERROR', { message: String('Please select or enter an index name') }, { component: 'SyncJiraData.jsx' })
      setToast({ message: 'Please select or enter an index name', type: 'error', show: true })
      return
    }

    setPulling(true)
    setError('')
    logger.info('[UI] SUCCESS', { message: String('') }, { component: 'SyncJiraData.jsx' })
    setSuccess('')
    setResult(null)

    try {
      const response = await apiService.pullJiraToIndex({
        project_key: projectKey,
        index_name: indexName.split('__')[0],
        pull_mode: pullMode
      })

      if (response.success) {
        setResult(response)
        const successMsg = response.message || 'Successfully pulled and indexed data from Jira!'
        logger.info('[UI] SUCCESS', { message: String(successMsg) }, { component: 'SyncJiraData.jsx' })
        setSuccess(successMsg)
        logger.info('[UI] SUCCESS', { message: String(successMsg) }, { component: 'SyncJiraData.jsx' })
        setToast({ message: successMsg, type: 'success', show: true })
        setPulledProjectIndexKeys(prev => new Set([...prev, `${projectKey}_${indexName}`]))
      } else {
        const errorMsg = response.message || 'Pull completed with warnings'
        setError(errorMsg)
        logger.warn('[UI] WARNING', { message: String(errorMsg) }, { component: 'SyncJiraData.jsx' })
        setToast({ message: errorMsg, type: 'warning', show: true })
        setResult(response)
      }
    } catch (err) {
      logger.error('Pull error:', { error: String(err) }, { component: 'SyncJiraData.jsx' })
      const errorMsg = err.response?.data?.detail || err.message || 'Failed to pull from Jira'
      setError(errorMsg)
      logger.error('[UI] ERROR', { message: String('Pull from Jira failed') }, { component: 'SyncJiraData.jsx' })
      setToast({ message: 'Pull from Jira failed', type: 'error', show: true })
    } finally {
      setPulling(false)
    }
  }

  const handleClearIndex = async () => {
    logger.info('Clearing Jira index', null, { component: 'SyncJiraData.jsx', action: 'handleClearIndex' })
    if (clearConfirm !== 'DELETE') {
      setError('Please type DELETE to confirm')
      logger.error('[UI] ERROR', { message: String('Please type DELETE to confirm') }, { component: 'SyncJiraData.jsx' })
      setToast({ message: 'Please type DELETE to confirm', type: 'error', show: true })
      return
    }

    setClearing(true)
    setError('')
    logger.info('[UI] SUCCESS', { message: String('') }, { component: 'SyncJiraData.jsx' })
    setSuccess('')

    try {
      const response = await apiService.clearIndex({
        index_name: indexName.split('__')[0]
      })

      if (response.success) {
        const successMsg = response.message || 'Index cleared successfully'
        logger.info('[UI] SUCCESS', { message: String(successMsg) }, { component: 'SyncJiraData.jsx' })
        setSuccess(successMsg)
        logger.info('[UI] SUCCESS', { message: String(successMsg) }, { component: 'SyncJiraData.jsx' })
        setToast({ message: successMsg, type: 'success', show: true })
        setClearConfirm('')
        setPulledProjectIndexKeys(prev => {
          const next = new Set(prev)
          next.delete(`${projectKey}_${indexName}`)
          return next
        })
      } else {
        const errorMsg = response.message || 'Clear operation completed with warnings'
        setError(errorMsg)
        logger.warn('[UI] WARNING', { message: String(errorMsg) }, { component: 'SyncJiraData.jsx' })
        setToast({ message: errorMsg, type: 'warning', show: true })
      }
    } catch (err) {
      logger.error('Clear error:', { error: String(err) }, { component: 'SyncJiraData.jsx' })
      const errorMsg = err.response?.data?.detail || err.message || 'Failed to clear index'
      setError(errorMsg)
      logger.error('[UI] ERROR', { message: String('Clear index failed') }, { component: 'SyncJiraData.jsx' })
      setToast({ message: 'Clear index failed', type: 'error', show: true })
    } finally {
      setClearing(false)
    }
  }

  const pullModeOptions = [
    { value: 'all', label: 'Pull All Test Cases', description: 'Pulls all test cases directly from the project, regardless of parent user story.' },
    { value: 'with_test_cases', label: 'Pull All Test Cases (Same behavior as mode 1)', description: 'Pulls all test cases directly from the project (same as mode 1).' },
    { value: 'append_mode', label: 'Append Mode: Skip if Test Case Exists, Otherwise Create', description: 'Checks if test case already exists in the index. If exists, skips it (avoids duplicates). If not exists, creates new record.' }
  ]

  return (
    <div className="max-w-6xl mx-auto">
      <div className="bg-white rounded-lg shadow-md p-6 mb-6">
        <div className="flex items-center mb-6">
          <RefreshCw className="h-6 w-6 text-primary mr-2" />
          <h2 className="text-2xl font-bold text-gray-800">Sync Jira Data</h2>
        </div>

        {jiraConfig ? (
          <div className="mb-4 p-4 bg-blue-50 rounded-lg border border-blue-200">
            <div className="flex items-center">
              <CheckCircle className="h-5 w-5 text-blue-600 mr-2" />
              <span className="text-sm text-blue-800">
                <strong>Active Jira Instance:</strong> {jiraConfig.name} - {jiraConfig.config?.JiraUrl || 'Unknown URL'}
              </span>
            </div>
          </div>
        ) : (
          <div className="mb-4 p-4 bg-yellow-50 rounded-lg border border-yellow-200">
            <div className="flex items-center">
              <AlertCircle className="h-5 w-5 text-yellow-600 mr-2" />
              <span className="text-sm text-yellow-800">
                No active Jira instance configured. Please configure one in System Settings → Jira Configuration
              </span>
            </div>
          </div>
        )}

        <div className="mb-6">
          <h3 className="text-lg font-semibold text-gray-700 mb-3">Pull Mode</h3>
          <div className="space-y-3">
            {pullModeOptions.map((option) => (
              <label key={option.value} className="flex items-start cursor-pointer">
                <input
                  type="radio"
                  name="pullMode"
                  value={option.value}
                  checked={pullMode === option.value}
                  onChange={(e) => setPullMode(e.target.value)}
                  className="mt-1 mr-3"
                />
                <div className="flex-1">
                  <div className="font-medium text-gray-800">{option.label}</div>
                  <div className="text-sm text-gray-600 mt-1">{option.description}</div>
                </div>
              </label>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-6 mb-6">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Jira Project
            </label>
            {availableProjects.length > 0 ? (
              <select
                value={projectKey}
                onChange={(e) => setProjectKey(e.target.value)}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
                disabled={loading}
              >
                <option value="">Select a project...</option>
                {availableProjects.map((project) => (
                  <option key={project.key} value={project.key}>
                    {project.key} - {project.name}
                  </option>
                ))}
              </select>
            ) : (
              <input
                type="text"
                value={projectKey}
                onChange={(e) => setProjectKey(e.target.value.toUpperCase())}
                placeholder="e.g., PROJ, TEST, SDLCP"
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
                disabled={loading}
              />
            )}
            {loading && (
              <div className="mt-2 text-sm text-gray-500 flex items-center">
                <Loader className="animate-spin h-4 w-4 mr-2" />
                Loading projects...
              </div>
            )}
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Index Name
            </label>
            {loadingIndices ? (
              <div className="w-full px-4 py-2 border border-gray-300 rounded-lg bg-gray-50 flex items-center">
                <Loader className="animate-spin h-4 w-4 mr-2 text-gray-500" />
                <span className="text-sm text-gray-500">Loading indices...</span>
              </div>
            ) : availableIndices.length > 0 ? (
              <select
                value={indexName}
                onChange={(e) => setIndexName(e.target.value)}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
              >
                <option value="">Select an index...</option>
                {availableIndices.map((idx) => (
                  <option key={`${idx.name || idx}_${idx.type || ''}`} value={`${idx.name || idx}__${idx.type || ''}`}>
                    {idx.name || idx} {idx.type ? `(${idx.type})` : ''}
                  </option>
                ))}
              </select>
            ) : (
              <input
                type="text"
                value={indexName}
                onChange={(e) => setIndexName(e.target.value)}
                placeholder="e.g., sdlc-demo-project"
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
              />
            )}
            {indexName && (
              <div className="mt-2 text-sm text-gray-600 flex items-center">
                <Database className="h-4 w-4 mr-2" />
                Data will be stored in index: <strong className="ml-1">{indexName}</strong>
              </div>
            )}
          </div>
        </div>

        <div className="mb-6">
          <button
            onClick={() => setShowClearSection(!showClearSection)}
            className="text-sm text-gray-600 hover:text-gray-800 flex items-center mb-4"
          >
            <Trash2 className="h-4 w-4 mr-2" />
            Clear Index Data
          </button>

          {showClearSection && (
            <div className="p-4 bg-red-50 rounded-lg border border-red-200">
              <div className="mb-4">
                <div className="flex items-center mb-2">
                  <AlertCircle className="h-5 w-5 text-red-600 mr-2" />
                  <span className="font-semibold text-red-800">Warning</span>
                </div>
                <p className="text-sm text-red-700 mb-2">
                  This will delete ALL documents from the index. This action cannot be undone!
                </p>
                <p className="text-sm text-gray-700">
                  <strong>Target Index:</strong> <code className="bg-gray-100 px-2 py-1 rounded">{indexName || 'Not selected'}</code>
                </p>
              </div>
              <div className="mb-4">
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Type 'DELETE' to confirm:
                </label>
                <input
                  type="text"
                  value={clearConfirm}
                  onChange={(e) => setClearConfirm(e.target.value)}
                  placeholder="Type 'DELETE' to confirm"
                  className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-red-500 focus:border-transparent"
                />
              </div>
              <button
                onClick={handleClearIndex}
                disabled={clearing || clearConfirm !== 'DELETE' || !indexName}
                className="w-full bg-red-200 hover:bg-red-300 text-red-800 px-4 py-2 rounded-lg font-medium transition-colors disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center"
              >
                {clearing ? (
                  <>
                    <Loader className="animate-spin h-5 w-5 mr-2" />
                    Clearing...
                  </>
                ) : (
                  <>
                    <Trash2 className="h-5 w-5 mr-2" />
                    Clear All Data from Index
                  </>
                )}
              </button>
            </div>
          )}
        </div>

        <button
          onClick={handlePull}
          disabled={pulling || !projectKey || !indexName || pulledProjectIndexKeys.has(`${projectKey}_${indexName}`)}
          className="w-full bg-blue-200 hover:bg-blue-300 text-blue-800 px-6 py-3 rounded-lg font-medium transition-colors disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center"
        >
          {pulling ? (
            <>
              <Loader className="animate-spin h-5 w-5 mr-2" />
              Pulling from Jira...
            </>
          ) : pulledProjectIndexKeys.has(`${projectKey}_${indexName}`) ? (
            <>
              <CheckCircle className="h-5 w-5 mr-2" />
              Already Pulled for this Project and Index
            </>
          ) : (
            <>
              <RefreshCw className="h-5 w-5 mr-2" />
              Pull from Jira and Add to Index
            </>
          )}
        </button>
      </div>

      {result && (
        <div className="bg-white rounded-lg shadow-md p-6 mb-6">
          <div className="flex items-center mb-4">
            <CheckCircle className="h-6 w-6 text-green-500 mr-2" />
            <h3 className="text-xl font-bold text-gray-800">Pull Results</h3>
          </div>

          <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-4">
            <div className="bg-gray-50 p-4 rounded-lg">
              <div className="text-sm text-gray-600">Index Name</div>
              <div className="text-lg font-semibold text-gray-800">{result.index_name}</div>
            </div>
            <div className="bg-gray-50 p-4 rounded-lg">
              <div className="text-sm text-gray-600">Pull Mode</div>
              <div className="text-lg font-semibold text-gray-800">
                {pullModeOptions.find(opt => opt.value === result.pull_mode)?.label || result.pull_mode}
              </div>
            </div>
            <div className="bg-gray-50 p-4 rounded-lg">
              <div className="text-sm text-gray-600">Test Cases Processed</div>
              <div className="text-lg font-semibold text-gray-800">{result.test_cases_processed || 0}</div>
              {result.test_cases_skipped > 0 && (
                <div className="text-xs text-gray-500 mt-1">({result.test_cases_skipped} skipped)</div>
              )}
            </div>
            <div className="bg-gray-50 p-4 rounded-lg">
              <div className="text-sm text-gray-600">Records Uploaded</div>
              <div className="text-lg font-semibold text-gray-800">{result.records_uploaded || 0}</div>
            </div>
          </div>

          <div className="p-4 bg-blue-50 rounded-lg border border-blue-200">
            <p className="text-sm text-blue-800">{result.message}</p>
          </div>

          <div className="mt-4 p-4 bg-green-50 rounded-lg border border-green-200">
            <div className="flex items-center mb-2">
              <Info className="h-5 w-5 text-green-600 mr-2" />
              <span className="font-semibold text-green-800">Next Steps</span>
            </div>
            <p className="text-sm text-green-700">
              Your data has been successfully indexed in <strong>{result.index_name}</strong>. You can now:
            </p>
            <ol className="list-decimal list-inside text-sm text-green-700 mt-2 space-y-1">
              <li>Go to <strong>Duplication Analysis</strong> (in the same 'Test Amplifier' tab)</li>
              <li>Select index: <strong>{result.index_name}</strong></li>
              <li>Run cosine similarity analysis on the pulled test cases</li>
            </ol>
          </div>
        </div>
      )}

      {error && (
        <div className="bg-white rounded-lg shadow-md p-6 mb-6">
          <div className="flex items-center text-red-600">
            <AlertCircle className="h-5 w-5 mr-2" />
            <span className="font-semibold">Error</span>
          </div>
          <p className="text-sm text-red-700 mt-2">{error}</p>
        </div>
      )}

      {toast.show && (
        <Toast
          message={toast.message}
          type={toast.type}
          onClose={() => setToast({ message: '', type: '', show: false })}
        />
      )}
    </div>
  )
}

export default SyncJiraData

