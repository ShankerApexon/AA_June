import { useCallback, useRef, useState } from 'react'
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  CheckCircle,
  ChevronDown,
  ChevronUp,
  ChevronsDown,
  ChevronsUp,
  Download,
  Loader,
  Plus,
  RefreshCw,
  Sparkles,
  Trash2,
  Upload,
} from 'lucide-react'
import { API_BASE_URL } from '../../config'
import logger from '../../utils/logger'

const MAX_ZIP_BYTES = 50 * 1024 * 1024

const FRAMEWORKS = [
  { id: 'playwright_typescript', label: 'Playwright TypeScript', lang: 'TypeScript' },
  { id: 'playwright_javascript', label: 'Playwright JavaScript', lang: 'JavaScript' },
  { id: 'playwright_java', label: 'Playwright Java', lang: 'Java' },
  { id: 'playwright_python', label: 'Playwright Python', lang: 'Python' },
  { id: 'playwright_csharp', label: 'Playwright C#', lang: 'C#' },
  { id: 'selenium_java', label: 'Selenium Java', lang: 'Java' },
  { id: 'cypress_js', label: 'Cypress', lang: 'JavaScript' },
  { id: 'webdriverio_js', label: 'WebdriverIO', lang: 'JavaScript' },
  { id: 'qaf_selenium', label: 'QAF / Selenium', lang: 'Java' },
]

const SOURCE_FRAMEWORKS = FRAMEWORKS
const TARGET_FRAMEWORKS = FRAMEWORKS

const CATEGORY_OPTIONS = ['setup', 'config', 'language', 'pom', 'tests', 'bdd', 'cleanup']

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function generateTaskId() {
  return `t${Date.now()}${Math.floor(Math.random() * 1000)}`
}

export default function FrameworkMigration() {
  const [step, setStep] = useState('select')
  const [sourceFramework, setSourceFramework] = useState(null)
  const [targetFramework, setTargetFramework] = useState(null)
  const [zipFile, setZipFile] = useState(null)
  const [isDragging, setIsDragging] = useState(false)
  const [error, setError] = useState(null)
  const [sessionId, setSessionId] = useState(null)
  const [inventory, setInventory] = useState({})
  const [plan, setPlan] = useState([])
  const [analyzerNotes, setAnalyzerNotes] = useState([])
  const [resultBlob, setResultBlob] = useState(null)
  const [summary, setSummary] = useState('')
  const [notes, setNotes] = useState([])
  const [fileCount, setFileCount] = useState(0)
  const [summaryOpen, setSummaryOpen] = useState(true)
  const [notesOpen, setNotesOpen] = useState(false)
  const [inventoryOpen, setInventoryOpen] = useState(true)
  const fileInputRef = useRef(null)

  const sourceLabel = SOURCE_FRAMEWORKS.find((f) => f.id === sourceFramework)?.label || ''
  const targetLabel = TARGET_FRAMEWORKS.find((f) => f.id === targetFramework)?.label || ''

  const resetAll = () => {
    setStep('select')
    setSourceFramework(null)
    setTargetFramework(null)
    setZipFile(null)
    setError(null)
    setSessionId(null)
    setInventory({})
    setPlan([])
    setAnalyzerNotes([])
    setResultBlob(null)
    setSummary('')
    setNotes([])
    setFileCount(0)
    setSummaryOpen(true)
    setNotesOpen(false)
    setInventoryOpen(true)
  }

  const validateZip = (file) => {
    if (!file) return 'No file selected'
    if (!file.name.toLowerCase().endsWith('.zip')) return 'Only .zip files are supported'
    if (file.size > MAX_ZIP_BYTES) return `File exceeds 50 MB limit (${formatBytes(file.size)})`
    return null
  }

  const handleFile = (file) => {
    const err = validateZip(file)
    if (err) {
      logger.warn('[UI] ERROR', { message: String(err) }, { component: 'FrameworkMigration.jsx' })
      setError(err)
      return
    }
    setError(null)
    setZipFile(file)
  }

  const handleDrop = useCallback((e) => {
    e.preventDefault()
    setIsDragging(false)
    const file = e.dataTransfer.files[0]
    if (file) handleFile(file)
  }, [])

    logger.info('Running framework analyzer', null, { component: 'FrameworkMigration.jsx', action: 'runAnalyzer' })
  const runAnalyzer = async () => {
    setError(null)
    setStep('analyzing')
    const email = localStorage.getItem('username') || ''
    const token = localStorage.getItem('assurealpha_token')
    const formData = new FormData()
    formData.append('project_zip', zipFile)
    formData.append('source_framework', sourceFramework)
    formData.append('target_framework', targetFramework)
    formData.append('email', email)

    try {
      const response = await fetch(`${API_BASE_URL}/api/framework-migrate/analyze`, {
        method: 'POST',
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        body: formData,
        signal: AbortSignal.timeout(600_000),
      })

      if (!response.ok) {
        let detail = `Analysis failed (${response.status})`
        try {
          const body = await response.json()
          if (body.detail) detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
        } catch {
          try {
            detail = await response.text()
          } catch {
            /* ignore */
          }
        }
        throw new Error(detail)
      }

      const data = await response.json()
      setSessionId(data.session_id)
      setInventory(data.inventory || {})
      const incomingPlan = Array.isArray(data.plan) ? data.plan : []
      setPlan(
        incomingPlan.map((t, i) => ({
          id: t.id || `t${i + 1}`,
          title: t.title || `Task ${i + 1}`,
          description: t.description || '',
          category: (t.category || 'tests').toLowerCase(),
          include: t.include !== false,
        }))
      )
      setAnalyzerNotes(Array.isArray(data.notes) ? data.notes : [])
      setStep('plan_review')
    } catch (err) {
      logger.warn('[UI] ERROR', { message: String(err.message || 'Analysis failed') }, { component: 'FrameworkMigration.jsx' })
      setError(err.message || 'Analysis failed')
      setStep('select')
    }
  }

    logger.info('Running framework execution', null, { component: 'FrameworkMigration.jsx', action: 'runExecution' })
  const runExecution = async () => {
    setError(null)
    setStep('executing')
    const email = localStorage.getItem('username') || ''
    const token = localStorage.getItem('assurealpha_token')

    try {
      const response = await fetch(`${API_BASE_URL}/api/framework-migrate/execute`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({
          session_id: sessionId,
          email,
          plan,
        }),
        signal: AbortSignal.timeout(600_000),
      })

      if (!response.ok) {
        let detail = `Migration failed (${response.status})`
        try {
          const body = await response.json()
          if (body.detail) detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
        } catch {
          try {
            detail = await response.text()
          } catch {
            /* ignore */
          }
        }
        throw new Error(detail)
      }

      const blob = await response.blob()
      const metaHeader = response.headers.get('X-Migration-Metadata')
      let meta = { summary: '', notes: [], file_count: 0 }
      if (metaHeader) {
        try {
          meta = JSON.parse(atob(metaHeader))
        } catch {
          /* ignore */
        }
      }

      setResultBlob(blob)
      setSummary(meta.summary || meta.migration_summary || '')
      setNotes(Array.isArray(meta.notes) ? meta.notes : [])
      setFileCount(meta.file_count ?? 0)
      setStep('result')
    } catch (err) {
      logger.warn('[UI] ERROR', { message: String(err.message || 'Migration failed') }, { component: 'FrameworkMigration.jsx' })
      setError(err.message || 'Migration failed')
      setStep('plan_review')
    }
  }

  const buildDownloadName = () => {
    const original = zipFile?.name || 'migrated_project.zip'
    const base = original.toLowerCase().endsWith('.zip') ? original.slice(0, -4) : original
    const safeBase = base.replace(/[\\/:*?"<>|]/g, '_').trim() || 'migrated_project'
    return `${safeBase}_${targetFramework}.zip`
  }

  const downloadResult = () => {
    if (!resultBlob) return
    const url = window.URL.createObjectURL(resultBlob)
    const a = document.createElement('a')
    a.href = url
    a.download = buildDownloadName()
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    window.URL.revokeObjectURL(url)
  }

  const updateTask = (id, patch) => {
    setPlan((prev) => prev.map((t) => (t.id === id ? { ...t, ...patch } : t)))
  }

  const removeTask = (id) => {
    setPlan((prev) => prev.filter((t) => t.id !== id))
  }

  const moveTask = (id, dir) => {
    setPlan((prev) => {
      const idx = prev.findIndex((t) => t.id === id)
      if (idx === -1) return prev
      const newIdx = dir === 'up' ? idx - 1 : idx + 1
      if (newIdx < 0 || newIdx >= prev.length) return prev
      const next = [...prev]
      const [item] = next.splice(idx, 1)
      next.splice(newIdx, 0, item)
      return next
    })
  }

  const addTask = () => {
    setPlan((prev) => [
      ...prev,
      {
        id: generateTaskId(),
        title: 'New task',
        description: '',
        category: 'tests',
        include: true,
      },
    ])
  }

  const goBackToSelect = async () => {
    if (sessionId) {
      const token = localStorage.getItem('assurealpha_token')
      try {
        await fetch(`${API_BASE_URL}/api/framework-migrate/session/${sessionId}`, {
          method: 'DELETE',
          headers: token ? { Authorization: `Bearer ${token}` } : {},
        })
      } catch {
        /* ignore */
      }
    }
    setSessionId(null)
    setInventory({})
    setPlan([])
    setAnalyzerNotes([])
    setError(null)
    setStep('select')
  }

  const canProceedSelect = sourceFramework && targetFramework
  const canProceedUpload = zipFile && !error
  const includedCount = plan.filter((t) => t.include).length

  return (
    <div className="max-w-5xl mx-auto">
      <h2 className="text-3xl font-bold text-gray-800 mb-2">Framework Migration</h2>
      <p className="text-gray-600 mb-8">
        AI analyzes your project, proposes a migration plan you can edit, then executes the approved plan.
      </p>

      {error && (
        <div className="mb-6 flex items-start gap-3 p-4 rounded-lg bg-red-50 border border-red-200 text-red-800">
          <AlertCircle className="w-5 h-5 shrink-0 mt-0.5" />
          <p className="text-sm">{error}</p>
        </div>
      )}

      {step === 'select' && (
        <div className="space-y-8">
          <div className="grid md:grid-cols-2 gap-6">
            <div>
              <label htmlFor="source-framework" className="block text-sm font-semibold text-gray-800 mb-2">
                Source Framework
              </label>
              <select
                id="source-framework"
                value={sourceFramework || ''}
                onChange={(e) => setSourceFramework(e.target.value || null)}
                className="w-full px-3 py-2.5 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary text-sm text-gray-800 font-medium bg-white"
              >
                <option value="">Select source framework</option>
                {SOURCE_FRAMEWORKS.map((fw) => (
                  <option key={fw.id} value={fw.id}>
                    {fw.label} ({fw.lang})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="target-framework" className="block text-sm font-semibold text-gray-800 mb-2">
                Target Framework
              </label>
              <select
                id="target-framework"
                value={targetFramework || ''}
                onChange={(e) => setTargetFramework(e.target.value || null)}
                className="w-full px-3 py-2.5 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary text-sm text-gray-800 font-medium bg-white"
              >
                <option value="">Select target framework</option>
                {TARGET_FRAMEWORKS.map((fw) => (
                  <option key={fw.id} value={fw.id}>
                    {fw.label} ({fw.lang})
                  </option>
                ))}
              </select>
            </div>
          </div>

          {canProceedSelect ? (
            <div className="space-y-4">
              <h3 className="text-sm font-semibold text-gray-800">Upload Project ZIP</h3>
              <div
                role="button"
                tabIndex={0}
                onDragOver={(e) => {
                  e.preventDefault()
                  setIsDragging(true)
                }}
                onDragLeave={() => setIsDragging(false)}
                onDrop={handleDrop}
                onClick={() => fileInputRef.current?.click()}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') fileInputRef.current?.click()
                }}
                className={`flex justify-center px-6 pt-8 pb-8 border-2 border-dashed rounded-lg transition-colors cursor-pointer ${
                  isDragging ? 'border-primary bg-purple-50' : 'border-gray-300 hover:border-primary hover:bg-gray-50'
                }`}
              >
                <div className="space-y-2 text-center pointer-events-none">
                  <Upload className={`mx-auto h-12 w-12 ${isDragging ? 'text-primary' : 'text-gray-400'}`} />
                  <p className="text-sm text-gray-600">Drag and drop file here</p>
                  <p className="text-xs text-gray-500">Limit 50MB per file. (.zip)</p>
                  {zipFile && (
                    <div className="text-sm text-green-600 font-medium mt-2">
                      <p> Selected: {zipFile.name}</p>
                      <p className={`text-xs ${(zipFile.size / (1024 * 1024)) <= 50 ? 'text-green-600' : 'text-blue-600'}`}>
                        File Size: {(zipFile.size / (1024 * 1024)).toFixed(2)} MB
                      </p>
                    </div>
                  )}
                </div>
                <input
                  ref={fileInputRef}
                  id="framework-migration-file-upload"
                  name="framework-migration-file-upload"
                  type="file"
                  className="sr-only"
                  accept=".zip"
                  onChange={(e) => {
                    const file = e.target.files[0]
                    if (file) handleFile(file)
                  }}
                />
              </div>
            </div>
          ) : (
            <div className="rounded-lg border border-dashed border-gray-200 bg-gray-50 px-6 py-8 text-center">
              <p className="text-sm text-gray-500">
                Select both source and target frameworks to upload your project ZIP.
              </p>
            </div>
          )}

          <div className="flex justify-end">
            <button
              type="button"
              disabled={!canProceedSelect || !canProceedUpload}
              onClick={runAnalyzer}
              className="flex items-center gap-2 px-6 py-2.5 rounded-lg bg-primary text-white font-medium disabled:opacity-50 disabled:cursor-not-allowed hover:bg-purple-700 transition-colors"
            >
              <Sparkles className="w-4 h-4" />
              Analyze Project
            </button>
          </div>
        </div>
      )}

      {step === 'analyzing' && (
        <div className="flex flex-col items-center justify-center py-20">
          <Loader className="w-12 h-12 text-primary animate-spin mb-4" />
          <p className="text-lg font-medium text-gray-800">Analyzing your project...</p>
          <p className="text-sm text-gray-500 mt-2">
            The analyzer is reviewing your code and drafting a migration plan.
          </p>
        </div>
      )}

      {step === 'plan_review' && (
        <div className="space-y-6">
          <div className="rounded-xl border border-gray-200 overflow-hidden">
            <button
              type="button"
              onClick={() => setInventoryOpen(!inventoryOpen)}
              className="w-full flex items-center justify-between px-4 py-3 bg-gray-50 text-left font-medium text-gray-800"
            >
              <span>Project Inventory</span>
              {inventoryOpen ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
            </button>
            {inventoryOpen && (
              <div className="p-4 grid md:grid-cols-2 gap-3 text-sm bg-white">
                <div>
                  <p className="text-xs uppercase text-gray-500">Source</p>
                  <p className="text-gray-800">{sourceLabel}</p>
                </div>
                <div>
                  <p className="text-xs uppercase text-gray-500">Target</p>
                  <p className="text-gray-800">{targetLabel}</p>
                </div>
                {inventory.detected_source && (
                  <div>
                    <p className="text-xs uppercase text-gray-500">Detected stack</p>
                    <p className="text-gray-800">{inventory.detected_source}</p>
                  </div>
                )}
                {inventory.language && (
                  <div>
                    <p className="text-xs uppercase text-gray-500">Language</p>
                    <p className="text-gray-800">{inventory.language}</p>
                  </div>
                )}
                {inventory.test_framework && (
                  <div>
                    <p className="text-xs uppercase text-gray-500">Test framework</p>
                    <p className="text-gray-800">{inventory.test_framework}</p>
                  </div>
                )}
                {inventory.file_count !== undefined && (
                  <div>
                    <p className="text-xs uppercase text-gray-500">Source files</p>
                    <p className="text-gray-800">{inventory.file_count}</p>
                  </div>
                )}
                {Array.isArray(inventory.patterns) && inventory.patterns.length > 0 && (
                  <div className="md:col-span-2">
                    <p className="text-xs uppercase text-gray-500">Patterns</p>
                    <p className="text-gray-800">{inventory.patterns.join(', ')}</p>
                  </div>
                )}
                {Array.isArray(inventory.dependencies) && inventory.dependencies.length > 0 && (
                  <div className="md:col-span-2">
                    <p className="text-xs uppercase text-gray-500">Dependencies</p>
                    <p className="text-gray-800">{inventory.dependencies.join(', ')}</p>
                  </div>
                )}
                {Array.isArray(inventory.configs) && inventory.configs.length > 0 && (
                  <div className="md:col-span-2">
                    <p className="text-xs uppercase text-gray-500">Configs</p>
                    <p className="text-gray-800">{inventory.configs.join(', ')}</p>
                  </div>
                )}
              </div>
            )}
          </div>

          <div>
            <div className="flex items-center justify-between mb-3">
              <div>
                <h3 className="text-lg font-semibold text-gray-800">Migration Plan</h3>
                <p className="text-xs text-gray-500">
                  {includedCount} of {plan.length} task(s) included. Edit, reorder, add, or remove tasks before execution.
                </p>
              </div>
              <button
                type="button"
                onClick={addTask}
                className="flex items-center gap-1 px-3 py-1.5 text-sm font-medium text-primary border border-primary rounded-lg hover:bg-purple-50"
              >
                <Plus className="w-4 h-4" />
                Add Task
              </button>
            </div>

            {plan.length === 0 ? (
              <div className="rounded-lg border border-dashed border-gray-200 bg-gray-50 px-6 py-8 text-center">
                <p className="text-sm text-gray-500">
                  No plan tasks. Add at least one task or re-run the analyzer.
                </p>
              </div>
            ) : (
              <ul className="space-y-3">
                {plan.map((task, idx) => (
                  <li
                    key={task.id}
                    className={`rounded-lg border p-4 ${task.include ? 'border-gray-200 bg-white' : 'border-gray-200 bg-gray-50 opacity-70'}`}
                  >
                    <div className="flex items-start gap-3">
                      <input
                        type="checkbox"
                        checked={task.include}
                        onChange={(e) => updateTask(task.id, { include: e.target.checked })}
                        className="mt-1 w-4 h-4 text-primary focus:ring-primary"
                        aria-label={`Include ${task.title}`}
                      />
                      <div className="flex-1 space-y-2">
                        <div className="flex items-center gap-2">
                          <span className="text-xs font-mono text-gray-400">#{idx + 1}</span>
                          <input
                            type="text"
                            value={task.title}
                            onChange={(e) => updateTask(task.id, { title: e.target.value })}
                            className="flex-1 px-2 py-1 text-sm font-medium text-gray-800 border border-transparent rounded hover:border-gray-200 focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary bg-transparent"
                          />
                          <select
                            value={task.category}
                            onChange={(e) => updateTask(task.id, { category: e.target.value })}
                            className="text-xs px-2 py-1 border border-gray-200 rounded text-gray-600 bg-white"
                          >
                            {CATEGORY_OPTIONS.map((c) => (
                              <option key={c} value={c}>
                                {c}
                              </option>
                            ))}
                          </select>
                        </div>
                        <textarea
                          value={task.description}
                          onChange={(e) => updateTask(task.id, { description: e.target.value })}
                          rows={2}
                          placeholder="Description"
                          className="w-full px-2 py-1 text-sm text-gray-700 border border-transparent rounded hover:border-gray-200 focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary bg-transparent resize-y"
                        />
                      </div>
                      <div className="flex flex-col items-center gap-1">
                        <button
                          type="button"
                          onClick={() => moveTask(task.id, 'up')}
                          disabled={idx === 0}
                          className="p-1 text-gray-400 hover:text-gray-700 disabled:opacity-30 disabled:cursor-not-allowed"
                          aria-label="Move up"
                        >
                          <ChevronsUp className="w-4 h-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => moveTask(task.id, 'down')}
                          disabled={idx === plan.length - 1}
                          className="p-1 text-gray-400 hover:text-gray-700 disabled:opacity-30 disabled:cursor-not-allowed"
                          aria-label="Move down"
                        >
                          <ChevronsDown className="w-4 h-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => removeTask(task.id)}
                          className="p-1 text-gray-400 hover:text-red-600"
                          aria-label="Remove task"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>

          {analyzerNotes.length > 0 && (
            <div className="rounded-lg border border-yellow-200 bg-yellow-50 p-4">
              <p className="text-sm font-semibold text-yellow-900 mb-2">Analyzer notes</p>
              <ul className="list-disc list-inside text-sm text-yellow-900 space-y-1">
                {analyzerNotes.map((n, i) => (
                  <li key={i}>{n}</li>
                ))}
              </ul>
            </div>
          )}

          <div className="flex justify-between">
            <button
              type="button"
              onClick={goBackToSelect}
              className="flex items-center gap-1 px-4 py-2 text-gray-600 hover:text-gray-800"
            >
              <ArrowLeft className="w-4 h-4" />
              Back
            </button>
            <button
              type="button"
              onClick={runExecution}
              disabled={includedCount === 0}
              className="flex items-center gap-2 px-6 py-2.5 rounded-lg bg-primary text-white font-medium disabled:opacity-50 disabled:cursor-not-allowed hover:bg-purple-700 transition-colors"
            >
              Begin Migration
              <ArrowRight className="w-4 h-4" />
            </button>
          </div>
        </div>
      )}

      {step === 'executing' && (
        <div className="flex flex-col items-center justify-center py-20">
          <Loader className="w-12 h-12 text-primary animate-spin mb-4" />
          <p className="text-lg font-medium text-gray-800">Migration in progress...</p>
          <p className="text-sm text-gray-500 mt-2">
            Executing the approved plan. This may take several minutes for large projects.
          </p>
        </div>
      )}

      {step === 'result' && (
        <div className="space-y-6">
          <div className="flex items-center gap-3 p-4 rounded-lg bg-green-50 border border-green-200">
            <CheckCircle className="w-6 h-6 text-green-600 shrink-0" />
            <div>
              <p className="font-semibold text-green-800">Migration complete</p>
              <p className="text-sm text-green-700">{fileCount} file(s) in output ZIP</p>
            </div>
          </div>

          <button
            type="button"
            onClick={downloadResult}
            className="flex items-center gap-2 px-6 py-3 rounded-lg bg-primary text-white font-medium hover:bg-purple-700 transition-colors"
          >
            <Download className="w-5 h-5" />
            Download Migrated Project
          </button>

          {summary && (
            <div className="rounded-lg border border-gray-200 overflow-hidden">
              <button
                type="button"
                onClick={() => setSummaryOpen(!summaryOpen)}
                className="w-full flex items-center justify-between px-4 py-3 bg-gray-50 text-left font-medium text-gray-800"
              >
                Migration Summary
                {summaryOpen ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
              </button>
              {summaryOpen && (
                <pre className="p-4 text-sm text-gray-700 whitespace-pre-wrap overflow-x-auto max-h-96 overflow-y-auto bg-white">
                  {summary}
                </pre>
              )}
            </div>
          )}

          {notes.length > 0 && (
            <div className="rounded-lg border border-gray-200 overflow-hidden">
              <button
                type="button"
                onClick={() => setNotesOpen(!notesOpen)}
                className="w-full flex items-center justify-between px-4 py-3 bg-gray-50 text-left font-medium text-gray-800"
              >
                Notes ({notes.length})
                {notesOpen ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
              </button>
              {notesOpen && (
                <ul className="p-4 space-y-2 list-disc list-inside text-sm text-gray-700 bg-white">
                  {notes.map((note, i) => (
                    <li key={i}>{note}</li>
                  ))}
                </ul>
              )}
            </div>
          )}

          <button
            type="button"
            onClick={resetAll}
            className="flex items-center gap-2 px-4 py-2 text-primary hover:text-purple-700 font-medium"
          >
            <RefreshCw className="w-4 h-4" />
            Start New Migration
          </button>
        </div>
      )}
    </div>
  )
}
