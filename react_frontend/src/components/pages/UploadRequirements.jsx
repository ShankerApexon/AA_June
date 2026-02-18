// src/components/pages/UploadRequirements.jsx

import {
  AlertCircle,
  CheckCircle,
  ChevronDown,
  Download,
  Info,
  Loader,
  Upload,
  X
} from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { apiService } from '../../services/api'
import { sortTestCasesBySubType } from '../../utils/testCaseSorter'
import TestCaseTable from '../TestCaseTable'
import Toast from '../Toast'

// === KG imports (3-file setup in the same folder; ensure exact case) ===
import { getKnowledgeGraphModel } from './KGApi'
import {
  collectCountsFromModel,
  flattenTestCasesFromModel,
  collectDefectsWithLinksFromModel
} from './KgUtils'
import { ToggleButtons, Collapsible } from './KGComponents'

function UploadRequirements({ sessionState, updateSessionState }) {
  const [defaultIndexName, setDefaultIndexName] = useState('test_jira')
  const [selectedFile, setSelectedFile] = useState(null) // For requirements file
  const [selectedContextFile, setSelectedContextFile] = useState(null) // For context file
  const [contextText, setContextText] = useState(sessionState.uploaded_context || '')
  const [loading, setLoading] = useState(false)
  const [results, setResults] = useState(null)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [toast, setToast] = useState({ message: '', type: '', show: false })
  const [savingToIndex, setSavingToIndex] = useState(false)
  const [isDragging, setIsDragging] = useState(false)
  const [isContextDragging, setIsContextDragging] = useState(false)
  const [selectedPreset, setSelectedPreset] = useState('basic')
  const [domains, setDomains] = useState([])
  const [selectedDomain, setSelectedDomain] = useState('')
  const [selectedSubDomain, setSelectedSubDomain] = useState('')
  const [loadingDomains, setLoadingDomains] = useState(false)
  const [domainSuccess, setDomainSuccess] = useState('')
  const fileInputRef = useRef(null) // For requirements file
  const contextFileInputRef = useRef(null) // For context file
  const [customTestCases, setCustomTestCases] = useState(10)
  const [customTypes, setCustomTypes] = useState(['Functional', 'UI/UX', 'API'])
  const [customSubTypes, setCustomSubTypes] = useState(['Positive', 'Negative', 'Edge Case'])
  const [showTypesDropdown, setShowTypesDropdown] = useState(false)
  const [showSubTypesDropdown, setShowSubTypesDropdown] = useState(false)
  const [editedTestCases, setEditedTestCases] = useState({})
  const [savedCurrentResultsToIndex, setSavedCurrentResultsToIndex] = useState(false)

  // === KG-related state ===
  const [kgLoading, setKgLoading] = useState(false)
  const [kgFetched, setKgFetched] = useState(false)
  const [kgResult, setKgResult] = useState('') // raw graph_context returned by KG
  const [kgModel, setKgModel] = useState(null)
  const [kgShow, setKgShow] = useState({
    epic: false,
    feature: false,
    userStory: false,
    testCase: false,
    defects: false
  })

  const handleTestCaseEdit = (storyId, index, field, value) => {
    const editKey = `table_${storyId}_${index}`
    setEditedTestCases(prev => ({
      ...prev,
      [editKey]: {
        ...prev[editKey],
        [field]: value
      }
    }))
    updateSessionState({ has_unsaved_changes: true })
  }

  const availableTypes = ['Functional', 'UI/UX', 'API', 'Integration', 'Performance', 'Security', 'Accessibility']
  const availableSubTypes = ['Positive', 'Negative', 'Edge Case', 'Boundary', 'Error Handling', 'Regression', 'Smoke', 'Sanity']

  const presets = {
    basic: {
      name: 'Basic (5 test cases)',
      testCases: 5,
      types: 'Functional',
      subTypes: 'Positive, Negative'
    },
    standard: {
      name: 'Standard (10 test cases)',
      testCases: 10,
      types: 'Functional, UI/UX',
      subTypes: 'Positive, Negative, Edge Case'
    },
    comprehensive: {
      name: 'Comprehensive (20 test cases)',
      testCases: 20,
      types: 'Functional, UI/UX, API',
      subTypes: 'Positive, Negative, Edge Case, Boundary'
    }
  }

  useEffect(() => {
    loadDefaultIndex()
    loadDomains()
  }, [])

  const handleTypeToggle = (type) => {
    if (customTypes.includes(type)) {
      setCustomTypes(customTypes.filter(t => t !== type))
    } else {
      setCustomTypes([...customTypes, type])
    }
  }

  const handleSubTypeToggle = (subType) => {
    if (customSubTypes.includes(subType)) {
      setCustomSubTypes(customSubTypes.filter(st => st !== subType))
    } else {
      setCustomSubTypes([...customSubTypes, subType])
    }
  }

  useEffect(() => {
    const handleClickOutside = (event) => {
      if (!event.target.closest('.relative')) {
        setShowTypesDropdown(false)
        setShowSubTypesDropdown(false)
      }
    }
    document.addEventListener('mousedown', handleClickOutside)
    return () => document.removeEventListener('mousedown', handleClickOutside)
  }, [])

  const loadDefaultIndex = async () => {
    try {
      const response = await apiService.getDefaultIndex()
      if (response.success && response.default_index) {
        setDefaultIndexName(response.default_index)
      }
    } catch (err) {
      console.error('Error loading default index:', err)
    }
  }

  const loadDomains = async () => {
    setLoadingDomains(true)
    setDomainSuccess('')
    try {
      const response = await apiService.getDomains()
      let domainsData = response.domains || []

      if (domainsData && typeof domainsData === 'object' && !Array.isArray(domainsData)) {
        domainsData = Object.entries(domainsData).map(([name, data]) => ({
          name: name,
          description: data.description || '',
          subdomains: Array.isArray(data.sub_domains)
            ? data.sub_domains
            : (data.sub_domains ? Object.values(data.sub_domains) : [])
        }))
      }

      setDomains(Array.isArray(domainsData) ? domainsData : [])
      setDomainSuccess(`Loaded ${domainsData.length} domain${domainsData.length !== 1 ? 's' : ''}`)
    } catch (err) {
      console.error('Failed to load domains:', err)
      const errorMessage = 'Failed to load domains'
      setError(errorMessage)
      setToast({ message: errorMessage, type: 'error', show: true })
    } finally {
      setLoadingDomains(false)
    }
  }

  const validateRequirementsFile = (file) => {
    const validTypes = [
      'application/pdf',
      'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      'text/plain'
    ]
    const validExtensions = ['.pdf', '.docx', '.txt', '.md']

    // Check by MIME type or file extension
    const isValidType = validTypes.includes(file.type)
    const hasValidExtension = validExtensions.some(ext => file.name.toLowerCase().endsWith(ext))

    return isValidType || hasValidExtension
  }

  const validateContextFile = (file) => {
    const validTypes = [
      'application/pdf',
      'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      'text/plain',
      'application/json',
      'text/csv',
      'image/png'
    ]
    const validExtensions = ['.pdf', '.docx', '.txt', '.json', '.csv', '.png']

    // Check by MIME type or file extension
    const isValidType = validTypes.includes(file.type)
    const hasValidExtension = validExtensions.some(ext => file.name.toLowerCase().endsWith(ext))

    return isValidType || hasValidExtension
  }

  const handleFileChange = (e) => {
    const file = e.target.files[0]
    if (file) {
      if (validateRequirementsFile(file)) {
        setSelectedFile(file)
        setError('')
      } else {
        const errorMessage = 'Please upload a PDF, DOCX, TXT, or MD file for requirements'
        setError(errorMessage)
        setToast({ message: errorMessage, type: 'error', show: true })
        setSelectedFile(null)
      }
    }
  }

  const handleContextFileChange = (e) => {
    const file = e.target.files[0]
    if (file) {
      if (validateContextFile(file)) {
        setSelectedContextFile(file)
        setError('')
      } else {
        const errorMessage = 'Please upload a TXT, JSON, DOCX, CSV, PNG, or PDF file for context'
        setError(errorMessage)
        setToast({ message: errorMessage, type: 'error', show: true })
        setSelectedContextFile(null)
      }
    }
  }

  const handleDragOver = (e) => {
    e.preventDefault()
    e.stopPropagation()
    setIsDragging(true)
  }

  const handleDragLeave = (e) => {
    e.preventDefault()
    e.stopPropagation()
    setIsDragging(false)
  }

  const handleDrop = (e) => {
    e.preventDefault()
    e.stopPropagation()
    setIsDragging(false)

    const file = e.dataTransfer.files[0]
    if (file) {
      if (validateRequirementsFile(file)) {
        setSelectedFile(file)
        setError('')
      } else {
        const errorMessage = 'Please upload a PDF, DOCX, TXT, or MD file for requirements'
        setError(errorMessage)
        setToast({ message: errorMessage, type: 'error', show: true })
        setSelectedFile(null)
      }
    }
  }

  const handleContextDragOver = (e) => {
    e.preventDefault()
    e.stopPropagation()
    setIsContextDragging(true)
  }

  const handleContextDragLeave = (e) => {
    e.preventDefault()
    e.stopPropagation()
    setIsContextDragging(false)
  }

  const handleContextDrop = (e) => {
    e.preventDefault()
    e.stopPropagation()
    setIsContextDragging(false)

    const file = e.dataTransfer.files[0]
    if (file) {
      if (validateContextFile(file)) {
        setSelectedContextFile(file)
        setError('')
      } else {
        const errorMessage = 'Please upload a TXT, JSON, DOCX, CSV, PNG, or PDF file for context'
        setError(errorMessage)
        setToast({ message: errorMessage, type: 'error', show: true })
        setSelectedContextFile(null)
      }
    }
  }

  const handleBoxClick = () => {
    fileInputRef.current?.click()
  }

  const handleContextBoxClick = () => {
    contextFileInputRef.current?.click()
  }

  const handleSaveToIndex = async () => {
    if (!results) {
      const errorMessage = 'No test cases available. Please generate test cases first.'
      setError(errorMessage)
      setToast({ message: errorMessage, type: 'error', show: true })
      return
    }

    setSavingToIndex(true)
    setError('')
    setSuccess('')

    try {
      let allTestCases = []
      let userStoryTitle = selectedFile?.name || 'Uploaded Requirements'
      let userStoryDescription = ''

      // Parse the test case data from results
      if (results.test_case_json) {
        const parsedData = typeof results.test_case_json === 'string'
          ? JSON.parse(results.test_case_json)
          : results.test_case_json

        if (parsedData.user_stories && Array.isArray(parsedData.user_stories)) {
          parsedData.user_stories.forEach((story) => {
            userStoryTitle = story.title || results.formatted_user_stories?.title || results.formatted_user_stories?.Summary || selectedFile?.name || 'Uploaded Requirements'
            userStoryDescription = story.description || results.formatted_user_stories?.description || ''

            if (story.test_cases && Array.isArray(story.test_cases)) {
              story.test_cases.forEach((tc) => {
                const mergedTestCase = { ...tc }
                allTestCases.push(mergedTestCase)
              })
            }
          })
        } else if (Array.isArray(parsedData)) {
          allTestCases = parsedData
        } else {
          allTestCases = [parsedData]
        }
      } else if (results.test_case) {
        allTestCases = Array.isArray(results.test_case) ? results.test_case : [results.test_case]
      } else if (results.formatted_test_cases) {
        allTestCases = Array.isArray(results.formatted_test_cases) ? results.formatted_test_cases : [results.formatted_test_cases]
      }

      if (allTestCases.length === 0) {
        throw new Error('No test case data available to save')
      }

      // Determine user story ID
      let userStoryId = results.unique_id

      if (!userStoryId) {
        if (allTestCases.length > 0) {
          const firstTc = allTestCases[0]
          if (firstTc.user_story_id) {
            userStoryId = firstTc.user_story_id
          } else if (firstTc.test_case_id && firstTc.test_case_id.startsWith('TC_US_')) {
            const parts = firstTc.test_case_id.split('_')
            if (parts.length >= 3) {
              userStoryId = `US_${parts[2]}`
            }
          }
        }
      }

      if (!userStoryId) {
        userStoryId = `upload_${Date.now()}`
      }

      const response = await apiService.saveToIndex({
        test_cases: allTestCases,
        unique_id: userStoryId,
        context_content: contextText || '',
        metadata: {
          source: 'upload_requirements',
          user_story_id: userStoryId,
          user_story_title: userStoryTitle,
          user_story_description: userStoryDescription,
        },
        index_name: defaultIndexName,
      })

      const isPartial = response.partial === true
      const toastType = isPartial ? 'warning' : 'success'
      const toastMsg = isPartial ? 'Saved to files only (rate limit reached)' : 'Saved successfully'
      setSuccess(toastMsg)
      setToast({ message: toastMsg, type: toastType, show: true })
      updateSessionState({ has_unsaved_changes: false })
      setSavedCurrentResultsToIndex(true)
    } catch (err) {
      console.error('Save to index error:', err)
      const errorMsg = err.response?.data?.detail || err.message || 'Failed to save to index'
      setError(errorMsg)
      setToast({ message: 'Save to index failed', type: 'error', show: true })
    } finally {
      setSavingToIndex(false)
    }
  }

  const handleGenerate = async () => {
    if (!selectedFile) {
      const errorMessage = 'Please select a requirements file to upload'
      setError(errorMessage)
      setToast({ message: errorMessage, type: 'error', show: true })
      return
    }

    setLoading(true)
    setError('')

    try {
      const formData = new FormData()
      formData.append('file', selectedFile)

      // === Include KG context (if fetched) along with manual context ===
      const combinedContext = [contextText, kgResult]
        .map(s => (s || '').trim())
        .filter(Boolean)
        .join('\n\n')
      formData.append('context', combinedContext)

      if (selectedDomain) {
        formData.append('domain', selectedDomain)
      }
      if (selectedSubDomain) {
        formData.append('sub_domain', selectedSubDomain)
      }
      let backendPreset = 'basic'
      let testCasesCount = '5'

      if (selectedPreset === 'custom') {
        backendPreset = 'basic'
        testCasesCount = customTestCases.toString()
        formData.append('test_types', Array.isArray(customTypes) ? customTypes.join(', ') : customTypes)
        formData.append('sub_types', Array.isArray(customSubTypes) ? customSubTypes.join(', ') : customSubTypes)
      } else {
        const presetMapping = {
          basic: 'basic',
          standard: 'standard',
          comprehensive: 'comprehensive'
        }
        backendPreset = presetMapping[selectedPreset] || 'basic'
        testCasesCount = presets[selectedPreset].testCases.toString()
      }

      formData.append('preset', backendPreset)
      formData.append('testCasesCount', testCasesCount)

      // Add context file if selected
      if (selectedContextFile) {
        formData.append('contextFile', selectedContextFile)
      }

      const response = await apiService.generateFromUpload(formData)

      setResults(response)
      setSavedCurrentResultsToIndex(false)
      updateSessionState({
        generated_results: response,
        has_unsaved_changes: true,
        generation_timestamp: new Date().toISOString(),
        generated_page: 'upload_requirements',
      })
      const successMessage = 'Test cases generated successfully!'
      setSuccess(successMessage)
      setToast({ message: successMessage, type: 'success', show: true })
    } catch (err) {
      const errorMessage = err.response?.data?.detail || 'Failed to generate test cases'
      setError(errorMessage)
      setToast({ message: 'Generation failed', type: 'error', show: true })
    } finally {
      setLoading(false)
    }
  }

  // Helper: KG query strictly from the uploaded Requirements file (TXT/MD only)
  const getKGQueryFromUploadFileOnly = () => {
    return new Promise((resolve) => {
      if (!selectedFile) return resolve('')

      const lower = selectedFile.name.toLowerCase()
      const isTextLike =
        selectedFile.type === 'text/plain' ||
        lower.endsWith('.txt') ||
        lower.endsWith('.md')

      if (!isTextLike) {
        // Not readable (client-side) → do NOT fallback to contextText per requirement
        return resolve('')
      }

      const reader = new FileReader()
      reader.onload = (e) => {
        const text = (e.target?.result || '').toString()
        resolve(text.trim())
      }
      reader.onerror = () => resolve('')
      reader.readAsText(selectedFile)
    })
  }

  // ===== KG: Fetch Additional Context (from Knowledge Graph) =====
  const fetchKGData = async () => {
    if (!selectedFile) {
      setToast({
        message: 'Please upload a requirements file first to fetch KG data.',
        type: 'warning',
        show: true
      })
      return
    }

    try {
      setKgLoading(true)
      setKgFetched(true)

      // Only use the uploaded requirements file (no other sources)
      const kgQuery = await getKGQueryFromUploadFileOnly()

      if (!kgQuery) {
        setToast({
          message:
            'Cannot fetch Additional Context: the uploaded file is not a readable text format (TXT/MD). Please upload a TXT/MD file to use KG.',
          type: 'error',
          show: true
        })
        setKgModel(null)
        setKgShow({ epic: false, feature: false, userStory: false, testCase: false, defects: false })
        return
      }

      const { rawGraphContext, kgModel: model, counts } = await getKnowledgeGraphModel(kgQuery)
      setKgResult(rawGraphContext || '')

      const hasAny = counts.features > 0 || counts.userStories > 0 || counts.testCases > 0 || counts.defects > 0

      if (!model || !hasAny) {
        setKgModel(null)
        setKgShow({ epic: false, feature: false, userStory: false, testCase: false, defects: false })
        return
      }

      setKgModel(model)
      // Keep toggles OFF initially
      setKgShow({ epic: false, feature: false, userStory: false, testCase: false, defects: false })
    } catch (error) {
      console.error('KG Error:', error)
      setToast({ message: 'Failed to fetch KG data', type: 'error', show: true })
      setKgModel(null)
      setKgShow({ epic: false, feature: false, userStory: false, testCase: false, defects: false })
    } finally {
      setKgLoading(false)
    }
  }

  // ===== KG: Derived data =====
  const kgCounts = kgModel ? collectCountsFromModel(kgModel) : { features: 0, userStories: 0, testCases: 0, defects: 0 }
  const kgHasData = kgModel && (kgCounts.features > 0 || kgCounts.userStories > 0 || kgCounts.testCases > 0 || kgCounts.defects > 0)
  const anyToggleOn = Object.values(kgShow).some(Boolean)
  const hasEpic = Boolean(kgModel?.epic?.title) && kgHasData
  const kgTcRows = kgModel ? flattenTestCasesFromModel(kgModel) : []
  const kgDefectRows = kgModel ? collectDefectsWithLinksFromModel(kgModel) : []

  return (
    <div className="max-w-6xl mx-auto pb-6">
      <h2 className="text-3xl font-bold text-gray-800 mb-2">Upload Requirements</h2>

      <div className="space-y-8">
        {/* Upload Requirements Section */}
        <div className="bg-white rounded-lg shadow-md p-6">
          <div className="flex items-center mb-4">
            <h3 className="text-lg font-semibold text-gray-800">Upload Requirements</h3>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <div className="lg:col-span-2">
              <div
                className={`flex justify-center px-6 pt-8 pb-8 border-2 border-dashed rounded-lg transition-colors cursor-pointer ${
                  isDragging ? 'border-primary bg-blue-50' : 'border-gray-300 hover:border-primary hover:bg-gray-50'
                }`}
                onDragOver={handleDragOver}
                onDragLeave={handleDragLeave}
                onDrop={handleDrop}
                onClick={handleBoxClick}
              >
                <div className="space-y-2 text-center pointer-events-none">
                  <Upload className={`mx-auto h-12 w-12 ${isDragging ? 'text-primary' : 'text-gray-400'}`} />
                  <p className="text-sm text-gray-600">Drag and drop file here</p>
                  <p className="text-xs text-gray-500">Limit 200MB per file. (PDF, DOCX, TXT, MD)</p>
                  {selectedFile && (
                    <div className="text-sm text-green-600 font-medium mt-2">
                      <p>✓ Selected: {selectedFile.name}</p>
                      <p className={`text-xs ${(selectedFile.size / (1024 * 1024)) <= 200 ? 'text-green-600' : 'text-blue-600'}`}>
                        File Size: {(selectedFile.size / (1024 * 1024)).toFixed(2)} MB
                      </p>
                    </div>
                  )}
                </div>
                <input
                  ref={fileInputRef}
                  id="file-upload"
                  name="file-upload"
                  type="file"
                  className="sr-only"
                  accept=".pdf,.docx,.txt,.md"
                  onChange={handleFileChange}
                />
              </div>
              <div className="mt-2 flex justify-end">
                <button
                  type="button"
                  onClick={handleBoxClick}
                  className="px-4 py-2 text-sm font-medium text-gray-700 bg-gray-100 border border-gray-300 rounded-lg hover:bg-gray-200 focus:outline-none focus:ring-2 focus:ring-primary focus:border-transparent"
                >
                  Browse Files
                </button>
              </div>
            </div>

            <div>
              <h4 className="text-sm font-medium text-gray-700 mb-2">Supported Formats</h4>
              <div className="space-y-1 text-sm text-gray-600">
                <div>- TXT - Plain text</div>
                <div>- DOCX - Word document</div>
                <div>- PDF - PDF document</div>
                <div>- MD - Markdown</div>
              </div>
            </div>
          </div>
        </div>

        {/* Business Domain Section */}
        <div className="bg-white rounded-lg shadow-md p-6 mb-6">
          <div className="mb-4">
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Select Business Domain:
              <Info className="inline h-4 w-4 ml-1 text-gray-400" title="Select a business domain to generate domain-specific test cases" />
            </label>
            <div className="relative">
              <select
                value={selectedDomain}
                onChange={(e) => setSelectedDomain(e.target.value)}
                className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent appearance-none bg-white text-gray-900"
                disabled={loadingDomains}
              >
                <option value="">None - Generate generic test cases</option>
                {domains.map((domain) => (
                  <option key={domain.name} value={domain.name}>
                    {domain.name}
                  </option>
                ))}
              </select>
              <ChevronDown className="absolute right-3 top-1/2 transform -translate-y-1/2 h-5 w-5 text-gray-400 pointer-events-none" />
            </div>
          </div>

          {selectedDomain && domains.find(d => d.name === selectedDomain)?.subdomains?.length > 0 && (
            <div className="mb-4">
              <label className="block text-sm font-medium text-gray-700 mb-2">
                Select Sub-Domain:
              </label>
              <div className="relative">
                <select
                  value={selectedSubDomain}
                  onChange={(e) => setSelectedSubDomain(e.target.value)}
                  className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent appearance-none bg-white text-gray-900"
                >
                  <option value="">None</option>
                  {domains.find(d => d.name === selectedDomain).subdomains.map((sub, idx) => (
                    <option key={idx} value={sub}>
                      {sub}
                    </option>
                  ))}
                </select>
                <ChevronDown className="absolute right-3 top-1/2 transform -translate-y-1/2 h-5 w-5 text-gray-400 pointer-events-none" />
              </div>
            </div>
          )}
        </div>

        {/* Quick Configuration Section */}
        <div className="bg-white rounded-lg shadow-md p-6">
          <div className="flex items-center mb-4">
            <h3 className="text-lg font-semibold text-gray-800">Quick Configuration</h3>
          </div>

          <div className="mb-4">
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Choose a preset configuration:
            </label>
            <div className="relative">
              <select
                value={selectedPreset}
                onChange={(e) => {
                  setSelectedPreset(e.target.value)
                  console.log(`Preset changed to: ${e.target.value}`, presets[e.target.value])
                }}
                className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent appearance-none bg-white text-gray-900"
              >
                {Object.entries(presets).map(([key, preset]) => (
                  <option key={key} value={key}>
                    {preset.name}
                  </option>
                ))}
                <option value="custom">Custom</option>
              </select>
              <ChevronDown className="absolute right-3 top-1/2 transform -translate-y-1/2 h-5 w-5 text-gray-400 pointer-events-none" />
            </div>
          </div>

          {selectedPreset === 'custom' ? (
            <div className="bg-gray-50 rounded-lg p-4 mt-2 space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2 flex items-center gap-2">
                  Number of Test Cases:
                  <Info className="h-4 w-4 text-gray-400" />
                </label>
                <div className="relative">
                  <input
                    type="range"
                    min="1"
                    max="100"
                    value={customTestCases}
                    onChange={(e) => setCustomTestCases(parseInt(e.target.value))}
                    className="w-full h-2 bg-gray-200 rounded-lg appearance-none cursor-pointer"
                    style={{
                      background: `linear-gradient(to right, #dc2626 0%, #dc2626 ${(customTestCases - 1) / 99 * 100}%, #e5e7eb ${(customTestCases - 1) / 99 * 100}%, #e5e7eb 100%)`
                    }}
                  />
                  <div className="flex justify-between items-center mt-2">
                    <span className="text-xs text-gray-500">1</span>
                    <span className="text-lg font-semibold text-red-600">{customTestCases}</span>
                    <span className="text-xs text-gray-500">100</span>
                  </div>
                </div>
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2 flex items-center gap-2">
                  Select Test Case Types:
                  <Info className="h-4 w-4 text-gray-400" />
                </label>
                <div className="relative">
                  <div
                    className="w-full min-h-[42px] px-3 py-2 border-2 border-red-500 rounded-lg bg-white flex flex-wrap gap-2 items-center cursor-pointer"
                    onClick={() => setShowTypesDropdown(!showTypesDropdown)}
                  >
                    {customTypes.length > 0 ? (
                      customTypes.map((type) => (
                        <span
                          key={type}
                          className="inline-flex items-center gap-1 px-3 py-1 bg-red-600 text-white text-sm rounded-full"
                        >
                          {type}
                          <X
                            className="h-3 w-3 cursor-pointer hover:text-red-200"
                            onClick={(e) => {
                              e.stopPropagation()
                              handleTypeToggle(type)
                            }}
                          />
                        </span>
                      ))
                    ) : (
                      <span className="text-gray-400 text-sm">Select types...</span>
                    )}
                    <ChevronDown className="h-4 w-4 text-gray-400 ml-auto" />
                  </div>
                  {showTypesDropdown && (
                    <div className="absolute z-10 w-full mt-1 bg-white border border-gray-300 rounded-lg shadow-lg max-h-48 overflow-y-auto">
                      {availableTypes.map((type) => (
                        <div
                          key={type}
                          className={`px-4 py-2 cursor-pointer hover:bg-gray-100 ${customTypes.includes(type) ? 'bg-red-50' : ''}`}
                          onClick={() => { handleTypeToggle(type) }}
                        >
                          <div className="flex items-center gap-2">
                            <input type="checkbox" checked={customTypes.includes(type)} readOnly className="w-4 h-4 text-red-600 rounded focus:ring-red-500" />
                            <span className="text-sm text-gray-700">{type}</span>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2 flex items-center gap-2">
                  Select Test Case Sub-Types:
                  <Info className="h-4 w-4 text-gray-400" />
                </label>
                <div className="relative">
                  <div
                    className="w-full min-h-[42px] px-3 py-2 border-2 border-red-500 rounded-lg bg-white flex flex-wrap gap-2 items-center cursor-pointer"
                    onClick={() => setShowSubTypesDropdown(!showSubTypesDropdown)}
                  >
                    {customSubTypes.length > 0 ? (
                      customSubTypes.map((subType) => (
                        <span
                          key={subType}
                          className="inline-flex items-center gap-1 px-3 py-1 bg-red-600 text-white text-sm rounded-full"
                        >
                          {subType}
                          <X
                            className="h-3 w-3 cursor-pointer hover:text-red-200"
                            onClick={(e) => {
                              e.stopPropagation()
                              handleSubTypeToggle(subType)
                            }}
                          />
                        </span>
                      ))
                    ) : (
                      <span className="text-gray-400 text-sm">Select sub-types...</span>
                    )}
                    <ChevronDown className="h-4 w-4 text-gray-400 ml-auto" />
                  </div>
                  {showSubTypesDropdown && (
                    <div className="absolute z-10 w-full mt-1 bg-white border border-gray-300 rounded-lg shadow-lg max-h-48 overflow-y-auto">
                      {availableSubTypes.map((subType) => (
                        <div
                          key={subType}
                          className={`px-4 py-2 cursor-pointer hover:bg-gray-100 ${customSubTypes.includes(subType) ? 'bg-red-50' : ''}`}
                          onClick={() => { handleSubTypeToggle(subType) }}
                        >
                          <div className="flex items-center gap-2">
                            <input type="checkbox" checked={customSubTypes.includes(subType)} readOnly className="w-4 h-4 text-red-600 rounded focus:ring-red-500" />
                            <span className="text-sm text-gray-700">{subType}</span>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </div>
          ) : (
            <div className="bg-gray-50 rounded-lg p-4">
              <div className="flex justify-between items-center text-sm text-gray-600">
                <span>• <strong>Test Cases:</strong> {presets[selectedPreset].testCases}</span>
                <span>• <strong>Types:</strong> {presets[selectedPreset].types}</span>
                <span>• <strong>Sub-Types:</strong> {presets[selectedPreset].subTypes}</span>
              </div>
            </div>
          )}
        </div>

        {/* Add Contextual Data Section */}
        <div className="bg-white rounded-lg shadow-md p-6">
          <div className="flex items-center mb-4">
            <h3 className="text-lg font-semibold text-gray-800">Add Contextual Data (Optional)</h3>
          </div>

          <div className="mb-6">
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Add additional context manually (you can also provide a URL):
            </label>
            <textarea
              className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent resize-y text-gray-900 bg-white placeholder-gray-400"
              rows="4"
              placeholder="Enter any additional context, background information, or paste a URL..."
              value={contextText}
              onChange={(e) => setContextText(e.target.value)}
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Upload a context file (TXT, JSON, DOCX, CSV, PNG, PDF)
            </label>
            <div
              className={`flex justify-center px-6 pt-8 pb-8 border-2 border-dashed rounded-lg transition-colors cursor-pointer ${
                isContextDragging ? 'border-primary bg-blue-50' : 'border-gray-300 hover:border-primary hover:bg-gray-50'
              }`}
              onDragOver={handleContextDragOver}
              onDragLeave={handleContextDragLeave}
              onDrop={handleContextDrop}
              onClick={handleContextBoxClick}
            >
              <div className="space-y-2 text-center pointer-events-none">
                <Upload className={`mx-auto h-12 w-12 ${isContextDragging ? 'text-primary' : 'text-gray-400'}`} />
                <p className="text-sm text-gray-600">Drag and drop file here</p>
                <p className="text-xs text-gray-500">Limit 200MB per file. (TXT, JSON, DOCX, CSV, PNG, PDF)</p>
                {selectedContextFile && (
                  <div className="text-sm text-green-600 font-medium mt-2">
                    <p>✓ Selected: {selectedContextFile.name}</p>
                    <p className={`text-xs ${(selectedContextFile.size / (1024 * 1024)) <= 200 ? 'text-green-600' : 'text-blue-600'}`}>
                      File Size: {(selectedContextFile.size / (1024 * 1024)).toFixed(2)} MB
                    </p>
                  </div>
                )}
              </div>
              <input
                ref={contextFileInputRef}
                id="context-file-upload"
                name="context-file-upload"
                type="file"
                className="sr-only"
                accept=".pdf,.docx,.txt,.json,.csv,.png"
                onChange={handleContextFileChange}
              />
            </div>
            <div className="mt-2 flex justify-end">
              <button
                type="button"
                onClick={handleContextBoxClick}
                className="px-4 py-2 text-sm font-medium text-gray-700 bg-gray-100 border border-gray-300 rounded-lg hover:bg-gray-200 focus:outline-none focus:ring-2 focus:ring-primary focus:border-transparent"
              >
                Browse files
              </button>
            </div>
          </div>
        </div>

        {/* ===== KG Button & Preview (KG query ONLY from uploaded requirements file) ===== */}
        <div className="bg-white rounded-lg shadow-md p-6">
          <div className="mb-4">
            <button
              onClick={fetchKGData}
              disabled={kgLoading}
              className="w-full bg-purple-200 hover:bg-purple-300 text-purple-800 px-6 py-3 rounded-lg font-medium transition-all flex items-center justify-center disabled:opacity-50"
            >
              {kgLoading ? (
                <>
                  <Loader className="animate-spin h-5 w-5 mr-2" />
                  Fetching Additional Context...
                </>
              ) : (
                'Additional Context from Knowledge Graph'
              )}
            </button>
          </div>

          {/* Preview area */}
          <div className="mt-4">
            {kgFetched && !kgHasData && (
              <div className="text-sm text-gray-700 bg-gray-50 border border-gray-200 rounded-md px-4 py-3">
                No Additional context present for the available input.
              </div>
            )}

            {kgHasData && (
              <>
                <ToggleButtons
                  show={kgShow}
                  setShow={setKgShow}
                  counts={kgCounts}
                  hasEpic={Boolean(kgModel?.epic?.title)}
                />

                {anyToggleOn && (
                  <div className="mb-3 text-sm text-gray-700">
                    {kgCounts.features > 0 && (
                      <span className="inline-flex items-center gap-2 bg-blue-100 text-blue-800 px-3 py-1 rounded mr-2">
                        <span className="font-medium">Features:</span>
                        <span className="font-bold">{kgCounts.features}</span>
                      </span>
                    )}
                    {kgCounts.userStories > 0 && (
                      <span className="inline-flex items-center gap-2 bg-blue-100 text-blue-800 px-3 py-1 rounded mr-2">
                        <span className="font-medium">User Stories:</span>
                        <span className="font-bold">{kgCounts.userStories}</span>
                      </span>
                    )}
                    {kgCounts.testCases > 0 && (
                      <span className="inline-flex items-center gap-2 bg-blue-100 text-blue-800 px-3 py-1 rounded mr-2">
                        <span className="font-medium">Test Cases:</span>
                        <span className="font-bold">{kgCounts.testCases}</span>
                      </span>
                    )}
                    {kgCounts.defects > 0 && (
                      <span className="inline-flex items-center gap-2 bg-blue-100 text-blue-800 px-3 py-1 rounded">
                        <span className="font-medium">Defects:</span>
                        <span className="font-bold">{kgCounts.defects}</span>
                      </span>
                    )}
                  </div>
                )}

                {/* EPIC */}
                {kgShow.epic && kgModel?.epic?.title && (
                  <Collapsible
                    title="Epic"
                    open={kgShow.epic}
                    onToggle={() => setKgShow(prev => ({ ...prev, epic: !prev.epic }))}
                    right={null}
                  >
                    <div className="text-gray-800 space-y-1">
                      <div>
                        <span className="font-medium">Requirement:</span>{' '}
                        <span className="text-gray-700">{kgModel.requirement_title}</span>
                      </div>
                      <div>
                        <span className="font-medium">Epic ID:</span> {kgModel.epic.id}
                      </div>
                      <div>
                        <span className="font-medium">Epic Title:</span> {kgModel.epic.title}
                      </div>
                      <div>
                        <span className="font-medium">Description:</span>{' '}
                        <span className="text-gray-700">{kgModel.epic.description || '—'}</span>
                      </div>
                    </div>
                  </Collapsible>
                )}

                {/* FEATURES */}
                {kgCounts.features > 0 && kgShow.feature && (
                  <Collapsible
                    title="Features"
                    open={kgShow.feature}
                    onToggle={() => setKgShow(prev => ({ ...prev, feature: !prev.feature }))}
                    right={<span className="text-sm text-gray-600">Total: {kgCounts.features}</span>}
                  >
                    <div className="overflow-x-auto">
                      <table className="w-full text-sm border border-gray-300 rounded-md">
                        <thead className="bg-gray-100">
                          <tr>
                            <th className="border px-3 py-2 text-left w-28">Feature ID</th>
                            <th className="border px-3 py-2 text-left">Feature Title</th>
                            <th className="border px-3 py-2 text-left w-36">User Stories</th>
                            <th className="border px-3 py-2 text-left w-36">Test Cases</th>
                          </tr>
                        </thead>
                        <tbody>
                          {(kgModel.epic.features || []).map((f) => {
                            const usCount = (f.user_stories || []).length
                            const tcCount = (f.user_stories || []).reduce(
                              (acc, us) => acc + (us.test_cases || []).length,
                              0
                            )
                            return (
                              <tr key={f.id}>
                                <td className="border px-3 py-2">{f.id}</td>
                                <td className="border px-3 py-2">{f.title}</td>
                                <td className="border px-3 py-2">{usCount}</td>
                                <td className="border px-3 py-2">{tcCount}</td>
                              </tr>
                            )
                          })}
                          {kgModel.epic.features?.length === 0 && (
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

                {/* USER STORIES */}
                {kgCounts.userStories > 0 && kgShow.userStory && (
                  <Collapsible
                    title="User Stories"
                    open={kgShow.userStory}
                    onToggle={() => setKgShow(prev => ({ ...prev, userStory: !prev.userStory }))}
                    right={<span className="text-sm text-gray-600">Total: {kgCounts.userStories}</span>}
                  >
                    <div className="overflow-x-auto">
                      <table className="w-full text-sm border border-gray-300 rounded-md">
                        <thead className="bg-gray-100">
                          <tr>
                            <th className="border px-3 py-2 text-left w-28">US ID</th>
                            <th className="border px-3 py-2 text-left">User Story Title</th>
                            <th className="border px-3 py-2 text-left">Feature</th>
                            <th className="border px-3 py-2 text-left w-36">Test Cases</th>
                          </tr>
                        </thead>
                        <tbody>
                          {(kgModel.epic.features || []).flatMap((f) =>
                            (f.user_stories || []).map((us) => (
                              <tr key={us.id}>
                                <td className="border px-3 py-2">{us.id}</td>
                                <td className="border px-3 py-2">{us.title}</td>
                                <td className="border px-3 py-2">{f.title}</td>
                                <td className="border px-3 py-2">{(us.test_cases || []).length}</td>
                              </tr>
                            ))
                          )}
                          {kgCounts.userStories === 0 && (
                            <tr>
                              <td className="border px-3 py-2 text-center text-gray-500" colSpan={4}>
                                No user stories found.
                              </td>
                            </tr>
                          )}
                        </tbody>
                      </table>
                    </div>
                  </Collapsible>
                )}

                {/* TEST CASES */}
                {kgCounts.testCases > 0 && kgShow.testCase && (
                  <Collapsible
                    title="Test Cases (with Steps)"
                    open={kgShow.testCase}
                    onToggle={() => setKgShow(prev => ({ ...prev, testCase: !prev.testCase }))}
                    right={<span className="text-sm text-gray-600">Total: {kgTcRows.length}</span>}
                  >
                    <div className="overflow-x-auto">
                      <table className="w-full text-sm border border-gray-300 rounded-md">
                        <thead className="bg-gray-100">
                          <tr>
                            <th className="border px-3 py-2 text-left w-24">TC ID</th>
                            <th className="border px-3 py-2 text-left">Title</th>
                            <th className="border px-3 py-2 text-left">Description</th>
                            <th className="border px-3 py-2 text-left w-24">Priority</th>
                            <th className="border px-3 py-2 text-left w-28">Type</th>
                            <th className="border px-3 py-2 text-left w-28">Sub-Type</th>
                            <th className="border px-3 py-2 text-left w-28">User Story</th>
                            <th className="border px-3 py-2 text-left w-28">Feature</th>
                            <th className="border px-3 py-2 text-left w-24">Steps</th>
                          </tr>
                        </thead>
                        <tbody>
                          {kgTcRows.map((r) => (
                            <tr key={r.test_case_id}>
                              <td className="border px-3 py-2">{r.test_case_id}</td>
                              <td className="border px-3 py-2">{r.test_case_title}</td>
                              <td className="border px-3 py-2">{r.test_case_description || '—'}</td>
                              <td className="border px-3 py-2">{r.priority || '—'}</td>
                              <td className="border px-3 py-2">{r.type || '—'}</td>
                              <td className="border px-3 py-2">{r.sub_type || '—'}</td>
                              <td className="border px-3 py-2">{r.user_story_title}</td>
                              <td className="border px-3 py-2">{r.feature_title}</td>
                              <td className="border px-3 py-2">
                                {r.steps.length > 0 ? (
                                  <ol className="list-decimal list-inside space-y-1">
                                    {r.steps.map((s, idx) => (
                                      <li key={idx}>{s}</li>
                                    ))}
                                  </ol>
                                ) : (
                                  <span className="text-gray-500">No steps</span>
                                )}
                              </td>
                            </tr>
                          ))}
                          {kgTcRows.length === 0 && (
                            <tr>
                              <td className="border px-3 py-2 text-center text-gray-500" colSpan={9}>
                                No test cases found.
                              </td>
                            </tr>
                          )}
                        </tbody>
                      </table>
                    </div>
                  </Collapsible>
                )}

                {/* DEFECTS */}
                {kgCounts.defects > 0 && kgShow.defects && (
                  <Collapsible
                    title="Defects"
                    open={kgShow.defects}
                    onToggle={() => setKgShow(prev => ({ ...prev, defects: !prev.defects }))}
                    right={<span className="text-sm text-gray-600">Total: {kgDefectRows.length}</span>}
                  >
                    <div className="overflow-x-auto">
                      <table className="w-full text-sm border border-gray-300 rounded-md">
                        <thead className="bg-gray-100">
                          <tr>
                            <th className="border px-3 py-2 text-left w-28">Defect ID</th>
                            <th className="border px-3 py-2 text-left">Title</th>
                            <th className="border px-3 py-2 text-left w-24">Severity</th>
                            <th className="border px-3 py-2 text-left w-24">TC ID</th>
                            <th className="border px-3 py-2 text-left w-48">Test Case Title</th>
                            <th className="border px-3 py-2 text-left w-48">User Story</th>
                            <th className="border px-3 py-2 text-left w-48">Feature</th>
                          </tr>
                        </thead>
                        <tbody>
                          {kgDefectRows.map((d) => (
                            <tr key={d.id}>
                              <td className="border px-3 py-2">{d.id}</td>
                              <td className="border px-3 py-2">{d.title}</td>
                              <td className="border px-3 py-2">{d.severity || '—'}</td>
                              <td className="border px-3 py-2">{d.linked_tc_id || '—'}</td>
                              <td className="border px-3 py-2">{d.linked_tc_title}</td>
                              <td className="border px-3 py-2">{d.linked_us_title}</td>
                              <td className="border px-3 py-2">{d.linked_feature_title}</td>
                            </tr>
                          ))}
                          {kgDefectRows.length === 0 && (
                            <tr>
                              <td className="border px-3 py-2 text-center text-gray-500" colSpan={7}>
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

        {/* Generate button */}
        <div className="flex justify-start">
          <button
            onClick={handleGenerate}
            disabled={loading || !selectedFile || results}
            className="bg-gradient-to-r from-blue-200 to-blue-300 hover:from-blue-300 hover:to-blue-400 text-blue-800 px-6 py-3 rounded-lg font-medium disabled:opacity-50 disabled:cursor-not-allowed transition-all flex items-center justify-center"
          >
            {loading ? (
              <>
                <Loader className="animate-spin h-5 w-5 mr-2" />
                Generating Test Cases...
              </>
            ) : results ? (
              <>
                <CheckCircle className="h-5 w-5 mr-2" />
                Test Cases Already Generated
              </>
            ) : (
              'Generate Test Cases'
            )}
          </button>
        </div>
      </div>

      {results && (
        <div className="bg-white rounded-lg shadow-md p-6">
          <div className="flex items-center justify-between mb-6">
            <div className="flex items-center">
              <CheckCircle className="h-6 w-6 text-green-500 mr-2" />
              <h3 className="text-xl font-bold text-gray-800">Test Cases Generated Successfully!</h3>
            </div>
            {selectedPreset && (
              <div className="bg-blue-50 border border-blue-200 rounded-lg px-4 py-2">
                <div className="text-xs text-blue-600 font-medium">Preset Configuration</div>
                <div className="text-sm text-blue-800 font-semibold">
                  {selectedPreset === 'custom' ? 'Custom' : presets[selectedPreset].name}
                </div>
              </div>
            )}
          </div>

          <TestCaseTable
            results={results}
            preset={selectedPreset === 'custom'
              ? {
                name: 'Custom',
                testCases: customTestCases,
                types: Array.isArray(customTypes) ? customTypes.join(', ') : customTypes,
                subTypes: Array.isArray(customSubTypes) ? customSubTypes.join(', ') : customSubTypes
              }
              : presets[selectedPreset]
            }
            editedTestCases={editedTestCases}
            onTestCaseEdit={handleTestCaseEdit}
          />

          <div className="mt-6 flex flex-wrap gap-4">
            <button
              className="flex-1 min-w-[200px] bg-blue-200 hover:bg-blue-300 text-blue-800 px-4 py-2 rounded-lg font-medium transition-colors flex items-center justify-center disabled:opacity-50 disabled:cursor-not-allowed"
              onClick={handleSaveToIndex}
              disabled={savingToIndex || savedCurrentResultsToIndex}
            >
              {savingToIndex ? (
                <>
                  <Loader className="animate-spin h-5 w-5 mr-2" />
                  Saving...
                </>
              ) : savedCurrentResultsToIndex ? (
                <>
                  <CheckCircle className="h-5 w-5 mr-2" />
                  Already Added to Index
                </>
              ) : (
                'Save to Index'
              )}
            </button>
            <button
              className="flex-1 min-w-[200px] bg-purple-200 hover:bg-purple-300 text-purple-800 px-4 py-2 rounded-lg font-medium transition-colors flex items-center justify-center"
              onClick={() => {
                const dataStr = JSON.stringify(results, null, 2)
                const dataBlob = new Blob([dataStr], { type: 'application/json' })
                const url = URL.createObjectURL(dataBlob)
                const link = document.createElement('a')
                link.href = url
                link.download = `test-cases-${new Date().getTime()}.json`
                link.click()
                URL.revokeObjectURL(url)
              }}
            >
              <Download className="h-5 w-5 mr-2" />
              Download JSON
            </button>
            <button
              className="flex-1 min-w-[200px] bg-green-200 hover:bg-green-300 text-green-800 px-4 py-2 rounded-lg font-medium transition-colors flex items-center justify-center"
              onClick={() => {
                try {
                  const testCaseData = results.test_case_json || results.test_case || results
                  const testCaseJson = typeof testCaseData === 'string' ? JSON.parse(testCaseData) : testCaseData

                  let csvContent = ''
                  const headers = ['User Story ID', 'User Story Title', 'Test Case ID', 'Test Case Title', 'Test Case Description', 'Test Priority', 'Test Type', 'Sub Type', 'Preconditions', 'Test Data', 'Test Steps', 'Expected Result', 'Status']
                  csvContent += headers.join(',') + '\n'

                  if (testCaseJson.user_stories) {
                    testCaseJson.user_stories.forEach(story => {
                      const sortedTestCases = sortTestCasesBySubType(story.test_cases || [])
                      sortedTestCases.forEach(tc => {
                        const row = [
                          story.user_story_id || '',
                          `"${(story.title || '').replace(/"/g, '""')}"`,
                          tc.test_case_id || '',
                          `"${(tc.test_case_title || '').replace(/"/g, '""')}"`,
                          `"${(tc.test_case_description || '').replace(/"/g, '""')}"`,
                          tc.test_priority || '',
                          tc.test_type || '',
                          tc.sub_type || '',
                          `"${(tc.preconditions?.join('; ') || '').replace(/"/g, '""')}"`,
                          `"${(JSON.stringify(tc.test_data || {})).replace(/"/g, '""')}"`,
                          `"${(tc.test_steps?.plain_english?.map(s => (s || '').trim()).filter(s => s).join('\n') || '').replace(/"/g, '""')}"`,
                          `"${(tc.expected_result || '').replace(/"/g, '""')}"`,
                          tc.status || ''
                        ]
                        csvContent += row.join(',') + '\n'
                      })
                    })
                  }

                  const blob = new Blob(['\ufeff' + csvContent], { type: 'text/csv;charset=utf-8;' })
                  const url = URL.createObjectURL(blob)
                  const link = document.createElement('a')
                  link.href = url
                  link.download = `test-cases-${new Date().getTime()}.csv`
                  link.click()
                  URL.revokeObjectURL(url)
                } catch (err) {
                  console.error('Error downloading Excel:', err)
                  const errorMessage = 'Failed to download Excel file'
                  setError(errorMessage)
                  setToast({ message: errorMessage, type: 'error', show: true })
                }
              }}
            >
              <Download className="h-5 w-5 mr-2" />
              Download Excel
            </button>
            <button
              className="flex-1 min-w-[200px] bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded-lg font-medium transition-colors flex items-center justify-center"
              onClick={async () => {
                try {
                  const testCaseData = results.test_case_json || results.test_case || results
                  const testCaseJson = typeof testCaseData === 'string' ? JSON.parse(testCaseData) : testCaseData

                  const blob = await apiService.downloadDocx(testCaseJson)
                  const url = window.URL.createObjectURL(blob)
                  const link = document.createElement('a')
                  link.href = url
                  link.download = `test-cases-${new Date().getTime()}.docx`
                  document.body.appendChild(link)
                  link.click()
                  document.body.removeChild(link)
                  window.URL.revokeObjectURL(url)
                } catch (err) {
                  console.error('Error downloading Word:', err)
                  const errorMessage = 'Failed to download Word file'
                  setError(errorMessage)
                  setToast({ message: errorMessage, type: 'error', show: true })
                }
              }}
            >
              <Download className="h-5 w-5 mr-2" />
              Download Word
            </button>
            <button
              className="flex-1 min-w-[200px] bg-gray-500 hover:bg-gray-600 text-white px-4 py-2 rounded-lg font-medium transition-colors flex items-center justify-center"
              onClick={() => {
                setResults(null)
                setSelectedFile(null)
                setSelectedContextFile(null)
                setContextText('')
                setError('')
                setSuccess('')
                setEditedTestCases({})
                setSavedCurrentResultsToIndex(false)
                // reset KG state
                setKgResult('')
                setKgModel(null)
                setKgFetched(false)
                setKgShow({ epic: false, feature: false, userStory: false, testCase: false, defects: false })
                if (fileInputRef.current) fileInputRef.current.value = ''
                if (contextFileInputRef.current) contextFileInputRef.current.value = ''
                updateSessionState({
                  generated_results: null,
                  has_unsaved_changes: false,
                  generated_page: null,
                })
              }}
            >
              Discard Results
            </button>
          </div>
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

export default UploadRequirements
