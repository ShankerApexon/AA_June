import { useState } from 'react'
import { API_BASE_URL } from '../../config'
import AutomationProgress from '../AutomationProgress'

const getKnowledgeGraphModel = async () => ({ rawGraphContext: '', kgModel: null, counts: { features: 0, userStories: 0, testCases: 0, defects: 0 } })
const collectCountsFromModel = () => ({ features: 0, userStories: 0, testCases: 0, defects: 0 })
const flattenTestCasesFromModel = () => []
const collectDefectsWithLinksFromModel = () => []
function ToggleButtons() { return null }
function Collapsible({ children, open }) { return open ? <div>{children}</div> : null }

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

  // KG functionality disabled — provide no-op storage for compatibility
  const kgLoading = [false]
  const setKgLoading = () => {}
  const kgFetched = [false]
  const setKgFetched = () => {}
  const kgResult = ['']            // raw graph_context (per row)
  const setKgResult = () => {}
  const kgModel = [null]            // parsed KG model (per row)
  const setKgModel = () => {}
  const kgShow = [{ epic: false, feature: false, userStory: false, testCase: false, defects: false }]
  const setKgShow = () => {}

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

          const initResponse = await fetch(`${API_BASE_URL}/api/workflow/init`, {
            method: 'POST',
            body: initFormData,
            credentials: 'include',
          })

          if (initResponse.ok) {
            const initData = await initResponse.json()
            const sessionId = initData.session_id

            if (sessionId) {
              const newSessionIds = [...sessionIds]
              const newShowProgress = [...showProgress]
              newSessionIds[i] = sessionId
              newShowProgress[i] = true
              setSessionIds(newSessionIds)
              setShowProgress(newShowProgress)
            }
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

        const initResponse = await fetch(`${API_BASE_URL}/api/workflow/init`, {
          method: 'POST',
          body: initFormData,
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

      // === ADDED: attach KG context for this row if fetched ===
      const rowKgCtx = (kgResult[i] || '').trim()
      if (rowKgCtx) {
        formData.append('kg_context', rowKgCtx)
      }

      formData.append('framework', framework)
      formData.append('email', email)
      formData.append('session_id', sessionId)

      const response = await fetch(`${API_BASE_URL}/api/workflow/start`, {
        method: 'POST',
        body: formData,
        credentials: 'include',
      })

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({ detail: 'Unknown error' }))
        throw new Error(errorData.detail || `HTTP error! status: ${response.status}`)
      }

      const startData = await response.json()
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
        const response = await fetch(
          `${API_BASE_URL}/api/workflow/download/${sessionId}?email=${encodeURIComponent(email)}`,
          { credentials: 'include' }
        )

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

        if (!response.ok) {
          const errorData = await response.json().catch(() => ({ detail: 'Unknown error' }))
          throw new Error(errorData.detail || `HTTP error! status: ${response.status}`)
        }

        let downloadFilename = file?.name?.split('.')[0] || 'test_scripts'
        const contentDisposition = response.headers.get('Content-Disposition')
        if (contentDisposition) {
          const filenameMatch = contentDisposition.match(/filename[^;=\n]*=((['"]).*?\2|[^;\n]*)/)
          if (filenameMatch && filenameMatch[1]) {
            downloadFilename = filenameMatch[1].replace(/['"]/g, '').replace('.zip', '')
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

    // === ADDED: extend KG arrays for the new row ===
    setKgLoading([...kgLoading, false])
    setKgFetched([...kgFetched, false])
    setKgResult([...kgResult, ''])
    setKgModel([...kgModel, null])
    setKgShow([...kgShow, { epic: false, feature: false, userStory: false, testCase: false, defects: false }])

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

  // ====== KG: Helpers to build query from JSON manual test cases (ADDED) ======
  const asArray = (x) => (Array.isArray(x) ? x : (x ? [x] : []))

  const buildKGQueryFromManualJson = (jsonObj) => {
    const parts = []

    const pushStoryBlock = (story) => {
      const sTitle = story.title || story.Summary || story.name || story.user_story_title || ''
      const sDesc = story.description || story.Description || ''
      if (sTitle || sDesc) {
        parts.push(`User Story: ${sTitle}`.trim())
        if (sDesc) parts.push(`Story Description: ${sDesc}`)
      }
      const tcs = asArray(story.test_cases)
      tcs.forEach(pushTestCaseBlock)
    }

    const pushTestCaseBlock = (tc) => {
      if (!tc || typeof tc !== 'object') return
      const tcId = tc.test_case_id || tc.id || ''
      const tcTitle = tc.test_case_title || tc.title || tc.name || ''
      const tcDesc =
        tc.test_case_description ||
        tc.description ||
        tc['Test Case Description'] ||
        ''

      let steps = []
      if (tc.test_steps?.plain_english) {
        steps = asArray(tc.test_steps.plain_english)
      } else if (tc.test_steps?.steps) {
        steps = asArray(tc.test_steps.steps)
      } else if (tc.steps) {
        steps = asArray(tc.steps)
      } else if (tc['Test Steps']) {
        steps = asArray(tc['Test Steps'])
      }
      steps = steps
        .map((s) => (typeof s === 'string' ? s : JSON.stringify(s)))
        .filter(Boolean)

      const expected =
        tc.expected_result ||
        tc.expected ||
        tc['Expected Result'] ||
        tc.expected_output ||
        ''

      parts.push(
        [
          `Test Case${tcId ? ` ${tcId}` : ''}: ${tcTitle}`.trim(),
          tcDesc ? `Description: ${tcDesc}` : '',
          steps.length
            ? `Steps:\n${steps.map((s, idx) => `${idx + 1}. ${s}`).join('\n')}`
            : '',
          expected ? `Expected: ${expected}` : '',
        ]
          .filter(Boolean)
          .join('\n')
      )
    }

    if (Array.isArray(jsonObj)) {
      jsonObj.slice(0, 15).forEach((item) => {
        if (item?.test_cases || item?.user_stories) {
          pushStoryBlock(item)
        } else {
          pushTestCaseBlock(item)
        }
      })
    } else if (jsonObj && typeof jsonObj === 'object') {
      if (Array.isArray(jsonObj.user_stories)) {
        jsonObj.user_stories.slice(0, 8).forEach(pushStoryBlock)
      }
      if (Array.isArray(jsonObj.test_cases)) {
        jsonObj.test_cases.slice(0, 15).forEach(pushTestCaseBlock)
      }
      if (jsonObj.story || jsonObj.requirement) {
        const s = jsonObj.story || jsonObj.requirement
        pushStoryBlock(s)
      }
    }

    if (parts.length === 0) {
      parts.push(JSON.stringify(jsonObj).slice(0, 5000))
    }

    const final = parts.join('\n\n')
    return final.length > 10000 ? final.slice(0, 10000) : final
  }

  const getKGQueryFromUploadedJsonIfAny = (i) => {
    return new Promise((resolve) => {
      const input = document.getElementsByClassName('fileInput')[i]
      const file = input?.files?.[0]
      if (!file) return resolve('')

      const lower = file.name.toLowerCase()
      if (!lower.endsWith('.json')) {
        // Non-JSON: keep original behavior (no extra validations), just no KG query
        return resolve('')
      }

      const reader = new FileReader()
      reader.onload = (e) => {
        try {
          const raw = (e.target?.result || '').toString()
          const data = JSON.parse(raw)
          const query = buildKGQueryFromManualJson(data)
          resolve(query.trim())
        } catch (err) {
          console.warn('Invalid JSON for KG query.')
          resolve('')
        }
      }
      reader.onerror = () => resolve('')
      reader.readAsText(file)
    })
  }

  const fetchKGData = async (i) => {
    // local helper to set per-row state easily
    const setRow = (setter, arr, idx, val) => {
      const next = [...arr]
      next[idx] = val
      setter(next)
    }

    // Require a file (matches your original behavior)
    const fileInput = document.getElementsByClassName('fileInput')[i]
    const file = fileInput?.files?.[0]
    if (!file) {
      alert('Please upload a document first to fetch Knowledge Graph context.')
      return
    }

    try {
      setRow(setKgLoading, kgLoading, i, true)
      setRow(setKgFetched, kgFetched, i, true)

      // Build KG query only if JSON with manual test cases; otherwise leave empty (no KG)
      const kgQuery = await getKGQueryFromUploadedJsonIfAny(i)
      if (!kgQuery) {
        setRow(setKgModel, kgModel, i, null)
        setRow(setKgShow, kgShow, i, { epic: false, feature: false, userStory: false, testCase: false, defects: false })
        setRow(setKgResult, kgResult, i, '')
        return
      }

      const { rawGraphContext, kgModel: model, counts } = await getKnowledgeGraphModel(kgQuery)
      setRow(setKgResult, kgResult, i, rawGraphContext || '')

      const hasAny = counts.features > 0 || counts.userStories > 0 || counts.testCases > 0 || counts.defects > 0
      if (!model || !hasAny) {
        setRow(setKgModel, kgModel, i, null)
        setRow(setKgShow, kgShow, i, { epic: false, feature: false, userStory: false, testCase: false, defects: false })
        return
      }

      setRow(setKgModel, kgModel, i, model)
      setRow(setKgShow, kgShow, i, { epic: false, feature: false, userStory: false, testCase: false, defects: false })
    } catch (error) {
      console.error('KG Error:', error)
      alert('Failed to fetch Knowledge Graph data')
      setRow(setKgModel, kgModel, i, null)
      setRow(setKgShow, kgShow, i, { epic: false, feature: false, userStory: false, testCase: false, defects: false })
    } finally {
      setRow(setKgLoading, kgLoading, i, false)
    }
  }
  // ====== End KG helpers ======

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
        {btnDisables.map((btnDisable, i) => {
          // Derive per-row KG computed values (ADDED)
          const model = kgModel[i]
          const counts = model ? collectCountsFromModel(model) : { features: 0, userStories: 0, testCases: 0, defects: 0 }
          const hasData = model && (counts.features > 0 || counts.userStories > 0 || counts.testCases > 0 || counts.defects > 0)
          const anyToggleOn = kgShow[i] && Object.values(kgShow[i]).some(Boolean)
          const tcRows = model ? flattenTestCasesFromModel(model) : []
          const defectRows = model ? collectDefectsWithLinksFromModel(model) : []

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

              {false && (
              <div className="bg-white border border-gray-200 rounded-lg p-4 mb-4">
                <div className="flex items-center justify-between mb-2">
                  {/* <h4 className="text-sm font-semibold text-gray-800">Additional Context from Knowledge Graph</h4> */}
                  {/* <span className="text-xs text-gray-500">
                    (Builds KG query from JSON manual test cases if JSON uploaded)
                  </span> */}
                </div>
                <button
                  onClick={() => fetchKGData(i)}
                  disabled={kgLoading[i]}
                  className="w-full bg-purple-200 hover:bg-purple-300 text-purple-800 px-4 py-2 rounded-lg font-medium transition-colors disabled:opacity-50 flex items-center justify-center"
                >
                  {kgLoading[i] ? (
                    <>
                      <span className="animate-spin h-4 w-4 mr-2 border-2 border-purple-600 border-t-transparent rounded-full"></span>
                      Fetching Additional Context...
                    </>
                  ) : (
                    'Additional Context from Knowledge Graph'
                  )}
                </button>

                <div className="mt-3">
                  {/* Use hasData here (kgHasData is not defined in this component) */}
                  {kgFetched && !kgLoading[i] && !hasData && (
                    <div className="text-sm text-gray-600">No Additional context present for the available input.</div>
                  )}

                  {hasData && (
                    <>
                      <ToggleButtons
                        show={kgShow[i]}
                        setShow={(updater) => {
                          const prev = kgShow[i]
                          const nextVal = typeof updater === 'function' ? updater(prev) : updater
                          const copy = [...kgShow]
                          copy[i] = nextVal
                          setKgShow(copy)
                        }}
                        counts={counts}
                        hasEpic={Boolean(model?.epic?.title)}
                      />

                      {anyToggleOn && (
                        <div className="mb-3 text-sm text-gray-700">
                          {counts.features > 0 && (
                            <span className="inline-flex items-center gap-2 bg-blue-100 text-blue-800 px-3 py-1 rounded mr-2">
                              <span className="font-medium">Features:</span>
                              <span className="font-bold">{counts.features}</span>
                            </span>
                          )}
                          {counts.userStories > 0 && (
                            <span className="inline-flex items-center gap-2 bg-blue-100 text-blue-800 px-3 py-1 rounded mr-2">
                              <span className="font-medium">User Stories:</span>
                              <span className="font-bold">{counts.userStories}</span>
                            </span>
                          )}
                          {counts.testCases > 0 && (
                            <span className="inline-flex items-center gap-2 bg-blue-100 text-blue-800 px-3 py-1 rounded mr-2">
                              <span className="font-medium">Test Cases:</span>
                              <span className="font-bold">{counts.testCases}</span>
                            </span>
                          )}
                          {counts.defects > 0 && (
                            <span className="inline-flex items-center gap-2 bg-blue-100 text-blue-800 px-3 py-1 rounded">
                              <span className="font-medium">Defects:</span>
                              <span className="font-bold">{counts.defects}</span>
                            </span>
                          )}
                        </div>
                      )}

                      {/* EPIC */}
                      {kgShow[i]?.epic && model?.epic?.title && (
                        <Collapsible
                          title="Epic"
                          open={kgShow[i].epic}
                          onToggle={() => {
                            const copy = [...kgShow]
                            copy[i] = { ...copy[i], epic: !copy[i].epic }
                            setKgShow(copy)
                          }}
                          right={null}
                        >
                          <div className="text-gray-800 space-y-1">
                            <div>
                              <span className="font-medium">Requirement:</span>{' '}
                              <span className="text-gray-700">{model.requirement_title}</span>
                            </div>
                            <div>
                              <span className="font-medium">Epic ID:</span> {model.epic.id}
                            </div>
                            <div>
                              <span className="font-medium">Epic Title:</span> {model.epic.title}
                            </div>
                            <div>
                              <span className="font-medium">Description:</span>{' '}
                              <span className="text-gray-700">{model.epic.description || '—'}</span>
                            </div>
                          </div>
                        </Collapsible>
                      )}

                      {/* FEATURES (aligned with Paste: Feature_ID | Name | Description | User Story Count) */}
                      {kgShow[i]?.feature && counts.features > 0 && (
                        <Collapsible
                          title="Features"
                          open={kgShow[i].feature}
                          onToggle={() => {
                            const copy = [...kgShow]
                            copy[i] = { ...copy[i], feature: !copy[i].feature }
                            setKgShow(copy)
                          }}
                          right={<span className="text-sm text-gray-600">Total: {counts.features}</span>}
                        >
                          <div className="overflow-x-auto">
                            <table className="w-full text-sm border border-gray-300 rounded-md">
                              <thead className="bg-gray-100">
                                <tr>
                                  <th className="border px-3 py-2 text-left w-32">Feature_ID</th>
                                  <th className="border px-3 py-2 text-left">Name</th>
                                  <th className="border px-3 py-2 text-left">Description</th>
                                  <th className="border px-3 py-2 text-left w-40">User Story Count</th>
                                </tr>
                              </thead>
                              <tbody>
                                {(model.epic.features || []).map((f) => {
                                  const usCount = (f.user_stories || []).length
                                  return (
                                    <tr key={f.id}>
                                      <td className="border px-3 py-2">{f.id}</td>
                                      <td className="border px-3 py-2">{f.title}</td>
                                      <td className="border px-3 py-2">{f.description || '—'}</td>
                                      <td className="border px-3 py-2">{usCount}</td>
                                    </tr>
                                  )
                                })}
                                {model.epic.features?.length === 0 && (
                                  <tr>
                                    <td className="border px-3 py-2 text-center text-gray-500" colSpan={4}>
                                      No features found.
                                    </td>
                                  </tr>
                                )}
                              </tbody>
                            </table>
                          </div>
                        </Collapsible>
                      )}

                      {/* USER STORIES (aligned with Paste: UserStory_Id | Name | Description | Feature_ID | TestcaseCount) */}
                      {kgShow[i]?.userStory && counts.userStories > 0 && (
                        <Collapsible
                          title="User Stories"
                          open={kgShow[i].userStory}
                          onToggle={() => {
                            const copy = [...kgShow]
                            copy[i] = { ...copy[i], userStory: !copy[i].userStory }
                            setKgShow(copy)
                          }}
                          right={<span className="text-sm text-gray-600">Total: {counts.userStories}</span>}
                        >
                          <div className="overflow-x-auto">
                            <table className="w-full text-sm border border-gray-300 rounded-md">
                              <thead className="bg-gray-100">
                                <tr>
                                  <th className="border px-3 py-2 text-left w-32">UserStory_Id</th>
                                  <th className="border px-3 py-2 text-left">Name</th>
                                  <th className="border px-3 py-2 text-left">Description</th>
                                  <th className="border px-3 py-2 text-left w-32">Feature_ID</th>
                                  <th className="border px-3 py-2 text-left w-40">TestcaseCount</th>
                                </tr>
                              </thead>
                              <tbody>
                                {(model.epic.features || []).flatMap((f) =>
                                  (f.user_stories || []).map((us) => (
                                    <tr key={us.id}>
                                      <td className="border px-3 py-2">{us.id}</td>
                                      <td className="border px-3 py-2">{us.title}</td>
                                      <td className="border px-3 py-2">{us.description || '—'}</td>
                                      <td className="border px-3 py-2">{f.id}</td>
                                      <td className="border px-3 py-2">{(us.test_cases || []).length}</td>
                                    </tr>
                                  ))
                                )}
                                {counts.userStories === 0 && (
                                  <tr>
                                    <td className="border px-3 py-2 text-center text-gray-500" colSpan={5}>
                                      No user stories found.
                                    </td>
                                  </tr>
                                )}
                              </tbody>
                            </table>
                          </div>
                        </Collapsible>
                      )}

                      {/* TEST CASES (aligned with Paste: Testcase_ID | Name | Description | UserStory_Id | Teststeps | Expected Result) */}
                      {kgShow[i]?.testCase && counts.testCases > 0 && (
                        <Collapsible
                          title="Test Cases (with Steps)"
                          open={kgShow[i].testCase}
                          onToggle={() => {
                            const copy = [...kgShow]
                            copy[i] = { ...copy[i], testCase: !copy[i].testCase }
                            setKgShow(copy)
                          }}
                          right={<span className="text-sm text-gray-600">Total: {tcRows.length}</span>}
                        >
                          <div className="overflow-x-auto">
                            <table className="w-full text-sm border border-gray-300 rounded-md">
                              <thead className="bg-gray-100">
                                <tr>
                                  <th className="border px-3 py-2 text-left w-28">Testcase_ID</th>
                                  <th className="border px-3 py-2 text-left">Name</th>
                                  <th className="border px-3 py-2 text-left">Description</th>
                                  <th className="border px-3 py-2 text-left w-32">UserStory_Id</th>
                                  <th className="border px-3 py-2 text-left w-40">Teststeps</th>
                                  <th className="border px-3 py-2 text-left w-40">Expected Result</th>
                                </tr>
                              </thead>
                              <tbody>
                                {tcRows.map((r) => (
                                  <tr key={r.test_case_id}>
                                    <td className="border px-3 py-2">{r.test_case_id}</td>
                                    <td className="border px-3 py-2">{r.test_case_title}</td>
                                    <td className="border px-3 py-2">{r.test_case_description || '—'}</td>
                                    <td className="border px-3 py-2">{r.user_story_id}</td>
                                    <td className="border px-3 py-2">
                                      {Array.isArray(r.steps) && r.steps.length > 0 ? (
                                        <ol className="list-decimal list-inside space-y-1">
                                          {r.steps.map((s, idx) => <li key={idx}>{s}</li>)}
                                        </ol>
                                      ) : (
                                        <span className="text-gray-500">No steps</span>
                                      )}
                                    </td>
                                    <td className="border px-3 py-2">
                                      {r.expected_result
                                        ? (<pre className="whitespace-pre-wrap text-sm text-gray-800">{r.expected_result}</pre>)
                                        : (<span className="text-gray-500">—</span>)
                                      }
                                    </td>
                                  </tr>
                                ))}
                                {tcRows.length === 0 && (
                                  <tr>
                                    <td className="border px-3 py-2 text-center text-gray-500" colSpan={6}>
                                      No test cases found.
                                    </td>
                                  </tr>
                                )}
                              </tbody>
                            </table>
                          </div>
                        </Collapsible>
                      )}

                      {/* DEFECTS (aligned with Paste: no Expected Result; use IDs) */}
                      {kgShow[i]?.defects && counts.defects > 0 && (
                        <Collapsible
                          title="Defects"
                          open={kgShow[i].defects}
                          onToggle={() => {
                            const copy = [...kgShow]
                            copy[i] = { ...copy[i], defects: !copy[i].defects }
                            setKgShow(copy)
                          }}
                          right={<span className="text-sm text-gray-600">Total: {defectRows.length}</span>}
                        >
                          <div className="overflow-x-auto">
                            <table className="w-full text-sm border border-gray-300 rounded-md">
                              <thead className="bg-gray-100">
                                <tr>
                                  <th className="border px-3 py-2 text-left w-28">Defect ID</th>
                                  <th className="border px-3 py-2 text-left">Name</th>
                                  <th className="border px-3 py-2 text-left">Description</th>
                                  <th className="border px-3 py-2 text-left w-32">UserStoryID</th>
                                  <th className="border px-3 py-2 text-left w-32">FeatureID</th>
                                  <th className="border px-3 py-2 text-left w-32">Impacted Testcase</th>
                                </tr>
                              </thead>
                              <tbody>
                                {defectRows.map((d) => (
                                  <tr key={d.id}>
                                    <td className="border px-3 py-2">{d.id}</td>
                                    <td className="border px-3 py-2">{d.title}</td>
                                    <td className="border px-3 py-2">{d.description || '—'}</td>
                                    <td className="border px-3 py-2">{d.linked_user_story_id || '—'}</td>
                                    <td className="border px-3 py-2">{d.linked_feature_id || '—'}</td>
                                    <td className="border px-3 py-2">{d.linked_tc_id || '—'}</td>
                                  </tr>
                                ))}
                                {defectRows.length === 0 && (
                                  <tr>
                                    <td className="border px-3 py-2 text-center text-gray-500" colSpan={6}>
                                      No defects found.
                                    </td>
                                  </tr>
                                )}
                              </tbody>
                            </table>
                          </div>
                        </Collapsible>
                      )}
                    </>
                  )}
                </div>
              </div>
              )}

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
          )
        })}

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