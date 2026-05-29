// react_frontend/src/components/pages/UploadRequirements.jsx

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
import logger from '../../utils/logger'
import { buildSaveToIndexPayload } from '../../utils/saveToIndexPayload'
import { sortTestCasesBySubType } from '../../utils/testCaseSorter'
import TestCaseTable from '../TestCaseTable'
import Toast from '../Toast'

function UploadRequirements({ sessionState, updateSessionState }) {
  const [defaultIndexName, setDefaultIndexName] = useState('test_jira')
  const [selectedFile, setSelectedFile] = useState(null) // Requirements file
  const [selectedContextFile, setSelectedContextFile] = useState(null) // Context file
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
  const fileInputRef = useRef(null)
  const contextFileInputRef = useRef(null)
  const [customTestCases, setCustomTestCases] = useState(10)
  const [customTypes, setCustomTypes] = useState(['Functional', 'UI/UX', 'API'])
  const [customSubTypes, setCustomSubTypes] = useState(['Positive', 'Negative', 'Edge Case'])
  const [showTypesDropdown, setShowTypesDropdown] = useState(false)
  const [showSubTypesDropdown, setShowSubTypesDropdown] = useState(false)
  const [editedTestCases, setEditedTestCases] = useState({})
  const [savedCurrentResultsToIndex, setSavedCurrentResultsToIndex] = useState(false)

  const handleTestCaseEdit = (storyId, index, field, value) => {
    const editKey = `table_${storyId}_${index}`
    setEditedTestCases(prev => ({
      ...prev,
      [editKey]: {
        ...(prev[editKey] || {}),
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
    logger.info('UploadRequirements page loaded', null, { component: 'UploadRequirements.jsx', action: 'mount' })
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
      logger.error('Error loading default index:', { error: String(err) }, { component: 'UploadRequirements.jsx' })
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

      setDomains(Array.isArray(domainsData) ? domainsData : []
      )
      setDomainSuccess(`Loaded ${domainsData.length} domain${domainsData.length !== 1 ? 's' : ''}`)
    } catch (err) {
      logger.error('Failed to load domains:', { error: String(err) }, { component: 'UploadRequirements.jsx' })
      const errorMessage = 'Failed to load domains'
      setError(errorMessage)
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'UploadRequirements.jsx' })
      setToast({ message: errorMessage, type: 'error', show: true })
    } finally {
      setLoadingDomains(false)
    }
  }

  // === Validation (include text/markdown & .md) ===
  const validateRequirementsFile = (file) => {
    const validTypes = [
      'application/pdf',
      'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      'text/plain',
      'text/markdown'
    ]
    const validExtensions = ['.pdf', '.docx', '.txt', '.md']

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
        logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'UploadRequirements.jsx' })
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
        logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'UploadRequirements.jsx' })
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
        logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'UploadRequirements.jsx' })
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
        logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'UploadRequirements.jsx' })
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

  /**
   * Normalize backend /api/* generated payload so TestCaseTable sees expected fields:
   * - test_case_title / test_case_description
   * - steps (array)
   * - expected_result (string; join array with \n)
   *
   * This mirrors the way PasteRequirements flow ensures the UI shape it needs.
   */
  /**
 * Normalize backend payload so TestCaseTable sees:
 * - test_case_title / test_case_description
 * - steps (array)
 * - expected_result (string; join array with \n)
 *
 * Handles:
 *   - results.test_case_json (string | obj | array)
 *   - results.test_case (array | obj)
 *   - results.formatted_test_cases (array | obj)
 *   -  root-level: results.user_stories[].test_cases
 *   -  root-level: results.test_cases
 */
  // ========== FULL CORRECTED NORMALIZER (DROP-IN REPLACEMENT) ==========
  const normalizeResultsForTable = (raw) => {
    if (!raw) return raw;

    const resultsClone = JSON.parse(JSON.stringify(raw));

    // Helper – ensure expected is always string
    const toExpectedString = (val) => {
      if (!val) return "";
      if (Array.isArray(val)) return val.join("\n");
      return String(val);
    };

    // Helper – pick steps array
    const pickSteps = (tc) => {
      if (tc?.test_steps?.plain_english && Array.isArray(tc.test_steps.plain_english))
        return tc.test_steps.plain_english;

      if (Array.isArray(tc?.test_steps)) return tc.test_steps;
      if (Array.isArray(tc?.steps)) return tc.steps;
      return [];
    };

    // Normalize one test case structure
    // Normalize one test case structure
    const hydrateTc = (tc) => {
    if (!tc || typeof tc !== "object") return tc;

    const steps = pickSteps(tc);
    const expected = toExpectedString(tc.expected_result);

    // compute a single title value we will use everywhere
    const finalTitle =
      tc.test_case_title || tc.name || tc.title || tc.summary || tc.id || "";

    const finalDescription = tc.test_case_description || tc.description || "";

    return {
      ...tc,

      // Table-friendly fields
      test_case_id: tc.test_case_id || tc.id || "",
      test_case_title: finalTitle,
      test_case_description: finalDescription,

      // Also populate generic fields for any component that reads name/title
      name: finalTitle,
      title: finalTitle,
      description: finalDescription,

      // Story linkage
      user_story_id: tc.user_story_id || tc.story_id || "",

      // Steps / expected
      steps,
      expected_result: expected,

      // Keep a consistent structure for exports that look for test_steps.plain_english
      test_steps: {
        ...(tc.test_steps && typeof tc.test_steps === "object" ? tc.test_steps : {}),
        plain_english: steps
      }
    };
  };

    // Normalize user story
    const normalizeStory = (us) => {
      if (!us) return us;

      const id = us.user_story_id || us.id || "";
      return {
        ...us,
        id,
        user_story_id: id,
        title: us.title || us.name || id,
        name: us.title || us.name || id,
        description: us.description || "",
        test_cases: Array.isArray(us.test_cases)
          ? us.test_cases.map(hydrateTc)
          : []
      };
    };

    // Handle various wrapper shapes
    const normalizeContainer = (container) => {
      if (!container) return container;

      if (Array.isArray(container)) return container.map(hydrateTc);

      if (Array.isArray(container.user_stories)) {
        return {
          ...container,
          user_stories: container.user_stories.map(normalizeStory)
        };
      }

      if (Array.isArray(container.test_cases)) {
        return {
          ...container,
          test_cases: container.test_cases.map(hydrateTc)
        };
      }

      return hydrateTc(container);
    };

    // Normalize known formats
    if (resultsClone.test_case_json) {
      const data =
        typeof resultsClone.test_case_json === "string"
          ? JSON.parse(resultsClone.test_case_json)
          : resultsClone.test_case_json;

      resultsClone.test_case_json = normalizeContainer(data);
    }

    if (resultsClone.test_case) {
      resultsClone.test_case = normalizeContainer(resultsClone.test_case);
    }

    if (resultsClone.formatted_test_cases) {
      resultsClone.formatted_test_cases = normalizeContainer(
        resultsClone.formatted_test_cases
      );
    }

    // Root‑level user_stories
    if (Array.isArray(resultsClone.user_stories)) {
      resultsClone.user_stories = resultsClone.user_stories.map(normalizeStory);
    }

    // Root‑level test_cases (UPLOAD ROUTE RETURNS THIS)
    if (Array.isArray(resultsClone.test_cases)) {
      resultsClone.test_cases = resultsClone.test_cases.map(hydrateTc);
    }

    // ========= SYNTHESIZE test_case_json (MOST IMPORTANT FIX) ============
    // TestCaseTable ONLY reads test_case_json.user_stories[].test_cases
    if (!resultsClone.test_case_json) {
      // Prefer if user_stories exist
      if (Array.isArray(resultsClone.user_stories) && resultsClone.user_stories.length) {
        resultsClone.test_case_json = {
          user_stories: resultsClone.user_stories.map(normalizeStory)
        };
      }
      // Otherwise build synthetic story from test_cases[]
      else if (Array.isArray(resultsClone.test_cases) && resultsClone.test_cases.length) {
        const syntheticId =
          resultsClone.test_cases[0].user_story_id || "US_UPLOADED";

        resultsClone.test_case_json = {
          user_stories: [
            {
              id: syntheticId,
              user_story_id: syntheticId,
              title: "Uploaded Requirements",
              name: "Uploaded Requirements",
              description: "",
              test_cases: resultsClone.test_cases.map(hydrateTc)
            }
          ]
        };
      }
    }

    return resultsClone;
  };


  
  const handleSaveToIndex = async () => {
    logger.info('Saving test cases to index', null, { component: 'UploadRequirements.jsx', action: 'handleSaveToIndex' })
    if (!results) {
      const errorMessage = 'No test cases available. Please generate test cases first.'
      setError(errorMessage)
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'UploadRequirements.jsx' })
      setToast({ message: errorMessage, type: 'error', show: true })
      return
    }

    setSavingToIndex(true)
    setError('')
    logger.info('[UI] SUCCESS', { message: String('') }, { component: 'UploadRequirements.jsx' })
    setSuccess('')

    try {
      const payload = buildSaveToIndexPayload(results, editedTestCases, {
        source: 'upload_requirements',
        defaultTitle: selectedFile?.name || 'Uploaded Requirements',
        contextContent: contextText || '',
        indexName: defaultIndexName,
        uniqueId: results.unique_id || null,
      })

      const response = await apiService.saveToIndex(payload)

      const isPartial = response.partial === true
      const toastType = isPartial ? 'warning' : 'success'
      const savedCount = response.saved_stories || payload.user_stories?.length || 1
      const toastMsg = isPartial
        ? `Saved ${savedCount} user stor${savedCount === 1 ? 'y' : 'ies'} to files only (rate limit reached)`
        : `Saved ${savedCount} user stor${savedCount === 1 ? 'y' : 'ies'} successfully`
      logger.info('[UI] SUCCESS', { message: String(toastMsg) }, { component: 'UploadRequirements.jsx' })
      setSuccess(toastMsg)
      setToast({ message: toastMsg, type: toastType, show: true })
      updateSessionState({ has_unsaved_changes: false })
      setSavedCurrentResultsToIndex(true)
      setEditedTestCases({})
    } catch (err) {
      logger.error('Save to index error:', { error: String(err) }, { component: 'UploadRequirements.jsx' })
      const errorMsg = err.response?.data?.detail || err.message || 'Failed to save to index'
      setError(errorMsg)
      logger.error('[UI] ERROR', { message: String('Save to index failed') }, { component: 'UploadRequirements.jsx' })
      setToast({ message: 'Save to index failed', type: 'error', show: true })
    } finally {
      setSavingToIndex(false)
    }
  }

  const handleGenerate = async () => {
    logger.info('Generating test cases from upload', null, { component: 'UploadRequirements.jsx', action: 'handleGenerate' })
    if (!selectedFile) {
      const errorMessage = 'Please select a requirements file to upload'
      setError(errorMessage)
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'UploadRequirements.jsx' })
      setToast({ message: errorMessage, type: 'error', show: true })
      return
    }

    setLoading(true)
    setError('')

    try {
      const isTextContextFile = (file) => {
        if (!file) return false
        const lower = (file.name || '').toLowerCase()
        const t = file.type || ''
        return lower.endsWith('.txt') || lower.endsWith('.json') || lower.endsWith('.csv') ||
          t.includes('text/plain') || t.includes('application/json') || t.includes('text/csv')
      }

      const contextParts = [contextText].map(s => (s || '').trim()).filter(Boolean)

      if (selectedContextFile && isTextContextFile(selectedContextFile)) {
        const fileText = await new Promise((resolve, reject) => {
          const reader = new FileReader()
          reader.onload = (e) => resolve(e.target.result)
          reader.onerror = reject
          reader.readAsText(selectedContextFile)
        }).catch(() => '')
        if (fileText && String(fileText).trim()) {
          contextParts.push(String(fileText).trim())
        }
      }

      const combinedContext = contextParts.join('\n\n')
      const formData = new FormData()
      formData.append('file', selectedFile)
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

      if (selectedContextFile && !isTextContextFile(selectedContextFile)) {
        formData.append('context_file', selectedContextFile)
      }

      const response = await apiService.generateFromUpload(formData)

      //  Normalize so UI table sees test_case_title/description, steps, expected_result
      const normalized = normalizeResultsForTable(response)
      setResults(normalized)
      setSavedCurrentResultsToIndex(false)
      updateSessionState({
        generated_results: normalized,
        has_unsaved_changes: true,
        generation_timestamp: new Date().toISOString(),
        generated_page: 'upload_requirements',
      })
      const successMessage = 'Test cases generated successfully!'
      logger.info('[UI] SUCCESS', { message: String(successMessage) }, { component: 'UploadRequirements.jsx' })
      setSuccess(successMessage)
      logger.info('[UI] SUCCESS', { message: String(successMessage) }, { component: 'UploadRequirements.jsx' })
      setToast({ message: successMessage, type: 'success', show: true })
    } catch (err) {
      const errorMessage = err.response?.data?.detail || 'Failed to generate test cases'
      setError(errorMessage)
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'UploadRequirements.jsx' })
      logger.error('Generation failed:', { error: String(err) }, { component: 'UploadRequirements.jsx', action: 'handleGenerate' })
      setToast({ message: errorMessage, type: 'error', show: true })
    } finally {
      setLoading(false)
    }
  }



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
                      <p> Selected: {selectedFile.name}</p>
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
                  logger.info(`Preset changed to: ${e.target.value}`, presets[e.target.value], { component: 'UploadRequirements.jsx' })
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
                    <p> Selected: {selectedContextFile.name}</p>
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

        {/* Generate button */}
        <div className="bg-white rounded-lg shadow-md p-6">
          <button
            onClick={handleGenerate}
            disabled={loading || !selectedFile || results}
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
                  logger.error('Error downloading Excel:', { error: String(err) }, { component: 'UploadRequirements.jsx' })
                  const errorMessage = 'Failed to download Excel file'
                  setError(errorMessage)
                  logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'UploadRequirements.jsx' })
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
                  logger.error('Error downloading Word:', { error: String(err) }, { component: 'UploadRequirements.jsx' })
                  const errorMessage = 'Failed to download Word file'
                  setError(errorMessage)
                  logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'UploadRequirements.jsx' })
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
                logger.info('[UI] SUCCESS', { message: String('') }, { component: 'UploadRequirements.jsx' })
                setSuccess('')
                setEditedTestCases({})
                setSavedCurrentResultsToIndex(false)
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