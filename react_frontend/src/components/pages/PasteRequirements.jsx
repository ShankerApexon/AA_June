import { AlertCircle, CheckCircle, ChevronDown, Cloud, Download, Info, Loader, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { apiService } from '../../services/api'
import { sortTestCasesBySubType } from '../../utils/testCaseSorter'
import TestCaseTable from '../TestCaseTable'
import Toast from '../Toast'

// === KG imports
import { getKnowledgeGraphModel } from './KGApi'
import {
  collectCountsFromModel,
  flattenTestCasesFromModel,
  collectDefectsWithLinksFromModel
} from './KgUtils'
import { ToggleButtons, Collapsible } from './KGComponents'

function PasteRequirements({ sessionState, updateSessionState }) {
  const [requirementsText, setRequirementsText] = useState('')
  const [contextText, setContextText] = useState(sessionState.uploaded_context || '')
  const [loading, setLoading] = useState(false)
  const [results, setResults] = useState(null)
  const [error, setError] = useState('')
  const [toast, setToast] = useState({ message: '', type: '', show: false })
  const [defaultIndexName, setDefaultIndexName] = useState('test_jira')
  const [savingToIndex, setSavingToIndex] = useState(false)
  const [domains, setDomains] = useState([])
  const [selectedDomain, setSelectedDomain] = useState('')
  const [selectedSubDomain, setSelectedSubDomain] = useState('')
  const [loadingDomains, setLoadingDomains] = useState(false)
  const [domainSuccess, setDomainSuccess] = useState('')
  const [presetConfig, setPresetConfig] = useState('basic')
  const [uploadedFile, setUploadedFile] = useState(null)
  const [isDragging, setIsDragging] = useState(false)
  const fileInputRef = useRef(null)
  const [customTestCases, setCustomTestCases] = useState(10)
  const [customTypes, setCustomTypes] = useState(['Functional', 'UI/UX', 'API'])
  const [customSubTypes, setCustomSubTypes] = useState(['Positive', 'Negative', 'Edge Case'])
  const [showTypesDropdown, setShowTypesDropdown] = useState(false)
  const [showSubTypesDropdown, setShowSubTypesDropdown] = useState(false)
  const [editedTestCases, setEditedTestCases] = useState({})
  const [savedCurrentResultsToIndex, setSavedCurrentResultsToIndex] = useState(false)

  // === KG-only state (added) ===
  const [kgLoading, setKgLoading] = useState(false)
  const [kgFetched, setKgFetched] = useState(false)
  const [kgResult, setKgResult] = useState('') // raw graph context returned by KG
  const [kgModel, setKgModel] = useState(null)
  const [kgShow, setKgShow] = useState({
    epic: false,
    feature: false,
    userStory: false,
    testCase: false,
    defects: false
  })

  const handleTestCaseEdit = (storyId, index, field, value, testCase) => {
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

  useEffect(() => {
    loadDefaultIndex()
    loadDomains()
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

  const handleFileSelect = (file) => {
    if (file) {
      if (file.size > 200 * 1024 * 1024) {
        const errorMessage = 'File size exceeds 200MB limit'
        setError(errorMessage)
        setToast({ message: errorMessage, type: 'error', show: true })
        return
      }
      const allowedTypes = ['text/plain', 'application/json', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'text/csv', 'image/png', 'application/pdf']
      if (!allowedTypes.some(type => file.type.includes(type.split('/')[1]) || file.name.toLowerCase().endsWith('.txt') || file.name.toLowerCase().endsWith('.json') || file.name.toLowerCase().endsWith('.docx') || file.name.toLowerCase().endsWith('.csv') || file.name.toLowerCase().endsWith('.png') || file.name.toLowerCase().endsWith('.pdf'))) {
        const errorMessage = 'Invalid file type. Allowed: TXT, JSON, DOCX, CSV, PNG, PDF'
        setError(errorMessage)
        setToast({ message: errorMessage, type: 'error', show: true })
        return
      }
      setUploadedFile(file)
      setError('')
    }
  }

  const handleDragOver = (e) => {
    e.preventDefault()
    setIsDragging(true)
  }

  const handleDragLeave = (e) => {
    e.preventDefault()
    setIsDragging(false)
  }

  const handleDrop = (e) => {
    e.preventDefault()
    setIsDragging(false)
    const file = e.dataTransfer.files[0]
    if (file) {
      handleFileSelect(file)
    }
  }

  const handleFileInputChange = (e) => {
    const file = e.target.files[0]
    if (file) {
      handleFileSelect(file)
    }
  }

  const getPresetConfigDetails = () => {
    if (presetConfig === 'custom') {
      return {
        cases: customTestCases,
        types: Array.isArray(customTypes) ? customTypes.join(', ') : customTypes,
        subTypes: Array.isArray(customSubTypes) ? customSubTypes.join(', ') : customSubTypes
      }
    }
    const configs = {
      basic: { cases: 5, types: 'Functional', subTypes: 'Positive, Negative' },
      standard: { cases: 10, types: 'Functional, UI/UX', subTypes: 'Positive, Negative, Edge Case' },
      comprehensive: { cases: 20, types: 'Functional, UI/UX, API', subTypes: 'Positive, Negative, Edge Case, Boundary' }
    }
    return configs[presetConfig] || configs.basic
  }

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

  const handleGenerate = async () => {
    if (!requirementsText.trim()) {
      const errorMessage = 'Please enter requirements text'
      setError(errorMessage)
      setToast({ message: errorMessage, type: 'error', show: true })
      return
    }

    setLoading(true)
    setError('')

    try {
      let contextContent = contextText

      if (uploadedFile) {
        const fileText = await new Promise((resolve, reject) => {
          const reader = new FileReader()
          reader.onload = (e) => resolve(e.target.result)
          reader.onerror = reject
          reader.readAsText(uploadedFile)
        }).catch(() => '')
        if (fileText) {
          contextContent = contextContent ? `${contextContent}\n\n${fileText}` : fileText
        }
      }

      // === KG-only: append KG context if fetched ===
      if (kgResult && kgResult.trim()) {
        contextContent = contextContent ? `${contextContent}\n\n${kgResult}` : kgResult
      }

      const presetDetails = getPresetConfigDetails()
      const testCasesCount = presetDetails.cases.toString()

      let backendPreset = 'basic'
      if (presetConfig === 'custom') {
        backendPreset = 'basic'
      } else {
        const presetMapping = {
          basic: 'basic',
          standard: 'standard',
          comprehensive: 'comprehensive'
        }
        backendPreset = presetMapping[presetConfig] || 'basic'
      }

      const requestData = {
        requirements: requirementsText,
        context: contextContent,
        domain: selectedDomain || undefined,
        sub_domain: selectedSubDomain || undefined,
        preset: backendPreset,
        testCasesCount: testCasesCount,
      }

      if (presetConfig === 'custom') {
        requestData.test_types = Array.isArray(customTypes) ? customTypes.join(', ') : (presetDetails.types || '')
        requestData.sub_types = Array.isArray(customSubTypes) ? customSubTypes.join(', ') : (presetDetails.subTypes || '')
      }

      const response = await apiService.generateFromPaste(requestData)

      setResults(response)
      setSavedCurrentResultsToIndex(false)
      updateSessionState({
        generated_results: response,
        has_unsaved_changes: true,
        generation_timestamp: new Date().toISOString(),
        generated_page: 'paste_requirements',
      })
      const successMessage = 'Test cases generated successfully!'
      setToast({ message: successMessage, type: 'success', show: true })
    } catch (err) {
      const errorMessage = err.response?.data?.detail || 'Failed to generate test cases'
      setError(errorMessage)
      setToast({ message: 'Generation failed', type: 'error', show: true })
    } finally {
      setLoading(false)
    }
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

    try {
      let allTestCases = []
      let userStoryTitle = 'Pasted Requirements'
      let userStoryDescription = ''

      // Parse the test case data from results
      if (results.test_case_json) {
        const parsedData = typeof results.test_case_json === 'string'
          ? JSON.parse(results.test_case_json)
          : results.test_case_json

        if (parsedData.user_stories && Array.isArray(parsedData.user_stories)) {
          parsedData.user_stories.forEach((story, storyIndex) => {
            const storyId = story.user_story_id || `story_${storyIndex}`
            userStoryTitle = story.title || results.formatted_user_stories?.title || results.formatted_user_stories?.Summary || 'Pasted Requirements'
            userStoryDescription = story.description || results.formatted_user_stories?.description || ''

            if (story.test_cases && Array.isArray(story.test_cases)) {
              story.test_cases.forEach((tc, idx) => {
                const editKey = `table_${storyId}_${idx}`
                const edits = editedTestCases[editKey] || {}

                // Create a merged copy instead of mutating original
                const mergedTestCase = { ...tc }

                if (edits.test_case_title !== undefined) mergedTestCase.test_case_title = edits.test_case_title
                if (edits.test_case_description !== undefined) mergedTestCase.test_case_description = edits.test_case_description
                if (edits.preconditions !== undefined) mergedTestCase.preconditions = typeof edits.preconditions === 'string' ? edits.preconditions.split('\n').filter(s => s.trim()) : edits.preconditions
                if (edits.expected_result !== undefined) mergedTestCase.expected_result = edits.expected_result

                if (edits.test_data !== undefined) {
                  try {
                    mergedTestCase.test_data = typeof edits.test_data === 'string' ? JSON.parse(edits.test_data) : edits.test_data
                  } catch (e) {
                    mergedTestCase.test_data = edits.test_data
                  }
                }

                if (edits.test_steps !== undefined) {
                  mergedTestCase.test_steps = {
                    ...(mergedTestCase.test_steps || {}),
                    plain_english: typeof edits.test_steps === 'string' ? edits.test_steps.split('\n').filter(s => s.trim()) : edits.test_steps
                  }
                }

                if (edits.test_steps_bdd !== undefined) {
                  if (!mergedTestCase.test_steps) mergedTestCase.test_steps = {}
                  mergedTestCase.test_steps.bdd = typeof edits.test_steps_bdd === 'string' ? edits.test_steps_bdd.split('\n').filter(s => s.trim()) : edits.test_steps_bdd
                }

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

      const userStoryId = results.unique_id || `paste_${Date.now()}`
      const response = await apiService.saveToIndex({
        test_cases: allTestCases,
        unique_id: userStoryId,
        context_content: contextText || '',
        metadata: {
          source: 'paste_requirements',
          user_story_id: userStoryId,
          user_story_title: userStoryTitle,
          user_story_description: userStoryDescription,
        },
        index_name: defaultIndexName,
      })

      const isPartial = response.partial === true
      const toastType = isPartial ? 'warning' : 'success'
      const toastMsg = isPartial ? 'Saved to files only (rate limit reached)' : 'Saved successfully'
      setToast({ message: toastMsg, type: toastType, show: true })
      updateSessionState({ has_unsaved_changes: false })
      setSavedCurrentResultsToIndex(true)
      setEditedTestCases({})
    } catch (err) {
      console.error('Save to index error:', err)
      const raw = err.response?.data?.detail || err.message || 'Failed to save to index'
      setError(raw)
      setToast({ message: 'Save to index failed', type: 'error', show: true })
    } finally {
      setSavingToIndex(false)
    }
  }

  // ===== KG-only: Fetch Additional Context using pasted requirements =====
  const fetchKGData = async () => {
    const query = (requirementsText || '').trim()
    if (!query) {
      setToast({
        message: 'Please enter requirements text first to fetch KG context.',
        type: 'warning',
        show: true
      })
      return
    }

    try {
      setKgLoading(true)
      setKgFetched(true)

      const { rawGraphContext, kgModel: model, counts } = await getKnowledgeGraphModel(query)
      setKgResult(rawGraphContext || '')

      const hasAny = counts.features > 0 || counts.userStories > 0 || counts.testCases > 0 || counts.defects > 0
      if (!model || !hasAny) {
        setKgModel(null)
        setKgShow({ epic: false, feature: false, userStory: false, testCase: false, defects: false })
        return
      }

      setKgModel(model)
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

  // ===== KG-only: Derived data for preview =====
  const kgCounts = kgModel ? collectCountsFromModel(kgModel) : { features: 0, userStories: 0, testCases: 0, defects: 0 }
  const kgHasData = kgModel && (kgCounts.features > 0 || kgCounts.userStories > 0 || kgCounts.testCases > 0 || kgCounts.defects > 0)
  const anyToggleOn = Object.values(kgShow).some(Boolean)
  const kgTcRows = kgModel ? flattenTestCasesFromModel(kgModel) : []
  const kgDefectRows = kgModel ? collectDefectsWithLinksFromModel(kgModel) : []

  return (
    <div className="max-w-6xl mx-auto">
      <h2 className="text-3xl font-bold text-gray-800 mb-2">Paste Requirements</h2>
      <p className="text-gray-600 mb-6">Enter your unstructured requirements or plain text:</p>

      <div className="bg-blue-50 border-l-4 border-blue-400 p-4 mb-6">
        <div className="flex">
          <div className="flex-shrink-0">
            <AlertCircle className="h-5 w-5 text-blue-400" />
          </div>
          <div className="ml-3">
            <p className="text-sm text-blue-700">
              <strong>Model Configuration:</strong> This page uses the system settings for AI model selection.
              Configure models in System Settings → Model Configuration.
            </p>
          </div>
        </div>
      </div>

      <div className="bg-white rounded-lg shadow-md p-6 mb-6">
        <div className="mb-6">
          <label className="block text-sm font-medium text-gray-700 mb-2">
            Requirements Text <span className="text-blue-500">*</span>
          </label>
          <textarea
            className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent resize-none text-gray-900 bg-white placeholder-gray-400"
            rows="12"
            placeholder="Paste your requirements here..."
            value={requirementsText}
            onChange={(e) => setRequirementsText(e.target.value)}
          />
        </div>

        {/* Business Domain Section */}
        <div className="mb-6">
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

          {selectedDomain && domains.find(d => d.name === selectedDomain)?.subdomains?.length > 0 && (
            <div className="mt-4">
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

        <div className="mb-6">
          <label className="block text-sm font-medium text-gray-700 mb-2">
            Choose a preset configuration:
          </label>
          <select
            value={presetConfig}
            onChange={(e) => setPresetConfig(e.target.value)}
            className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white mb-2"
          >
            <option value="basic">Basic (5 test cases)</option>
            <option value="standard">Standard (10 test cases)</option>
            <option value="comprehensive">Comprehensive (20 test cases)</option>
            <option value="custom">Custom</option>
          </select>
          {presetConfig === 'custom' ? (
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
                          className={`px-4 py-2 cursor-pointer hover:bg-gray-100 ${customTypes.includes(type) ? 'bg-red-50' : ''
                            }`}
                          onClick={() => {
                            handleTypeToggle(type)
                          }}
                        >
                          <div className="flex items-center gap-2">
                            <input
                              type="checkbox"
                              checked={customTypes.includes(type)}
                              onChange={() => { }}
                              className="w-4 h-4 text-red-600 rounded focus:ring-red-500"
                            />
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
                          className={`px-4 py-2 cursor-pointer hover:bg-gray-100 ${customSubTypes.includes(subType) ? 'bg-red-50' : ''
                            }`}
                          onClick={() => {
                            handleSubTypeToggle(subType)
                          }}
                        >
                          <div className="flex items-center gap-2">
                            <input
                              type="checkbox"
                              checked={customSubTypes.includes(subType)}
                              onChange={() => { }}
                              className="w-4 h-4 text-red-600 rounded focus:ring-red-500"
                            />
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
            (() => {
              const details = getPresetConfigDetails()
              return (
                <div className="bg-gray-50 rounded-lg p-4">
                  <div className="flex justify-between items-center text-sm text-gray-600">
                    <span>• <strong>Test Cases:</strong> {details.cases}</span>
                    <span>• <strong>Types:</strong> {details.types}</span>
                    <span>• <strong>Sub-Types:</strong> {details.subTypes}</span>
                  </div>
                </div>
              )
            })()
          )}
        </div>

        <div className="mb-6">
          <h3 className="text-lg font-semibold text-gray-800 mb-2">Add Contextual Data (Optional)</h3>
          <label className="block text-sm font-medium text-gray-700 mb-2">
            Add additional context manually (you can also provide a URL):
          </label>
          <textarea
            className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent resize-y text-gray-900 bg-white placeholder-gray-400 mb-4"
            rows="4"
            placeholder="Enter any additional context, background information, or paste a URL..."
            value={contextText}
            onChange={(e) => setContextText(e.target.value)}
          />
          <div>
            <p className="text-sm text-gray-600 mb-2">
              Upload a contextual file (TXT, JSON, DOCX, CSV, PNG, PDF).
            </p>
            <div
              onDragOver={handleDragOver}
              onDragLeave={handleDragLeave}
              onDrop={handleDrop}
              className={`border-2 border-dashed rounded-lg p-8 text-center ${isDragging ? 'border-blue-500 bg-blue-50' : 'border-gray-300 bg-gray-50'
                }`}
            >
              <Cloud className="h-12 w-12 text-gray-400 mx-auto mb-3" />
              <p className="text-sm text-gray-600 mb-2">
                Drag and drop file here
              </p>
              <p className="text-xs text-gray-500 mb-4">
                Limit 200MB per file - TXT, JSON, DOCX, CSV, PNG, PDF
              </p>
              <div className="flex items-center justify-center gap-2">
                <input
                  ref={fileInputRef}
                  type="file"
                  onChange={handleFileInputChange}
                  accept=".txt,.json,.docx,.csv,.png,.pdf"
                  className="hidden"
                />
                <button
                  onClick={() => fileInputRef.current?.click()}
                  className="px-4 py-2 bg-gray-200 hover:bg-gray-300 text-gray-800 rounded-lg text-sm"
                >
                  Browse files
                </button>
              </div>
              {uploadedFile && (
                <div className="mt-3 text-sm text-gray-700">
                  Selected: {uploadedFile.name} ({(uploadedFile.size / 1024 / 1024).toFixed(2)} MB)
                </div>
              )}
            </div>
          </div>
        </div>

        {/* ===== KG-only: Button & Preview (uses pasted requirements as query) ===== */}
        <div className="mb-6">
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
        {/* ===== End KG ===== */}

        {error && (
          <div className="mb-6 bg-blue-50 border-l-4 border-blue-200 p-4">
            <div className="flex">
              <AlertCircle className="h-5 w-5 text-blue-300" />
              <p className="ml-3 text-sm text-blue-600">{error}</p>
            </div>
          </div>
        )}

        <button
          onClick={handleGenerate}
          disabled={loading || results}
          className="w-full bg-gradient-to-r from-blue-200 to-blue-300 hover:from-blue-300 hover:to-blue-400 text-blue-800 px-6 py-3 rounded-lg font-medium disabled:opacity-50 disabled:cursor-not-allowed transition-all flex items-center justify-center"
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

      {results && (
        <div className="bg-white rounded-lg shadow-md p-6">
          <div className="flex items-center mb-6">
            <CheckCircle className="h-6 w-6 text-green-500 mr-2" />
            <h3 className="text-xl font-bold text-gray-800">Test Cases Generated Successfully!</h3>
          </div>

          {(() => {
            const presetDetails = getPresetConfigDetails()
            let presetName = 'Custom'
            if (presetConfig === 'basic') {
              presetName = 'Basic (5 test cases)'
            } else if (presetConfig === 'standard') {
              presetName = 'Standard (10 test cases)'
            } else if (presetConfig === 'comprehensive') {
              presetName = 'Comprehensive (20 test cases)'
            }
            return (
              <TestCaseTable
                results={results}
                preset={{
                  name: presetName,
                  testCases: presetDetails.cases,
                  types: presetDetails.types,
                  subTypes: presetDetails.subTypes
                }}
                editedTestCases={editedTestCases}
                onTestCaseEdit={handleTestCaseEdit}
              />
            )
          })()}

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
              className="flex-1 min-w-[200px] bg-purple-500 hover:bg-purple-600 text-white px-4 py-2 rounded-lg font-medium transition-colors flex items-center justify-center"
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
              className="flex-1 min-w-[200px] bg-blue-200 hover:bg-blue-300 text-blue-800 px-4 py-2 rounded-lg font-medium transition-colors flex items-center justify-center"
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
              className="flex-1 min-w-[200px] bg-gray-200 hover:bg-gray-300 text-gray-800 px-4 py-2 rounded-lg font-medium transition-colors flex items-center justify-center"
              onClick={() => {
                setResults(null)
                setRequirementsText('')
                setContextText('')
                setUploadedFile(null)
                setError('')
                setEditedTestCases({})
                setSavedCurrentResultsToIndex(false)
                if (fileInputRef.current) fileInputRef.current.value = ''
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

export default PasteRequirements