// src/components/pages/ImportFromJira.jsx

import {
  AlertCircle,
  Calendar,
  CheckCircle,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Cloud,
  Download,
  FileText,
  Folder,
  Info,
  Loader,
  Pencil,
  RefreshCw,
  Search,
  Settings,
  Star,
  X,
  Zap,
} from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { apiService } from '../../services/api'
import { sortTestCasesBySubType } from '../../utils/testCaseSorter'
import TestCaseTable from '../TestCaseTable'
import Toast from '../Toast'

// === KG imports (3-file setup in the same folder; ensure exact casing) ===
import { getKnowledgeGraphModel } from './KGApi'
import {
  collectCountsFromModel,
  flattenTestCasesFromModel,
  collectDefectsWithLinksFromModel,
} from './KgUtils'
import { ToggleButtons, Collapsible } from './KGComponents'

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
    console.error('Error parsing Atlassian document:', error)
    return JSON.stringify(doc)
  }
}

function ImportFromJira({ sessionState, updateSessionState }) {
  const [componentError, setComponentError] = useState(null)
  const [jiraConfig, setJiraConfig] = useState(null)
  const [availableProjects, setAvailableProjects] = useState([])
  const [projectKey, setProjectKey] = useState('')
  const [issueTypeFilter, setIssueTypeFilter] = useState('All Stories')
  const [statusFilter, setStatusFilter] = useState('All')
  const [priorityFilter, setPriorityFilter] = useState('All')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [fetchedIssues, setFetchedIssues] = useState([])
  const [selectedStory, setSelectedStory] = useState('')
  const [storyDetails, setStoryDetails] = useState(null)
  const [loading, setLoading] = useState(false)
  const [fetching, setFetching] = useState(false)
  const [loadingProjects, setLoadingProjects] = useState(false)
  const [creatingInJira, setCreatingInJira] = useState(false)
  const [savingToIndex, setSavingToIndex] = useState(false)
  const [results, setResults] = useState(null)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [toast, setToast] = useState({ message: '', type: '', show: false })
  const [currentPage, setCurrentPage] = useState(1)
  const [itemsPerPage, setItemsPerPage] = useState(20)
  const [domains, setDomains] = useState([])
  const [selectedDomain, setSelectedDomain] = useState('')
  const [selectedSubDomain, setSelectedSubDomain] = useState('')
  const [loadingDomains, setLoadingDomains] = useState(false)
  const [domainSuccess, setDomainSuccess] = useState('')
  const [testCaseIssueType, setTestCaseIssueType] = useState('Testcase')
  const [autoAssign, setAutoAssign] = useState(true)
  const [addLabels, setAddLabels] = useState(true)
  const [createInBulk, setCreateInBulk] = useState(true)
  const [includeAcceptanceCriteria, setIncludeAcceptanceCriteria] = useState(true)
  const [includeIssueComments, setIncludeIssueComments] = useState(false)
  const [includeAttachments, setIncludeAttachments] = useState(false)
  const [presetConfig, setPresetConfig] = useState('basic')
  const [contextualData, setContextualData] = useState('')
  const [uploadedFile, setUploadedFile] = useState(null)
  const [isDragging, setIsDragging] = useState(false)
  const fileInputRef = useRef(null)
  const [showDomainHelp, setShowDomainHelp] = useState(false)
  const [defaultIndexName, setDefaultIndexName] = useState('test_jira')
  const [customTestCases, setCustomTestCases] = useState(10)
  const [customTypes, setCustomTypes] = useState(['Functional', 'UI/UX', 'API'])
  const [customSubTypes, setCustomSubTypes] = useState(['Positive', 'Negative', 'Edge Case'])
  const [showTypesDropdown, setShowTypesDropdown] = useState(false)
  const [showSubTypesDropdown, setShowSubTypesDropdown] = useState(false)
  const [editedTestCases, setEditedTestCases] = useState({})
  const [generatedStoryIds, setGeneratedStoryIds] = useState(new Set())
  const [createdInJiraStoryIds, setCreatedInJiraStoryIds] = useState(new Set())
  const [savedToIndexKeys, setSavedToIndexKeys] = useState(new Set())

  // ===== KG-related state =====
  const [jiraKGQuery, setJiraKGQuery] = useState('')   // Derived from Jira story (Summary + Description)
  const [kgLoading, setKgLoading] = useState(false)
  const [kgFetched, setKgFetched] = useState(false)
  const [kgResult, setKgResult] = useState('')         // raw graph_context
  const [kgModel, setKgModel] = useState(null)
  const [kgShow, setKgShow] = useState({
    epic: false,
    feature: false,
    userStory: false,
    testCase: false,
    defects: false,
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

  useEffect(() => {
    loadJiraConfig()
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

  useEffect(() => {
    if (jiraConfig) {
      loadAvailableProjects()
    }
  }, [jiraConfig])

  useEffect(() => {
    if (selectedStory) {
      loadStoryDetails(selectedStory)
    } else {
      setStoryDetails(null)
    }
  }, [selectedStory])

  // Restore results only if they belong to this page
  useEffect(() => {
    if (!sessionState.generated_results || sessionState.generated_page !== 'jira_import') {
      setResults(null)
    }
  }, [sessionState.generated_results, sessionState.generated_page])

  const loadJiraConfig = async () => {
    try {
      const config = await apiService.getJiraConfig()
      setJiraConfig(config.active_instance)
    } catch (err) {
      console.error('Failed to load Jira config:', err)
    }
  }

  const loadAvailableProjects = async () => {
    setLoadingProjects(true)
    try {
      const response = await apiService.getJiraProjects()
      setAvailableProjects(response.projects || [])
    } catch (err) {
      console.error('Failed to load projects:', err)
      setError('Failed to load available projects')
    } finally {
      setLoadingProjects(false)
    }
  }

  const loadStoryDetails = async (storyKey) => {
    if (!storyKey) {
      setStoryDetails(null)
      return
    }

    try {
      const details = await apiService.getJiraStoryDetails(storyKey)

      if (details.Description && typeof details.Description === 'object') {
        extractTextFromAtlassianDoc(details.Description) // logs elsewhere
      }

      const safeDetails = {
        Key: details.Key || storyKey,
        Summary: details.Summary || 'No summary available',
        IssueType: details.IssueType || 'Unknown',
        Status: details.Status || 'Unknown',
        Priority: details.Priority || 'None',
        Description: typeof details.Description === 'string'
          ? details.Description
          : (details.Description
            ? (typeof details.Description === 'object'
              ? extractTextFromAtlassianDoc(details.Description)
              : String(details.Description)
            )
            : ''),
        AcceptanceCriteria: details.AcceptanceCriteria || details.acceptance_criteria || [],
        Assignee: details.Assignee || 'Unassigned',
        Reporter: details.Reporter || 'Unknown',
        Created: details.Created || '',
        Updated: details.Updated || ''
      }

      setStoryDetails(safeDetails)
    } catch (err) {
      console.error('Failed to load story details:', err)

      const selectedIssue = fetchedIssues.find(issue => issue.Key === storyKey)
      if (selectedIssue) {
        const fallbackDetails = {
          Key: selectedIssue.Key || storyKey,
          Summary: selectedIssue.Summary || 'No summary available',
          IssueType: selectedIssue.IssueType || 'Unknown',
          Status: selectedIssue.Status || 'Unknown',
          Priority: selectedIssue.Priority || 'None',
          Description: typeof selectedIssue.Description === 'string'
            ? selectedIssue.Description
            : (selectedIssue.Description
              ? (typeof selectedIssue.Description === 'object'
                ? extractTextFromAtlassianDoc(selectedIssue.Description)
                : String(selectedIssue.Description)
              )
              : ''),
          AcceptanceCriteria: selectedIssue.AcceptanceCriteria || selectedIssue.acceptance_criteria || [],
          Assignee: selectedIssue.Assignee || 'Unassigned',
          Reporter: selectedIssue.Reporter || 'Unknown',
          Created: selectedIssue.Created || '',
          Updated: selectedIssue.Updated || ''
        }
        setStoryDetails(fallbackDetails)
        setError(`Using basic story details (detailed info unavailable): ${err.message || 'API error'}`)
      } else {
        setError(`Failed to load story details: ${err.message || 'Unknown error'}`)
        setStoryDetails(null)
      }
    }
  }

  const handleFetchIssues = async () => {
    if (!projectKey.trim()) {
      setError('Please enter a project key')
      return
    }

    if (!jiraConfig) {
      setError('No active Jira instance configured. Please configure Jira in System Settings → Jira Configuration')
      return
    }

    setFetching(true)
    setError('')
    setSuccess('')

    try {
      const params = {
        project_key: projectKey,
        issue_type: issueTypeFilter === 'All Stories' ? undefined : issueTypeFilter,
        status: statusFilter === 'All' ? undefined : statusFilter,
        priority: priorityFilter === 'All' ? undefined : priorityFilter,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
      }

      const response = await apiService.getJiraStories(params)
      setFetchedIssues(response.issues || [])
      setCurrentPage(1)

      if (response.issues && response.issues.length > 0) {
        const successMessage = `Found ${response.issues.length} issues`
        setSuccess(successMessage)
        setToast({ message: successMessage, type: 'success', show: true })
      } else {
        const errorMessage = 'No issues found for the selected project and filters. Try adjusting your filters or check if the project key is correct.'
        setError(errorMessage)
        setToast({ message: errorMessage, type: 'error', show: true })
      }

      setSelectedStory('')
      setStoryDetails(null)
    } catch (err) {
      console.error('Fetch issues error:', err)
      const errorMessage = err.response?.data?.detail || err.message || 'Failed to fetch issues from Jira'
      const fullErrorMessage = `Failed to fetch issues: ${errorMessage}`
      setError(fullErrorMessage)
      setToast({ message: fullErrorMessage, type: 'error', show: true })
      setFetchedIssues([])
    } finally {
      setFetching(false)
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

      setDomains(Array.isArray(domainsData) ? domainsData : [] )
      setDomainSuccess(`Loaded ${domainsData.length} domain${domainsData.length !== 1 ? 's' : ''}`)
    } catch (err) {
      console.error('Failed to load domains:', err)
      setError('Failed to load domains')
    } finally {
      setLoadingDomains(false)
    }
  }

  const handleFileSelect = (file) => {
    if (file) {
      if (file.size > 200 * 1024 * 1024) {
        setError('File size exceeds 200MB limit')
        return
      }
      const allowedTypes = [
        'text/plain',
        'application/json',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'text/csv',
        'image/png',
        'application/pdf'
      ]
      if (!allowedTypes.some(type =>
        file.type.includes(type.split('/')[1]) ||
        file.name.toLowerCase().endsWith('.txt') ||
        file.name.toLowerCase().endsWith('.json') ||
        file.name.toLowerCase().endsWith('.docx') ||
        file.name.toLowerCase().endsWith('.csv') ||
        file.name.toLowerCase().endsWith('.png') ||
        file.name.toLowerCase().endsWith('.pdf')
      )) {
        setError('Invalid file type. Allowed: TXT, JSON, DOCX, CSV, PNG, PDF')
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

  // ===== Build the Jira-based KG query whenever storyDetails change =====
  useEffect(() => {
    if (!storyDetails) {
      setJiraKGQuery('')
      return
    }
    const parts = []
    if (storyDetails.Summary) parts.push(storyDetails.Summary)
    if (storyDetails.Description) parts.push(storyDetails.Description)
    // You could add Acceptance Criteria, etc., if desired:
    // if (Array.isArray(storyDetails.AcceptanceCriteria) && storyDetails.AcceptanceCriteria.length) parts.push(storyDetails.AcceptanceCriteria.join('\n'))
    const q = parts.join('\n\n').trim()
    setJiraKGQuery(q || selectedStory || '')
  }, [storyDetails, selectedStory])

  const handleGenerate = async () => {
    try {
      if (!selectedStory) {
        const errorMessage = 'Please select an issue from the table'
        setError(errorMessage)
        setToast({ message: errorMessage, type: 'error', show: true })
        return
      }

      if (generatedStoryIds.has(selectedStory)) {
        setToast({ message: 'Test cases already generated for this story', type: 'warning', show: true })
        return
      }

      if (loading) {
        return
      }

      setLoading(true)
      setError('')
      setSuccess('')
      setComponentError(null)

      const presetDetails = getPresetConfigDetails()
      const testCasesCount = presetDetails.cases.toString()

      // Collect context parts: manual contextualData, uploaded file text if any, and KG result if fetched
      const contextParts = []
      if (contextualData && contextualData.trim()) contextParts.push(contextualData.trim())

      if (uploadedFile) {
        const fileText = await new Promise((resolve, reject) => {
          const reader = new FileReader()
          reader.onload = (e) => resolve(e.target.result)
          reader.onerror = reject
          reader.readAsText(uploadedFile)
        }).catch(() => '')
        if (fileText && String(fileText).trim()) contextParts.push(String(fileText).trim())
      }

      if (kgResult && kgResult.trim()) contextParts.push(kgResult.trim())
      const contextContent = contextParts.length ? contextParts.join('\n\n') : ''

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
        story_key: selectedStory,
        project_key: projectKey,
        domain: selectedDomain || undefined,
        sub_domain: selectedSubDomain || undefined,
        preset: backendPreset,
        testCasesCount: testCasesCount,
        context: contextContent || undefined,
        test_case_issue_type: testCaseIssueType,
        auto_assign: autoAssign,
        add_labels: addLabels,
        create_in_bulk: createInBulk,
        include_acceptance_criteria: includeAcceptanceCriteria,
        include_issue_comments: includeIssueComments,
        include_attachments: includeAttachments,
      }

      if (presetConfig === 'custom') {
        requestData.test_types = Array.isArray(customTypes) ? customTypes.join(', ') : (presetDetails.types || '')
        requestData.sub_types = Array.isArray(customSubTypes) ? customSubTypes.join(', ') : (presetDetails.subTypes || '')
      }

      const response = await apiService.generateFromJira(requestData)

      if (response) {
        setResults(response)
        updateSessionState({
          generated_results: response,
          has_unsaved_changes: true,
          generation_timestamp: new Date().toISOString(),
          generated_page: 'jira_import',
          jira_story_key: selectedStory,
        })
        const successMessage = 'Test cases generated successfully!'
        setSuccess(successMessage)
        setToast({ message: successMessage, type: 'success', show: true })
        setGeneratedStoryIds(prev => new Set([...prev, selectedStory]))
      } else {
        const errorMessage = 'No response received from server'
        setError(errorMessage)
        setToast({ message: errorMessage, type: 'error', show: true })
      }
    } catch (apiErr) {
      console.error('Generation error:', apiErr)
      const errorMsg = apiErr.response?.data?.detail || apiErr.message || 'Unknown error'
      setError(`Generation failed: ${errorMsg}`)
      setToast({ message: 'Generation failed', type: 'error', show: true })
    } finally {
      setLoading(false)
    }
  }

  const handleCreateInJira = async () => {
    if (!results) {
      setToast({ message: 'No test cases available. Please generate test cases first.', type: 'error', show: true })
      return
    }

    setCreatingInJira(true)
    setError('')
    setSuccess('')

    try {
      let formattedUserStory = JSON.parse(JSON.stringify(results.formatted_user_story || {}))

      if (typeof formattedUserStory === 'string') {
        if (formattedUserStory.startsWith('Error:') || !formattedUserStory.startsWith('{')) {
          formattedUserStory = {}
        } else {
          try {
            formattedUserStory = JSON.parse(formattedUserStory)
          } catch {
            formattedUserStory = {}
          }
        }
      }

      if (!formattedUserStory['Story id']) {
        formattedUserStory['Story id'] = selectedStory
      }

      // Get test cases from results
      let testCasesData = null
      if (results.test_case) {
        testCasesData = JSON.parse(JSON.stringify(results.test_case))
      } else if (results.test_case_json) {
        try {
          testCasesData = JSON.parse(results.test_case_json)
        } catch (e) {
          console.error('Failed to parse test_case_json', e)
        }
      }

      // Merge edits from table
      if (testCasesData) {
        if (testCasesData.user_stories) {
          testCasesData.user_stories.forEach(story => {
            if (story.test_cases) {
              story.test_cases.forEach((tc, idx) => {
                const storyId = story.user_story_id || selectedStory
                const editKey = `table_${storyId}_${idx}`
                const edits = editedTestCases[editKey] || {}

                if (edits.test_case_title !== undefined) tc.test_case_title = edits.test_case_title
                if (edits.test_case_description !== undefined) tc.test_case_description = edits.test_case_description
                if (edits.preconditions !== undefined) tc.preconditions = edits.preconditions
                if (edits.expected_result !== undefined) tc.expected_result = edits.expected_result
                if (Edits.test_priority !== undefined) tc.test_priority = edits.test_priority
                if (edits.test_type !== undefined) tc.test_type = edits.test_type

                if (edits.test_steps !== undefined) {
                  if (typeof edits.test_steps === 'string') {
                    tc.test_steps = { plain_english: edits.test_steps.split('\n').filter(s => s.trim()) }
                  } else {
                    tc.test_steps = edits.test_steps
                  }
                }
                if (edits.test_steps_bdd !== undefined) {
                  if (!tc.test_steps) tc.test_steps = {}
                  tc.test_steps.bdd = edits.test_steps_bdd.split('\n').filter(s => s.trim())
                }
              })
            }
          })
        }
        formattedUserStory.test_case = testCasesData
      }

      if (!formattedUserStory.test_case) {
        throw new Error('No test case data available. Please generate test cases first.')
      }

      const response = await apiService.createJiraTestCases({
        formatted_user_story: formattedUserStory,
        jira_story_key: selectedStory,
        jira_settings: {
          issue_type: testCaseIssueType,
          auto_assign: autoAssign,
          add_labels: addLabels,
          create_in_bulk: createInBulk,
          include_attachments: includeAttachments,
        },
      })

      const successCount = response.success_count || response.created_count || 0
      const failureCount = response.failure_count || 0

      if (failureCount > 0 && response.failed_issues) {
        const errorMessages = response.failed_issues.map(fi => `${fi.title}: ${fi.error}`).join('; ')
        const errorMessage = `${failureCount} test case(s) failed to create. ${successCount} succeeded. Errors: ${errorMessages.substring(0, 200)}`
        setError(errorMessage)
        setToast({ message: 'Some test cases failed to create in Jira', type: 'error', show: true })
      }

      if (successCount > 0) {
        const successMessage = `Test cases created in Jira successfully! ${successCount} test case(s) created.`
        setSuccess(successMessage)
        setToast({ message: successMessage, type: 'success', show: true })
        updateSessionState({ has_unsaved_changes: false })
        setCreatedInJiraStoryIds(prev => new Set([...prev, selectedStory]))
      } else if (failureCount === 0) {
        const errorMessage = 'No test cases were created. Please check the test case data.'
        setError(errorMessage)
        setToast({ message: errorMessage, type: 'error', show: true })
      }
    } catch (err) {
      console.error('Create in Jira error:', err)
      const errorMsg = err.response?.data?.detail || err.message || 'Failed to create test cases in Jira'
      setError(`Failed to create test cases: ${errorMsg}`)
      setToast({ message: 'Failed to create test cases in Jira', type: 'error', show: true })
    } finally {
      setCreatingInJira(false)
    }
  }

  const handleSaveToIndex = async () => {
    if (!results) {
      setToast({ message: 'No test cases available. Please generate test cases first.', type: 'error', show: true })
      return
    }

    setSavingToIndex(true)
    setError('')
    setSuccess('')

    try {
      let allTestCases = []
      let userStoryTitle = results.formatted_user_story?.title || results.formatted_user_story?.Summary || ''
      let userStoryDescription = results.formatted_user_story?.description || ''

      if (results.test_case_json) {
        const parsedData = typeof results.test_case_json === 'string'
          ? JSON.parse(results.test_case_json)
          : results.test_case_json

        if (parsedData.user_stories && Array.isArray(parsedData.user_stories)) {
          parsedData.user_stories.forEach((story) => {
            userStoryTitle = story.title || userStoryTitle
            userStoryDescription = story.description || userStoryDescription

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
        const testCaseData = results.test_case

        if (testCaseData.user_stories && Array.isArray(testCaseData.user_stories)) {
          testCaseData.user_stories.forEach((story) => {
            userStoryTitle = story.title || userStoryTitle
            userStoryDescription = story.description || userStoryDescription

            if (story.test_cases && Array.isArray(story.test_cases)) {
              story.test_cases.forEach((tc) => {
                const mergedTestCase = { ...tc }
                allTestCases.push(mergedTestCase)
              })
            }
          })
        } else if (Array.isArray(testCaseData)) {
          allTestCases = testCaseData
        } else {
          allTestCases = [testCaseData]
        }
      }

      if (allTestCases.length === 0) {
        throw new Error('No test case data available to save')
      }

      const userStoryId = results.unique_id || selectedStory

      const response = await apiService.saveToIndex({
        test_cases: allTestCases,
        unique_id: userStoryId,
        context_content: '',
        metadata: {
          source: 'jira_import',
          story_key: selectedStory,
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
      setSavedToIndexKeys(prev => new Set([...prev, `${selectedStory}_${defaultIndexName}`]))
    } catch (err) {
      console.error('Save to index error:', err)
      const errorMsg = err.response?.data?.detail || err.message || 'Failed to save to index'
      setError(`Failed to save to index: ${errorMsg}`)
      setToast({ message: 'Save to index failed', type: 'error', show: true })
    } finally {
      setSavingToIndex(false)
    }
  }

  const handleDownloadJSON = () => {
    if (!results) {
      setToast({ message: 'No test cases available to download', type: 'error', show: true })
      return
    }
    try {
      const dataStr = JSON.stringify(results, null, 2)
      const dataUri = 'data:application/json;charset=utf-8,' + encodeURIComponent(dataStr)
      const exportFileDefaultName = `test-cases-${selectedStory}-${Date.now()}.json`

      const linkElement = document.createElement('a')
      linkElement.setAttribute('href', dataUri)
      linkElement.setAttribute('download', exportFileDefaultName)
      linkElement.click()

      const successMessage = 'JSON file downloaded successfully!'
      setToast({ message: successMessage, type: 'success', show: true })
    } catch (err) {
      console.error('Error downloading JSON:', err)
      const errorMessage = 'Failed to download JSON file'
      setError(errorMessage)
      setToast({ message: errorMessage, type: 'error', show: true })
    }
  }

  const handleDownloadExcel = async () => {
    if (!results) {
      setToast({ message: 'No test cases available to download', type: 'error', show: true })
      return
    }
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
              `"${(tc.expected_result || tc['Expected Result'] || tc.expectedResult || tc.expected_output || tc.expected || '').trim().replace(/"/g, '""')}"`,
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
      link.download = `test-cases-${selectedStory}-${Date.now()}.csv`
      link.click()
      URL.revokeObjectURL(url)

      const successMessage = 'Excel file downloaded successfully!'
      setToast({ message: successMessage, type: 'success', show: true })
    } catch (err) {
      console.error('Error downloading Excel:', err)
      const errorMessage = 'Failed to download Excel file'
      setError(errorMessage)
      setToast({ message: errorMessage, type: 'error', show: true })
    }
  }

  const handleDownloadWord = async () => {
    if (!results) {
      setToast({ message: 'No test cases available to download', type: 'error', show: true })
      return
    }
    try {
      const testCaseData = results.test_case_json || results.test_case || results
      const testCaseJson = typeof testCaseData === 'string' ? JSON.parse(testCaseData) : testCaseData

      const blob = await apiService.downloadDocx(testCaseJson)
      const url = window.URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `test-cases-${selectedStory}-${Date.now()}.docx`
      document.body.appendChild(link)
      link.click()
      document.body.removeChild(link)
      window.URL.revokeObjectURL(url)

      const successMessage = 'Word file downloaded successfully!'
      setToast({ message: successMessage, type: 'success', show: true })
    } catch (err) {
      console.error('Error downloading Word:', err)
      const errorMessage = 'Failed to download Word file'
      setError(errorMessage)
      setToast({ message: errorMessage, type: 'error', show: true })
    }
  }

  // ===== KG: Fetch Additional Context (from Jira) =====
  const fetchKGDataFromJira = async () => {
    const query = (jiraKGQuery || '').trim()
    if (!query) {
      setToast({
        message: 'No Jira-derived query available for KG. Select an issue or ensure Summary/Description are present.',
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

  // ===== KG: Derived data =====
  const kgCounts = kgModel ? collectCountsFromModel(kgModel) : { features: 0, userStories: 0, testCases: 0, defects: 0 }
  const kgHasData = kgModel && (kgCounts.features > 0 || kgCounts.userStories > 0 || kgCounts.testCases > 0 || kgCounts.defects > 0)
  const anyToggleOn = Object.values(kgShow).some(Boolean)
  const hasEpic = Boolean(kgModel?.epic?.title) && kgHasData
  const kgTcRows = kgModel ? flattenTestCasesFromModel(kgModel) : []
  const kgDefectRows = kgModel ? collectDefectsWithLinksFromModel(kgModel) : []

  if (componentError) {
    return (
      <div className="max-w-7xl mx-auto">
        <h2 className="text-3xl font-bold text-gray-800 mb-2">Import from Jira</h2>
        <div className="bg-red-50 border-l-4 border-red-400 p-4 mb-6">
          <div className="flex">
            <AlertCircle className="h-5 w-5 text-red-400 flex-shrink-0" />
            <div className="ml-3">
              <p className="text-sm text-red-700 font-medium">Component Error</p>
              <p className="text-sm text-red-600 mt-1">{componentError}</p>
              <button
                onClick={() => {
                  setComponentError(null)
                  setError('')
                  setStoryDetails(null)
                  setSelectedStory('')
                }}
                className="mt-2 px-3 py-1 bg-red-100 hover:bg-red-200 text-red-700 rounded text-sm"
              >
                Clear Error & Reload
              </button>
            </div>
          </div>
        </div>
      </div>
    )
  }

  try {
    return (
      <div className="max-w-7xl mx-auto">
        <h2 className="text-3xl font-bold text-gray-800 mb-2">Import from Jira</h2>
        <p className="text-gray-600 mb-6">Connect to Jira and import user stories:</p>

        {jiraConfig ? (
          <div className="bg-green-50 border-l-4 border-green-400 p-4 mb-6">
            <div className="flex">
              <CheckCircle className="h-5 w-5 text-green-400 flex-shrink-0" />
              <div className="ml-3">
                <p className="text-sm text-green-700 font-medium">
                  Using Jira Instance: {jiraConfig.name || 'Unnamed'}
                </p>
                <p className="text-xs text-green-600 mt-1">
                  URL: {jiraConfig.config?.JiraUrl || 'Not configured'}
                </p>
              </div>
            </div>
          </div>
        ) : (
          <div className="bg-yellow-50 border-l-4 border-yellow-400 p-4 mb-6">
            <div className="flex">
              <AlertCircle className="h-5 w-5 text-yellow-400 flex-shrink-0" />
              <div className="ml-3">
                <p className="text-sm text-yellow-700">
                  No active Jira instance configured. Please configure Jira in System Settings → Jira Configuration
                </p>
              </div>
            </div>
          </div>
        )}

        <div className="bg-white rounded-lg shadow-md p-6 mb-6">
          <h3 className="text-lg font-semibold text-gray-800 mb-4">
            Project & Issue Selection
          </h3>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-2">
                Project Key <span className="text-blue-500">*</span>
              </label>
              <div className="space-y-2">
                <div className="flex gap-2">
                  <select
                    className="flex-1 px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white"
                    value={projectKey}
                    onChange={(e) => setProjectKey(e.target.value)}
                    disabled={loadingProjects}
                  >
                    <option value="">-- Select Project --</option>
                    {availableProjects.map((project) => (
                      <option key={project.key} value={project.key}>
                        {project.key} - {project.name}
                      </option>
                    ))}
                  </select>
                  <button
                    onClick={loadAvailableProjects}
                    disabled={loadingProjects || !jiraConfig}
                    className="px-3 py-3 bg-gray-200 hover:bg-gray-300 text-gray-800 rounded-lg disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                    title="Refresh Projects"
                  >
                    <RefreshCw className={`h-4 w-4 ${loadingProjects ? 'animate-spin' : ''}`} />
                  </button>
                </div>

                <div className="flex items-center gap-2">
                  <span className="text-sm text-gray-600">Or enter manually:</span>
                  <input
                    type="text"
                    className="flex-1 px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white placeholder-gray-400 text-sm"
                    placeholder="e.g., PROJ, TEST, DEV"
                    value={projectKey}
                    onChange={(e) => setProjectKey(e.target.value.toUpperCase())}
                  />
                </div>
              </div>
              <p className="text-xs text-gray-500 mt-1">
                {loadingProjects ? (
                  <span className="flex items-center">
                    <Loader className="animate-spin h-3 w-3 mr-1" />
                    Loading projects...
                  </span>
                ) : (
                  'Select from dropdown or enter manually'
                )}
              </p>
            </div>

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-2">
                Issue Type
              </label>
              <select
                className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white"
                value={issueTypeFilter}
                onChange={(e) => setIssueTypeFilter(e.target.value)}
              >
                <option>All Stories</option>
                <option>User Stories</option>
                <option>Features</option>
                <option>Epics</option>
                <option>Tasks</option>
                <option>Bugs</option>
              </select>
            </div>
          </div>

          <button
            onClick={() => setShowAdvanced(!showAdvanced)}
            className="text-primary hover:text-primary-dark text-sm font-medium mb-4"
          >
            {showAdvanced ? '▼' : '▶'} Advanced Filters
          </button>

          {showAdvanced && (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-4 p-4 bg-gray-50 rounded-lg">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Status
                </label>
                <select
                  className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white"
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                >
                  <option>All</option>
                  <option>To Do</option>
                  <option>In Progress</option>
                  <option>Done</option>
                  <option>Blocked</option>
                </select>
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Priority
                </label>
                <select
                  className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white"
                  value={priorityFilter}
                  onChange={(e) => setPriorityFilter(e.target.value)}
                >
                  <option>All</option>
                  <option>Highest</option>
                  <option>High</option>
                  <option>Medium</option>
                  <option>Low</option>
                  <option>Lowest</option>
                </select>
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  <Calendar className="w-4 h-4 inline mr-1" />
                  Date Range
                </label>
                <div className="grid grid-cols-2 gap-2">
                  <input
                    type="date"
                    className="px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary text-sm text-gray-900 bg-white"
                    value={dateFrom}
                    onChange={(e) => setDateFrom(e.target.value)}
                    placeholder="From"
                  />
                  <input
                    type="date"
                    className="px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary text-sm text-gray-900 bg-white"
                    value={dateTo}
                    onChange={(e) => setDateTo(e.target.value)}
                    placeholder="To"
                  />
                </div>
              </div>
            </div>
          )}

          <button
            onClick={handleFetchIssues}
            disabled={fetching || !jiraConfig || !projectKey}
            className="w-full bg-blue-200 hover:bg-blue-300 text-blue-800 px-6 py-3 rounded-lg font-medium disabled:opacity-50 disabled:cursor-not-allowed transition-all flex items-center justify-center mb-6"
          >
            {fetching ? (
              <>
                <Loader className="animate-spin h-5 w-5 mr-2" />
                Fetching Issues...
              </>
            ) : (
              <>
                <Search className="h-5 w-5 mr-2" />
                Fetch Issues
              </>
            )}
          </button>

          {fetchedIssues.length > 0 && (
            <div className="mb-6">
              <div className="flex items-center justify-between mb-4">
                <h3 className="text-xl font-bold text-gray-800 flex items-center gap-2">
                  <FileText className="h-5 w-5" />
                  Available Issues
                </h3>
                <div className="flex items-center gap-2">
                  <label className="text-sm text-gray-700">Items per page:</label>
                  <select
                    value={itemsPerPage}
                    onChange={(e) => {
                      setItemsPerPage(Number(e.target.value))
                      setCurrentPage(1)
                    }}
                    className="px-3 py-1 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary text-sm"
                  >
                    <option value={10}>10</option>
                    <option value={20}>20</option>
                    <option value={50}>50</option>
                    <option value={100}>100</option>
                  </select>
                </div>
              </div>

              <div className="mb-4 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => setCurrentPage(prev => Math.max(1, prev - 1))}
                    disabled={currentPage === 1}
                    className="px-3 py-1 border border-gray-300 rounded-lg hover:bg-gray-50 disabled:opacity-50 disabled:cursor-not-allowed text-sm flex items-center gap-1"
                  >
                    <ChevronLeft className="h-4 w-4" />
                    Previous
                  </button>
                  <span className="text-sm text-gray-700">
                    Page {currentPage} of {Math.ceil(fetchedIssues.length / itemsPerPage)}
                  </span>
                  <button
                    onClick={() => setCurrentPage(prev => Math.min(Math.ceil(fetchedIssues.length / itemsPerPage), prev + 1))}
                    disabled={currentPage >= Math.ceil(fetchedIssues.length / itemsPerPage)}
                    className="px-3 py-1 border border-gray-300 rounded-lg hover:bg-gray-50 disabled:opacity-50 disabled:cursor-not-allowed text-sm flex items-center gap-1"
                  >
                    Next
                    <ChevronRight className="h-4 w-4" />
                  </button>
                </div>
                <div className="text-sm text-gray-600">
                  Showing {((currentPage - 1) * itemsPerPage) + 1} - {Math.min(currentPage * itemsPerPage, fetchedIssues.length)} of {fetchedIssues.length} issues
                </div>
              </div>

              <div className="bg-white border border-gray-200 rounded-lg overflow-hidden">
                <table className="w-full">
                  <thead className="bg-gray-50">
                    <tr>
                      <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Key</th>
                      <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Summary</th>
                      <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Status</th>
                      <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Priority</th>
                      <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Assignee</th>
                      <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Created</th>
                    </tr>
                  </thead>
                  <tbody className="bg-white divide-y divide-gray-200">
                    {fetchedIssues
                      .slice((currentPage - 1) * itemsPerPage, currentPage * itemsPerPage)
                      .map((issue) => (
                        <tr
                          key={issue.Key}
                          onClick={() => setSelectedStory(issue.Key)}
                          className={`cursor-pointer hover:bg-gray-50 ${selectedStory === issue.Key ? 'bg-blue-50' : ''}`}
                        >
                          <td className="px-4 py-3 whitespace-nowrap text-sm font-medium text-gray-900">
                            {issue.Key}
                          </td>
                          <td className="px-4 py-3 text-sm text-gray-700">
                            {issue.Summary || 'No summary'}
                          </td>
                          <td className="px-4 py-3 whitespace-nowrap text-sm text-gray-600">
                            {issue.Status || 'N/A'}
                          </td>
                          <td className="px-4 py-3 whitespace-nowrap text-sm text-gray-600">
                            {issue.Priority || 'N/A'}
                          </td>
                          <td className="px-4 py-3 whitespace-nowrap text-sm text-gray-600">
                            {issue.Assignee || 'Unassigned'}
                          </td>
                          <td className="px-4 py-3 whitespace-nowrap text-sm text-gray-600">
                            {issue.Created ? new Date(issue.Created).toLocaleString() : 'N/A'}
                          </td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {selectedStory && (
            <div className="mb-4">
              <div className="bg-gray-100 border border-gray-300 rounded-lg p-3 flex items-center justify-between">
                <div className="flex items-center gap-2 flex-1">
                  <Info className="h-4 w-4 text-gray-600" />
                  <span className="text-sm font-medium text-gray-700">
                    {selectedStory} - {fetchedIssues.find(issue => issue.Key === selectedStory)?.Summary || 'No summary'}
                  </span>
                </div>
              </div>
            </div>
          )}

          {storyDetails && (
            <div className="bg-white border border-gray-200 rounded-lg p-6 mb-4">
              <h4 className="text-lg font-bold text-gray-800 mb-6 flex items-center gap-2">
                Issue Details
                <Pencil className="h-4 w-4 text-gray-500" />
              </h4>

              <div className="grid grid-cols-2 gap-6 mb-6">
                <div className="space-y-4">
                  <div>
                    <span className="text-sm font-medium text-gray-700">Issue Key:</span>
                    <div className="text-sm text-gray-900 mt-1">{storyDetails.Key || 'N/A'}</div>
                  </div>
                  <div>
                    <span className="text-sm font-medium text-gray-700">Summary:</span>
                    <div className="text-sm text-gray-900 mt-1">{storyDetails.Summary || 'N/A'}</div>
                  </div>
                  <div>
                    <span className="text-sm font-medium text-gray-700">Status:</span>
                    <div className="text-sm text-gray-900 mt-1">{storyDetails.Status || 'N/A'}</div>
                  </div>
                  <div>
                    <span className="text-sm font-medium text-gray-700">Priority:</span>
                    <div className="text-sm text-gray-900 mt-1">{storyDetails.Priority || 'N/A'}</div>
                  </div>
                  <div>
                    <span className="text-sm font-medium text-gray-700">Assignee:</span>
                    <div className="text-sm text-gray-900 mt-1">{storyDetails.Assignee || 'Unassigned'}</div>
                  </div>
                </div>

                <div className="space-y-4">
                  <div>
                    <span className="text-sm font-medium text-gray-700">Type:</span>
                    <div className="text-sm text-gray-900 mt-1">{storyDetails.IssueType || 'N/A'}</div>
                  </div>
                  <div>
                    <span className="text-sm font-medium text-gray-700">Created:</span>
                    <div className="text-sm text-gray-900 mt-1">{storyDetails.Created || 'N/A'}</div>
                  </div>
                  <div>
                    <span className="text-sm font-medium text-gray-700">Updated:</span>
                    <div className="text-sm text-gray-900 mt-1">{storyDetails.Updated || 'N/A'}</div>
                  </div>
                  <div>
                    <span className="text-sm font-medium text-gray-700">Reporter:</span>
                    <div className="text-sm text-gray-900 mt-1">{storyDetails.Reporter || 'N/A'}</div>
                  </div>
                </div>
              </div>

              {storyDetails.Description && (
                <div className="mb-6">
                  <h5 className="text-sm font-semibold text-gray-700 mb-2">Description:</h5>
                  <div className="text-sm text-gray-900 whitespace-pre-wrap bg-gray-50 rounded-lg p-4">
                    {storyDetails.Description}
                  </div>
                </div>
              )}

              {storyDetails.AcceptanceCriteria && Array.isArray(storyDetails.AcceptanceCriteria) && storyDetails.AcceptanceCriteria.length > 0 && (
                <div>
                  <h5 className="text-sm font-semibold text-gray-700 mb-2">Acceptance Criteria:</h5>
                  <ul className="list-disc list-inside space-y-2 text-sm text-gray-900">
                    {storyDetails.AcceptanceCriteria.map((criteria, index) => (
                      <li key={index} className="bg-gray-50 rounded-lg p-3">
                        {typeof criteria === 'string' ? criteria : JSON.stringify(criteria)}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          {error && (
            <div className="mb-4 bg-blue-50 border-l-4 border-blue-400 p-4">
              <div className="flex">
                <AlertCircle className="h-5 w-5 text-blue-400 flex-shrink-0" />
                <p className="ml-3 text-sm text-blue-700">{error}</p>
              </div>
            </div>
          )}

          {success && !results && (
            <div className="mb-4 bg-green-50 border-l-4 border-green-400 p-4">
              <div className="flex">
                <CheckCircle className="h-5 w-5 text-green-400 flex-shrink-0" />
                <p className="ml-3 text-sm text-green-700">{success}</p>
              </div>
            </div>
          )}
        </div>

        {selectedStory && (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 mb-6">
            {/* LEFT: Settings + Context + KG */}
            <div className="lg:col-span-2 space-y-6">
              {/* Settings Card */}
              <div className="bg-white rounded-lg shadow-md p-6">
                <h3 className="text-xl font-bold text-gray-800 mb-4 flex items-center gap-2">
                  <Settings className="h-5 w-5 text-blue-600" />
                  Test Case Generation Settings
                </h3>

                <div className="space-y-6">
                  {/* Domain Configuration */}
                  <div>
                    <div className="flex items-center justify-between mb-2">
                      <h4 className="text-lg font-semibold text-gray-800 flex items-center gap-2">
                        <Folder className="h-5 w-5 text-gray-600" />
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

                  {/* Quick Config */}
                  <div>
                    <h4 className="text-lg font-semibold text-gray-800 mb-3 flex items-center gap-2">
                      <Zap className="h-5 w-5 text-pink-600" />
                      Quick Configuration
                    </h4>
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      Choose a preset configuration:
                    </label>
                    <div className="relative">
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
                      <Info className="absolute right-10 top-1/2 transform -translate-y-1/2 h-4 w-4 text-gray-400 pointer-events-none" />
                    </div>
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
                                    className={`px-4 py-2 cursor-pointer hover:bg-gray-100 ${customTypes.includes(type) ? 'bg-red-50' : ''}`}
                                    onClick={() => { handleTypeToggle(type) }}
                                  >
                                    <div className="flex items-center gap-2">
                                      <input
                                        type="checkbox"
                                        checked={customTypes.includes(type)}
                                        onChange={() => {}}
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
                                    className={`px-4 py-2 cursor-pointer hover:bg-gray-100 ${customSubTypes.includes(subType) ? 'bg-red-50' : ''}`}
                                    onClick={() => { handleSubTypeToggle(subType) }}
                                  >
                                    <div className="flex items-center gap-2">
                                      <input
                                        type="checkbox"
                                        checked={customSubTypes.includes(subType)}
                                        onChange={() => {}}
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

                  {/* Add Contextual Data */}
                  <div>
                    <h4 className="text-lg font-semibold text-gray-800 mb-3 flex items-center gap-2">
                      <Star className="h-5 w-5 text-blue-600" />
                      Add Contextual Data (Optional)
                    </h4>
                    <p className="text-sm text-gray-700 mb-3">
                      Add additional context manually (you can also provide a URL):
                    </p>
                    <textarea
                      value={contextualData}
                      onChange={(e) => setContextualData(e.target.value)}
                      className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white placeholder-gray-400 resize-y"
                      rows="4"
                      placeholder="Enter any additional context, background information, or paste a URL..."
                    />
                    <div className="mt-4">
                      <p className="text-sm text-gray-600 mb-2">
                        Upload a contextual file (TXT, JSON, DOCX, CSV, PNG, PDF).
                      </p>
                      <div
                        onDragOver={handleDragOver}
                        onDragLeave={handleDragLeave}
                        onDrop={handleDrop}
                        className={`border-2 border-dashed rounded-lg p-8 text-center ${isDragging ? 'border-blue-500 bg-blue-50' : 'border-gray-300 bg-gray-50'}`}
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
                </div>
              </div>

              {/* ===== Knowledge Graph (from Jira story) ===== */}
              <div className="bg-white rounded-lg shadow-md p-6">
                <div className="flex items-center justify-between mb-3">
                  <div className="flex items-center">
                  </div>
                </div>

                <button
                  onClick={fetchKGDataFromJira}
                  disabled={kgLoading || !jiraKGQuery}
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

                <div className="mt-4">
                  {kgFetched && !kgHasData && (
                    <div className="text-sm text-gray-700 bg-gray-50 border border-gray-200 rounded-md px-4 py-3">
                      No Additional context present for this Jira story.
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
            </div>

            {/* RIGHT: Jira Settings panel */}
            <div className="lg:col-span-1">
              <div className="bg-white rounded-lg shadow-md p-6 sticky top-6">
                <h3 className="text-lg font-semibold text-gray-800 mb-4">Jira Settings</h3>
                <div className="space-y-4">
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      Test Case Issue Type
                    </label>
                    <select
                      value={testCaseIssueType}
                      onChange={(e) => setTestCaseIssueType(e.target.value)}
                      className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white"
                    >
                      <option value="Testcase">Testcase</option>
                      <option value="Test Case">Test Case</option>
                      <option value="Bug">Bug</option>
                    </select>
                  </div>

                  <div className="space-y-3">
                    <label className="flex items-center cursor-pointer">
                      <input
                        type="checkbox"
                        checked={autoAssign}
                        onChange={(e) => setAutoAssign(e.target.checked)}
                        className="w-4 h-4 text-blue-600 rounded focus:ring-blue-500"
                      />
                      <span className="ml-2 text-sm text-gray-700">Auto-assign to current user</span>
                    </label>
                    <label className="flex items-center cursor-pointer">
                      <input
                        type="checkbox"
                        checked={addLabels}
                        onChange={(e) => setAddLabels(e.target.checked)}
                        className="w-4 h-4 text-blue-600 rounded focus:ring-blue-500"
                      />
                      <span className="ml-2 text-sm text-gray-700">Add labels</span>
                    </label>
                    <label className="flex items-center cursor-pointer">
                      <input
                        type="checkbox"
                        checked={createInBulk}
                        onChange={(e) => setCreateInBulk(e.target.checked)}
                        className="w-4 h-4 text-blue-600 rounded focus:ring-blue-500"
                      />
                      <span className="ml-2 text-sm text-gray-700">Create in bulk</span>
                    </label>
                  </div>

                  <div className="border-t border-gray-200 pt-4 mt-4">
                    <h4 className="text-sm font-semibold text-gray-800 mb-3 flex items-center gap-2">
                      <Settings className="h-4 w-4 text-gray-600" />
                      Context Settings
                    </h4>
                    <div className="space-y-3">
                      <label className="flex items-center cursor-pointer">
                        <input
                          type="checkbox"
                          checked={includeAcceptanceCriteria}
                          onChange={(e) => setIncludeAcceptanceCriteria(e.target.checked)}
                          className="w-4 h-4 text-blue-600 rounded focus:ring-blue-500"
                        />
                        <span className="ml-2 text-sm text-gray-700">Include Acceptance Criteria</span>
                      </label>
                      <label className="flex items-center cursor-pointer">
                        <input
                          type="checkbox"
                          checked={includeIssueComments}
                          onChange={(e) => setIncludeIssueComments(e.target.checked)}
                          className="w-4 h-4 text-blue-600 rounded focus:ring-blue-500"
                        />
                        <span className="ml-2 text-sm text-gray-700">Include Issue Comments</span>
                      </label>
                      <label className="flex items-center cursor-pointer">
                        <input
                          type="checkbox"
                          checked={includeAttachments}
                          onChange={(e) => setIncludeAttachments(e.target.checked)}
                          className="w-4 h-4 text-blue-600 rounded focus:ring-blue-500"
                        />
                        <span className="ml-2 text-sm text-gray-700">Include Attachments</span>
                      </label>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}

        {selectedStory && (
          <div className="mb-6">
            <button
              onClick={handleGenerate}
              disabled={loading || !selectedStory || !jiraConfig || generatedStoryIds.has(selectedStory) || results}
              className="w-full bg-gradient-to-r from-blue-200 to-blue-300 hover:from-blue-300 hover:to-blue-400 text-blue-800 px-6 py-3 rounded-lg font-medium disabled:opacity-50 disabled:cursor-not-allowed transition-all flex items-center justify-center gap-2"
            >
              {loading ? (
                <>
                  <Loader className="animate-spin h-5 w-5" />
                  Generating Test Cases...
                </>
              ) : (generatedStoryIds.has(selectedStory) || results) ? (
                <>
                  <CheckCircle className="h-5 w-5" />
                  Test Cases Already Generated
                </>
              ) : (
                <>
                  <Settings className="h-5 w-5" />
                  Generate Test Cases
                </>
              )}
            </button>
          </div>
        )}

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
                onClick={handleCreateInJira}
                disabled={creatingInJira || savingToIndex || createdInJiraStoryIds.has(selectedStory)}
                className="flex-1 min-w-[200px] bg-blue-200 hover:bg-blue-300 text-blue-800 px-4 py-3 rounded-lg font-medium transition-colors flex items-center justify-center disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {creatingInJira ? (
                  <>
                    <Loader className="animate-spin h-5 w-5 mr-2" />
                    Creating...
                  </>
                ) : createdInJiraStoryIds.has(selectedStory) ? (
                  <>
                    <CheckCircle className="h-5 w-5 mr-2" />
                    Already Created in Jira
                  </>
                ) : (
                  'Create in Jira'
                )}
              </button>
              <button
                onClick={handleSaveToIndex}
                disabled={creatingInJira || savingToIndex || savedToIndexKeys.has(`${selectedStory}_${defaultIndexName}`)}
                className="flex-1 min-w-[200px] bg-green-200 hover:bg-green-300 text-green-800 px-4 py-3 rounded-lg font-medium transition-colors flex items-center justify-center disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {savingToIndex ? (
                  <>
                    <Loader className="animate-spin h-5 w-5 mr-2" />
                    Saving...
                  </>
                ) : savedToIndexKeys.has(`${selectedStory}_${defaultIndexName}`) ? (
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
                disabled={creatingInJira || savingToIndex}
                className="flex-1 min-w-[200px] bg-purple-200 hover:bg-purple-300 text-purple-800 px-4 py-3 rounded-lg font-medium transition-colors flex items-center justify-center disabled:opacity-50 disabled:cursor-not-allowed"
              >
                <Download className="h-5 w-5 mr-2" />
                Download JSON
              </button>
              <button
                onClick={handleDownloadExcel}
                disabled={creatingInJira || savingToIndex}
                className="flex-1 min-w-[200px] bg-green-200 hover:bg-green-300 text-green-800 px-4 py-3 rounded-lg font-medium transition-colors flex items-center justify-center disabled:opacity-50 disabled:cursor-not-allowed"
              >
                <Download className="h-5 w-5 mr-2" />
                Download Excel
              </button>
              <button
                onClick={handleDownloadWord}
                disabled={creatingInJira || savingToIndex}
                className="flex-1 min-w-[200px] bg-blue-200 hover:bg-blue-300 text-blue-800 px-4 py-3 rounded-lg font-medium transition-colors flex items-center justify-center disabled:opacity-50 disabled:cursor-not-allowed"
              >
                <Download className="h-5 w-5 mr-2" />
                Download Word
              </button>
              <button
                onClick={() => {
                  setResults(null)
                  setError('')
                  setSuccess('')
                  setEditedTestCases({})
                  if (selectedStory) {
                    setGeneratedStoryIds(prev => {
                      const newSet = new Set(prev)
                      newSet.delete(selectedStory)
                      return newSet
                    })
                    setSavedToIndexKeys(prev => {
                      const newSet = new Set(prev)
                      newSet.delete(`${selectedStory}_${defaultIndexName}`)
                      return newSet
                    })
                  }
                  updateSessionState({
                    generated_results: null,
                    has_unsaved_changes: false,
                    generated_page: null,
                    jira_story_key: null,
                  })
                }}
                disabled={creatingInJira || savingToIndex}
                className="flex-1 min-w-[200px] bg-gray-200 hover:bg-gray-300 text-gray-800 px-4 py-3 rounded-lg font-medium transition-colors flex items-center justify-center disabled:opacity-50 disabled:cursor-not-allowed"
              >
                <span className="mr-2">🗑️</span>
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
  } catch (err) {
    console.error('Component error:', err)
    setComponentError(err.message || 'An unexpected error occurred')
    return (
      <div className="max-w-7xl mx-auto">
        <h2 className="text-3xl font-bold text-gray-800 mb-2">Import from Jira - Error</h2>
        <div className="bg-red-50 border-l-4 border-red-400 p-4 mb-6">
          <div className="flex">
            <AlertCircle className="h-5 w-5 text-red-400 flex-shrink-0" />
            <div className="ml-3">
              <p className="text-sm text-red-700 font-medium">Component Error</p>
              <p className="text-sm text-red-600 mt-1">{err.message || 'An unexpected error occurred'}</p>
              <button
                onClick={() => {
                  setComponentError(null)
                  setError('')
                  setStoryDetails(null)
                  setSelectedStory('')
                  setResults(null)
                }}
                className="mt-2 px-3 py-1 bg-red-100 hover:bg-red-200 text-red-700 rounded text-sm"
              >
                Clear Error & Reload
              </button>
            </div>
          </div>
        </div>
      </div>
    )
  }
}

export default ImportFromJira