import { useState } from 'react'
import { apiService } from '../../services/api'
import AutomationProgress from '../AutomationProgress'

const downloadFun = (blob, downloadFileName) => {
  // Ensure the blob has the correct MIME type
  const zipBlob = new Blob([blob], { type: 'application/zip' })
  const url = window.URL.createObjectURL(zipBlob)
  const a = document.createElement('a')
  a.href = url
  // Ensure .zip extension
  const filename = downloadFileName.endsWith('.zip') ? downloadFileName : `${downloadFileName}.zip`
  a.download = filename
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  window.URL.revokeObjectURL(url)
}

export default function TestScriptFromArtifacts() {
  const [btnDisables, setBtnDisables] = useState([true])
  const [applicationUrls, setApplicationUrls] = useState([''])
  const [sessionIds, setSessionIds] = useState([null])
  const [showProgress, setShowProgress] = useState([false])

  const [authRequired, setAuthRequired] = useState([false])
  const [authCredentials, setAuthCredentials] = useState([{ username: '', password: '' }])
  const [bddMode, setBddMode] = useState([false])

  const updateFileName = async (i) => {
    const fileInput = document.getElementsByClassName('fileInput')[i]
    if (fileInput.files[0]) {
      btnDisables[i] = false
      setBtnDisables([...btnDisables])

      const email = localStorage.getItem('username') || ''
      if (email && !sessionIds[i]) {
        try {
          const initFormData = new FormData()
          initFormData.append('email', email)

          const initData = await apiService.workflowInit(initFormData)
          const sessionId = initData?.session_id

          if (sessionId) {
            const newSessionIds = [...sessionIds]
            const newShowProgress = [...showProgress]
            newSessionIds[i] = sessionId
            newShowProgress[i] = true
            setSessionIds(newSessionIds)
            setShowProgress(newShowProgress)
          }
        } catch (error) {
          console.error('Error initializing workflow:', error)
        }
      }
    } else {
      btnDisables[i] = true
      setBtnDisables([...btnDisables])
      const newSessionIds = [...sessionIds]
      const newShowProgress = [...showProgress]
      newSessionIds[i] = null
      newShowProgress[i] = false
      setSessionIds(newSessionIds)
      setShowProgress(newShowProgress)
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

    const applicationUrl = applicationUrls[i]?.trim() || ''
    const email = localStorage.getItem('username') || ''

    document.getElementsByClassName('fileInput')[i].disabled = true
    btnDisables[i] = true
    setBtnDisables([...btnDisables])
    document.getElementsByClassName('loader')[i].style.display = 'block'

    let sessionId = sessionIds[i]

    if (!sessionId) {
      try {
        const initFormData = new FormData()
        initFormData.append('email', email)

        const initData = await apiService.workflowInit(initFormData)
        sessionId = initData?.session_id

        if (!sessionId) {
          throw new Error(initData?.detail || 'Failed to initialize workflow')
        }

        {
          const newSessionIds = [...sessionIds]
          const newShowProgress = [...showProgress]
          newSessionIds[i] = sessionId
          newShowProgress[i] = true
          setSessionIds(newSessionIds)
          setShowProgress(newShowProgress)
        }
      } catch (error) {
        console.error('Error initializing workflow:', error)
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

      if (applicationUrl) {
        formData.append('application_url', applicationUrl)
      }
      if (authRequired[i]) {
        formData.append('auth_username', authCredentials[i].username)
        formData.append('auth_password', authCredentials[i].password)
      }
      if (bddMode[i]) {
        formData.append('bdd_mode', 'true')
      }

      formData.append('framework', framework)
      formData.append('email', email)
      formData.append('session_id', sessionId)

      const startData = await apiService.workflowStart(formData)

      if (!startData?.session_id && !sessionId) {
        throw new Error(startData?.detail || 'Failed to start workflow')
      }
      console.log('Workflow started:', startData)

      const newSessionIds = [...sessionIds]
      const newShowProgress = [...showProgress]
      newSessionIds[i] = startData.session_id || sessionId
      newShowProgress[i] = true
      setSessionIds(newSessionIds)
      setShowProgress(newShowProgress)

      const loaderElements = document.getElementsByClassName('loader')
      if (loaderElements[i]) {
        loaderElements[i].style.display = 'none'
      }

    } catch (error) {
      console.error('Error:', error)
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

    const maxRetries = 10
    const retryDelay = 3000

    for (let attempt = 0; attempt < maxRetries; attempt++) {
      try {
        const response = await apiService.workflowDownload(sessionId, email)

        if (response.status === 202) {
          console.log(`Download not ready yet, retrying in ${retryDelay / 1000}s (attempt ${attempt + 1}/${maxRetries})`)
          await new Promise(resolve => setTimeout(resolve, retryDelay))
          continue
        }

        if (response.status === 404 && attempt < maxRetries - 1) {
          console.log(`Download not found yet, retrying in ${retryDelay / 1000}s (attempt ${attempt + 1}/${maxRetries})`)
          await new Promise(resolve => setTimeout(resolve, retryDelay))
          continue
        }

        if (response.status === 503 || response.status >= 500) {
          let errMsg = response.status === 503 ? 'Workflow failed' : 'Server error'
          try {
            const raw = response.data
            const text = raw instanceof Blob ? await raw.text() : (typeof raw === 'string' ? raw : '')
            const parsed = JSON.parse(text || '{}')
            errMsg = parsed.detail || errMsg
          } catch (_) {}
          const messageDiv1 = document.getElementsByClassName('messageDiv1')[i]
          const messageDiv2 = document.getElementsByClassName('messageDiv2')[i]
          if (messageDiv1) messageDiv1.innerHTML = `Error: ${errMsg}`
          if (messageDiv2) messageDiv2.innerHTML = response.status === 503 ? 'Check System Settings for valid OpenAI/Azure API configuration.' : ''
          return
        }

        if (!response.ok) {
          throw new Error(`HTTP error! status: ${response.status}`)
        }

        let downloadFilename = file?.name?.split('.')[0] || 'test_scripts'
        const contentDisposition = response.headers?.get?.('Content-Disposition') || response.headers?.['content-disposition']
        if (contentDisposition) {
          const filenameMatch = contentDisposition.match(/filename[^;=\n]*=((['"]).*?\2|[^;\n]*)/)
          if (filenameMatch && filenameMatch[1]) {
            downloadFilename = filenameMatch[1].replace(/['"]/g, '').replace('.zip', '')
          }
        }

        const blob = response.data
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
        return
      } catch (error) {
        console.error('Error downloading result:', error)
        if (attempt >= maxRetries - 1) return
      }
    }
  }

  const qafMaven = async (i) => {
    await runWorkflow(i, 'qaf')
  }

  const javaSeleniumProcess = async (i) => {
    await runWorkflow(i, 'selenium')
  }

  const appiumJava = async (i) => {
    await runWorkflow(i, 'appium')
  }

  const cypressJS = async (i) => {
    await runWorkflow(i, 'cypress')
  }

  const testCase = async (i) => {
    await runWorkflow(i, 'manual')
  }

  const apiTestCase = async (i) => {
    await runWorkflow(i, 'api')
  }

  const playwright = async (i) => {
    await runWorkflow(i, 'playwright')
  }

  const yesFun = () => {
    setBtnDisables([...btnDisables, btnDisables.push(false)])
    setApplicationUrls([...applicationUrls, ''])
    setAuthRequired([...authRequired, false])
    setAuthCredentials([...authCredentials, { username: '', password: '' }])
    setBddMode([...bddMode, false])
    setSessionIds([...sessionIds, null])
    setShowProgress([...showProgress, false])

    document.getElementById('loopDiv').style.display = 'none'
  }

  const handleApplicationUrlChange = (i, value) => {
    const newUrls = [...applicationUrls]
    newUrls[i] = value
    setApplicationUrls(newUrls)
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

  const navButtons = [
    { text: 'Open Source QAF', fun: (i) => qafMaven(i) },
    { text: 'Selenium TestNG', fun: (i) => javaSeleniumProcess(i) },
    { text: 'Appium Java', fun: (i) => appiumJava(i) },
    { text: 'Cypress', fun: (i) => cypressJS(i) },
    { text: 'Manual Test Case', fun: (i) => testCase(i) },
    { text: 'API Test Case', fun: (i) => apiTestCase(i) },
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
        {btnDisables.map((btnDisable, i) => (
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

              <div className="mb-4">
                <div className="flex items-center justify-between mb-2">
                  <label className="block text-sm font-medium text-gray-700">
                    Application URL <span className="text-gray-500 font-normal">(Optional)</span>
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
                  placeholder="https://example.com"
                  value={applicationUrls[i] || ''}
                  onChange={(e) => handleApplicationUrlChange(i, e.target.value)}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary"
                />
              </div>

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
                      placeholder="••••••••"
                      value={authCredentials[i]?.password || ''}
                      onChange={(e) => handleAuthCredentialsChange(i, 'password', e.target.value)}
                      className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary"
                    />
                  </div>
                </div>
              )}

              <div className="mb-4">
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Framework Structure (Optional ZIP)
                </label>
                <input
                  type="file"
                  className="frameworkZipInput w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary"
                  accept=".zip"
                />
                <p className="text-xs text-gray-500 mt-1">
                  Upload a ZIP file containing your existing framework structure to use as a template.
                </p>
              </div>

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

              <div className="mb-4">
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Kindly Choose a Framework from the below listed options
                </label>
                <div className="flex flex-wrap gap-2">
                  {navButtons.map((navButton, x) => (
                    <button
                      key={x}
                      className="px-4 py-2 bg-blue-200 hover:bg-blue-300 text-blue-800 rounded-lg transition-all disabled:opacity-50 disabled:cursor-not-allowed"
                      disabled={btnDisable}
                      onClick={() => {
                        navButton.fun(i)
                      }}
                    >
                      {navButton.text}
                    </button>
                  ))}
                </div>
              </div>

              {showProgress[i] && sessionIds[i] && (
                <AutomationProgress
                  key={`progress-${i}-${sessionIds[i]}`}
                  sessionId={sessionIds[i]}
                  email={localStorage.getItem('username') || ''}
                  onComplete={() => {
                    handleWorkflowComplete(i)
                  }}
                />
              )}
              <div className="loader mb-4" style={{ display: 'none' }}>
                <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary mx-auto"></div>
              </div>
              <div className="messageDiv1 mb-4 text-sm text-gray-700"></div>
              <div className="messageDiv2 mb-4 text-sm text-gray-700"></div>
            </div>
        ))}

        <div
          id="loopDiv"
          className="w-full max-w-2xl mx-auto mt-6 p-4 bg-gray-50 rounded-lg"
          style={{ display: 'none' }}
        >
          <p className="mb-4 font-semibold text-gray-800">
            Would you like to continue with further Script Generation?
          </p>
          <div className="flex gap-2">
            {loopButtons.map((loopButton, i) => (
              <button
                key={i}
                className="px-6 py-2 bg-green-500 hover:bg-green-600 text-white rounded-lg font-medium transition-colors"
                onClick={loopButton.fun}
              >
                {loopButton.text}
              </button>
            ))}
          </div>
          <div id="thanksDiv" className="mt-4 text-gray-600"></div>
        </div>
      </div>
    </div>
  )
}