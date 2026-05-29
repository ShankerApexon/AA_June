import axios from 'axios'
import { API_BASE_URL } from '../config'
import logger, { generateCorrelationId } from '../utils/logger'

const api = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  withCredentials: true,
})

const TOKEN_KEY = 'assurealpha_token'

api.interceptors.request.use((config) => {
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
    return Promise.reject(error)
  }
)

export const apiService = {
  // Authentication
  login: async (username, password) => {
    const response = await api.post('/api/login', { username, password })
    return response.data
  },

  logout: async () => {
    const response = await api.post('/api/logout')
    return response.data
  },

  checkAuth: async () => {
    try {
      const response = await api.get('/api/check-auth')
      return response.data
    } catch (error) {
      return { authenticated: false }
    }
  },

  // Test Case Generation
  generateFromPaste: async (data) => {
    const response = await api.post('/api/generate-from-paste', data)
    return response.data
  },

  generateFromUpload: async (formData) => {
    const response = await api.post('/api/generate-from-upload', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    })
    return response.data
  },

  generateFromJira: async (data) => {
    const response = await api.post('/api/generate-from-jira', data)
    return response.data
  },

  amplifyTests: async (data) => {
    const response = await api.post('/api/amplify-tests', data)
    return response.data
  },

  // Analysis
  coverageAnalysis: async (userStoryId, indexName) => {
    const response = await api.get('/api/coverage-analysis', {
      params: { user_story_id: userStoryId, index_name: indexName }
    })
    return response.data
  },

  duplicationAnalysis: async (params = {}) => {
    // Use poc similarity analysis - simple cosine similarity approach
    const requestData = {
      index_name: params.index_name || 'test_jira',
      similarity_threshold: params.similarity_threshold !== undefined ? params.similarity_threshold / 100 : 0.1, // Convert percentage to decimal
      max_results: params.max_results || 50,
      debug_mode: params.debug_mode || false
    }
    const response = await api.post('/api/duplication-analysis', requestData)
    return response.data
  },

  // Get stories from vector index
  getStoriesFromIndex: async (indexName = 'test_jira') => {
    try {
      const response = await api.get('/api/stories-from-index', {
        params: { index_name: indexName }
      })
      return response.data
    } catch (error) {
      logger.error('Error fetching stories from index:', { error: String(error) }, { component: 'api_direct.js' })
      // Return empty array as fallback
      return { success: false, stories: [], total: 0 }
    }
  },

  // Test Data Generator
  generateTestData: async (data) => {
    const response = await api.post('/api/generate-test-data', data)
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

  deleteDomain: async (domainName) => {
    const response = await api.delete(`/api/domains/${domainName}`)
    return response.data
  },

  // Admin Management
  getAdminUsers: async () => {
    const response = await api.get('/api/admin-users')
    return response.data
  },

  addAdminUser: async (data) => {
    const response = await api.post('/api/admin-users', data)
    return response.data
  },

  deleteAdminUser: async (username) => {
    const response = await api.delete(`/api/admin-users/${username}`)
    return response.data
  },

  // Jira Configuration
  getJiraInstances: async () => {
    const response = await api.get('/api/jira-instances')
    return response.data
  },

  saveJiraInstance: async (data) => {
    const response = await api.post('/api/jira-instances', data)
    return response.data
  },

  setActiveJiraInstance: async (instanceName) => {
    const response = await api.put('/api/jira-instances/active', { instance_name: instanceName })
    return response.data
  },

  deleteJiraInstance: async (instanceName) => {
    const response = await api.delete(`/api/jira-instances/${instanceName}`)
    return response.data
  },

  // Settings
  getSystemSettings: async () => {
    const response = await api.get('/api/system-settings')
    return response.data
  },

  saveSystemSettings: async (data) => {
    const response = await api.post('/api/system-settings', data)
    return response.data
  },

  // Search
  searchTestCases: async (query) => {
    const response = await api.get('/api/search', {
      params: { q: query }
    })
    return response.data
  },

  // Save to Index
  saveToIndex: async (data) => {
    const response = await api.post('/api/save-to-index', data)
    return response.data
  },
}

export default api

