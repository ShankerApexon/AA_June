import { AlertCircle, BarChart3, CheckCircle, Eye, EyeOff, Loader, Settings, Trash2, X } from 'lucide-react'
import React, { useEffect, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { apiService } from '../../services/api'
import Toast from '../Toast'
import logger from '../../utils/logger'

function JiraConfiguration() {
  const queryClient = useQueryClient()
  const [activeTab, setActiveTab] = useState('instances')
  const [showPassword, setShowPassword] = useState(false)
  const [message, setMessage] = useState({ type: '', text: '' })
  const [toast, setToast] = useState({ message: '', type: '', show: false })
  const [testingConnection, setTestingConnection] = useState(false)

  const [formData, setFormData] = useState({
    name: '',
    description: '',
    url: '',
    username: '',
    api_token: '',
    default_project_key: '',
    max_results: '100',
    timeout: '30',
    retry_attempts: '2',
    set_as_active: false,
    api_version: '3',
    api_base_path: '/rest/api/3',
    default_issue_types: ['Story', 'Task', 'Bug', 'Epic'],
    default_statuses: ['To Do', 'In Progress', 'In Review', 'Done'],
    default_priorities: ['Highest', 'High', 'Medium', 'Low', 'Lowest']
  })

  const [issueTypeDropdown, setIssueTypeDropdown] = useState(false)
  const [statusDropdown, setStatusDropdown] = useState(false)
  const [priorityDropdown, setPriorityDropdown] = useState(false)
  const [defaultIndex, setDefaultIndex] = useState('')
  const [savingIndex, setSavingIndex] = useState(false)

  const availableIssueTypes = ['Story', 'Task', 'Bug', 'Epic', 'Subtask', 'Feature', 'Improvement']
  const availableStatuses = ['To Do', 'In Progress', 'In Review', 'Done', 'Backlog', 'Testing', 'Blocked', 'Cancelled']
  const availablePriorities = ['Highest', 'High', 'Medium', 'Low', 'Lowest', 'Critical', 'Trivial']

  const { data: instancesData, isLoading: loading, refetch: refetchInstances } = useQuery({
    queryKey: ['jira-instances'],
    queryFn: () => apiService.getJiraInstances(),
    select: (r) => r.instances || [],
  })
  const instances = instancesData ?? []

  const { data: activeConfigData } = useQuery({
    queryKey: ['jira-config'],
    queryFn: () => apiService.getJiraConfig(),
  })
  const activeInstance = activeConfigData?.active_instance ?? null

  const { data: configStatus, refetch: refetchConfigStatus } = useQuery({
    queryKey: ['jira-config-status'],
    queryFn: () => apiService.getJiraConfigStatus(),
    enabled: activeTab === 'status',
  })

  const handleTestConnection = async () => {
    if (!activeInstance) {
      const errorMessage = 'No active instance to test'
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'JiraConfiguration.jsx' })
      setMessage({ type: 'error', text: errorMessage })
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'JiraConfiguration.jsx' })
      setToast({ message: errorMessage, type: 'error', show: true })
      return
    }

    setTestingConnection(true)
    setMessage({ type: '', text: '' })

    try {
      const instanceId = activeInstance.id || activeInstance.name
      const result = await apiService.testJiraConnection(instanceId)

      if (result.success || result.valid) {
        const successMessage = result.message || 'Connection test successful!'
        logger.info('[UI] SUCCESS', { message: String(successMessage) }, { component: 'JiraConfiguration.jsx' })
        setMessage({ type: 'success', text: successMessage })
        logger.info('[UI] SUCCESS', { message: String(successMessage) }, { component: 'JiraConfiguration.jsx' })
        setToast({ message: successMessage, type: 'success', show: true })
        queryClient.invalidateQueries({ queryKey: ['jira-config-status'] })
      } else {
        const errorMessage = result.error || result.message || 'Connection test failed'
        logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'JiraConfiguration.jsx' })
        setMessage({ type: 'error', text: errorMessage })
        logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'JiraConfiguration.jsx' })
        setToast({ message: errorMessage, type: 'error', show: true })
      }
    } catch (err) {
      logger.error('Error testing connection:', { error: String(err) }, { component: 'JiraConfiguration.jsx' })
      const errorMessage = err.response?.data?.detail || err.message || 'Failed to test connection'
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'JiraConfiguration.jsx' })
      setMessage({ type: 'error', text: errorMessage })
      logger.error('[UI] ERROR', { message: String('Connection test failed') }, { component: 'JiraConfiguration.jsx' })
      setToast({ message: 'Connection test failed', type: 'error', show: true })
    } finally {
      setTestingConnection(false)
    }
  }

  const { data: indexSettingsData, isLoading: loadingIndexes } = useQuery({
    queryKey: ['jira-available-indexes', 'jira-default-index'],
    queryFn: async () => {
      const [indexesResponse, defaultIndexResponse] = await Promise.all([
        apiService.getAvailableIndexes(),
        apiService.getDefaultIndex()
      ])
      return {
        indexes: indexesResponse.success ? (indexesResponse.indexes || []) : [],
        defaultIndex: defaultIndexResponse.success ? (defaultIndexResponse.default_index || '') : '',
      }
    },
    enabled: activeTab === 'index-settings',
  })
  const availableIndexes = indexSettingsData?.indexes ?? []
  useEffect(() => {
    logger.info('JiraConfiguration page loaded', null, { component: 'JiraConfiguration.jsx', action: 'mount' })
    if (indexSettingsData?.defaultIndex != null) {
      const match = indexSettingsData.indexes?.find(i => i.name === indexSettingsData.defaultIndex)
      setDefaultIndex(`${indexSettingsData.defaultIndex}__${match?.type || ''}`)
    }
  }, [indexSettingsData])

  const handleSaveDefaultIndex = async () => {
    logger.info('Saving default Jira index', null, { component: 'JiraConfiguration.jsx', action: 'handleSaveDefaultIndex' })
    if (!defaultIndex) {
      const errorMessage = 'Please select an index'
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'JiraConfiguration.jsx' })
      setMessage({ type: 'error', text: errorMessage })
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'JiraConfiguration.jsx' })
      setToast({ message: errorMessage, type: 'error', show: true })
      return
    }

    setSavingIndex(true)
    setMessage({ type: '', text: '' })

    try {
      const response = await apiService.updateDefaultIndex(defaultIndex.split('__')[0])
      
      if (response.success) {
        setDefaultIndex(defaultIndex)
        queryClient.invalidateQueries({ queryKey: ['jira-available-indexes', 'jira-default-index'] })
        queryClient.invalidateQueries({ queryKey: ['jira-config'] })
        await queryClient.refetchQueries({ queryKey: ['jira-available-indexes', 'jira-default-index'] })
        const successMessage = response.message || 'Default index saved successfully!'
        logger.info('[UI] SUCCESS', { message: String(successMessage) }, { component: 'JiraConfiguration.jsx' })
        setMessage({ type: 'success', text: successMessage })
        logger.info('[UI] SUCCESS', { message: String(successMessage) }, { component: 'JiraConfiguration.jsx' })
        setToast({ message: successMessage, type: 'success', show: true })
      } else {
        const errorMessage = response.error || 'Failed to save default index'
        logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'JiraConfiguration.jsx' })
        setMessage({ type: 'error', text: errorMessage })
        logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'JiraConfiguration.jsx' })
        setToast({ message: errorMessage, type: 'error', show: true })
      }
    } catch (err) {
      logger.error('Error saving default index:', { error: String(err) }, { component: 'JiraConfiguration.jsx' })
      const errorMessage = err.response?.data?.detail || err.message || 'Failed to save default index'
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'JiraConfiguration.jsx' })
      setMessage({ type: 'error', text: errorMessage })
      logger.error('[UI] ERROR', { message: String('Save default index failed') }, { component: 'JiraConfiguration.jsx' })
      setToast({ message: 'Save default index failed', type: 'error', show: true })
    } finally {
      setSavingIndex(false)
    }
  }

  const handleInputChange = (field, value) => {
    setFormData(prev => {
      const updated = {
        ...prev,
        [field]: value
      }
      if (field === 'api_version') {
        updated.api_base_path = `/rest/api/${value}`
      }
      return updated
    })
  }

  const handleAddIssueType = (type) => {
    if (!formData.default_issue_types.includes(type)) {
      handleInputChange('default_issue_types', [...formData.default_issue_types, type])
    }
    setIssueTypeDropdown(false)
  }

  const handleRemoveIssueType = (type) => {
    handleInputChange('default_issue_types', formData.default_issue_types.filter(t => t !== type))
  }

  const handleAddStatus = (status) => {
    if (!formData.default_statuses.includes(status)) {
      handleInputChange('default_statuses', [...formData.default_statuses, status])
    }
    setStatusDropdown(false)
  }

  const handleRemoveStatus = (status) => {
    handleInputChange('default_statuses', formData.default_statuses.filter(s => s !== status))
  }

  const handleAddPriority = (priority) => {
    if (!formData.default_priorities.includes(priority)) {
      handleInputChange('default_priorities', [...formData.default_priorities, priority])
    }
    setPriorityDropdown(false)
  }

  const handleRemovePriority = (priority) => {
    handleInputChange('default_priorities', formData.default_priorities.filter(p => p !== priority))
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setMessage({ type: '', text: '' })

    try {
      const instanceData = {
        name: formData.name,
        description: formData.description,
        url: formData.url,
        username: formData.username,
        api_token: formData.api_token,
        config: {
          JiraUrl: formData.url,
          Username: formData.username,
          Jira_API_Token: formData.api_token,
          DefaultProjectKey: formData.default_project_key,
          MaxResults: parseInt(formData.max_results),
          Timeout: parseInt(formData.timeout),
          RetryAttempts: parseInt(formData.retry_attempts),
          ApiVersion: formData.api_version,
          ApiBasePath: formData.api_base_path,
          DefaultIssueTypes: formData.default_issue_types,
          DefaultStatuses: formData.default_statuses,
          DefaultPriorities: formData.default_priorities
        }
      }

      const response = await apiService.saveJiraInstance(instanceData)

      if (!response.success) {
        const errorMsg = response.error || response.errors?.join(', ') || 'Failed to add Jira instance'
        logger.error('[UI] ERROR', { message: String(errorMsg) }, { component: 'JiraConfiguration.jsx' })
        setMessage({ type: 'error', text: errorMsg })
        logger.error('[UI] ERROR', { message: String(errorMsg) }, { component: 'JiraConfiguration.jsx' })
        setToast({ message: errorMsg, type: 'error', show: true })
        return
      }

      const instanceId = response.instance?.id || instanceData.id

      if (formData.set_as_active && instanceId) {
        try {
          await apiService.setActiveJiraInstance(instanceId)
        } catch (err) {
          logger.error('Failed to set active instance:', { error: String(err) }, { component: 'JiraConfiguration.jsx' })
        }
      }

      const successMessage = response.message || 'Jira instance added successfully!'
      logger.info('[UI] SUCCESS', { message: String(successMessage) }, { component: 'JiraConfiguration.jsx' })
      setMessage({ type: 'success', text: successMessage })
      logger.info('[UI] SUCCESS', { message: String(successMessage) }, { component: 'JiraConfiguration.jsx' })
      setToast({ message: successMessage, type: 'success', show: true })
      resetForm()
      queryClient.invalidateQueries({ queryKey: ['jira-instances', 'jira-config'] })
      setActiveTab('instances')
    } catch (err) {
      logger.error('Error adding Jira instance:', { error: String(err) }, { component: 'JiraConfiguration.jsx' })
      const errorMsg = err.response?.data?.detail || err.response?.data?.error || err.message || 'Failed to add Jira instance'
      logger.error('[UI] ERROR', { message: String(errorMsg) }, { component: 'JiraConfiguration.jsx' })
      setMessage({ type: 'error', text: errorMsg })
      logger.error('[UI] ERROR', { message: String('Add Jira instance failed') }, { component: 'JiraConfiguration.jsx' })
      setToast({ message: 'Add Jira instance failed', type: 'error', show: true })
    }
  }

  const resetForm = () => {
    setFormData({
      name: '',
      description: '',
      url: '',
      username: '',
      api_token: '',
      default_project_key: '',
      max_results: '100',
      timeout: '30',
      retry_attempts: '2',
      set_as_active: false,
      api_version: '3',
      api_base_path: '/rest/api/3',
      default_issue_types: ['Story', 'Task', 'Bug', 'Epic'],
      default_statuses: ['To Do', 'In Progress', 'In Review', 'Done'],
      default_priorities: ['Highest', 'High', 'Medium', 'Low', 'Lowest']
    })
  }

  const handleSetActive = async (instanceId) => {
    logger.info('Setting active Jira instance', { instanceId }, { component: 'JiraConfiguration.jsx', action: 'handleSetActive' })
    try {
      await apiService.setActiveJiraInstance(instanceId)
      const successMessage = 'Active instance updated!'
      logger.info('[UI] SUCCESS', { message: String(successMessage) }, { component: 'JiraConfiguration.jsx' })
      setMessage({ type: 'success', text: successMessage })
      logger.info('[UI] SUCCESS', { message: String(successMessage) }, { component: 'JiraConfiguration.jsx' })
      setToast({ message: successMessage, type: 'success', show: true })
      queryClient.invalidateQueries({ queryKey: ['jira-instances'] })
      queryClient.invalidateQueries({ queryKey: ['jira-config'] })
      await Promise.all([
        refetchInstances(),
        queryClient.refetchQueries({ queryKey: ['jira-config'] })
      ])
    } catch (err) {
      const errorMessage = 'Failed to set active instance'
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'JiraConfiguration.jsx' })
      setMessage({ type: 'error', text: errorMessage })
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'JiraConfiguration.jsx' })
      setToast({ message: errorMessage, type: 'error', show: true })
    }
  }

  const handleDelete = async (instanceId) => {
    logger.info('Deleting Jira instance', { instanceId }, { component: 'JiraConfiguration.jsx', action: 'handleDelete' })
    if (!confirm('Are you sure you want to delete this instance?')) return

    try {
      await apiService.deleteJiraInstance(instanceId)
      const successMessage = 'Instance deleted successfully!'
      logger.info('[UI] SUCCESS', { message: String(successMessage) }, { component: 'JiraConfiguration.jsx' })
      setMessage({ type: 'success', text: successMessage })
      logger.info('[UI] SUCCESS', { message: String(successMessage) }, { component: 'JiraConfiguration.jsx' })
      setToast({ message: successMessage, type: 'success', show: true })
      queryClient.invalidateQueries({ queryKey: ['jira-instances', 'jira-config'] })
    } catch (err) {
      const errorMessage = 'Failed to delete instance'
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'JiraConfiguration.jsx' })
      setMessage({ type: 'error', text: errorMessage })
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'JiraConfiguration.jsx' })
      setToast({ message: errorMessage, type: 'error', show: true })
    }
  }

  if (loading) {
    return (
      <div className="max-w-6xl mx-auto">
        <div className="flex items-center justify-center py-20">
          <Loader className="animate-spin h-8 w-8 text-primary" />
        </div>
      </div>
    )
  }

  return (
    <div className="max-w-6xl mx-auto">
      <div className="flex items-center mb-2">
        <Settings className="h-8 w-8 text-gray-700 mr-3" />
        <h2 className="text-3xl font-bold text-gray-800">Jira Configuration Management</h2>
      </div>
      <p className="text-gray-600 mb-6">Manage multiple Jira Instances and their configurations</p>

      {message.text && (
        <div className={`mb-6 border-l-4 p-4 ${message.type === 'success' ? 'bg-green-50 border-green-400' : 'bg-red-50 border-red-400'}`}>
          <div className="flex">
            {message.type === 'success' ? (
              <CheckCircle className="h-5 w-5 text-green-400" />
            ) : (
              <AlertCircle className="h-5 w-5 text-red-400" />
            )}
            <p className={`ml-3 text-sm ${message.type === 'success' ? 'text-green-700' : 'text-red-700'}`}>
              {message.text}
            </p>
          </div>
        </div>
      )}

      <div className="bg-white rounded-lg shadow-md mb-6">
        <div className="border-b border-gray-200">
          <div className="flex">
            <button
              onClick={() => setActiveTab('instances')}
              className={`px-6 py-3 font-medium transition-colors ${activeTab === 'instances'
                ? 'text-primary border-b-2 border-primary'
                : 'text-gray-600 hover:text-gray-800'
                }`}
            >
              Instances
            </button>
            <button
              onClick={() => setActiveTab('add')}
              className={`px-6 py-3 font-medium transition-colors ${activeTab === 'add'
                ? 'text-primary border-b-2 border-primary'
                : 'text-gray-600 hover:text-gray-800'
                }`}
            >
              Add Instance
            </button>
            <button
              onClick={() => setActiveTab('settings')}
              className={`px-6 py-3 font-medium transition-colors ${activeTab === 'settings'
                ? 'text-primary border-b-2 border-primary'
                : 'text-gray-600 hover:text-gray-800'
                }`}
            >
              Settings
            </button>
            <button
              onClick={() => setActiveTab('status')}
              className={`px-6 py-3 font-medium transition-colors ${activeTab === 'status'
                ? 'text-primary border-b-2 border-primary'
                : 'text-gray-600 hover:text-gray-800'
                }`}
            >
              Status
            </button>
            <button
              onClick={() => setActiveTab('index-settings')}
              className={`px-6 py-3 font-medium transition-colors ${activeTab === 'index-settings'
                ? 'text-primary border-b-2 border-primary'
                : 'text-gray-600 hover:text-gray-800'
                }`}
            >
              Index Settings
            </button>
          </div>
        </div>

        {activeTab === 'instances' && (
          <div className="p-6">
            <div className="space-y-4">
              {instances.length === 0 ? (
                <p className="text-gray-500 text-center py-8">No Jira instances configured</p>
              ) : (
                instances.map((instance) => (
                  <div
                    key={instance.id || instance.name}
                    className={`p-4 border-2 rounded-lg ${activeInstance?.id === instance.id || activeInstance?.name === instance.name
                      ? 'border-green-400 bg-green-50'
                      : 'border-gray-200'
                      }`}
                  >
                    <div className="flex justify-between items-center">
                      <div>
                        <h4 className="font-semibold text-gray-800">{instance.name}</h4>
                        <p className="text-sm text-gray-600">{instance.config?.JiraUrl || instance.url}</p>
                      </div>
                      <div className="flex gap-2">
                        {(activeInstance?.id !== instance.id && activeInstance?.name !== instance.name) && (
                          <button
                            onClick={() => handleSetActive(instance.id || instance.name)}
                            className="px-4 py-2 bg-blue-200 hover:bg-blue-300 text-blue-800 rounded-lg text-sm font-medium transition-colors"
                          >
                            Set Active
                          </button>
                        )}
                        {(activeInstance?.id === instance.id || activeInstance?.name === instance.name) && (
                          <span className="px-4 py-2 bg-green-200 text-green-800 rounded-lg text-sm font-medium">
                            Active
                          </span>
                        )}
                        <button
                          onClick={() => handleDelete(instance.id || instance.name)}
                          className="p-2 bg-blue-200 hover:bg-blue-300 text-blue-800 rounded-lg transition-colors"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        )}

        {activeTab === 'add' && (
          <form onSubmit={handleSubmit} className="p-6">
            <h3 className="text-lg font-semibold text-gray-800 mb-6">Add New Jira Instance</h3>

            <div className="space-y-6">
              <div>
                <h4 className="text-md font-medium text-gray-700 mb-4">Basic Information</h4>
                <div className="space-y-4">
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      Instance Name
                    </label>
                    <input
                      type="text"
                      placeholder="e.g., Production Jira"
                      className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white placeholder-gray-400"
                      value={formData.name}
                      onChange={(e) => handleInputChange('name', e.target.value)}
                      required
                    />
                  </div>
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      Description
                    </label>
                    <textarea
                      placeholder="Brief description of this Jira Instance"
                      rows="3"
                      className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white placeholder-gray-400 resize-none"
                      value={formData.description}
                      onChange={(e) => handleInputChange('description', e.target.value)}
                    />
                  </div>
                </div>
              </div>

              <div>
                <h4 className="text-md font-medium text-gray-700 mb-4">Connection Details</h4>
                <div className="space-y-4">
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      Jira URL
                    </label>
                    <input
                      type="url"
                      placeholder="https://your-domain.atlassian.net/"
                      className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white placeholder-gray-400"
                      value={formData.url}
                      onChange={(e) => handleInputChange('url', e.target.value)}
                      required
                    />
                  </div>
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      Username/Email
                    </label>
                    <input
                      type="email"
                      placeholder="you-email@domain.com"
                      className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white placeholder-gray-400"
                      value={formData.username}
                      onChange={(e) => handleInputChange('username', e.target.value)}
                      required
                    />
                  </div>
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      API Token
                    </label>
                    <div className="relative">
                      <input
                        type={showPassword ? 'text' : 'password'}
                        placeholder="Your Jira API token"
                        className="w-full px-4 py-3 pr-12 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white placeholder-gray-400"
                        value={formData.api_token}
                        onChange={(e) => handleInputChange('api_token', e.target.value)}
                        required
                      />
                      <button
                        type="button"
                        onClick={() => setShowPassword(!showPassword)}
                        className="absolute right-3 top-1/2 transform -translate-y-1/2 text-gray-400 hover:text-gray-600"
                      >
                        {showPassword ? <EyeOff className="h-5 w-5" /> : <Eye className="h-5 w-5" />}
                      </button>
                    </div>
                  </div>
                </div>
              </div>

              <div>
                <h4 className="text-md font-medium text-gray-700 mb-4">Advanced Settings</h4>
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      Default Project Key
                    </label>
                    <input
                      type="text"
                      placeholder="e.g., TEST"
                      className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white placeholder-gray-400"
                      value={formData.default_project_key}
                      onChange={(e) => handleInputChange('default_project_key', e.target.value)}
                    />
                  </div>
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      Max Results
                    </label>
                    <input
                      type="number"
                      className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white"
                      value={formData.max_results}
                      onChange={(e) => handleInputChange('max_results', e.target.value)}
                    />
                  </div>
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      Timeout (seconds)
                    </label>
                    <input
                      type="number"
                      className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white"
                      value={formData.timeout}
                      onChange={(e) => handleInputChange('timeout', e.target.value)}
                    />
                  </div>
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      Retry Attempts
                    </label>
                    <input
                      type="number"
                      className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white"
                      value={formData.retry_attempts}
                      onChange={(e) => handleInputChange('retry_attempts', e.target.value)}
                    />
                  </div>
                </div>
                <div className="mt-4">
                  <label className="flex items-center">
                    <input
                      type="checkbox"
                      className="w-4 h-4 text-primary border-gray-300 rounded focus:ring-primary"
                      checked={formData.set_as_active}
                      onChange={(e) => handleInputChange('set_as_active', e.target.checked)}
                    />
                    <span className="ml-2 text-sm font-medium text-gray-700">Set as Active Instance</span>
                  </label>
                </div>
              </div>

              <div>
                <h4 className="text-md font-medium text-gray-700 mb-4">API Version Settings</h4>
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      Jira API Version
                    </label>
                    <select
                      className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white"
                      value={formData.api_version}
                      onChange={(e) => handleInputChange('api_version', e.target.value)}
                    >
                      <option value="2">2</option>
                      <option value="3">3</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      API Base Path
                    </label>
                    <input
                      type="text"
                      className="w-full px-4 py-3 border border-gray-300 rounded-lg bg-gray-100 text-gray-600 cursor-not-allowed"
                      value={formData.api_base_path}
                      readOnly
                      disabled
                    />
                  </div>
                </div>
              </div>

              <div>
                <h4 className="text-md font-medium text-gray-700 mb-4">Default Values</h4>
                <div className="space-y-4">
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      Default Issue Types
                    </label>
                    <div className="flex flex-wrap gap-2 mb-2">
                      {formData.default_issue_types.map((type) => (
                        <span
                          key={type}
                          className="inline-flex items-center px-3 py-1 rounded-full text-sm font-medium bg-blue-100 text-blue-800"
                        >
                          {type}
                          <button
                            type="button"
                            onClick={() => handleRemoveIssueType(type)}
                            className="ml-2 text-blue-600 hover:text-blue-800"
                          >
                            <X className="h-4 w-4" />
                          </button>
                        </span>
                      ))}
                    </div>
                    <div className="relative">
                      <select
                        className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white"
                        onChange={(e) => {
                          if (e.target.value) {
                            handleAddIssueType(e.target.value)
                            e.target.value = ''
                          }
                        }}
                      >
                        <option value="">Add Issue Type</option>
                        {availableIssueTypes
                          .filter(type => !formData.default_issue_types.includes(type))
                          .map((type) => (
                            <option key={type} value={type}>
                              {type}
                            </option>
                          ))}
                      </select>
                    </div>
                  </div>

                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      Default Statuses
                    </label>
                    <div className="flex flex-wrap gap-2 mb-2">
                      {formData.default_statuses.map((status) => (
                        <span
                          key={status}
                          className="inline-flex items-center px-3 py-1 rounded-full text-sm font-medium bg-blue-100 text-blue-800"
                        >
                          {status}
                          <button
                            type="button"
                            onClick={() => handleRemoveStatus(status)}
                            className="ml-2 text-blue-600 hover:text-blue-800"
                          >
                            <X className="h-4 w-4" />
                          </button>
                        </span>
                      ))}
                    </div>
                    <div className="relative">
                      <select
                        className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white"
                        onChange={(e) => {
                          if (e.target.value) {
                            handleAddStatus(e.target.value)
                            e.target.value = ''
                          }
                        }}
                      >
                        <option value="">Add Status</option>
                        {availableStatuses
                          .filter(status => !formData.default_statuses.includes(status))
                          .map((status) => (
                            <option key={status} value={status}>
                              {status}
                            </option>
                          ))}
                      </select>
                    </div>
                  </div>

                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      Default Priorities
                    </label>
                    <div className="flex flex-wrap gap-2 mb-2">
                      {formData.default_priorities.map((priority) => (
                        <span
                          key={priority}
                          className="inline-flex items-center px-3 py-1 rounded-full text-sm font-medium bg-blue-100 text-blue-800"
                        >
                          {priority}
                          <button
                            type="button"
                            onClick={() => handleRemovePriority(priority)}
                            className="ml-2 text-blue-600 hover:text-blue-800"
                          >
                            <X className="h-4 w-4" />
                          </button>
                        </span>
                      ))}
                    </div>
                    <div className="relative">
                      <select
                        className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white"
                        onChange={(e) => {
                          if (e.target.value) {
                            handleAddPriority(e.target.value)
                            e.target.value = ''
                          }
                        }}
                      >
                        <option value="">Add Priority</option>
                        {availablePriorities
                          .filter(priority => !formData.default_priorities.includes(priority))
                          .map((priority) => (
                            <option key={priority} value={priority}>
                              {priority}
                            </option>
                          ))}
                      </select>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            <div className="mt-6">
              <button
                type="submit"
                className="bg-gradient-to-r from-blue-200 to-blue-300 hover:from-blue-300 hover:to-blue-400 text-blue-800 px-6 py-3 rounded-lg font-medium transition-colors"
              >
                Add Instance
              </button>
            </div>
          </form>
        )}

        {activeTab === 'settings' && (
          <div className="p-6">
            <p className="text-gray-600">Settings tab content coming soon...</p>
          </div>
        )}

        {activeTab === 'index-settings' && (
          <div className="p-6">
            <h3 className="text-lg font-semibold text-gray-800 mb-6">Index Settings</h3>
            <p className="text-gray-600 mb-6">Configure the default index for all Jira instances</p>

            <div className="space-y-6">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Default Index
                </label>
                {loadingIndexes ? (
                  <div className="flex items-center">
                    <Loader className="animate-spin h-5 w-5 text-primary mr-2" />
                    <span className="text-gray-600">Loading available indexes...</span>
                  </div>
                ) : (
                  <select
                    className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white"
                    value={defaultIndex}
                    onChange={(e) => setDefaultIndex(e.target.value)}
                  >
                    <option value="">Select an index</option>
                    {availableIndexes.map((idx) => (
                      <option key={`${idx.name}_${idx.type || ''}`} value={`${idx.name}__${idx.type || ''}`}>
                        {idx.name} {idx.type ? `(${idx.type})` : ''}
                      </option>
                    ))}
                  </select>
                )}
                {availableIndexes.length === 0 && !loadingIndexes && (
                  <p className="text-sm text-gray-500 mt-2">No indexes available. Please check your storage provider configuration.</p>
                )}
              </div>

              <div>
                <button
                  onClick={handleSaveDefaultIndex}
                  disabled={savingIndex || !defaultIndex || loadingIndexes}
                  className="bg-gradient-to-r from-blue-200 to-blue-300 hover:from-blue-300 hover:to-blue-400 disabled:bg-gray-400 text-blue-800 disabled:text-gray-600 px-6 py-3 rounded-lg font-medium transition-colors flex items-center"
                >
                  {savingIndex ? (
                    <>
                      <Loader className="animate-spin h-5 w-5 mr-2" />
                      Saving...
                    </>
                  ) : (
                    'Save Default Index'
                  )}
                </button>
              </div>

              {defaultIndex && (
                <div className="bg-blue-50 border border-blue-200 rounded-lg p-4">
                  <p className="text-sm text-blue-800">
                    <strong>Current Default Index:</strong> {defaultIndex.split('__')[0]}
                  </p>
                  <p className="text-xs text-blue-600 mt-1">
                    This index will be used as the default for all Jira instances unless overridden.
                  </p>
                </div>
              )}
            </div>
          </div>
        )}

        {activeTab === 'status' && (
          <div className="p-6">
            <div className="space-y-6">
              <div className="bg-white border border-gray-200 rounded-lg p-6">
                <div className="flex items-center mb-4">
                  <BarChart3 className="h-5 w-5 text-gray-700 mr-2" />
                  <h3 className="text-lg font-semibold text-gray-800">Configuration Status</h3>
                </div>
                <div className="grid grid-cols-3 gap-4">
                  <div>
                    <p className="text-sm text-gray-600 mb-1">Total Instances</p>
                    <p className="text-2xl font-bold text-gray-800">{configStatus?.total_instances || instances.length || 0}</p>
                  </div>
                  <div>
                    <p className="text-sm text-gray-600 mb-1">Active Instance</p>
                    <p className="text-2xl font-bold text-gray-800">{configStatus?.has_active_instance || activeInstance ? 'Yes' : 'No'}</p>
                  </div>
                  <div>
                    <p className="text-sm text-gray-600 mb-1">Status</p>
                    <div className="flex items-center">
                      <div className={`w-3 h-3 rounded-full mr-2 ${configStatus?.has_active_instance || activeInstance ? 'bg-green-300' : 'bg-blue-300'}`}></div>
                      <p className="text-2xl font-bold text-gray-800">{configStatus?.has_active_instance || activeInstance ? 'Healthy' : 'Unhealthy'}</p>
                    </div>
                  </div>
                </div>
              </div>

              {activeInstance && (
                <div className="bg-white border border-gray-200 rounded-lg p-6">
                  <div className="flex items-center mb-4">
                    <div className="w-3 h-3 rounded-full bg-green-300 mr-2"></div>
                    <h3 className="text-lg font-semibold text-gray-800">Active Instance</h3>
                  </div>
                  <div className="space-y-3">
                    <div>
                      <p className="text-sm text-gray-600 mb-1">Name</p>
                      <p className="text-base font-medium text-gray-800">{activeInstance.name || 'N/A'}</p>
                    </div>
                    <div>
                      <p className="text-sm text-gray-600 mb-1">URL</p>
                      <a
                        href={activeInstance.config?.JiraUrl || activeInstance.url || '#'}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-base font-medium text-blue-600 hover:text-blue-800 underline"
                      >
                        {activeInstance.config?.JiraUrl || activeInstance.url || 'N/A'}
                      </a>
                    </div>
                    <div>
                      <p className="text-sm text-gray-600 mb-1">Username</p>
                      <a
                        href={`mailto:${activeInstance.config?.Username || activeInstance.username || ''}`}
                        className="text-base font-medium text-blue-600 hover:text-blue-800 underline"
                      >
                        {activeInstance.config?.Username || activeInstance.username || 'N/A'}
                      </a>
                    </div>
                    <div>
                      <p className="text-sm text-gray-600 mb-1">Created</p>
                      <p className="text-base font-medium text-gray-800">
                        {activeInstance.created_at ? new Date(activeInstance.created_at).toLocaleString() : 'N/A'}
                      </p>
                    </div>
                    <div>
                      <p className="text-sm text-gray-600 mb-1">Default Project</p>
                      <p className="text-base font-medium text-gray-800">
                        {activeInstance.config?.DefaultProjectKey || activeInstance.config?.DefaultProject || 'N/A'}
                      </p>
                    </div>
                    <div className="pt-4">
                      <button
                        onClick={handleTestConnection}
                        disabled={testingConnection}
                        className="px-4 py-2 bg-blue-200 hover:bg-blue-300 disabled:bg-gray-300 text-blue-800 rounded-lg font-medium transition-colors flex items-center"
                      >
                        {testingConnection ? (
                          <>
                            <Loader className="animate-spin h-4 w-4 mr-2" />
                            Testing...
                          </>
                        ) : (
                          'Test Active Instance Connection'
                        )}
                      </button>
                    </div>
                  </div>
                </div>
              )}

              {!activeInstance && (
                <div className="bg-yellow-50 border border-yellow-200 rounded-lg p-6">
                  <p className="text-yellow-800">No active instance configured. Please set an active instance from the Instances tab.</p>
                </div>
              )}
            </div>
          </div>
        )}
      </div>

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

export default JiraConfiguration
