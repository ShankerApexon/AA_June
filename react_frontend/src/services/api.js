import axios from 'axios'
import { API_BASE_URL } from '../config'
import logger, { generateCorrelationId } from '../utils/logger'

const TOKEN_KEY = 'assurealpha_token'

const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 600000,
  headers: {
    'Content-Type': 'application/json',
  },
  withCredentials: true,
})

api.interceptors.request.use((config) => {
  if (config.data instanceof FormData) {
    delete config.headers['Content-Type']
  }
  const token = localStorage.getItem(TOKEN_KEY)
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  const cid = generateCorrelationId()
  config.headers['X-Correlation-ID'] = cid
  config.headers['X-Session-ID'] = logger.getSessionCorrelationId()
  logger.setCorrelationId(cid)
  config.metadata = { ...(config.metadata || {}), correlationId: cid }
  return config
})

api.interceptors.response.use(
  (response) => {
    logger.clearCorrelationId()
    return response
  },
  (error) => {
    logger.clearCorrelationId()
    if (error.response && error.response.status === 401) {
      localStorage.removeItem(TOKEN_KEY)
      window.dispatchEvent(new CustomEvent('auth:unauthorized'))
    }
    return Promise.reject(error)
  }
)

export const apiService = {
  // Authentication
  login: async (username, password) => {
    const response = await api.post('/api/login', { username, password })
    return response.data
  },

  ssoLogin: async (username, password) => {
    const response = await api.post('/api/sso-login', { username, password })
    return response.data
  },

  logout: async () => {
    const response = await api.post('/api/logout')
    return response.data
  },

  checkAuth: async () => {
    try {
      const response = await api.get('/api/check-auth', { timeout: 15000 })
      return response.data
    } catch (error) {
      return { authenticated: false }
    }
  },

  getInsightsDashboard: async (days = 30) => {
    const response = await api.get('/api/insights/dashboard', { params: { days } })
    return response.data
  },

  workflowInit: async (formData) => {
    const response = await api.post('/api/workflow/init', formData)
    return response.data
  },

  workflowStart: async (formData) => {
    const response = await api.post('/api/workflow/start', formData, { timeout: 600000 })
    return response.data
  },

  workflowDownload: async (sessionId, email) => {
    const response = await api.get(`/api/workflow/download/${sessionId}`, {
      params: { email },
      responseType: 'blob',
      validateStatus: () => true,
    })
    return {
      status: response.status,
      ok: response.status >= 200 && response.status < 300,
      data: response.data,
      headers: { get: (name) => response.headers[name?.toLowerCase()] || response.headers[name] },
    }
  },

  workflowStatus: async (sessionId, email) => {
    const response = await api.get(`/api/workflow/status/${sessionId}`, { params: { email } })
    return response.data
  },

  chatbotAsk: async (query) => {
    const response = await api.post('/api/chatbot/ask', { query })
    return response.data
  },

  // Test Case Generation
  generateFromPaste: async (data) => {
    const response = await api.post('/api/generate-from-paste', data)
    return response.data
  },

  generateFromPasteMultipart: async (formData) => {
    const response = await api.post('/api/generate-from-paste-multipart', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 600000,
    })
    return response.data
  },

  generateFromUpload: async (formData) => {
    const response = await api.post('/api/generate-from-upload', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
      timeout: 600000,
    })
    return response.data
  },

  downloadDocx: async (testCaseJson) => {
    const response = await api.post('/api/download-docx', { test_case_json: testCaseJson }, {
      responseType: 'blob',
    })
    return response.data
  },


  // Jira Integration
  getJiraStories: async (params) => {
    const response = await api.get('/enhanced-jira/stories', { params })
    return response.data
  },

  getJiraStoryDetails: async (storyKey) => {
    const response = await api.get('/enhanced-jira/story_details', {
      params: { story_key: storyKey }
    })
    return response.data
  },

  generateFromJira: async (data) => {
    const response = await api.post('/api/generate-from-jira', data)
    return response.data
  },

  createJiraTestCases: async (data) => {
    const response = await api.post('/enhanced-jira/update_test_cases', data)
    return response.data
  },

  getJiraConfig: async () => {
    const response = await api.get('/jira-config/active')
    return response.data
  },

  getIssueTypes: async (projectKey) => {
    const response = await api.get('/enhanced-jira/issue_types', {
      params: { project_key: projectKey }
    })
    return response.data
  },

  // Test Amplifier
  amplifyTests: async (data) => {
    const response = await api.post('/api/amplify-tests', data)
    return response.data
  },

  getCoverageAnalysis: async (userStoryId) => {
    const response = await api.get('/api/coverage-analysis', {
      params: { user_story_id: userStoryId }
    })
    return response.data
  },

  getDuplicationAnalysis: async (params = {}) => {
    // Use poc similarity analysis - simple cosine similarity approach
    // Note: similarity_threshold should be in 0-1 scale (not percentage)
    const requestData = {
      index_name: params.index_name || 'test_jira',
      similarity_threshold: params.similarity_threshold !== undefined ? params.similarity_threshold : 0.1,
      max_results: params.max_results || 50,
      debug_mode: params.debug_mode || false
    }
    const response = await api.post('/api/duplication-analysis', requestData)
    return response.data
  },

  // POC Similarity Analysis (direct endpoint)
  runPocSimilarityAnalysis: async (params = {}) => {
    const requestData = {
      index_name: params.index_name || 'test_jira',
      similarity_threshold: params.similarity_threshold !== undefined ? params.similarity_threshold : 0.1,
      max_results: params.max_results || 50,
      debug_mode: params.debug_mode || false
    }
    const response = await api.post('/poc-similarity-analysis', requestData)
    return response.data
  },

  compareUserStories: async (params = {}) => {
    const requestData = {
      user_story_ids: params.user_story_ids || [],
      index_name: params.index_name || 'test_jira',
      debug_mode: params.debug_mode || false
    }
    const response = await api.post('/api/compare-user-stories', requestData)
    return response.data
  },

  getUserStoriesList: async (indexName = 'test_jira') => {
    try {
      const response = await api.get('/api/user-stories-list', {
        params: { index_name: indexName }
      })
      return response.data
    } catch (error) {
      logger.error('Error fetching user stories list', { error: String(error) }, { component: 'api.js', action: 'getUserStoriesList' })
      return { success: false, user_stories: [], total: 0 }
    }
  },

  // Get stories from vector index
  getStoriesFromIndex: async (indexName = 'test_jira') => {
    try {
      const response = await api.get('/api/stories-from-index', {
        params: { index_name: indexName }
      })
      return response.data
    } catch (error) {
      logger.error('Error fetching stories from index', { error: String(error) }, { component: 'api.js', action: 'getStoriesFromIndex' })
      return { success: false, stories: [], total: 0 }
    }
  },

  // Vector Storage
  saveToIndex: async (data) => {
    const response = await api.post('/save-to-index', data)
    return response.data
  },

  searchVectors: async (data) => {
    const response = await api.post('/search-vectors', data)
    return response.data
  },

  // System Settings
  getSystemSettings: async () => {
    const response = await api.get('/system-settings')
    return response.data
  },

  updateSystemSettings: async (data) => {
    const response = await api.post('/system-settings', data)
    return response.data
  },

  getModelConfig: async () => {
    const response = await api.get('/system-settings/model-config')
    return response.data
  },

  updateModelConfig: async (data) => {
    const response = await api.post('/system-settings/model-config', data)
    return response.data
  },

  getSystemSettings: async () => {
    const response = await api.get('/system-settings')
    return response.data
  },

  getAvailableModules: async () => {
    const response = await api.get('/system-settings/modules')
    return response.data
  },

  getAvailableModels: async () => {
    const response = await api.get('/system-settings/models')
    return response.data
  },

  getClaudeConfig: async () => {
    const response = await api.get('/system-settings/claude-config')
    return response.data
  },

  getSystemStatus: async () => {
    const response = await api.get('/system-settings/status')
    return response.data
  },

  testModelConnection: async (modelType, modelParams) => {
    const response = await api.post('/system-settings/test-connection', {
      model_type: modelType,
      model_params: modelParams
    })
    return response.data
  },

  exportSettings: async () => {
    const response = await api.get('/system-settings/export')
    return response.data
  },

  importSettings: async (settings) => {
    const response = await api.post('/system-settings/import', settings)
    return response.data
  },

  resetAllSettings: async () => {
    const response = await api.post('/system-settings/reset-all')
    return response.data
  },

  getStorageProvider: async () => {
    const response = await api.get('/system-settings/storage-provider')
    return response.data
  },

  updateStorageProvider: async (data) => {
    const response = await api.post('/system-settings/storage-provider', data)
    return response.data
  },

  testStorageConnection: async (storageProvider) => {
    const response = await api.post('/system-settings/test-storage-connection', {
      storage_provider: storageProvider
    })
    return response.data
  },

  getAwsOptions: async () => {
    const response = await api.get('/system-settings/aws-options')
    return response.data
  },

  getGeneralSettings: async () => {
    const response = await api.get('/system-settings/general')
    return response.data
  },

  updateGeneralSettings: async (settings) => {
    const response = await api.post('/system-settings/general', settings)
    return response.data
  },

  // OpenSearch Index Management
  getOpenSearchIndex: async () => {
    const response = await api.get('/system-settings/opensearch-index')
    return response.data
  },

  updateOpenSearchIndex: async (indexName) => {
    const response = await api.post('/system-settings/opensearch-index', { index_name: indexName })
    return response.data
  },
  getJiraInstances: async () => {
    const response = await api.get('/jira-config/instances')
    return response.data
  },

  saveJiraInstance: async (data) => {
    const response = await api.post('/jira-config/instances', data)
    return response.data
  },

  setActiveJiraInstance: async (instanceName) => {
    const response = await api.post(`/jira-config/instances/${instanceName}/activate`)
    return response.data
  },

  deleteJiraInstance: async (instanceName) => {
    const response = await api.delete(`/jira-config/instances/${instanceName}`)
    return response.data
  },

  getJiraConfigStatus: async () => {
    const response = await api.get('/jira-config/status')
    return response.data
  },

  testJiraConnection: async (instanceId) => {
    const response = await api.post(`/jira-config/instances/${instanceId}/test`)
    return response.data
  },

  checkJiraConfigStatus: async () => {
    const response = await api.get('/enhanced-jira/config_status')
    return response.data
  },

  getAvailableIndexes: async () => {
    const response = await api.get('/jira-config/available-indexes')
    return response.data
  },

  getDefaultIndex: async () => {
    const response = await api.get('/jira-config/default-index')
    return response.data
  },

  updateDefaultIndex: async (defaultIndex) => {
    const response = await api.put('/jira-config/default-index', { default_index: defaultIndex })
    return response.data
  },

  // Admin Management
  getAdmins: async () => {
    const response = await api.get('/api/auth/users')
    return response.data
  },

  addAdmin: async (data) => {
    const response = await api.post('/api/auth/users', data)
    return response.data
  },

  updateAdmin: async (username, data) => {
    const response = await api.put(`/api/auth/users/${username}`, data)
    return response.data
  },

  deleteAdmin: async (username) => {
    const response = await api.delete(`/api/auth/users/${username}`)
    return response.data
  },

  // Domain Management
  getDomains: async () => {
    const response = await api.get('/api/domains')
    return response.data
  },

  saveDomain: async (data) => {
    const response = await api.post('/api/domains', data)
    return response.data
  },

  updateDomain: async (domainName, data) => {
    const response = await api.put(`/api/domains/${domainName}`, data)
    return response.data
  },

  deleteDomain: async (domainName) => {
    const response = await api.delete(`/api/domains/${domainName}`)
    return response.data
  },

  // Test Data Generator
  generateTestData: async (data) => {
    const response = await api.post('/api/generate-test-data', data)
    return response.data
  },

  // Jira Integration
  getJiraConfig: async () => {
    const response = await api.get('/jira-config/active')
    return response.data
  },

  getJiraProjects: async () => {
    const response = await api.get('/enhanced-jira/projects')
    return response.data
  },

  getJiraStories: async (params) => {
    const response = await api.get('/enhanced-jira/fetch_stories', { params })
    return response.data
  },

  getJiraStoryDetails: async (storyKey) => {
    const response = await api.get('/enhanced-jira/story_details', {
      params: { story_key: storyKey }
    })
    return response.data
  },

  generateFromJira: async (data) => {
    const response = await api.post('/api/generate-from-jira', data)
    return response.data
  },

  createJiraTestCases: async (data) => {
    const response = await api.post('/enhanced-jira/update_test_cases', data)
    return response.data
  },

  pullJiraToIndex: async (data) => {
    const response = await api.post('/enhanced-jira/pull-jira-to-index', data)
    return response.data
  },

  clearIndex: async (data) => {
    const response = await api.post('/enhanced-jira/clear-index', data)
    return response.data
  },

  parseImageRequirement: async (file, contextContent = '', preset = 'basic', testCasesCount = '5') => {
    const formData = new FormData()
    formData.append('file', file)
    formData.append('context_content', contextContent)
    formData.append('preset', preset)
    formData.append('testCasesCount', testCasesCount)
    const response = await api.post('/api/parse-image-requirement', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    })
    return response.data
  },

  exportTestCases: async (data) => {
    const response = await api.post('/api/export-test-cases', data, {
      params: { index_name: data.index_name || 'test_jira' },
      responseType: 'blob'
    })
    return response
  },

  getTestDataFiles: async () => {
    const response = await api.get('/api/test-data-files')
    return response.data
  },

  getUserStoriesFromFiles: async () => {
    const response = await api.get('/api/user-stories-from-files')
    return response.data
  },

  loadTestCases: async (filename) => {
    const response = await api.post('/api/load-test-cases', { filename })
    return response.data
  },

  analyzeTestData: async (testCases) => {
    const response = await api.post('/api/analyze-test-data', { test_cases: testCases })
    return response.data
  },

  generateEnhancedTestData: async (fieldConfigs, recordCount, domainContext = '') => {
    const response = await api.post('/api/generate-enhanced-test-data', {
      field_configs: fieldConfigs,
      record_count: recordCount,
      domain_context: domainContext
    })
    return response.data
  },

  previewImportFile: async (formData) => {
    const response = await api.post('/api/preview-import-file', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    })
    return response.data
  },

  importTestCases: async (formData) => {
    const response = await api.post('/api/import-test-cases', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    })
    return response.data
  },
}

export default api

