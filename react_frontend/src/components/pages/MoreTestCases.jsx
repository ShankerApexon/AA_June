import { AlertCircle, BarChart3, CheckCircle, ChevronDown, Cloud, Database, Download, FileText, Folder, Info, Loader, Plus, Search, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { apiService } from '../../services/api'
import { sortTestCasesBySubType } from '../../utils/testCaseSorter'
import TestCaseTable from '../TestCaseTable'
import Toast from '../Toast'
import logger from '../../utils/logger'

const extractTextFromAtlassianDoc = (doc) => {
  if (!doc || typeof doc !== 'object') return ''

  try {
    if (doc.type === 'doc' && doc.content) {
      let text = ''

      doc.content.forEach(block => {
        if (block.type === 'paragraph' && block.content) {
          block.content.forEach(item => {
            if (item.type === 'text' && item.text) {
              text += item.text + ' '
            }
          })
        }
      })

      const descriptionMatch = text.match(/\*\*Description:\*\*\s*(.*?)(?:\*\*|$)/s)
      if (descriptionMatch && descriptionMatch[1]) {
        let cleanText = descriptionMatch[1].trim()
        cleanText = cleanText.replace(/\\n/g, ' ')
        cleanText = cleanText.replace(/\n/g, ' ')
        cleanText = cleanText.replace(/\s+/g, ' ').trim()
        cleanText = cleanText.split(/\s*(#{1,6}|---+|\*{3,})\s*/)[0].trim()
        return cleanText
      }

      return text.replace(/\n/g, ' ').replace(/\s+/g, ' ').trim()
    }

    return JSON.stringify(doc)
  } catch (error) {
    logger.error('Error parsing Atlassian document:', { error: String(error) }, { component: 'MoreTestCases.jsx' })
    return JSON.stringify(doc)
  }
}

function MoreTestCases({ sessionState, updateSessionState }) {
  const [userStoryId, setUserStoryId] = useState('')
  const [additionalContext, setAdditionalContext] = useState('')
  const [existingTestCases, setExistingTestCases] = useState([])
  const [missingTestCases, setMissingTestCases] = useState([])
  const [additionalTestCases, setAdditionalTestCases] = useState([])
  const [accessibilityTestCases, setAccessibilityTestCases] = useState([])
  const [coverageStats, setCoverageStats] = useState(null)
  const [loading, setLoading] = useState(false)
  const [fetching, setFetching] = useState(false)
  const [savingToIndex, setSavingToIndex] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [toast, setToast] = useState({ message: '', type: '', show: false })
  const [activeTab, setActiveTab] = useState('summary')
  const [defaultIndexName, setDefaultIndexName] = useState('test_jira')
  const [userStoryDetails, setUserStoryDetails] = useState(null)
  const [tableResults, setTableResults] = useState(null)
  const [domains, setDomains] = useState([])
  const [selectedDomain, setSelectedDomain] = useState('')
  const [selectedSubDomain, setSelectedSubDomain] = useState('')
  const [loadingDomains, setLoadingDomains] = useState(false)
  const [domainSuccess, setDomainSuccess] = useState('')
  const [testCaseIssueType, setTestCaseIssueType] = useState('Testcase')
  const [showDomainHelp, setShowDomainHelp] = useState(false)
  const [editedTestCases, setEditedTestCases] = useState({})
  const [uploadedFile, setUploadedFile] = useState(null)
  const [isDragging, setIsDragging] = useState(false)
  const fileInputRef = useRef(null)

  // Preset configuration state
  const [preset, setPreset] = useState('basic')
  const [testCasesCount, setTestCasesCount] = useState(5)
  const [selectedTypes, setSelectedTypes] = useState(['Functional'])
  const [selectedSubTypes, setSelectedSubTypes] = useState(['Positive', 'Negative'])
  const [showTypesDropdown, setShowTypesDropdown] = useState(false)
  const [showSubTypesDropdown, setShowSubTypesDropdown] = useState(false)
  const [savedToIndexKeys, setSavedToIndexKeys] = useState(new Set())
  const [amplifiedStoryIds, setAmplifiedStoryIds] = useState(new Set())

  const availableTypes = ['Functional', 'UI/UX', 'API', 'Integration', 'Performance', 'Security', 'Accessibility']
  const availableSubTypes = ['Positive', 'Negative', 'Edge Case', 'Boundary', 'Error Handling', 'Regression', 'Smoke', 'Sanity']

  const presetConfigs = {
    basic: { count: 5, types: ['Functional'], subTypes: ['Positive', 'Negative'] },
    standard: { count: 10, types: ['Functional', 'UI/UX'], subTypes: ['Positive', 'Negative', 'Edge Case'] },
    comprehensive: { count: 20, types: ['Functional', 'UI/UX', 'API'], subTypes: ['Positive', 'Negative', 'Edge Case', 'Boundary'] },
    custom: { count: 10, types: ['Functional', 'UI/UX', 'API'], subTypes: ['Positive', 'Negative', 'Edge Case'] },
  }

  const handlePresetChange = (newPreset) => {
    setPreset(newPreset)
    const config = presetConfigs[newPreset]
    if (config) {
      setTestCasesCount(config.count)
      setSelectedTypes([...config.types])
      setSelectedSubTypes([...config.subTypes])
    }
  }

  const handleTypeToggle = (type) => {
    if (selectedTypes.includes(type)) {
      setSelectedTypes(selectedTypes.filter(t => t !== type))
    } else {
      setSelectedTypes([...selectedTypes, type])
    }
  }

  const handleSubTypeToggle = (subType) => {
    if (selectedSubTypes.includes(subType)) {
      setSelectedSubTypes(selectedSubTypes.filter(st => st !== subType))
    } else {
      setSelectedSubTypes([...selectedSubTypes, subType])
    }
  }


  const handleFileSelect = (file) => {
    if (file) {
      if (file.size > 200 * 1024 * 1024) {
        const errorMessage = 'File size exceeds 200MB limit'
        setError(errorMessage)
        logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'MoreTestCases.jsx' })
        setToast({ message: errorMessage, type: 'error', show: true })
        return
      }
      const allowedTypes = ['text/plain', 'application/json', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'text/csv', 'image/png', 'application/pdf']
      if (!allowedTypes.some(type => file.type.includes(type.split('/')[1]) || file.name.toLowerCase().endsWith('.txt') || file.name.toLowerCase().endsWith('.json') || file.name.toLowerCase().endsWith('.docx') || file.name.toLowerCase().endsWith('.csv') || file.name.toLowerCase().endsWith('.png') || file.name.toLowerCase().endsWith('.pdf'))) {
        const errorMessage = 'Invalid file type. Allowed: TXT, JSON, DOCX, CSV, PNG, PDF'
        setError(errorMessage)
        logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'MoreTestCases.jsx' })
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

  useEffect(() => {
    logger.info('MoreTestCases page loaded', null, { component: 'MoreTestCases.jsx', action: 'mount' })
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
      logger.error('Error loading default index:', { error: String(err) }, { component: 'MoreTestCases.jsx' })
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
      logger.error('Failed to load domains:', { error: String(err) }, { component: 'MoreTestCases.jsx' })
      logger.warn('[UI] ERROR', { message: String('Failed to load domains') }, { component: 'MoreTestCases.jsx' })
      setError('Failed to load domains')
    } finally {
      setLoadingDomains(false)
    }
  }

  const handleFetchStories = async () => {
    logger.info('Fetching stories for more test cases', null, { component: 'MoreTestCases.jsx', action: 'handleFetchStories' })
    const trimmed = userStoryId.trim()
    if (!trimmed) {
      const errorMessage = 'Please enter a User Story ID'
      setError(errorMessage)
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'MoreTestCases.jsx' })
      setToast({ message: errorMessage, type: 'error', show: true })
      return
    }
    if (trimmed.length < 4 && !trimmed.includes('-')) {
      const errorMessage = 'Please enter a valid User Story ID (e.g. Jira key like PROJ-123 or at least 4 characters).'
      setError(errorMessage)
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'MoreTestCases.jsx' })
      setToast({ message: errorMessage, type: 'error', show: true })
      setUserStoryDetails(null)
      return
    }

    setFetching(true)
    setError('')
    logger.info('[UI] SUCCESS', { message: String('') }, { component: 'MoreTestCases.jsx' })
    setSuccess('')
    setUserStoryDetails(null)

    try {
      // Only call Jira API if the ID looks like a Jira key (contains hyphen like PROJ-123)
      const isJiraKey = userStoryId.includes('-')

      const promises = [
        apiService.searchVectors({
          query: userStoryId,
          filter_by_story: true,
          index_name: defaultIndexName,
        })
      ]

      // Only add Jira call if it looks like a Jira key
      if (isJiraKey) {
        promises.push(apiService.getJiraStoryDetails(userStoryId))
      }

      const results = await Promise.allSettled(promises)
      const vectorResponse = results[0]
      const storyDetailsResponse = isJiraKey ? results[1] : { status: 'rejected', reason: 'Not a Jira key' }

      let existingTestCasesData = []
      let jsonTitle = ''
      let jsonDescription = ''
      let jsonAcceptanceCriteria = []
      let jsonFileExists = false
      if (vectorResponse.status === 'fulfilled' && vectorResponse.value) {
        const response = vectorResponse.value
        const requestedId = userStoryId.trim()
        if (response.results && response.results.length > 0) {
          const exactMatchOnly = (response.results || []).filter(
            (r) => (r.user_story_id || r.metadata?.user_story_id || r.metadata?.story_key || '').toString().trim() === requestedId
          )
          existingTestCasesData = exactMatchOnly
          setExistingTestCases(existingTestCasesData)
          if (exactMatchOnly.length > 0) {
            const successMessage = `Found ${exactMatchOnly.length} existing test cases`
            logger.info('[UI] SUCCESS', { message: String(successMessage) }, { component: 'MoreTestCases.jsx' })
            setToast({ message: successMessage, type: 'success', show: true })
          }
        } else {
          setExistingTestCases([])
        }
        jsonTitle = response.user_story_title || ''
        jsonDescription = response.user_story_description || ''
        jsonAcceptanceCriteria = response.user_story_acceptance_criteria || []
        jsonFileExists = response.json_file_exists || false
      }

      if (storyDetailsResponse.status === 'fulfilled' && storyDetailsResponse.value) {
        const details = storyDetailsResponse.value
        const jiraKey = (details.Key || '').toString().trim()
        if (jiraKey !== userStoryId.trim()) {
          if (existingTestCasesData.length === 0) {
            setUserStoryDetails(null)
            logger.error('[UI] ERROR', { message: String('No user story found for this ID. Please enter an exact User Story ID.') }, { component: 'MoreTestCases.jsx' })
            setToast({ message: 'No user story found for this ID. Please enter an exact User Story ID.', type: 'error', show: true })
          } else {
            const firstTestCase = existingTestCasesData[0]
            const extractedAcceptanceCriteria = existingTestCasesData
              .map(tc => tc.expected_result || tc.acceptance_criteria || tc.metadata?.expected_result || tc.metadata?.acceptance_criteria)
              .filter(Boolean)
              .flatMap(item => Array.isArray(item) ? item : [item])
              .filter((value, index, self) => self.indexOf(value) === index)
            setUserStoryDetails({
              Key: userStoryId,
              Summary: jsonTitle || firstTestCase.user_story_title || firstTestCase.metadata?.user_story_title || '',
              Description: jsonDescription || firstTestCase.user_story_description || firstTestCase.metadata?.user_story_description || firstTestCase.metadata?.description || '',
              AcceptanceCriteria: jsonAcceptanceCriteria.length > 0 ? jsonAcceptanceCriteria : (extractedAcceptanceCriteria.length > 0 ? extractedAcceptanceCriteria : (firstTestCase.metadata?.acceptance_criteria || []))
            })
          }
        } else {
        let acceptanceCriteria = []
        if (details.AcceptanceCriteria) {
          if (Array.isArray(details.AcceptanceCriteria)) {
            acceptanceCriteria = details.AcceptanceCriteria
          } else if (typeof details.AcceptanceCriteria === 'string') {
            acceptanceCriteria = details.AcceptanceCriteria.split('\n').filter(c => c.trim())
          } else {
            acceptanceCriteria = [String(details.AcceptanceCriteria)]
          }
        } else if (details.acceptance_criteria) {
          if (Array.isArray(details.acceptance_criteria)) {
            acceptanceCriteria = details.acceptance_criteria
          } else if (typeof details.acceptance_criteria === 'string') {
            acceptanceCriteria = details.acceptance_criteria.split('\n').filter(c => c.trim())
          } else {
            acceptanceCriteria = [String(details.acceptance_criteria)]
          }
        } else if (details.formatted_user_story?.acceptance_criteria) {
          const ac = details.formatted_user_story.acceptance_criteria
          if (Array.isArray(ac)) {
            acceptanceCriteria = ac
          } else if (typeof ac === 'string') {
            acceptanceCriteria = ac.split('\n').filter(c => c.trim())
          } else {
            acceptanceCriteria = [String(ac)]
          }
        }

        const userStoryData = {
          Key: details.Key || userStoryId,
          Summary: details.Summary || details.formatted_user_story?.title || jsonTitle || '',
          Description: typeof details.Description === 'string'
            ? details.Description
            : (details.Description
              ? (typeof details.Description === 'object'
                ? extractTextFromAtlassianDoc(details.Description)
                : String(details.Description)
              )
              : (details.formatted_user_story?.description || '')),
          AcceptanceCriteria: acceptanceCriteria
        }

        logger.info('Processed user story data:', userStoryData, { component: 'MoreTestCases.jsx' })
        setUserStoryDetails(userStoryData)
        }
      } else if (storyDetailsResponse.status === 'rejected') {
        const errorReason = storyDetailsResponse.reason
        logger.warn('Failed to fetch user story details from Jira:', errorReason, { component: 'MoreTestCases.jsx' })

        if (existingTestCasesData.length === 0) {
          setUserStoryDetails(null)
          setExistingTestCases([])
          logger.error('[UI] ERROR', { message: String('No user story found for this ID. Please enter an exact User Story ID.') }, { component: 'MoreTestCases.jsx' })
          setToast({ message: 'No user story found for this ID. Please enter an exact User Story ID.', type: 'error', show: true })
        } else if (!jsonFileExists) {
          const indexDetails = {
            Key: userStoryId,
            Summary: jsonTitle || userStoryId,
            Description: jsonDescription || '',
            AcceptanceCriteria: jsonAcceptanceCriteria || []
          }
          setUserStoryDetails(indexDetails)
        } else {
          const firstTestCase = existingTestCasesData[0]
          const extractedAcceptanceCriteria = existingTestCasesData
            .map(tc => tc.expected_result || tc.acceptance_criteria || tc.metadata?.expected_result || tc.metadata?.acceptance_criteria)
            .filter(Boolean)
            .flatMap(item => Array.isArray(item) ? item : [item])
            .filter((value, index, self) => self.indexOf(value) === index)

          const extractedDetails = {
            Key: userStoryId,
            Summary: jsonTitle || firstTestCase.user_story_title || firstTestCase.metadata?.user_story_title || '',
            Description: jsonDescription || firstTestCase.user_story_description || firstTestCase.metadata?.user_story_description || firstTestCase.metadata?.description || '',
            AcceptanceCriteria: jsonAcceptanceCriteria.length > 0
              ? jsonAcceptanceCriteria
              : (extractedAcceptanceCriteria.length > 0
                ? extractedAcceptanceCriteria
                : (firstTestCase.metadata?.acceptance_criteria || []))
          }

          if (extractedDetails.Summary || extractedDetails.Description || extractedDetails.AcceptanceCriteria.length > 0) {
            setUserStoryDetails(extractedDetails)
          } else {
            setUserStoryDetails({
              Key: userStoryId,
              Summary: jsonTitle || userStoryId,
              Description: jsonDescription || '',
              AcceptanceCriteria: jsonAcceptanceCriteria || []
            })
          }
        }
      }
    } catch (err) {
      logger.error('Fetch error:', { error: String(err) }, { component: 'MoreTestCases.jsx' })
      const errorMessage = 'Failed to fetch existing test cases. You can still generate new ones.'
      setError(errorMessage)
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'MoreTestCases.jsx' })
      setToast({ message: errorMessage, type: 'error', show: true })
      setExistingTestCases([])
      setUserStoryDetails(null)
    } finally {
      setFetching(false)
    }
  }

  const handleAmplify = async () => {
    if (!userStoryId.trim()) {
      const errorMessage = 'Please enter a User Story ID'
      setError(errorMessage)
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'MoreTestCases.jsx' })
      setToast({ message: errorMessage, type: 'error', show: true })
      return
    }

    if (amplifiedStoryIds.has(userStoryId)) {
      logger.warn('[UI] WARNING', { message: String('Test cases already amplified for this story') }, { component: 'MoreTestCases.jsx' })
      setToast({ message: 'Test cases already amplified for this story', type: 'warning', show: true })
      return
    }

    if (loading) {
      return
    }

    setLoading(true)
    setError('')
    logger.info('[UI] SUCCESS', { message: String('') }, { component: 'MoreTestCases.jsx' })
    setSuccess('')

    try {
      const isImageOrPdf = (file) => {
        if (!file) return false
        const lower = (file.name || '').toLowerCase()
        const t = file.type || ''
        return lower.endsWith('.png') || lower.endsWith('.pdf') || lower.endsWith('.docx') ||
          t.includes('image/png') || t.includes('application/pdf') || t.includes('wordprocessingml')
      }

      let contextContent = additionalContext

      if (uploadedFile && !isImageOrPdf(uploadedFile)) {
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

      let response
      if (uploadedFile && isImageOrPdf(uploadedFile)) {
        const formData = new FormData()
        formData.append('user_story_id', userStoryId)
        formData.append('additional_context', contextContent)
        formData.append('context_file', uploadedFile)
        formData.append('domain', selectedDomain || '')
        formData.append('preset', preset)
        formData.append('testCasesCount', String(testCasesCount))
        formData.append('test_types', selectedTypes.join(', '))
        formData.append('sub_types', selectedSubTypes.join(', '))
        formData.append('test_case_issue_type', testCaseIssueType || 'Testcase')
        response = await apiService.amplifyTestsMultipart(formData)
      } else {
        response = await apiService.amplifyTests({
          user_story_id: userStoryId,
          additional_context: contextContent,
          domain: selectedDomain || undefined,
          sub_domain: selectedSubDomain || undefined,
          test_case_issue_type: testCaseIssueType,
          preset: preset,
          testCasesCount: String(testCasesCount),
          test_types: selectedTypes.join(', '),
          sub_types: selectedSubTypes.join(', '),
        })
      }

      if (response.success === false || !response.success) {
        const errorMsg = response.message || 'No data found for this user story ID.'
        setError(errorMsg)
        logger.error('[UI] ERROR', { message: String('No data found for this user story ID') }, { component: 'MoreTestCases.jsx' })
        setToast({ message: 'No data found for this user story ID', type: 'error', show: true })
        return
      }

      const missing = response.missing_test_cases || []
      const additional = response.additional_test_cases || []
      const accessibility = response.accessibility_test_cases || []
      const existingFromResponse = response.existing_test_cases || []

      const existingToUse = existingTestCases.length > 0 ? existingTestCases : existingFromResponse
      const newMissing = [...missingTestCases, ...missing]
      const newAdditional = [...additionalTestCases, ...additional]
      const newAccessibility = [...accessibilityTestCases, ...accessibility]

      const withSource = (list, src) => list.map(tc => ({ ...tc, _src: src }))
      const combined = [
        ...withSource(existingToUse, 'existing'),
        ...withSource(newMissing, 'missing'),
        ...withSource(newAdditional, 'additional'),
        ...withSource(newAccessibility, 'accessibility')
      ]
      const seenIds = new Set()
      const allTestCases = []
      let fromExisting = 0
      let fromMissing = 0
      let fromAdditional = 0
      let fromAccessibility = 0
      for (const tc of combined) {
        const id = tc.test_case_id || tc.id || (tc.test_case_title ? `_${userStoryId}_${tc.test_case_title}` : null) || `_${allTestCases.length}`
        if (seenIds.has(id)) continue
        seenIds.add(id)
        const { _src, ...rest } = tc
        allTestCases.push({ ...rest, user_story_id: userStoryId })
        if (_src === 'existing') fromExisting += 1
        else if (_src === 'missing') fromMissing += 1
        else if (_src === 'additional') fromAdditional += 1
        else if (_src === 'accessibility') fromAccessibility += 1
      }

      const totalRecommended = allTestCases.length
      const coverage = totalRecommended > 0 ? ((fromExisting / totalRecommended) * 100).toFixed(1) : 0

      setExistingTestCases(existingToUse)
      setMissingTestCases(newMissing)
      setAdditionalTestCases(newAdditional)
      setAccessibilityTestCases(newAccessibility)

      setCoverageStats({
        existing: fromExisting,
        missing: fromMissing,
        additional: fromAdditional,
        accessibility: fromAccessibility,
        total: totalRecommended,
        coverage: parseFloat(coverage)
      })

      const addedCount = missing.length + additional.length + accessibility.length
      const successMessage = addedCount > 0
        ? `Analysis complete! ${totalRecommended} total test cases (${addedCount} added this run).`
        : `Analysis complete! ${totalRecommended} total test cases.`
      logger.info('[UI] SUCCESS', { message: String(successMessage) }, { component: 'MoreTestCases.jsx' })
      setSuccess(successMessage)
      logger.info('[UI] SUCCESS', { message: String(successMessage) }, { component: 'MoreTestCases.jsx' })
      setToast({ message: successMessage, type: 'success', show: true })
      setActiveTab('summary')
      setAmplifiedStoryIds(prev => new Set([...prev, userStoryId]))

      setTableResults({
        user_stories: [{
          user_story_id: userStoryId,
          title: userStoryDetails?.Summary || userStoryId,
          description: userStoryDetails?.Description || '',
          test_cases: allTestCases
        }],
        formatted_user_stories: userStoryDetails ? {
          title: userStoryDetails.Summary,
          Summary: userStoryDetails.Summary
        } : null
      })

      // if (missing.length > 0 || additional.length > 0 || accessibility.length > 0) {
      //   try {
      //     const response = await apiService.saveToIndex({
      //       test_cases: allTestCases,
      //       unique_id: userStoryId,
      //       metadata: {
      //         source: 'amplification',
      //         user_story_id: userStoryId,
      //         user_story_title: userStoryDetails?.Summary || userStoryId,
      //         user_story_description: userStoryDetails?.Description || '',
      //       },
      //       index_name: defaultIndexName,
      //     })
      //     const saveMessage = response.message || 'Test cases saved to JSON files and vector database successfully!'
      //     setToast({ message: saveMessage, type: 'success', show: true })
      //   } catch (saveErr) {
      //     console.error('Auto-save error:', saveErr)
      //   }
      // }
    } catch (err) {
      const errorMessage = err.response?.data?.detail || 'Failed to amplify test cases'
      setError(errorMessage)
      logger.error('[UI] ERROR', { message: String('Amplify failed') }, { component: 'MoreTestCases.jsx' })
      setToast({ message: 'Amplify failed', type: 'error', show: true })
    } finally {
      setLoading(false)
    }
  }

  const handleTestCaseEdit = (category, index, field, value) => {
    const key = `${category}_${index}`
    setEditedTestCases(prev => ({
      ...prev,
      [key]: {
        ...prev[key],
        category,
        index,
        [field]: value
      }
    }))
  }

  const handleTableTestCaseEdit = (storyId, index, field, value, originalTestCase) => {
    const key = `table_${storyId}_${index}`
    setEditedTestCases(prev => ({
      ...prev,
      [key]: {
        ...prev[key],
        [field]: value
      }
    }))
  }

  const getEditedTestCase = (category, index) => {
    const key = `${category}_${index}`
    return editedTestCases[key] || {}
  }

  const handleSaveToIndex = async () => {
    logger.info('Saving amplified test cases to index', null, { component: 'MoreTestCases.jsx', action: 'handleSaveToIndex' })
    try {
      let allTestCases = []

      if (tableResults && tableResults.user_stories) {
        tableResults.user_stories.forEach(story => {
          const storyId = story.user_story_id
          if (story.test_cases && Array.isArray(story.test_cases)) {
            story.test_cases.forEach((tc, idx) => {
              const editKey = `table_${storyId}_${idx}`
              const edits = editedTestCases[editKey] || {}

              const mergedTestCase = { ...tc }

              if (edits.test_case_title !== undefined) mergedTestCase.test_case_title = edits.test_case_title
              if (edits.test_case_description !== undefined) mergedTestCase.test_case_description = edits.test_case_description
              if (edits.preconditions !== undefined) mergedTestCase.preconditions = edits.preconditions
              if (edits.expected_result !== undefined) mergedTestCase.expected_result = edits.expected_result
              if (edits.test_steps !== undefined) {
                mergedTestCase.test_steps = {
                  plain_english: edits.test_steps.split('\n').filter(s => s.trim())
                }
              }
              if (edits.test_steps_bdd !== undefined) {
                if (!mergedTestCase.test_steps) mergedTestCase.test_steps = {}
                mergedTestCase.test_steps.bdd = edits.test_steps_bdd.split('\n').filter(s => s.trim())
              }

              allTestCases.push(mergedTestCase)
            })
          }
        })
      } else {
        missingTestCases.forEach((tc, idx) => {
          const edits = getEditedTestCase('missing', idx)
          const mergedTestCase = { ...tc }

          if (edits.test_case_title !== undefined) mergedTestCase.test_case_title = edits.test_case_title
          if (edits.test_case_description !== undefined) mergedTestCase.test_case_description = edits.test_case_description
          if (edits.preconditions !== undefined) mergedTestCase.preconditions = edits.preconditions
          if (edits.expected_result !== undefined) mergedTestCase.expected_result = edits.expected_result
          if (edits.test_steps !== undefined) mergedTestCase.test_steps = edits.test_steps
          if (edits.test_steps_bdd !== undefined) mergedTestCase.test_steps_bdd = edits.test_steps_bdd

          allTestCases.push(mergedTestCase)
        })

        additionalTestCases.forEach((tc, idx) => {
          const edits = getEditedTestCase('additional', idx)
          const mergedTestCase = { ...tc }

          if (edits.test_case_title !== undefined) mergedTestCase.test_case_title = edits.test_case_title
          if (edits.test_case_description !== undefined) mergedTestCase.test_case_description = edits.test_case_description
          if (edits.preconditions !== undefined) mergedTestCase.preconditions = edits.preconditions
          if (edits.expected_result !== undefined) mergedTestCase.expected_result = edits.expected_result
          if (edits.test_steps !== undefined) mergedTestCase.test_steps = edits.test_steps
          if (edits.test_steps_bdd !== undefined) mergedTestCase.test_steps_bdd = edits.test_steps_bdd

          allTestCases.push(mergedTestCase)
        })

        accessibilityTestCases.forEach((tc, idx) => {
          const edits = getEditedTestCase('accessibility', idx)
          const mergedTestCase = { ...tc }

          if (edits.test_case_title !== undefined) mergedTestCase.test_case_title = edits.test_case_title
          if (edits.test_case_description !== undefined) mergedTestCase.test_case_description = edits.test_case_description
          if (edits.preconditions !== undefined) mergedTestCase.preconditions = edits.preconditions
          if (edits.expected_result !== undefined) mergedTestCase.expected_result = edits.expected_result
          if (edits.test_steps !== undefined) mergedTestCase.test_steps = edits.test_steps
          if (edits.test_steps_bdd !== undefined) mergedTestCase.test_steps_bdd = edits.test_steps_bdd

          allTestCases.push(mergedTestCase)
        })
      }

      if (allTestCases.length === 0) {
        const errorMessage = 'No test cases to save. Please generate missing or additional test cases first.'
        setError(errorMessage)
        logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'MoreTestCases.jsx' })
        setToast({ message: errorMessage, type: 'error', show: true })
        return
      }

      setSavingToIndex(true)
      setError('')
      logger.info('[UI] SUCCESS', { message: String('') }, { component: 'MoreTestCases.jsx' })
      setSuccess('')

      const response = await apiService.saveToIndex({
        test_cases: allTestCases,
        unique_id: userStoryId,
        context_content: additionalContext || '',
        metadata: {
          source: 'amplification',
          user_story_id: userStoryId,
          user_story_title: userStoryDetails?.Summary || userStoryId,
          user_story_description: userStoryDetails?.Description || '',
        },
        index_name: defaultIndexName,
      })

      const isPartial = response.partial === true
      const toastType = isPartial ? 'warning' : 'success'
      const toastMsg = isPartial ? 'Saved to files only (rate limit reached)' : 'Saved successfully'
      logger.info('[UI] SUCCESS', { message: String(toastMsg) }, { component: 'MoreTestCases.jsx' })
      setSuccess(toastMsg)
      setToast({ message: toastMsg, type: toastType, show: true })
      setSavedToIndexKeys(prev => new Set([...prev, `${userStoryId}_${defaultIndexName}`]))

      if (tableResults && tableResults.user_stories) {
        const updatedUserStories = tableResults.user_stories.map(story => ({
          ...story,
          test_cases: allTestCases.filter(tc => tc.user_story_id === story.user_story_id)
        }))

        setTableResults({
          ...tableResults,
          user_stories: updatedUserStories
        })
      }

      setEditedTestCases({})
    } catch (err) {
      logger.error('Save to index error:', { error: String(err) }, { component: 'MoreTestCases.jsx' })
      const errorMsg = err.response?.data?.detail || err.message || 'Failed to save to index'
      setError(errorMsg)
      logger.error('[UI] ERROR', { message: String('Save to index failed') }, { component: 'MoreTestCases.jsx' })
      setToast({ message: 'Save to index failed', type: 'error', show: true })
    } finally {
      setSavingToIndex(false)
    }
  }

  const handleDownloadJSON = () => {
    const data = {
      user_story_id: userStoryId,
      existing_test_cases: existingTestCases,
      missing_test_cases: missingTestCases,
      additional_test_cases: additionalTestCases,
      accessibility_test_cases: accessibilityTestCases,
      coverage_stats: coverageStats,
    }

    const dataStr = JSON.stringify(data, null, 2)
    const dataUri = 'data:application/json;charset=utf-8,' + encodeURIComponent(dataStr)
    const exportFileDefaultName = `amplified-test-cases-${userStoryId}-${Date.now()}.json`

    const linkElement = document.createElement('a')
    linkElement.setAttribute('href', dataUri)
    linkElement.setAttribute('download', exportFileDefaultName)
    linkElement.click()
  }

  const handleDownloadExcel = () => {
    try {
      let allTestCases = []
      let userStoryTitle = userStoryDetails?.Summary || userStoryId

      if (tableResults && tableResults.user_stories) {
        tableResults.user_stories.forEach(story => {
          story.test_cases?.forEach(tc => {
            allTestCases.push({
              ...tc,
              user_story_id: story.user_story_id || userStoryId,
              user_story_title: story.title || userStoryTitle
            })
          })
        })
      } else {
        const existing = existingTestCases.map(tc => ({
          ...tc,
          user_story_id: userStoryId,
          user_story_title: userStoryTitle,
          category: 'Existing'
        }))
        const missing = missingTestCases.map(tc => ({
          ...tc,
          user_story_id: userStoryId,
          user_story_title: userStoryTitle,
          category: 'Missing'
        }))
        const additional = additionalTestCases.map(tc => ({
          ...tc,
          user_story_id: userStoryId,
          user_story_title: userStoryTitle,
          category: 'Additional'
        }))
        const accessibility = accessibilityTestCases.map(tc => ({
          ...tc,
          user_story_id: userStoryId,
          user_story_title: userStoryTitle,
          category: 'Accessibility'
        }))
        allTestCases = [...existing, ...missing, ...additional, ...accessibility]
      }

      if (allTestCases.length === 0) {
        logger.error('[UI] ERROR', { message: String('No test cases available to download') }, { component: 'MoreTestCases.jsx' })
        setToast({ message: 'No test cases available to download', type: 'error', show: true })
        return
      }

      const sortedTestCases = sortTestCasesBySubType(allTestCases)

      let csvContent = ''
      const headers = ['User Story ID', 'User Story Title', 'Category', 'Test Case ID', 'Test Case Title', 'Test Case Description', 'Test Priority', 'Test Type', 'Sub Type', 'Preconditions', 'Test Data', 'Test Steps', 'Expected Result', 'Status']
      csvContent += headers.join(',') + '\n'

      sortedTestCases.forEach(tc => {
        const row = [
          tc.user_story_id || userStoryId || '',
          `"${(tc.user_story_title || userStoryTitle || '').replace(/"/g, '""')}"`,
          tc.category || '',
          tc.test_case_id || '',
          `"${(tc.test_case_title || tc.title || '').replace(/"/g, '""')}"`,
          `"${(tc.test_case_description || tc.description || '').replace(/"/g, '""')}"`,
          tc.test_priority || '',
          tc.test_type || '',
          tc.sub_type || '',
          `"${(Array.isArray(tc.preconditions) ? tc.preconditions.join('; ') : (tc.preconditions || '')).replace(/"/g, '""')}"`,
          `"${(JSON.stringify(tc.test_data || {})).replace(/"/g, '""')}"`,
          `"${(tc.test_steps?.plain_english ? tc.test_steps.plain_english.map(s => (s || '').trim()).filter(s => s).join('\n') : (Array.isArray(tc.test_steps) ? tc.test_steps.map(s => (s || '').trim()).filter(s => s).join('\n') : (tc.test_steps || tc.steps || ''))).replace(/"/g, '""')}"`,
          `"${(tc.expected_result || '').trim().replace(/"/g, '""')}"`,
          tc.status || ''
        ]
        csvContent += row.join(',') + '\n'
      })

      const blob = new Blob(['\ufeff' + csvContent], { type: 'text/csv;charset=utf-8;' })
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `amplified-test-cases-${userStoryId}-${Date.now()}.csv`
      link.click()
      URL.revokeObjectURL(url)

      const successMessage = 'Excel file downloaded successfully!'
      logger.info('[UI] SUCCESS', { message: String(successMessage) }, { component: 'MoreTestCases.jsx' })
      setToast({ message: successMessage, type: 'success', show: true })
    } catch (err) {
      logger.error('Error downloading Excel:', { error: String(err) }, { component: 'MoreTestCases.jsx' })
      const errorMessage = 'Failed to download Excel file'
      setError(errorMessage)
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'MoreTestCases.jsx' })
      setToast({ message: errorMessage, type: 'error', show: true })
    }
  }

  const handleDownloadWord = async () => {
    try {
      let allTestCases = []
      let userStoryTitle = userStoryDetails?.Summary || userStoryId

      if (tableResults && tableResults.user_stories) {
        tableResults.user_stories.forEach(story => {
          story.test_cases?.forEach(tc => {
            allTestCases.push({
              ...tc,
              user_story_id: story.user_story_id || userStoryId,
              user_story_title: story.title || userStoryTitle,
            })
          })
        })
      } else {
        const existing = existingTestCases.map(tc => ({
          ...tc,
          user_story_id: userStoryId,
          user_story_title: userStoryTitle,
        }))
        const missing = missingTestCases.map(tc => ({
          ...tc,
          user_story_id: userStoryId,
          user_story_title: userStoryTitle,
        }))
        const additional = additionalTestCases.map(tc => ({
          ...tc,
          user_story_id: userStoryId,
          user_story_title: userStoryTitle,
        }))
        const accessibility = accessibilityTestCases.map(tc => ({
          ...tc,
          user_story_id: userStoryId,
          user_story_title: userStoryTitle,
        }))
        allTestCases = [...existing, ...missing, ...additional, ...accessibility]
      }

      if (allTestCases.length === 0) {
        logger.error('[UI] ERROR', { message: String('No test cases available to download') }, { component: 'MoreTestCases.jsx' })
        setToast({ message: 'No test cases available to download', type: 'error', show: true })
        return
      }

      // Build the test case JSON structure expected by the backend
      const testCaseJson = {
        user_stories: [{
          user_story_id: userStoryId,
          title: userStoryTitle,
          test_cases: allTestCases
        }]
      }

      const blob = await apiService.downloadDocx(testCaseJson)
      const url = window.URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `amplified-test-cases-${userStoryId}-${Date.now()}.docx`
      document.body.appendChild(link)
      link.click()
      document.body.removeChild(link)
      window.URL.revokeObjectURL(url)

      const successMessage = 'Word file downloaded successfully!'
      logger.info('[UI] SUCCESS', { message: String(successMessage) }, { component: 'MoreTestCases.jsx' })
      setToast({ message: successMessage, type: 'success', show: true })
    } catch (err) {
      logger.error('Error downloading Word:', { error: String(err) }, { component: 'MoreTestCases.jsx' })
      const errorMessage = 'Failed to download Word file'
      setError(errorMessage)
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'MoreTestCases.jsx' })
      setToast({ message: errorMessage, type: 'error', show: true })
    }
  }

  const renderTestCaseCard = (testCase, index, type) => {
    const typeColors = {
      missing: 'border-orange-200 bg-orange-50',
      additional: 'border-blue-200 bg-blue-50',
      accessibility: 'border-indigo-200 bg-indigo-50',
      existing: 'border-gray-200 bg-gray-50'
    }

    const edits = getEditedTestCase(type, index)

    const getStringValue = (value) => {
      if (value === null || value === undefined) return ''
      if (typeof value === 'string') return value
      if (Array.isArray(value)) return value.join('\n')
      if (typeof value === 'object') return JSON.stringify(value, null, 2)
      return String(value)
    }

    const getPreconditions = () => {
      if (edits.preconditions !== undefined) return edits.preconditions
      const prec = testCase.preconditions
      if (Array.isArray(prec)) return prec.join('\n')
      return getStringValue(prec)
    }

    const getTestSteps = () => {
      if (edits.test_steps !== undefined) return edits.test_steps
      if (testCase.test_steps?.plain_english) return testCase.test_steps.plain_english.join('\n')
      if (testCase.test_steps && typeof testCase.test_steps === 'string') return testCase.test_steps
      if (testCase.steps) return getStringValue(testCase.steps)
      return ''
    }

    const getTestStepsBdd = () => {
      if (edits.test_steps_bdd !== undefined) return edits.test_steps_bdd
      if (testCase.test_steps?.bdd) return testCase.test_steps.bdd.join('\n')
      if (testCase.test_steps_bdd) return getStringValue(testCase.test_steps_bdd)
      return ''
    }

    const currentTitle = edits.test_case_title !== undefined ? edits.test_case_title : getStringValue(testCase.test_case_title || testCase.title)
    const currentDescription = edits.test_case_description !== undefined ? edits.test_case_description : getStringValue(testCase.test_case_description || testCase.description)
    const currentPreconditions = getPreconditions()
    const currentExpectedResult = edits.expected_result !== undefined ? edits.expected_result : getStringValue(testCase.expected_result)
    const currentTestSteps = getTestSteps()
    const currentTestStepsBdd = getTestStepsBdd()

    return (
      <div key={index} className={`border-2 rounded-lg p-4 mb-3 ${typeColors[type] || 'border-gray-200 bg-white'}`}>
        <div className="flex items-start justify-between mb-3">
          <div className="flex-1 mr-4">
            <label className="block text-xs font-medium text-gray-600 mb-1">Title</label>
            <input
              type="text"
              value={currentTitle}
              onChange={(e) => handleTestCaseEdit(type, index, 'test_case_title', e.target.value)}
              className="w-full px-3 py-2 border border-gray-300 rounded-md text-sm focus:ring-2 focus:ring-blue-500 focus:border-transparent"
              placeholder="Enter test case title"
            />
          </div>
          <div className="flex gap-2">
            {testCase.test_priority && (
              <span className={`px-2 py-1 rounded text-xs font-medium ${testCase.test_priority === 'High' ? 'bg-blue-100 text-blue-800' :
                testCase.test_priority === 'Medium' ? 'bg-yellow-100 text-yellow-800' :
                  'bg-green-100 text-green-800'
                }`}>
                {testCase.test_priority}
              </span>
            )}
            {testCase.test_type && (
              <span className="px-2 py-1 rounded text-xs font-medium bg-purple-100 text-purple-800">
                {testCase.test_type}
              </span>
            )}
          </div>
        </div>

        <div className="mb-3">
          <label className="block text-xs font-medium text-gray-600 mb-1">Description</label>
          <textarea
            value={currentDescription}
            onChange={(e) => handleTestCaseEdit(type, index, 'test_case_description', e.target.value)}
            className="w-full px-3 py-2 border border-gray-300 rounded-md text-sm focus:ring-2 focus:ring-blue-500 focus:border-transparent"
            rows="2"
            placeholder="Enter test case description"
          />
        </div>

        <div className="grid grid-cols-2 gap-3 mb-3">
          <div>
            <label className="block text-xs font-medium text-gray-600 mb-1">Preconditions</label>
            <textarea
              value={currentPreconditions}
              onChange={(e) => handleTestCaseEdit(type, index, 'preconditions', e.target.value)}
              className="w-full px-3 py-2 border border-gray-300 rounded-md text-sm focus:ring-2 focus:ring-blue-500 focus:border-transparent"
              rows="2"
              placeholder="Enter preconditions"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-gray-600 mb-1">Expected Result</label>
            <textarea
              value={currentExpectedResult}
              onChange={(e) => handleTestCaseEdit(type, index, 'expected_result', e.target.value)}
              className="w-full px-3 py-2 border border-gray-300 rounded-md text-sm focus:ring-2 focus:ring-blue-500 focus:border-transparent"
              rows="2"
              placeholder="Enter expected result"
            />
          </div>
        </div>

        <div className="mb-3">
          <label className="block text-xs font-medium text-gray-600 mb-1">Test Steps</label>
          <textarea
            value={currentTestSteps}
            onChange={(e) => handleTestCaseEdit(type, index, 'test_steps', e.target.value)}
            className="w-full px-3 py-2 border border-gray-300 rounded-md text-sm focus:ring-2 focus:ring-blue-500 focus:border-transparent"
            rows="3"
            placeholder="Enter test steps (one per line)"
          />
        </div>

        <div>
          <label className="block text-xs font-medium text-gray-600 mb-1">Test Steps in BDD Format</label>
          <textarea
            value={currentTestStepsBdd}
            onChange={(e) => handleTestCaseEdit(type, index, 'test_steps_bdd', e.target.value)}
            className="w-full px-3 py-2 border border-gray-300 rounded-md text-sm focus:ring-2 focus:ring-blue-500 focus:border-transparent"
            rows="3"
            placeholder="Enter test steps in BDD format (Given/When/Then)"
          />
        </div>
      </div>
    )
  }

  return (
    <div className="max-w-7xl mx-auto">
      <h2 className="text-3xl font-bold text-gray-800 mb-2">More Test Cases</h2>
      <p className="text-gray-600 mb-6">Generate additional test cases to improve coverage:</p>

      {/* Input Section */}
      <div className="bg-white rounded-lg shadow-md p-6 mb-6">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-6">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              User Story ID <span className="text-blue-500">*</span>
            </label>
            <div className="flex gap-2">
              <input
                type="text"
                className="flex-1 px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white placeholder-gray-400"
                placeholder="e.g., US-123"
                value={userStoryId}
                onChange={(e) => setUserStoryId(e.target.value)}
              />
              <button
                onClick={handleFetchStories}
                disabled={fetching || !userStoryId}
                className="px-4 py-3 bg-blue-200 hover:bg-blue-300 text-blue-800 rounded-lg font-medium disabled:opacity-50 disabled:cursor-not-allowed transition-all flex items-center gap-2"
              >
                {fetching ? (
                  <Loader className="animate-spin h-5 w-5" />
                ) : (
                  <>
                    <Search className="h-5 w-5" />
                    <span className="hidden sm:inline">Fetch</span>
                  </>
                )}
              </button>
            </div>
            <p className="text-xs text-gray-500 mt-1">
              {userStoryDetails ? 'Enter user story ID and click Fetch to load existing test cases' : 'Enter a User Story ID and click Fetch to load a user story. Only exact User Story ID matches are accepted.'}
            </p>
          </div>

          {userStoryDetails && (
          <div>
            <h3 className="text-lg font-semibold text-gray-800 mb-2">Add Contextual Data (Optional)</h3>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Add additional context manually (you can also provide a URL):
            </label>
            <textarea
              className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent resize-y text-gray-900 bg-white placeholder-gray-400"
              rows="3"
              placeholder="Enter any additional context, background information, or paste a URL..."
              value={additionalContext}
              onChange={(e) => setAdditionalContext(e.target.value)}
            />
            <div className="mt-4">
              <p className="text-sm text-gray-600 mb-2">
                Upload a contextual file (TXT, JSON, DOCX, CSV, PNG, PDF).
              </p>
              <div
                onDragOver={handleDragOver}
                onDragLeave={handleDragLeave}
                onDrop={handleDrop}
                className={`border-2 border-dashed rounded-lg p-6 text-center ${isDragging ? 'border-blue-500 bg-blue-50' : 'border-gray-300 bg-gray-50'
                  }`}
              >
                <Cloud className="h-10 w-10 text-gray-400 mx-auto mb-2" />
                <p className="text-sm text-gray-600 mb-2">
                  Drag and drop file here
                </p>
                <p className="text-xs text-gray-500 mb-3">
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
                    className="px-3 py-1.5 bg-gray-200 hover:bg-gray-300 text-gray-800 rounded-lg text-sm"
                  >
                    Browse files
                  </button>
                </div>
                {uploadedFile && (
                  <div className="mt-3 text-sm text-gray-700 flex items-center justify-center gap-2">
                    <span>Selected: {uploadedFile.name} ({(uploadedFile.size / 1024 / 1024).toFixed(2)} MB)</span>
                    <X
                      className="h-4 w-4 cursor-pointer text-red-500 hover:text-red-700"
                      onClick={(e) => {
                        e.stopPropagation()
                        setUploadedFile(null)
                      }}
                    />
                  </div>
                )}
              </div>
            </div>
          </div>
          )}

        </div>

        {userStoryDetails && (
        <>
        <div className="grid grid-cols-1 gap-4 mb-6">
          <div>
            <div className="flex items-center justify-between mb-2">
              <h4 className="text-sm font-semibold text-gray-800 flex items-center gap-2">
                <Folder className="h-4 w-4 text-gray-600" />
                Domain Configuration (Optional)
              </h4>
              <button
                onClick={() => setShowDomainHelp(!showDomainHelp)}
                className="text-blue-600 hover:text-blue-700"
              >
                <Info className="h-4 w-4" />
              </button>
            </div>
            {showDomainHelp && (
              <div className="mb-3 bg-blue-50 border border-blue-200 rounded-lg p-3">
                <p className="text-sm text-blue-800">
                  Domains help generate domain-specific test cases tailored to your business context.
                </p>
              </div>
            )}
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Select Business Domains:
            </label>
            <div className="relative">
              <select
                value={selectedDomain}
                onChange={(e) => setSelectedDomain(e.target.value)}
                className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent appearance-none text-gray-900 bg-white"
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
                    className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent appearance-none text-gray-900 bg-white"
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
            {!selectedDomain && (
              <div className="mt-2 bg-blue-50 border border-blue-200 rounded-lg p-3 flex items-center gap-2">
                <Info className="h-4 w-4 text-blue-600" />
                <span className="text-sm text-blue-800">
                  No domain selected - will generate generic test cases
                </span>
              </div>
            )}
          </div>
        </div>



        {error && (
          <div className="mb-6 bg-red-50 border-l-4 border-red-400 p-4">
            <div className="flex">
              <AlertCircle className="h-5 w-5 text-red-400 flex-shrink-0" />
              <p className="ml-3 text-sm text-red-700">{error}</p>
            </div>
          </div>
        )}

        {/* Preset Configuration Block */}
        <div className="mb-6">
          <label className="block text-sm font-medium text-gray-700 mb-2">
            Choose a preset configuration:
          </label>
          <select
            value={preset}
            onChange={(e) => handlePresetChange(e.target.value)}
            className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white mb-2"
          >
            <option value="basic">Basic (5 test cases)</option>
            <option value="standard">Standard (10 test cases)</option>
            <option value="comprehensive">Comprehensive (20 test cases)</option>
            <option value="custom">Custom</option>
          </select>

          {preset === 'custom' ? (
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
                    value={testCasesCount}
                    onChange={(e) => setTestCasesCount(parseInt(e.target.value))}
                    className="w-full h-2 bg-gray-200 rounded-lg appearance-none cursor-pointer"
                    style={{
                      background: `linear-gradient(to right, #dc2626 0%, #dc2626 ${(testCasesCount - 1) / 99 * 100}%, #e5e7eb ${(testCasesCount - 1) / 99 * 100}%, #e5e7eb 100%)`
                    }}
                  />
                  <div className="flex justify-between items-center mt-2">
                    <span className="text-xs text-gray-500">1</span>
                    <span className="text-lg font-semibold text-red-600">{testCasesCount}</span>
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
                    {selectedTypes.length > 0 ? (
                      selectedTypes.map((type) => (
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
                          className={`px-4 py-2 cursor-pointer hover:bg-gray-100 ${selectedTypes.includes(type) ? 'bg-red-50' : ''}`}
                          onClick={() => handleTypeToggle(type)}
                        >
                          <div className="flex items-center gap-2">
                            <input
                              type="checkbox"
                              checked={selectedTypes.includes(type)}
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
                    {selectedSubTypes.length > 0 ? (
                      selectedSubTypes.map((subType) => (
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
                          className={`px-4 py-2 cursor-pointer hover:bg-gray-100 ${selectedSubTypes.includes(subType) ? 'bg-red-50' : ''}`}
                          onClick={() => handleSubTypeToggle(subType)}
                        >
                          <div className="flex items-center gap-2">
                            <input
                              type="checkbox"
                              checked={selectedSubTypes.includes(subType)}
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
            <div className="bg-gray-50 rounded-lg p-4">
              <div className="flex justify-between items-center text-sm text-gray-600">
                <span>• <strong>Test Cases:</strong> {testCasesCount}</span>
                <span>• <strong>Types:</strong> {selectedTypes.join(', ')}</span>
                <span>• <strong>Sub-Types:</strong> {selectedSubTypes.join(', ')}</span>
              </div>
            </div>
          )}
        </div>


        {userStoryDetails && (
          <div className="mb-6 bg-blue-50 border border-blue-200 rounded-lg p-4">
            <h3 className="text-lg font-semibold text-blue-900 mb-3">User Story Details</h3>
            <div className="space-y-3">
              {userStoryDetails.Key && (
                <div>
                  <span className="text-sm font-medium text-blue-700">User Story ID:</span>
                  <p className="text-sm text-blue-900 mt-1">{userStoryDetails.Key}</p>
                </div>
              )}
              <div>
                <span className="text-sm font-medium text-blue-700">Title:</span>
                <p className="text-sm text-blue-900 mt-1 min-h-[20px]">{userStoryDetails.Summary}</p>
              </div>

              {userStoryDetails.AcceptanceCriteria && userStoryDetails.AcceptanceCriteria.length > 0 && (
                <div>
                  <span className="text-sm font-medium text-blue-700">Acceptance Criteria:</span>
                  <ul className="list-disc list-inside text-sm text-blue-900 mt-1 space-y-1">
                    {userStoryDetails.AcceptanceCriteria.map((criteria, idx) => (
                      <li key={idx}>{criteria}</li>
                    ))}
                  </ul>
                </div>
              )}
              {(!userStoryDetails.Summary || userStoryDetails.Summary === 'No summary available') &&
                (!userStoryDetails.Description || !userStoryDetails.Description.trim()) &&
                (!userStoryDetails.AcceptanceCriteria || userStoryDetails.AcceptanceCriteria.length === 0) && (
                  <div className="text-sm text-blue-700 italic">
                    User story details are not available. The story may not exist in Jira or the API call failed.
                  </div>
                )}
            </div>
          </div>
        )}

        <button
          onClick={handleAmplify}
          disabled={loading || !userStoryId || !userStoryDetails || amplifiedStoryIds.has(userStoryId) || coverageStats}
          className="w-full bg-blue-200 hover:bg-blue-300 text-blue-800 px-6 py-3 rounded-lg font-medium disabled:opacity-50 disabled:cursor-not-allowed transition-all flex items-center justify-center"
        >
          {loading ? (
            <>
              <Loader className="animate-spin h-5 w-5 mr-2" />
              Generating Additional Test Cases...
            </>
          ) : (amplifiedStoryIds.has(userStoryId) || coverageStats) ? (
            <>
              <CheckCircle className="h-5 w-5 mr-2" />
              Test Cases Already Amplified
            </>
          ) : (
            <>
              <Plus className="h-5 w-5 mr-2" />
              Amplify Test Cases
            </>
          )}
        </button>
          </>
          )}
      </div>

      {coverageStats && tableResults && (
        <div className="bg-white rounded-lg shadow-md p-4 mb-4">
          <div className="grid grid-cols-2 md:grid-cols-5 gap-3 text-sm">
            <div className="bg-green-50 border border-green-200 rounded p-3">
              <span className="font-semibold text-green-700">{coverageStats.existing}</span>
              <span className="text-green-600 ml-1">Existing</span>
            </div>
            <div className="bg-orange-50 border border-orange-200 rounded p-3">
              <span className="font-semibold text-orange-700">{coverageStats.missing}</span>
              <span className="text-orange-600 ml-1">Missing</span>
            </div>
            <div className="bg-blue-50 border border-blue-200 rounded p-3">
              <span className="font-semibold text-blue-700">{coverageStats.additional}</span>
              <span className="text-blue-600 ml-1">Additional</span>
            </div>
            <div className="bg-indigo-50 border border-indigo-200 rounded p-3">
              <span className="font-semibold text-indigo-700">{coverageStats.accessibility || 0}</span>
              <span className="text-indigo-600 ml-1">Accessibility</span>
            </div>
            <div className="bg-purple-50 border border-purple-200 rounded p-3">
              <span className="font-semibold text-purple-700">{coverageStats.total}</span>
              <span className="text-purple-600 ml-1">Total</span>
            </div>
          </div>
        </div>
      )}

      {tableResults && (
        <div className="bg-white rounded-lg shadow-md p-6 mb-6">
          <div className="flex items-center mb-6">
            <CheckCircle className="h-6 w-6 text-green-500 mr-2" />
            <h3 className="text-xl font-bold text-gray-800">
              All Test Cases
              {tableResults?.user_stories?.[0]?.test_cases?.length != null && (
                <span className="ml-2 text-base font-normal text-gray-600">
                  ({tableResults.user_stories[0].test_cases.length} total)
                </span>
              )}
            </h3>
          </div>

          <TestCaseTable
            key={tableResults?.user_stories?.[0]?.test_cases?.length ?? 0}
            results={tableResults}
            onTestCaseEdit={handleTableTestCaseEdit}
            editedTestCases={editedTestCases}
          />

          <div className="mt-6 flex flex-wrap gap-4">
            <button
              onClick={handleSaveToIndex}
              disabled={savingToIndex || savedToIndexKeys.has(`${userStoryId}_${defaultIndexName}`)}
              className="flex-1 min-w-[200px] bg-green-200 hover:bg-green-300 text-green-800 px-4 py-3 rounded-lg font-medium transition-colors flex items-center justify-center disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {savingToIndex ? (
                <>
                  <Loader className="animate-spin h-5 w-5 mr-2" />
                  Saving...
                </>
              ) : savedToIndexKeys.has(`${userStoryId}_${defaultIndexName}`) ? (
                <>
                  <CheckCircle className="h-5 w-5 mr-2" />
                  Already Added to Index
                </>
              ) : (
                'Save to Index'
              )}
            </button>
            <button
              onClick={handleDownloadJSON}
              className="flex-1 min-w-[200px] bg-purple-200 hover:bg-purple-300 text-purple-800 px-4 py-3 rounded-lg font-medium transition-colors flex items-center justify-center"
            >
              <Download className="h-5 w-5 mr-2" />
              Download JSON
            </button>
            <button
              onClick={handleDownloadExcel}
              className="flex-1 min-w-[200px] bg-green-200 hover:bg-green-300 text-green-800 px-4 py-3 rounded-lg font-medium transition-colors flex items-center justify-center"
            >
              <Download className="h-5 w-5 mr-2" />
              Download Excel
            </button>
            <button
              onClick={handleDownloadWord}
              className="flex-1 min-w-[200px] bg-blue-200 hover:bg-blue-300 text-blue-800 px-4 py-3 rounded-lg font-medium transition-colors flex items-center justify-center"
            >
              <Download className="h-5 w-5 mr-2" />
              Download Word
            </button>
            <button
              onClick={() => {
                if (userStoryId) {
                  setAmplifiedStoryIds(prev => {
                    const newSet = new Set(prev)
                    newSet.delete(userStoryId)
                    return newSet
                  })
                  setSavedToIndexKeys(prev => {
                    const newSet = new Set(prev)
                    newSet.delete(`${userStoryId}_${defaultIndexName}`)
                    return newSet
                  })
                }
                setMissingTestCases([])
                setAdditionalTestCases([])
                setAccessibilityTestCases([])
                setCoverageStats(null)
                setExistingTestCases([])
                setUserStoryId('')
                setUserStoryDetails(null)
                setAdditionalContext('')
                setUploadedFile(null)
                setError('')
                logger.info('[UI] SUCCESS', { message: String('') }, { component: 'MoreTestCases.jsx' })
                setSuccess('')
                setTableResults(null)
                setEditedTestCases({})
                updateSessionState({
                  generated_results: null,
                  has_unsaved_changes: false,
                  generated_page: null,
                  jira_story_key: null,
                })
              }}
              className="flex-1 min-w-[200px] bg-gray-500 hover:bg-gray-600 text-white px-4 py-3 rounded-lg font-medium transition-colors flex items-center justify-center"
            >
              <span className="mr-2">🗑️</span>
              Clear All
            </button>
          </div>
        </div>
      )}

      {/* Results Section with Tabs */}
      {coverageStats && !tableResults && (
        <div className="bg-white rounded-lg shadow-md overflow-hidden">
          {/* Tabs Header */}
          <div className="border-b border-gray-200">
            <nav className="flex -mb-px">
              <button
                onClick={() => setActiveTab('summary')}
                className={`px-6 py-3 border-b-2 font-medium text-sm transition-colors ${activeTab === 'summary'
                  ? 'border-primary text-primary'
                  : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
                  }`}
              >
                <BarChart3 className="inline h-4 w-4 mr-2" />
                Summary
              </button>
              <button
                onClick={() => setActiveTab('missing')}
                className={`px-6 py-3 border-b-2 font-medium text-sm transition-colors ${activeTab === 'missing'
                  ? 'border-primary text-primary'
                  : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
                  }`}
              >
                Missing Cases ({missingTestCases.length})
              </button>
              <button
                onClick={() => setActiveTab('additional')}
                className={`px-6 py-3 border-b-2 font-medium text-sm transition-colors ${activeTab === 'additional'
                  ? 'border-primary text-primary'
                  : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
                  }`}
              >
                Additional Cases ({additionalTestCases.length})
              </button>
              <button
                onClick={() => setActiveTab('accessibility')}
                className={`px-6 py-3 border-b-2 font-medium text-sm transition-colors ${activeTab === 'accessibility'
                  ? 'border-primary text-primary'
                  : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
                  }`}
              >
                Accessibility Cases ({accessibilityTestCases.length})
              </button>
              <button
                onClick={() => setActiveTab('existing')}
                className={`px-6 py-3 border-b-2 font-medium text-sm transition-colors ${activeTab === 'existing'
                  ? 'border-primary text-primary'
                  : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
                  }`}
              >
                Existing Cases ({existingTestCases.length})
              </button>
            </nav>
          </div>

          {/* Tab Content */}
          <div className="p-6">
            {/* Summary Tab */}
            {activeTab === 'summary' && (
              <div>
                <h3 className="text-xl font-bold text-gray-800 mb-4">
                  Optimization Results
                </h3>

                {/* Coverage Stats */}
                <div className="grid grid-cols-1 md:grid-cols-5 gap-4 mb-6">
                  <div className="bg-gradient-to-br from-green-50 to-green-100 border border-green-200 rounded-lg p-4">
                    <div className="text-3xl font-bold text-green-700">{coverageStats.existing}</div>
                    <div className="text-sm text-green-600 font-medium">Existing Test Cases</div>
                  </div>
                  <div className="bg-gradient-to-br from-orange-50 to-orange-100 border border-orange-200 rounded-lg p-4">
                    <div className="text-3xl font-bold text-orange-700">{coverageStats.missing}</div>
                    <div className="text-sm text-orange-600 font-medium">Missing Test Cases</div>
                  </div>
                  <div className="bg-gradient-to-br from-blue-50 to-blue-100 border border-blue-200 rounded-lg p-4">
                    <div className="text-3xl font-bold text-blue-700">{coverageStats.additional}</div>
                    <div className="text-sm text-blue-600 font-medium">Additional Test Cases</div>
                  </div>
                  <div className="bg-gradient-to-br from-indigo-50 to-indigo-100 border border-indigo-200 rounded-lg p-4">
                    <div className="text-3xl font-bold text-indigo-700">{coverageStats.accessibility || 0}</div>
                    <div className="text-sm text-indigo-600 font-medium">Accessibility Test Cases</div>
                  </div>
                  <div className="bg-gradient-to-br from-purple-50 to-purple-100 border border-purple-200 rounded-lg p-4">
                    <div className="text-3xl font-bold text-purple-700">{coverageStats.total}</div>
                    <div className="text-sm text-purple-600 font-medium">Total Recommended</div>
                  </div>
                </div>

                {/* Coverage Bar */}
                <div className="bg-gray-50 rounded-lg p-6">
                  <div className="flex items-center justify-between mb-2">
                    <span className="text-sm font-medium text-gray-700">Test Case Distribution</span>
                    <span className="text-2xl font-bold text-primary">{coverageStats.coverage}%</span>
                  </div>
                  <div className="w-full bg-gray-200 rounded-full h-4 overflow-hidden">
                    <div
                      className="h-full bg-gradient-to-r from-primary to-primary-dark rounded-full transition-all duration-500"
                      style={{ width: `${coverageStats.coverage}%` }}
                    />
                  </div>
                  <p className="text-xs text-gray-600 mt-2">
                    {coverageStats.coverage < 50 ? 'Low coverage - Consider adding more test cases' :
                      coverageStats.coverage < 80 ? 'Good coverage - Room for improvement' :
                        'Excellent coverage!'}
                  </p>
                </div>

                {/* Recommendations */}
                <div className="mt-6 bg-blue-50 border border-blue-200 rounded-lg p-4">
                  <h4 className="font-semibold text-blue-900 mb-2">Recommendations</h4>
                  <ul className="text-sm text-blue-800 space-y-1">
                    {coverageStats.missing > 0 && (
                      <li>• Review the {coverageStats.missing} missing test case{coverageStats.missing !== 1 ? 's' : ''} in the "Missing Cases" tab</li>
                    )}
                    {coverageStats.additional > 0 && (
                      <li>• Consider adding the {coverageStats.additional} additional test case{coverageStats.additional !== 1 ? 's' : ''} for enhanced coverage</li>
                    )}
                    {coverageStats.accessibility > 0 && (
                      <li>• Review the {coverageStats.accessibility} accessibility test case{coverageStats.accessibility !== 1 ? 's' : ''} for WCAG 2.1 AA compliance</li>
                    )}
                    <li>• Save generated test cases to the index for future reference</li>
                    {coverageStats.coverage < 80 && (
                      <li>• Current coverage is {coverageStats.coverage}% - aim for 80%+ for robust testing</li>
                    )}
                  </ul>
                </div>
              </div>
            )}

            {/* Missing Cases Tab */}
            {activeTab === 'missing' && (
              <div>
                <h3 className="text-xl font-bold text-gray-800 mb-4">
                  Missing Test Cases ({missingTestCases.length})
                </h3>
                {missingTestCases.length > 0 ? (
                  <div>
                    <p className="text-gray-600 mb-4">
                      These test cases were identified as missing based on requirements analysis:
                    </p>
                    {missingTestCases.map((tc, idx) => renderTestCaseCard(tc, idx, 'missing'))}
                  </div>
                ) : (
                  <div className="text-center py-12">
                    <CheckCircle className="h-16 w-16 text-green-500 mx-auto mb-4" />
                    <p className="text-gray-600">No missing test cases identified. Your coverage looks good!</p>
                  </div>
                )}
              </div>
            )}

            {/* Additional Cases Tab */}
            {activeTab === 'additional' && (
              <div>
                <h3 className="text-xl font-bold text-gray-800 mb-4">
                  Additional Test Cases ({additionalTestCases.length})
                </h3>
                {additionalTestCases.length > 0 ? (
                  <div>
                    <p className="text-gray-600 mb-4">
                      These additional test cases (edge cases) can enhance your test coverage:
                    </p>
                    {additionalTestCases.map((tc, idx) => renderTestCaseCard(tc, idx, 'additional'))}
                  </div>
                ) : (
                  <div className="text-center py-12">
                    <FileText className="h-16 w-16 text-gray-400 mx-auto mb-4" />
                    <p className="text-gray-600">No additional test cases generated.</p>
                  </div>
                )}
              </div>
            )}

            {/* Accessibility Cases Tab */}
            {activeTab === 'accessibility' && (
              <div>
                <h3 className="text-xl font-bold text-gray-800 mb-4">
                  Accessibility Test Cases ({accessibilityTestCases.length})
                </h3>
                {accessibilityTestCases.length > 0 ? (
                  <div>
                    <p className="text-gray-600 mb-4">
                      These accessibility test cases ensure WCAG 2.1 AA compliance:
                    </p>
                    {accessibilityTestCases.map((tc, idx) => renderTestCaseCard(tc, idx, 'accessibility'))}
                  </div>
                ) : (
                  <div className="text-center py-12">
                    <FileText className="h-16 w-16 text-gray-400 mx-auto mb-4" />
                    <p className="text-gray-600">No accessibility test cases generated.</p>
                  </div>
                )}
              </div>
            )}

            {/* Existing Cases Tab */}
            {activeTab === 'existing' && (
              <div>
                <h3 className="text-xl font-bold text-gray-800 mb-4">
                  Existing Test Cases ({existingTestCases.length})
                </h3>
                {existingTestCases.length > 0 ? (
                  <div>
                    <p className="text-gray-600 mb-4">
                      Test cases currently in the database for this user story:
                    </p>
                    {existingTestCases.map((tc, idx) => renderTestCaseCard(tc, idx, 'existing'))}
                  </div>
                ) : (
                  <div className="text-center py-12">
                    <Database className="h-16 w-16 text-gray-400 mx-auto mb-4" />
                    <p className="text-gray-600">No existing test cases found in database.</p>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Action Buttons */}
          <div className="border-t border-gray-200 p-6 bg-gray-50">
            <div className="flex flex-wrap gap-4">
              <button
                onClick={handleSaveToIndex}
                disabled={savingToIndex || savedToIndexKeys.has(`${userStoryId}_${defaultIndexName}`)}
                className="flex-1 min-w-[200px] bg-green-200 hover:bg-green-300 text-green-800 px-4 py-3 rounded-lg font-medium transition-colors flex items-center justify-center disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {savingToIndex ? (
                  <>
                    <Loader className="animate-spin h-5 w-5 mr-2" />
                    Saving...
                  </>
                ) : savedToIndexKeys.has(`${userStoryId}_${defaultIndexName}`) ? (
                  <>
                    <CheckCircle className="h-5 w-5 mr-2" />
                    Already Added to Index
                  </>
                ) : (
                  'Save to Index'
                )}
              </button>
              <button
                onClick={handleDownloadJSON}
                className="flex-1 min-w-[200px] bg-purple-200 hover:bg-purple-300 text-purple-800 px-4 py-3 rounded-lg font-medium transition-colors flex items-center justify-center"
              >
                <Download className="h-5 w-5 mr-2" />
                Download JSON
              </button>
              <button
                onClick={handleDownloadExcel}
                className="flex-1 min-w-[200px] bg-green-200 hover:bg-green-300 text-green-800 px-4 py-3 rounded-lg font-medium transition-colors flex items-center justify-center"
              >
                <Download className="h-5 w-5 mr-2" />
                Download Excel
              </button>
              <button
                onClick={handleDownloadWord}
                className="flex-1 min-w-[200px] bg-blue-200 hover:bg-blue-300 text-blue-800 px-4 py-3 rounded-lg font-medium transition-colors flex items-center justify-center"
              >
                <Download className="h-5 w-5 mr-2" />
                Download Word
              </button>
              <button
                onClick={() => {
                  if (userStoryId) {
                    setAmplifiedStoryIds(prev => {
                      const newSet = new Set(prev)
                      newSet.delete(userStoryId)
                      return newSet
                    })
                    setSavedToIndexKeys(prev => {
                      const newSet = new Set(prev)
                      newSet.delete(`${userStoryId}_${defaultIndexName}`)
                      return newSet
                    })
                  }
                  setMissingTestCases([])
                  setAdditionalTestCases([])
                  setAccessibilityTestCases([])
                  setCoverageStats(null)
                  setExistingTestCases([])
                  setUserStoryId('')
                  setUserStoryDetails(null)
                  setAdditionalContext('')
                  setUploadedFile(null)
                  setError('')
                  logger.info('[UI] SUCCESS', { message: String('') }, { component: 'MoreTestCases.jsx' })
                  setSuccess('')
                  setTableResults(null)
                  setEditedTestCases({})
                  updateSessionState({
                    generated_results: null,
                    has_unsaved_changes: false,
                    generated_page: null,
                    jira_story_key: null,
                  })
                }}
                className="flex-1 min-w-[200px] bg-gray-500 hover:bg-gray-600 text-white px-4 py-3 rounded-lg font-medium transition-colors flex items-center justify-center"
              >
                <span className="mr-2">🗑️</span>
                Clear All
              </button>
            </div>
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

export default MoreTestCases
