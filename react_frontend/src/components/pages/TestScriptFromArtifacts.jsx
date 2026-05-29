// src/components/TestScriptFromArtifacts.jsx

import { useState } from 'react'
import { API_BASE_URL } from '../../config'
import AutomationProgress from '../AutomationProgress'
import QafAutomationProgress from '../QafAutomationProgress'
import logger from '../../utils/logger'

const downloadFun = (blob, downloadFileName) => {
  const zipBlob = new Blob([blob], { type: 'application/zip' })
  const url = window.URL.createObjectURL(zipBlob)
  const a = document.createElement('a')
  a.href = url
  const filename = downloadFileName.endsWith('.zip') ? downloadFileName : `${downloadFileName}.zip`
  a.download = filename
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  window.URL.revokeObjectURL(url)
}

export default function TestScriptFromArtifacts() {
  const [btnDisables, setBtnDisables] = useState([true])
  const [swaggerUrls, setSwaggerUrls] = useState([''])
  const [repoUrls, setRepoUrls] = useState([''])
  const [repoTokens, setRepoTokens] = useState([''])
  const [includeSwaggerOps, setIncludeSwaggerOps] = useState([false])
  const [sessionIds, setSessionIds] = useState([null])
  const [showProgress, setShowProgress] = useState([false])
  const [frameworks, setFrameworks] = useState([null]) // Track selected framework per row
  const [automationScriptType, setAutomationScriptType] = useState(['ui']) // 'ui' | 'api' | 'perf'
  const [qafRepoOpen, setQafRepoOpen] = useState([false])
  const [runCompleted, setRunCompleted] = useState([false])
  const [downloadTriggered, setDownloadTriggered] = useState([false])
  const [downloadedSessionIds, setDownloadedSessionIds] = useState([null])

  const [authRequired, setAuthRequired] = useState([false])
  const [authCredentials, setAuthCredentials] = useState([{ username: '', password: '' }])
  const [bddMode, setBddMode] = useState([false])

  // HAR upload mode state
  const [apiTestMode, setApiTestMode] = useState(['swagger']) // 'swagger', 'har', or 'manual_perf' per row
  const [harFiles, setHarFiles] = useState([null]) // Store HAR file per row

  const resetWorkflowStateForRow = (i, nextFramework = null) => {
    const newSessionIds = [...sessionIds]
    const newShowProgress = [...showProgress]
    const newFrameworks = [...frameworks]
    const newRunCompleted = [...runCompleted]
    const newDownloadTriggered = [...downloadTriggered]
    const newDownloadedSessionIds = [...downloadedSessionIds]

    newSessionIds[i] = null
    newShowProgress[i] = false
    newFrameworks[i] = nextFramework
    newRunCompleted[i] = false
    newDownloadTriggered[i] = false
    newDownloadedSessionIds[i] = null

    setSessionIds(newSessionIds)
    setShowProgress(newShowProgress)
    setFrameworks(newFrameworks)
    setRunCompleted(newRunCompleted)
    setDownloadTriggered(newDownloadTriggered)
    setDownloadedSessionIds(newDownloadedSessionIds)
  }

  const updateFileName = async (i) => {
    const fileInput = document.getElementsByClassName('fileInput')[i]
    if (fileInput.files[0]) {
      btnDisables[i] = false
      setBtnDisables([...btnDisables])
      // Don't auto-initialize workflow on file upload - wait for button click
    } else {
      btnDisables[i] = true
      setBtnDisables([...btnDisables])
      const newSessionIds = [...sessionIds]
      const newShowProgress = [...showProgress]
      const newRunCompleted = [...runCompleted]
      const newDownloadTriggered = [...downloadTriggered]
      const newDownloadedSessionIds = [...downloadedSessionIds]
      newSessionIds[i] = null
      newShowProgress[i] = false
      newRunCompleted[i] = false
      newDownloadTriggered[i] = false
      newDownloadedSessionIds[i] = null
      setSessionIds(newSessionIds)
      setShowProgress(newShowProgress)
      setRunCompleted(newRunCompleted)
      setDownloadTriggered(newDownloadTriggered)
      setDownloadedSessionIds(newDownloadedSessionIds)
    }
  }

  const runWorkflow = async (i, framework) => {
    const file = document.getElementsByClassName(`fileInput`)[i].files[0]
    if (!file) {
      alert('Please select a file first')
      return
    }

    const typearray = file.name.split('.')
    const type = typearray[typearray.length - 1]
    if (type !== 'docx' && type !== 'doc' && type !== 'xls' && type !== 'xlsx' && type !== 'json') {
      alert('INVALID format! \nPlease upload a file in .doc/.docx/.xls/.xlsx/.json format only.')
      return
    }

    const url = swaggerUrls[i]?.trim() || ''
    const email = localStorage.getItem('username') || ''

    let sessionId = sessionIds[i]

    if (frameworks[i] && frameworks[i] !== framework) {
      resetWorkflowStateForRow(i, framework)
      sessionId = null
    }

    document.getElementsByClassName('fileInput')[i].disabled = true
    btnDisables[i] = true
    setBtnDisables([...btnDisables])
    document.getElementsByClassName('loader')[i].style.display = 'block'
    const newRunCompleted = [...runCompleted]
    newRunCompleted[i] = false
    setRunCompleted(newRunCompleted)
    const newDownloadTriggered = [...downloadTriggered]
    const newDownloadedSessionIds = [...downloadedSessionIds]
    newDownloadTriggered[i] = false
    newDownloadedSessionIds[i] = null
    setDownloadTriggered(newDownloadTriggered)
    setDownloadedSessionIds(newDownloadedSessionIds)

    if (!sessionId) {
      try {
        const initFormData = new FormData()
        initFormData.append('email', email)
        initFormData.append('framework', framework)

        const initResponse = await fetch(`${API_BASE_URL}/api/workflow/init`, {
          method: 'POST',
          body: initFormData,
          headers: {
            'Authorization': `Bearer ${localStorage.getItem('assurealpha_token')}`
          },
          credentials: 'include',
        })

        if (!initResponse.ok) {
          const errorData = await initResponse.json().catch(() => ({ detail: 'Unknown error' }))
          throw new Error(errorData.detail || `Failed to initialize workflow: ${initResponse.status}`)
        }

        const initData = await initResponse.json()
        sessionId = initData.session_id

        if (sessionId) {
          const newSessionIds = [...sessionIds]
          const newShowProgress = [...showProgress]
          const newFrameworks = [...frameworks]
          newSessionIds[i] = sessionId
          newShowProgress[i] = true
          newFrameworks[i] = framework
          setSessionIds(newSessionIds)
          setShowProgress(newShowProgress)
          setFrameworks(newFrameworks)
        }
      } catch (error) {
        logger.error('Error initializing workflow:', { error: String(error) }, { component: 'TestScriptFromArtifacts.jsx' })
        throw error
      }
    }

    try {
      const formData = new FormData()
      formData.append('document', file)

      const frameworkZipFile = document.getElementsByClassName('frameworkZipInput')[i]?.files[0]
      if (frameworkZipFile) {
        formData.append('framework_structure_zip', frameworkZipFile)
      }

      const repoUrl = (repoUrls[i] || '').trim()
      const repoToken = (repoTokens[i] || '').trim()
      if (repoUrl) {
        formData.append('repo_url', repoUrl)
      }
      if (repoToken) {
        formData.append('repo_token', repoToken)
      }

      // Handle HAR file for jmeter_har workflow
      if (framework === 'jmeter_har' && harFiles[i]) {
        formData.append('har_file', harFiles[i])
      }

      // Send URL based on framework type
      if (url) {
        if (framework === 'api' || framework === 'swagger' || framework === 'swagger_api' || framework === 'swagger_playwright' || framework === 'cypress_api' || framework === 'jmeter' || framework === 'jmeter_har') {
          formData.append('swagger_uri', url)
        } else {
          formData.append('application_url', url)
        }
      }
      if (apiTestMode[i] === 'swagger' && includeSwaggerOps[i]) {
        formData.append('include_swagger_ops', 'true')
      }
      if (apiTestMode[i] === 'swagger' && authRequired[i]) {
        formData.append('auth_username', authCredentials[i].username)
        formData.append('auth_password', authCredentials[i].password)
      }
      if (bddMode[i]) {
        formData.append('bdd_mode', 'true')
      }

      formData.append('framework', framework)
      formData.append('email', email)
      formData.append('session_id', sessionId)

      const response = await fetch(`${API_BASE_URL}/api/workflow/start`, {
        method: 'POST',
        body: formData,
        headers: {
          'Authorization': `Bearer ${localStorage.getItem('assurealpha_token')}`
        },
        credentials: 'include',
      })

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({ detail: 'Unknown error' }))
        throw new Error(errorData.detail || `HTTP error! status: ${response.status}`)
      }

      const startData = await response.json()
      logger.info('Workflow started:', startData, { component: 'TestScriptFromArtifacts.jsx' })

      const newSessionIds = [...sessionIds]
      const newShowProgress = [...showProgress]
      const newFrameworks = [...frameworks]
      newSessionIds[i] = startData.session_id || sessionId
      newShowProgress[i] = true
      newFrameworks[i] = framework
      setSessionIds(newSessionIds)
      setShowProgress(newShowProgress)
      setFrameworks(newFrameworks)

      const loaderElements = document.getElementsByClassName('loader')
      if (loaderElements[i]) {
        loaderElements[i].style.display = 'none'
      }

    } catch (error) {
      logger.error('Error:', { error: String(error) }, { component: 'TestScriptFromArtifacts.jsx' })
      const loaderElements = document.getElementsByClassName('loader')
      if (loaderElements[i]) {
        loaderElements[i].style.display = 'none'
      }
      alert(`Error in workflow: ${error.message}`)
    }
  }

  const handleWorkflowComplete = async (i) => {
    const sessionId = sessionIds[i]
    const email = localStorage.getItem('username') || ''
    const file = document.getElementsByClassName(`fileInput`)[i]?.files[0]

    if (!sessionId) return
    if (downloadTriggered[i] && downloadedSessionIds[i] === sessionId) return

    try {
      const statusRes = await fetch(
        `${API_BASE_URL}/api/workflow/status/${sessionId}?email=${encodeURIComponent(email)}`,
        {
          headers: {
            Authorization: `Bearer ${localStorage.getItem('assurealpha_token')}`,
          },
          credentials: 'include',
        }
      )
      if (statusRes.ok) {
        const statusData = await statusRes.json()
        if (statusData.status === 'failed') {
          const errMsg = statusData.error || statusData.message || 'Workflow failed'
          logger.error('Workflow failed', { error: String(errMsg) }, { component: 'TestScriptFromArtifacts.jsx' })
          alert(errMsg)
          return
        }
      }
    } catch (statusErr) {
      logger.warn('Could not verify workflow status before download', { error: String(statusErr) }, { component: 'TestScriptFromArtifacts.jsx' })
    }

    logger.info('Workflow completed, downloading result', null, { component: 'TestScriptFromArtifacts.jsx', action: 'handleWorkflowComplete' })

    const newDownloadTriggered = [...downloadTriggered]
    const newDownloadedSessionIds = [...downloadedSessionIds]
    newDownloadTriggered[i] = true
    newDownloadedSessionIds[i] = sessionId
    setDownloadTriggered(newDownloadTriggered)
    setDownloadedSessionIds(newDownloadedSessionIds)

    const maxRetries = 10
    const retryDelay = 3002

    for (let attempt = 0; attempt < maxRetries; attempt++) {
      try {
        const response = await fetch(
          `${API_BASE_URL}/api/workflow/download/${sessionId}?email=${encodeURIComponent(email)}`,
          { 
            headers: {
              'Authorization': `Bearer ${localStorage.getItem('assurealpha_token')}`
            },
            credentials: 'include' 
          }
        )

        if (response.status === 202) {
          logger.info(`Download not ready yet, retrying in ${retryDelay / 1000}s (attempt ${attempt + 1}/${maxRetries})`, null, { component: 'TestScriptFromArtifacts.jsx' })
          await new Promise(resolve => setTimeout(resolve, retryDelay))
          continue
        }

        if (response.status === 404 && attempt < maxRetries - 1) {
          logger.info(`Download not found yet, retrying in ${retryDelay / 1000}s (attempt ${attempt + 1}/${maxRetries})`, null, { component: 'TestScriptFromArtifacts.jsx' })
          await new Promise(resolve => setTimeout(resolve, retryDelay))
          continue
        }

        if (!response.ok) {
          const errorData = await response.json().catch(() => ({ detail: 'Unknown error' }))
          throw new Error(errorData.detail || `HTTP error! status: ${response.status}`)
        }

        let downloadFilename = file?.name?.split('.')[0] || 'test_scripts'
        const contentDisposition = response.headers.get('Content-Disposition')
        if (contentDisposition) {
          const filenameMatch = contentDisposition.match(/filename[^;=\n]*=((['"]).*?\2|[^;\n]*)/)
          if (filenameMatch && filenameMatch[1]) {
            downloadFilename = filenameMatch[1].replace(/['"]/g, '')
          }
        }

        const blob = await response.blob()
        downloadFun(blob, downloadFilename)

        const messageDiv1Elements = document.getElementsByClassName('messageDiv1')
        const messageDiv2Elements = document.getElementsByClassName('messageDiv2')
        const loopDiv = document.getElementById('loopDiv')

        if (messageDiv1Elements[i]) {
          messageDiv1Elements[i].innerHTML =
            'Workflow completed successfully!<br>Your test suite with locators and execution results is ready.'
        }
        if (messageDiv2Elements[i]) {
          messageDiv2Elements[i].innerHTML =
            `<b>TIPS</b>: <i>Kindly access the Test Suite at ${downloadFilename}.zip in your downloads folder<br>` +
            'The ZIP includes test scripts, locator maps, and execution results.</i>'
        }
        if (loopDiv) {
          loopDiv.style.display = 'block'
        }
        const newRunCompleted = [...runCompleted]
        newRunCompleted[i] = true
        setRunCompleted(newRunCompleted)
        return
      } catch (error) {
        logger.error('Error downloading result:', { error: String(error) }, { component: 'TestScriptFromArtifacts.jsx' })
        if (attempt < maxRetries - 1) {
          await new Promise(resolve => setTimeout(resolve, retryDelay))
          continue
        }
        const resetDownloadTriggered = [...downloadTriggered]
        const resetDownloadedSessionIds = [...downloadedSessionIds]
        resetDownloadTriggered[i] = false
        resetDownloadedSessionIds[i] = null
        setDownloadTriggered(resetDownloadTriggered)
        setDownloadedSessionIds(resetDownloadedSessionIds)
        return
      }
    }

    const resetDownloadTriggered = [...downloadTriggered]
    const resetDownloadedSessionIds = [...downloadedSessionIds]
    resetDownloadTriggered[i] = false
    resetDownloadedSessionIds[i] = null
    setDownloadTriggered(resetDownloadTriggered)
    setDownloadedSessionIds(resetDownloadedSessionIds)
  }

  const qafMaven = async (i) => { await runWorkflow(i, 'qaf') }
  const javaSeleniumProcess = async (i) => { await runWorkflow(i, 'selenium') }
  const appiumJava = async (i) => { await runWorkflow(i, 'appium') }
  const cypressJS = async (i) => { await runWorkflow(i, 'cypress') }
  const testCase = async (i) => { await runWorkflow(i, 'manual') }
  const apiTestCase = async (i) => { await runWorkflow(i, 'swagger') }
  const cypressApiTestCase = async (i) => { await runWorkflow(i, 'cypress_api') }
  const jmeterTestCase = async (i) => { 
    // Use different framework based on API test mode
    const framework = apiTestMode[i] === 'har'
      ? 'jmeter_har'
      : apiTestMode[i] === 'manual_perf'
        ? 'jmeter_manual'
        : 'jmeter'
    await runWorkflow(i, framework)
  }
  const playwright = async (i) => { await runWorkflow(i, 'playwright') }
  const swaggerFlow = async (i) => { await runWorkflow(i, 'swagger') }

  const yesFun = () => {
    // SAFEGUARD: Prevent duplicate rows in dev mode
    if (btnDisables.length > 5) {
      logger.warn('[TestScriptFromArtifacts] Too many form rows! Preventing additional row creation.', null, { component: 'TestScriptFromArtifacts.jsx' })
      alert('Maximum 5 test forms allowed');
      return
    }
    
    const prevIndex = btnDisables.length - 1

    const newBtnDisables = [...btnDisables]
    newBtnDisables[prevIndex] = true
    newBtnDisables.push(false)
    setBtnDisables(newBtnDisables)

    const newShowProgress = [...showProgress]
    newShowProgress[prevIndex] = false
    newShowProgress.push(false)
    setShowProgress(newShowProgress)

    const newSessionIds = [...sessionIds]
    newSessionIds[prevIndex] = null
    newSessionIds.push(null)
    setSessionIds(newSessionIds)

    const newFrameworks = [...frameworks]
    newFrameworks[prevIndex] = null
    newFrameworks.push(null)
    setFrameworks(newFrameworks)

    setSwaggerUrls([...swaggerUrls, ''])
    setRepoUrls([...repoUrls, ''])
    setRepoTokens([...repoTokens, ''])
    setIncludeSwaggerOps([...includeSwaggerOps, false])
    setAuthRequired([...authRequired, false])
    setAuthCredentials([...authCredentials, { username: '', password: '' }])
    setBddMode([...bddMode, false])
    setApiTestMode([...apiTestMode, 'swagger'])
    setHarFiles([...harFiles, null])
    setQafRepoOpen([...qafRepoOpen, false])
    setAutomationScriptType([...automationScriptType, 'ui'])
    setRunCompleted([...runCompleted, false])
    setDownloadTriggered([...downloadTriggered, false])
    setDownloadedSessionIds([...downloadedSessionIds, null])
  }

  const handleDiscard = (i) => {
    const newRunCompletedImmediate = [...runCompleted]
    newRunCompletedImmediate[i] = false
    setRunCompleted(newRunCompletedImmediate)

    const newSessionIds = [...sessionIds]
    const newShowProgress = [...showProgress]
    const newFrameworks = [...frameworks]
    const newBtnDisables = [...btnDisables]
    const newSwaggerUrls = [...swaggerUrls]
    const newRepoUrls = [...repoUrls]
    const newRepoTokens = [...repoTokens]
    const newIncludeSwaggerOps = [...includeSwaggerOps]
    const newAuthRequired = [...authRequired]
    const newAuthCredentials = [...authCredentials]
    const newBddMode = [...bddMode]
    const newApiTestMode = [...apiTestMode]
    const newHarFiles = [...harFiles]
    const newQafRepoOpen = [...qafRepoOpen]
    const newAutomationScriptType = [...automationScriptType]
    const newRunCompleted = [...newRunCompletedImmediate]
    const newDownloadTriggered = [...downloadTriggered]
    const newDownloadedSessionIds = [...downloadedSessionIds]

    newSessionIds[i] = null
    newShowProgress[i] = false
    newFrameworks[i] = null
    newBtnDisables[i] = true
    newSwaggerUrls[i] = ''
    newRepoUrls[i] = ''
    newRepoTokens[i] = ''
    newIncludeSwaggerOps[i] = false
    newAuthRequired[i] = false
    newAuthCredentials[i] = { username: '', password: '' }
    newBddMode[i] = false
    newApiTestMode[i] = 'swagger'
    newHarFiles[i] = null
    newQafRepoOpen[i] = false
    newAutomationScriptType[i] = 'ui'
    newRunCompleted[i] = false
    newDownloadTriggered[i] = false
    newDownloadedSessionIds[i] = null

    setSessionIds(newSessionIds)
    setShowProgress(newShowProgress)
    setFrameworks(newFrameworks)
    setBtnDisables(newBtnDisables)
    setSwaggerUrls(newSwaggerUrls)
    setRepoUrls(newRepoUrls)
    setRepoTokens(newRepoTokens)
    setIncludeSwaggerOps(newIncludeSwaggerOps)
    setAuthRequired(newAuthRequired)
    setAuthCredentials(newAuthCredentials)
    setBddMode(newBddMode)
    setApiTestMode(newApiTestMode)
    setHarFiles(newHarFiles)
    setQafRepoOpen(newQafRepoOpen)
    setAutomationScriptType(newAutomationScriptType)
    setRunCompleted(newRunCompleted)
    setDownloadTriggered(newDownloadTriggered)
    setDownloadedSessionIds(newDownloadedSessionIds)

    const fileInput = document.getElementsByClassName('fileInput')[i]
    if (fileInput) {
      fileInput.disabled = false
      fileInput.value = ''
    }

    const frameworkZipInput = document.getElementsByClassName('frameworkZipInput')[i]
    if (frameworkZipInput) {
      frameworkZipInput.value = ''
    }

    const loaderElements = document.getElementsByClassName('loader')
    if (loaderElements[i]) {
      loaderElements[i].style.display = 'none'
    }

    const messageDiv1Elements = document.getElementsByClassName('messageDiv1')
    const messageDiv2Elements = document.getElementsByClassName('messageDiv2')
    if (messageDiv1Elements[i]) {
      messageDiv1Elements[i].innerHTML = ''
    }
    if (messageDiv2Elements[i]) {
      messageDiv2Elements[i].innerHTML = ''
    }
  }

  const handleSwaggerUrlChange = (i, value) => {
    const newUrls = [...swaggerUrls]
    newUrls[i] = value
    setSwaggerUrls(newUrls)
  }

  const handleRepoUrlChange = (i, value) => {
    const newUrls = [...repoUrls]
    newUrls[i] = value
    setRepoUrls(newUrls)
  }

  const handleRepoTokenChange = (i, value) => {
    const newTokens = [...repoTokens]
    newTokens[i] = value
    setRepoTokens(newTokens)
  }

  const handleApiTestModeChange = (i, mode) => {
    const newModes = [...apiTestMode]
    newModes[i] = mode
    setApiTestMode(newModes)

    // Switching perf mode (swagger/har/manual) should not reuse previous run session.
    // Reset progress state to prevent auto-download from old completed sessions.
    resetWorkflowStateForRow(i, null)
  }

  const handleAutomationScriptTypeChange = (i, type) => {
    const newTypes = [...automationScriptType]
    newTypes[i] = type
    setAutomationScriptType(newTypes)
    resetWorkflowStateForRow(i, null)
  }

  const handleHarFileChange = (i, file) => {
    const newFiles = [...harFiles]
    newFiles[i] = file
    setHarFiles(newFiles)
  }

  const handleIncludeSwaggerOpsChange = (i, checked) => {
    const newStates = [...includeSwaggerOps]
    newStates[i] = checked
    setIncludeSwaggerOps(newStates)
  }

  const handleAuthRequiredChange = (i, checked) => {
    const newAuthRequired = [...authRequired]
    newAuthRequired[i] = checked
    setAuthRequired(newAuthRequired)
  }

  const handleAuthCredentialsChange = (i, field, value) => {
    const newAuthCredentials = [...authCredentials]
    newAuthCredentials[i] = { ...newAuthCredentials[i], [field]: value }
    setAuthCredentials(newAuthCredentials)
  }

  const handleBddModeChange = (i, checked) => {
    const newBddMode = [...bddMode]
    newBddMode[i] = checked
    setBddMode(newBddMode)
  }

  const noFun = () => {
    document.getElementById('thanksDiv').innerHTML =
      'Thanks for using AssureAlpha.\nIf you have more scripts to generate you can come back again.\nHope you have wonderful time.\nWe look forward to connect with you next time.'
    document.getElementById('loopDiv').style.display = 'none'
  }

  // === Rendering ===

  const navButtons = [
    { text: 'QAF-Selenium', fun: (i) => {
      resetWorkflowStateForRow(i, 'qaf')
      const next = [...qafRepoOpen]
      next[i] = true
      setQafRepoOpen(next)
    } },
    { text: 'Selenium TestNG', fun: (i) => javaSeleniumProcess(i) },
    { text: 'Appium Java', fun: (i) => appiumJava(i) },
    { text: 'Cypress', fun: (i) => cypressJS(i) },
    { text: 'Manual Test Case', fun: (i) => testCase(i) },
    { text: 'playwright api scripts', fun: (i) => apiTestCase(i) },
    { text: 'cypress api scripts', fun: (i) => cypressApiTestCase(i) },
    { text: 'Performance test (JMeter)', fun: (i) => jmeterTestCase(i) },
    { text: 'Playwright', fun: (i) => playwright(i) },
  ]

  const loopButtons = [
    { text: 'Yes', fun: yesFun },
    { text: 'No', fun: noFun },
  ]

  return (
    <div className="max-w-6xl mx-auto">
      <h2 className="text-3xl font-bold text-gray-800 mb-2">Test Scripts From Existing Artifacts</h2>
      <p className="text-gray-600 mb-6">Upload documents to generate test automation scripts:</p>

      <div className="bg-white rounded-lg shadow-md p-6">
        {btnDisables.map((btnDisable, i) => {
          return (
            <div
              key={i}
              className="w-full max-w-6xl mx-auto mb-6"
            >
              <div className="mb-4">
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Kindly Upload a Doc file for us to Process and Generate Automation Scripts
                </label>
                <input
                  type="file"
                  className="fileInput w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary"
                  onChange={() => updateFileName(i)}
                />
              </div>

              {/* Primary Automation Type Selection */}
              <div className="mb-4 p-4 bg-gray-50 rounded-lg border border-gray-200">
                <label className="block text-sm font-medium text-gray-700 mb-3">
                  Create automation scripts for
                </label>
                <div className="flex flex-wrap gap-6">
                  <div className="flex items-center">
                    <input
                      type="radio"
                      id={`automation-type-ui-${i}`}
                      name={`automation-type-${i}`}
                      value="ui"
                      checked={automationScriptType[i] === 'ui' || !automationScriptType[i]}
                      onChange={() => handleAutomationScriptTypeChange(i, 'ui')}
                      className="h-4 w-4 text-blue-600 focus:ring-blue-500 border-gray-300"
                    />
                    <label htmlFor={`automation-type-ui-${i}`} className="ml-2 text-sm text-gray-700 select-none cursor-pointer font-medium">
                      UI
                    </label>
                  </div>
                  <div className="flex items-center">
                    <input
                      type="radio"
                      id={`automation-type-api-${i}`}
                      name={`automation-type-${i}`}
                      value="api"
                      checked={automationScriptType[i] === 'api'}
                      onChange={() => handleAutomationScriptTypeChange(i, 'api')}
                      className="h-4 w-4 text-blue-600 focus:ring-blue-500 border-gray-300"
                    />
                    <label htmlFor={`automation-type-api-${i}`} className="ml-2 text-sm text-gray-700 select-none cursor-pointer font-medium">
                      API
                    </label>
                  </div>
                  <div className="flex items-center">
                    <input
                      type="radio"
                      id={`automation-type-perf-${i}`}
                      name={`automation-type-${i}`}
                      value="perf"
                      checked={automationScriptType[i] === 'perf' || !automationScriptType[i]}
                      onChange={() => handleAutomationScriptTypeChange(i, 'perf')}
                      className="h-4 w-4 text-blue-600 focus:ring-blue-500 border-gray-300"
                    />
                    <label htmlFor={`automation-type-perf-${i}`} className="ml-2 text-sm text-gray-700 select-none cursor-pointer font-medium">
                      Perf testing
                    </label>
                  </div>
                </div>

              </div>

              {/* API Test Mode Selection - Radio Buttons */}
              {automationScriptType[i] === 'perf' && (
                <div className="mb-4 p-4 bg-blue-50 rounded-lg border border-blue-200">
                <label className="block text-sm font-medium text-gray-700 mb-3">
                  API Performance Test Mode
                </label>
                <div className="flex gap-6">
                  <div className="flex items-center">
                    <input
                      type="radio"
                      id={`api-mode-swagger-${i}`}
                      name={`api-test-mode-${i}`}
                      value="swagger"
                      checked={apiTestMode[i] === 'swagger' || !apiTestMode[i]}
                      onChange={() => handleApiTestModeChange(i, 'swagger')}
                      className="h-4 w-4 text-blue-600 focus:ring-blue-500 border-gray-300"
                    />
                    <label htmlFor={`api-mode-swagger-${i}`} className="ml-2 text-sm text-gray-700 select-none cursor-pointer font-medium">
                      Swagger/OpenAPI Specification
                    </label>
                  </div>
                  <div className="flex items-center">
                    <input
                      type="radio"
                      id={`api-mode-har-${i}`}
                      name={`api-test-mode-${i}`}
                      value="har"
                      checked={apiTestMode[i] === 'har'}
                      onChange={() => handleApiTestModeChange(i, 'har')}
                      className="h-4 w-4 text-blue-600 focus:ring-blue-500 border-gray-300"
                    />
                    <label htmlFor={`api-mode-har-${i}`} className="ml-2 text-sm text-gray-700 select-none cursor-pointer font-medium">
                      HAR (HTTP Archive) File
                    </label>
                  </div>
                  <div className="flex items-center">
                    <input
                      type="radio"
                      id={`api-mode-manual-perf-${i}`}
                      name={`api-test-mode-${i}`}
                      value="manual_perf"
                      checked={apiTestMode[i] === 'manual_perf'}
                      onChange={() => handleApiTestModeChange(i, 'manual_perf')}
                      className="h-4 w-4 text-blue-600 focus:ring-blue-500 border-gray-300"
                    />
                    <label htmlFor={`api-mode-manual-perf-${i}`} className="ml-2 text-sm text-gray-700 select-none cursor-pointer font-medium">
                      Manual Perf. Test Scenario
                    </label>
                  </div>
                </div>
              </div>
              )}

              {/* URL Field (always visible) */}
              {(
                <div className="mb-4">
                  <div className="flex items-center justify-between mb-2">
                    <label className="block text-sm font-medium text-gray-700">
                      Application URL or Swagger URL <span className="text-gray-500 font-normal">(Optional)</span>
                    </label>
                    <div className="flex items-center">
                      <input
                        type="checkbox"
                        id={`auth-required-${i}`}
                        checked={authRequired[i] || false}
                        onChange={(e) => handleAuthRequiredChange(i, e.target.checked)}
                        className="h-4 w-4 text-blue-600 focus:ring-blue-500 border-gray-300 rounded mr-2"
                      />
                      <label htmlFor={`auth-required-${i}`} className="text-sm text-gray-700 select-none cursor-pointer">
                        Authentication required
                      </label>
                    </div>
                  </div>
                  <input
                    type="text"
                    placeholder="https://example.com (Application) or https://petstore.swagger.io/v2/swagger.json (Swagger)"
                    value={swaggerUrls[i] || ''}
                    onChange={(e) => handleSwaggerUrlChange(i, e.target.value)}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary"
                  />
                </div>
              )}

              {/* BDD Mode - Available for ALL automation types */}
              <div className="mb-4">
                <div className="flex items-center">
                  <input
                    type="checkbox"
                    id={`bdd-mode-${i}`}
                    checked={bddMode[i] || false}
                    onChange={(e) => handleBddModeChange(i, e.target.checked)}
                    className="h-4 w-4 text-blue-600 focus:ring-blue-500 border-gray-300 rounded mr-2"
                  />
                  <label htmlFor={`bdd-mode-${i}`} className="text-sm font-medium text-gray-700 select-none cursor-pointer">
                    Enable BDD Mode (Generate Feature Files & Step Definitions)
                  </label>
                </div>
                <p className="text-xs text-gray-500 mt-1 ml-6">
                  If checked, test cases will be converted to Gherkin format (Given/When/Then) if they aren't already.
                </p>
              </div>

              {/* HAR Mode Fields */}
              {automationScriptType[i] === 'perf' && apiTestMode[i] === 'har' && (
                <div className="mb-4">
                  <label className="block text-sm font-medium text-gray-700 mb-2">
                    Upload HAR File <span className="text-red-500">*</span>
                  </label>
                  <input
                    type="file"
                    accept=".har"
                    onChange={(e) => handleHarFileChange(i, e.target.files[0])}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary"
                  />
                  <p className="text-xs text-gray-500 mt-1">
                    Upload a HAR (HTTP Archive) file captured from browser DevTools Network tab. This will be used to generate JMeter performance tests.
                  </p>
                  {harFiles[i] && (
                    <p className="text-xs text-green-600 mt-2 font-medium">
                      Selected: {harFiles[i].name}
                    </p>
                  )}
                </div>
              )}

              {/* Manual Performance Scenario Mode */}
              {automationScriptType[i] === 'perf' && apiTestMode[i] === 'manual_perf' && (
                <div className="mb-4 p-3 bg-gray-50 border border-gray-200 rounded-lg text-sm text-gray-700">
                  No additional upload is required for this mode. Performance test generation will use the uploaded scenario document only.
                </div>
              )}

              {/* Auth Credentials - Available for ALL when auth is required */}
              {authRequired[i] && (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-4 p-4 bg-gray-50 rounded-lg border border-gray-200">
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      Username / Email ID
                    </label>
                    <input
                      type="text"
                      placeholder="user@example.com"
                      value={authCredentials[i]?.username || ''}
                      onChange={(e) => handleAuthCredentialsChange(i, 'username', e.target.value)}
                      className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary"
                    />
                  </div>
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      Password
                    </label>
                    <input
                      type="password"
                      placeholder="ΓÇóΓÇóΓÇóΓÇóΓÇóΓÇóΓÇóΓÇó"
                      value={authCredentials[i]?.password || ''}
                      onChange={(e) => handleAuthCredentialsChange(i, 'password', e.target.value)}
                      className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary"
                    />
                  </div>
                </div>
              )}

              <div className="mb-4">
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Kindly Choose a Framework from the below listed options
                </label>
                <div className="flex flex-wrap gap-2">
                  {navButtons.map((navButton, x) => {
                    const text = navButton.text
                    const isCoreOption =
                      text === 'QAF-Selenium' ||
                      text === 'Selenium TestNG' ||
                      text === 'Cypress' ||
                      text === 'Playwright' ||
                      text === 'playwright api scripts' ||
                      text === 'cypress api scripts' ||
                      text === 'Performance test (JMeter)'

                    const selectedType = automationScriptType[i] || 'perf'
                    const isSelectedTypeOption =
                      (selectedType === 'ui' && (text === 'QAF-Selenium' || text === 'Selenium TestNG' || text === 'Cypress' || text === 'Playwright')) ||
                      (selectedType === 'api' && (text === 'playwright api scripts' || text === 'cypress api scripts')) ||
                      (selectedType === 'perf' && text === 'Performance test (JMeter)')

                    const repoRequiredOk = true

                    const lockedToQaf = frameworks[i] === 'qaf'
                    const isEnabled =
                      !btnDisable &&
                      isCoreOption &&
                      isSelectedTypeOption &&
                      repoRequiredOk &&
                      (!lockedToQaf || text === 'QAF-Selenium')

                    return (
                      <button
                        key={x}
                        className={`px-4 py-2 rounded-lg transition-all disabled:cursor-not-allowed ${
                          isEnabled
                            ? 'bg-blue-200 hover:bg-blue-300 text-blue-800'
                            : 'bg-gray-200 text-gray-500'
                        }`}
                        disabled={!isEnabled}
                        onClick={() => {
                          navButton.fun(i)
                        }}
                      >
                        {navButton.text}
                      </button>
                    )
                  })}
                </div>
              </div>

              {qafRepoOpen[i] && (
                <div className="mb-4 p-4 bg-gray-50 rounded-lg border border-gray-200">
                  <label className="block text-sm font-medium text-gray-700 mb-3">
                    Repository Access (Optional)
                  </label>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-4">
                    <div>
                      <label className="block text-sm font-medium text-gray-700 mb-2">
                        Repo URL
                      </label>
                      <input
                        type="text"
                        placeholder="https://github.com/org/repo.git"
                        value={repoUrls[i] || ''}
                        onChange={(e) => handleRepoUrlChange(i, e.target.value)}
                        className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary"
                        autoComplete="off"
                        spellCheck={false}
                      />
                    </div>
                    <div>
                      <label className="block text-sm font-medium text-gray-700 mb-2">
                        Access Token
                      </label>
                      <input
                        type="password"
                        placeholder="Token"
                        value={repoTokens[i] || ''}
                        onChange={(e) => handleRepoTokenChange(i, e.target.value)}
                        className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary"
                        autoComplete="off"
                        spellCheck={false}
                      />
                    </div>
                  </div>
                  <button
                    type="button"
                    className="w-full bg-blue-200 hover:bg-blue-300 text-blue-800 px-4 py-2 rounded-lg font-medium transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                    disabled={btnDisable}
                    onClick={() => qafMaven(i)}
                  >
                    Continue
                  </button>
                </div>
              )}

              {showProgress[i] && sessionIds[i] && (
                frameworks[i] === 'qaf' ? (
                  <QafAutomationProgress
                    key={`qaf-progress-${i}-${sessionIds[i]}`}
                    sessionId={sessionIds[i]}
                    email={localStorage.getItem('username') || ''}
                    onComplete={() => {
                      handleWorkflowComplete(i)
                    }}
                  />
                ) : (
                  <AutomationProgress
                    key={`progress-${i}-${sessionIds[i]}`}
                    sessionId={sessionIds[i]}
                    email={localStorage.getItem('username') || ''}
                    framework={frameworks[i]}
                    onComplete={() => {
                      handleWorkflowComplete(i)
                    }}
                  />
                )
              )}
              <div className="loader mb-4" style={{ display: 'none' }}>
                <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary mx-auto"></div>
              </div>
              <div className="messageDiv1 mb-4 text-sm text-gray-700"></div>
              <div className="messageDiv2 mb-4 text-sm text-gray-700"></div>
              {runCompleted[i] && (
                <div className="flex w-full gap-3">
                  <button
                    type="button"
                    className="flex-1 min-w-[200px] bg-gray-200 hover:bg-gray-300 text-gray-800 px-4 py-3 rounded-lg font-medium transition-colors flex items-center justify-center disabled:opacity-50 disabled:cursor-not-allowed"
                    onClick={() => handleDiscard(i)}
                  >
                    RESET
                  </button>
                </div>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}
