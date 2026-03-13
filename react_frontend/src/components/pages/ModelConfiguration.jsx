import { AlertCircle, CheckCircle, Download, Info, Lightbulb, Loader, RefreshCw, Save, TestTube, Upload, Wrench, X } from 'lucide-react'
import React, { useEffect, useState } from 'react'
import api, { apiService } from '../../services/api'

function ModelConfiguration() {
  const toNum = (v, fallback = 0.5) => {
    const n = Number(v)
    return isNaN(n) ? fallback : n
  }
  const [defaultConfig, setDefaultConfig] = useState(null)
  const [modules, setModules] = useState([])
  const [moduleConfigs, setModuleConfigs] = useState({})
  const [availableModels, setAvailableModels] = useState({})
  const [claudeConfig, setClaudeConfig] = useState(null)
  const [systemStatus, setSystemStatus] = useState(null)
  const [storageProvider, setStorageProvider] = useState(null)
  const [awsOptions, setAwsOptions] = useState(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState({})
  const [message, setMessage] = useState({ type: '', text: '' })
  const [activeTab, setActiveTab] = useState('default')
  const [selectedModule, setSelectedModule] = useState(null)

  useEffect(() => {
    loadAllData()
  }, [])

  const loadAllData = async () => {
    setLoading(true)
    try {
      await Promise.all([
        loadClaudeConfig(),
        loadAvailableModels(),
        loadModules(),
        loadSystemStatus(),
        loadStorageProvider(),
        loadAwsOptions(),
        loadDefaultOpenSearchIndex()
      ])
      await loadDefaultConfig()
    } catch (err) {
      setMessage({ type: 'error', text: 'Failed to load configuration' })
    } finally {
      setLoading(false)
    }
  }

  const loadDefaultConfig = async () => {
    try {
      const response = await apiService.getModelConfig()
      setDefaultConfig({
        model_type: response.model_type || 'openai',
        primary_model: response.primary_model || 'gpt-4-32k',
        claude_model_id: response.claude_model_id || '',
        aws_region: response.aws_region || (claudeConfig?.default_region || 'ap-south-1'),
        temperature: (response.temperature !== undefined && !isNaN(Number(response.temperature))) ? Number(response.temperature) : 0.5,
        max_tokens: response.max_tokens !== undefined ? response.max_tokens : 3000
      })
    } catch (err) {
      console.error('Failed to load default config:', err)
      setDefaultConfig({
        model_type: 'openai',
        primary_model: 'gpt-4-32k',
        claude_model_id: '',
        aws_region: claudeConfig?.default_region || 'ap-south-1',
        temperature: 0.5,
        max_tokens: 3000
      })
    }
  }

  const loadModules = async () => {
    try {
      const response = await apiService.getAvailableModules()
      const modulesList = response.modules || []
      setModules(modulesList)

      const configs = {}
      for (const module of modulesList) {
        try {
          const moduleResponse = await api.get(`/system-settings/module/${module}`)
          configs[module] = moduleResponse.data
        } catch (err) {
          console.error(`Failed to load config for ${module}:`, err)
        }
      }
      setModuleConfigs(configs)
    } catch (err) {
      console.error('Failed to load modules:', err)
    }
  }

  const loadAvailableModels = async () => {
    try {
      const models = await apiService.getAvailableModels()
      console.log('Loaded available models:', models)
      setAvailableModels(models || {})
    } catch (err) {
      console.error('Failed to load available models:', err)
      setAvailableModels({})
    }
  }

  const loadClaudeConfig = async () => {
    try {
      const config = await apiService.getClaudeConfig()
      setClaudeConfig(config)
    } catch (err) {
      console.error('Failed to load Claude config:', err)
    }
  }

  const loadSystemStatus = async () => {
    try {
      const status = await apiService.getSystemStatus()
      setSystemStatus(status)
    } catch (err) {
      console.error('Failed to load system status:', err)
    }
  }

  const loadStorageProvider = async () => {
    try {
      const provider = await apiService.getStorageProvider()
      setStorageProvider(provider)
    } catch (err) {
      console.error('Failed to load storage provider:', err)
      setStorageProvider({
        storage_provider: 'azure',
        aws_config: {},
        azure_config: {}
      })
    }
  }

  /* OpenSearch Index State */
  const [defaultOpenSearchIndex, setDefaultOpenSearchIndex] = useState('')
  const [savingIndex, setSavingIndex] = useState(false)

  const loadAwsOptions = async () => {
    try {
      const options = await apiService.getAwsOptions()
      setAwsOptions(options)
      if (options.default_opensearch_index) {
        setDefaultOpenSearchIndex(options.default_opensearch_index)
      }
    } catch (err) {
      console.error('Failed to load AWS options:', err)
      setAwsOptions({
        regions: ['ap-south-1', 'us-east-1', 'us-west-2', 'eu-west-1'],
        bedrock_models: ['amazon.titan-embed-text-v2:0', 'cohere.embed-english-v3'],
        opensearch_indexes: ['assurealpha-index', 'test-cases-vector', 'user-stories-vector']
      })
    }
  }

  const loadDefaultOpenSearchIndex = async () => {
    try {
      const response = await apiService.getOpenSearchIndex()
      if (response.success && response.default_index) {
        setDefaultOpenSearchIndex(response.default_index)
      }
    } catch (err) {
      console.error('Failed to load default OpenSearch index:', err)
    }
  }

  const handleSaveOpenSearchIndex = async () => {
    if (!defaultOpenSearchIndex) return

    setSavingIndex(true)
    setMessage({ type: '', text: '' })

    try {
      const response = await apiService.updateOpenSearchIndex(defaultOpenSearchIndex)
      if (response.success) {
        setMessage({ type: 'success', text: `OpenSearch index updated to '${response.index_name}'` })
        // Reload options to ensure everything is in sync
        await loadAwsOptions()
      } else {
        setMessage({ type: 'error', text: 'Failed to update OpenSearch index' })
      }
    } catch (err) {
      console.error('Error saving OpenSearch index:', err)
      setMessage({ type: 'error', text: err.response?.data?.detail || 'Failed to update OpenSearch index' })
    } finally {
      setSavingIndex(false)
    }
  }

  const loadModuleConfig = async (moduleName) => {
    try {
      const response = await api.get(`/system-settings/module/${moduleName}`)
      setModuleConfigs(prev => ({ ...prev, [moduleName]: response.data }))
    } catch (err) {
      console.error(`Failed to load module config for ${moduleName}:`, err)
    }
  }

  const handleSaveDefault = async () => {
    setSaving(true)
    setMessage({ type: '', text: '' })

    try {
      const modelType = defaultConfig.model_type || 'openai'
      const saveConfig = {
        primary_model: modelType === 'openai' ? defaultConfig.primary_model : defaultConfig.claude_model_id,
        model_type: modelType,
        temperature: defaultConfig.temperature,
        max_tokens: defaultConfig.max_tokens,
        aws_region: defaultConfig.aws_region,
        claude_model_id: defaultConfig.claude_model_id
      }
      await apiService.updateModelConfig(saveConfig)
      setMessage({ type: 'success', text: 'Default configuration saved successfully!' })
      await loadDefaultConfig()
    } catch (err) {
      setMessage({ type: 'error', text: err.response?.data?.detail || 'Failed to save configuration' })
    } finally {
      setSaving(false)
    }
  }

  const handleSaveModule = async (moduleName) => {
    setSaving(true)
    setMessage({ type: '', text: '' })

    try {
      const config = moduleConfigs[moduleName]
      await api.post('/system-settings/module', {
        module: moduleName,
        model_type: config.type || 'openai',
        model_params: config.params || {}
      })
      setMessage({ type: 'success', text: `${moduleName} configuration saved successfully!` })
      await loadModuleConfig(moduleName)
      await loadSystemStatus()
    } catch (err) {
      setMessage({ type: 'error', text: err.response?.data?.detail || 'Failed to save module configuration' })
    } finally {
      setSaving(false)
    }
  }

  const handleTestConnection = async (modelType, modelParams, moduleName = null) => {
    const testKey = moduleName || 'default'
    setTesting(prev => ({ ...prev, [testKey]: true }))

    try {
      const result = await apiService.testModelConnection(modelType, modelParams)

      if (result.status === 'success') {
        setMessage({ type: 'success', text: `Connection test successful: ${result.message}` })
      } else {
        setMessage({ type: 'error', text: `Connection test failed: ${result.message}` })
      }
    } catch (err) {
      setMessage({ type: 'error', text: `Connection test error: ${err.message}` })
    } finally {
      setTesting(prev => ({ ...prev, [testKey]: false }))
    }
  }

  const handleResetModule = async (moduleName) => {
    if (!confirm(`Reset ${moduleName} to default settings?`)) return

    try {
      await api.delete(`/system-settings/module/${moduleName}`)
      setMessage({ type: 'success', text: `${moduleName} reset to default settings` })
      await loadModuleConfig(moduleName)
      await loadSystemStatus()
    } catch (err) {
      setMessage({ type: 'error', text: `Failed to reset ${moduleName}` })
    }
  }

  const handleResetAll = async () => {
    if (!confirm('Reset all settings to defaults? This cannot be undone.')) return

    try {
      await apiService.resetAllSettings()
      setMessage({ type: 'success', text: 'All settings reset to defaults' })
      await loadAllData()
    } catch (err) {
      setMessage({ type: 'error', text: 'Failed to reset all settings' })
    }
  }

  const handleExport = async () => {
    try {
      const settings = await apiService.exportSettings()
      const blob = new Blob([JSON.stringify(settings, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `model-config-${new Date().toISOString().split('T')[0]}.json`
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      URL.revokeObjectURL(url)
      setMessage({ type: 'success', text: 'Configuration exported successfully' })
    } catch (err) {
      setMessage({ type: 'error', text: 'Failed to export configuration' })
    }
  }

  const handleImport = async (event) => {
    const file = event.target.files[0]
    if (!file) return

    try {
      const text = await file.text()
      const settings = JSON.parse(text)
      await apiService.importSettings(settings)
      setMessage({ type: 'success', text: 'Configuration imported successfully' })
      await loadAllData()
    } catch (err) {
      setMessage({ type: 'error', text: `Failed to import: ${err.message}` })
    }

    event.target.value = ''
  }

  const updateModuleConfig = (moduleName, field, value) => {
    setModuleConfigs(prev => ({
      ...prev,
      [moduleName]: {
        ...prev[moduleName],
        [field]: value
      }
    }))
  }

  const updateModuleParams = (moduleName, param, value) => {
    setModuleConfigs(prev => ({
      ...prev,
      [moduleName]: {
        ...prev[moduleName],
        params: {
          ...prev[moduleName]?.params,
          [param]: value
        }
      }
    }))
  }

  if (loading) {
    return (
      <div className="max-w-7xl mx-auto">
        <div className="flex items-center justify-center py-20">
          <Loader className="animate-spin h-8 w-8 text-primary" />
        </div>
      </div>
    )
  }

  return (
    <div className="max-w-7xl mx-auto">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h2 className="text-3xl font-bold text-gray-800 mb-2">Model Configuration</h2>
          <p className="text-gray-600">Configure AI models and module-specific settings</p>
        </div>
        <div className="flex gap-2">
          <button
            onClick={handleExport}
            className="px-4 py-2 bg-gray-200 hover:bg-gray-300 text-gray-800 rounded-lg flex items-center gap-2"
          >
            <Download className="h-4 w-4" />
            Export
          </button>
          <label className="px-4 py-2 bg-gray-200 hover:bg-gray-300 text-gray-800 rounded-lg flex items-center gap-2 cursor-pointer">
            <Upload className="h-4 w-4" />
            Import
            <input type="file" accept=".json" onChange={handleImport} className="hidden" />
          </label>
          <button
            onClick={handleResetAll}
            className="px-4 py-2 bg-gradient-to-r from-blue-200 to-blue-300 hover:from-blue-300 hover:to-blue-400 text-blue-800 rounded-lg flex items-center gap-2"
          >
            <RefreshCw className="h-4 w-4" />
            Reset All
          </button>
        </div>
      </div>

      {systemStatus && (
        <div className="bg-blue-50 border-l-4 border-blue-400 p-4 mb-6 rounded">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-sm">
            <div>
              <span className="font-semibold text-blue-900">Default Model:</span>
              <span className="ml-2 text-blue-700">{systemStatus.default_model?.params?.model || 'N/A'}</span>
            </div>
            <div>
              <span className="font-semibold text-blue-900">Configured Modules:</span>
              <span className="ml-2 text-blue-700">{systemStatus.configured_modules}/{systemStatus.total_modules}</span>
            </div>
            <div>
              <span className="font-semibold text-blue-900">OpenAI Models:</span>
              <span className="ml-2 text-blue-700">{systemStatus.available_models?.openai || 0}</span>
            </div>
            <div>
              <span className="font-semibold text-blue-900">Claude Models:</span>
              <span className="ml-2 text-blue-700">{systemStatus.available_models?.claude || 0}</span>
            </div>
          </div>
        </div>
      )}

      {message.text && (
        <div className={`mb-6 border-l-4 p-4 rounded ${message.type === 'success' ? 'bg-green-50 border-green-400' : 'bg-red-50 border-red-400'}`}>
          <div className="flex items-center justify-between">
            <div className="flex items-center">
              {message.type === 'success' ? (
                <CheckCircle className="h-5 w-5 text-green-400 mr-3" />
              ) : (
                <AlertCircle className="h-5 w-5 text-red-400 mr-3" />
              )}
              <p className={`text-sm ${message.type === 'success' ? 'text-green-700' : 'text-red-700'}`}>
                {message.text}
              </p>
            </div>
            <button onClick={() => setMessage({ type: '', text: '' })} className="text-gray-400 hover:text-gray-600">
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>
      )}

      <div className="bg-white rounded-lg shadow-md">
        <div className="border-b border-gray-200">
          <div className="flex">
            <button
              onClick={() => setActiveTab('default')}
              className={`px-6 py-3 font-medium text-sm ${activeTab === 'default' ? 'border-b-2 border-primary text-primary' : 'text-gray-600 hover:text-gray-900'}`}
            >
              Default Configuration
            </button>
            <button
              onClick={() => setActiveTab('modules')}
              className={`px-6 py-3 font-medium text-sm ${activeTab === 'modules' ? 'border-b-2 border-primary text-primary' : 'text-gray-600 hover:text-gray-900'}`}
            >
              Module Configuration
            </button>
            <button
              onClick={() => setActiveTab('models')}
              className={`px-6 py-3 font-medium text-sm ${activeTab === 'models' ? 'border-b-2 border-primary text-primary' : 'text-gray-600 hover:text-gray-900'}`}
            >
              Available Models
            </button>
            <button
              onClick={() => setActiveTab('storage')}
              className={`px-6 py-3 font-medium text-sm ${activeTab === 'storage' ? 'border-b-2 border-primary text-primary' : 'text-gray-600 hover:text-gray-900'}`}
            >
              Storage Provider
            </button>
          </div>
        </div>

        <div className="p-6">
          {activeTab === 'default' && (
            <div className="space-y-6">
              {!defaultConfig && (
                <div className="flex items-center justify-center py-8">
                  <Loader className="animate-spin h-6 w-6 text-primary" />
                </div>
              )}
              {defaultConfig && (
                <>
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      Model Type
                    </label>
                    <select
                      className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
                      value={defaultConfig.model_type || 'openai'}
                      onChange={(e) => {
                        const newModelType = e.target.value
                        setDefaultConfig({
                          ...defaultConfig,
                          model_type: newModelType,
                          primary_model: newModelType === 'openai' ? (defaultConfig.primary_model || 'gpt-4-32k') : defaultConfig.primary_model,
                          claude_model_id: newModelType === 'claude' ? (defaultConfig.claude_model_id || '') : defaultConfig.claude_model_id
                        })
                      }}
                    >
                      <option value="openai">openai</option>
                      <option value="claude">claude</option>
                    </select>
                  </div>

                  {(defaultConfig.model_type === 'openai' || !defaultConfig.model_type) && (
                    <div>
                      <label className="block text-sm font-medium text-gray-700 mb-2">
                        OpenAI Model
                      </label>
                      <select
                        className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
                        value={defaultConfig.primary_model || 'gpt-4-32k'}
                        onChange={(e) => setDefaultConfig({ ...defaultConfig, primary_model: e.target.value })}
                      >
                        {availableModels.openai && availableModels.openai.length > 0 ? (
                          availableModels.openai.map((model) => (
                            <option key={model.model} value={model.model}>
                              {model.name}
                            </option>
                          ))
                        ) : (
                          <option value="gpt-4-32k">GPT-4-32K</option>
                        )}
                      </select>
                    </div>
                  )}

                  {defaultConfig.model_type === 'claude' && claudeConfig && (
                    <>
                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-2">
                          AWS Region
                        </label>
                        <select
                          className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
                          value={defaultConfig.aws_region || claudeConfig.default_region}
                          onChange={(e) => setDefaultConfig({ ...defaultConfig, aws_region: e.target.value })}
                        >
                          {claudeConfig.available_regions?.map((region) => (
                            <option key={region} value={region}>
                              {region}
                            </option>
                          ))}
                        </select>
                      </div>

                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-2">
                          Claude Model
                        </label>
                        <select
                          className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
                          value={defaultConfig.claude_model_id || ''}
                          onChange={(e) => setDefaultConfig({ ...defaultConfig, claude_model_id: e.target.value })}
                        >
                          <option value="">Select Claude model...</option>
                          {availableModels.claude?.map((model) => (
                            <option key={model.model} value={model.model}>
                              {model.name}
                            </option>
                          ))}
                        </select>
                      </div>

                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-2">
                          Max Tokens
                        </label>
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() => {
                              const current = defaultConfig.max_tokens || 3000
                              if (current > 0) {
                                setDefaultConfig({ ...defaultConfig, max_tokens: current - 100 })
                              }
                            }}
                            className="px-3 py-2 border border-gray-300 rounded-lg hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-primary"
                          >
                            -
                          </button>
                          <input
                            type="number"
                            className="flex-1 px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-center"
                            value={defaultConfig.max_tokens || 3000}
                            onChange={(e) => setDefaultConfig({ ...defaultConfig, max_tokens: parseInt(e.target.value) || 0 })}
                          />
                          <button
                            type="button"
                            onClick={() => {
                              const current = defaultConfig.max_tokens || 3000
                              setDefaultConfig({ ...defaultConfig, max_tokens: current + 100 })
                            }}
                            className="px-3 py-2 border border-gray-300 rounded-lg hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-primary"
                          >
                            +
                          </button>
                        </div>
                        <p className="mt-1 text-xs text-gray-500">Maximum number of tokens in the response</p>
                      </div>

                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-2">
                          Temperature
                        </label>
                        <div className="space-y-2">
                          <div className="text-center">
                            <span className="text-lg font-semibold text-gray-900">
                              {toNum(defaultConfig?.temperature).toFixed(2)}
                            </span>
                          </div>
                          <input
                            type="range"
                            min="0"
                            max="1"
                            step="0.01"
                            className="w-full h-2 bg-gray-200 rounded-lg appearance-none cursor-pointer accent-primary"
                            style={{
                              background: `linear-gradient(to right, #2563EB 0%, #2563EB ${toNum(defaultConfig?.temperature) * 100}%, #e5e7eb ${toNum(defaultConfig?.temperature) * 100}%, #e5e7eb 100%)`
                            }}
                            value={toNum(defaultConfig?.temperature)}
                            onChange={(e) => setDefaultConfig({ ...defaultConfig, temperature: parseFloat(e.target.value) })}
                          />
                        </div>
                        <p className="mt-1 text-xs text-gray-500">Controls randomness (0 = deterministic, 1 = very creative)</p>
                      </div>
                    </>
                  )}

                  {defaultConfig.model_type === 'openai' && (
                    <>
                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-2">
                          Max Tokens
                        </label>
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() => {
                              const current = defaultConfig.max_tokens || 2000
                              if (current > 0) {
                                setDefaultConfig({ ...defaultConfig, max_tokens: current - 100 })
                              }
                            }}
                            className="px-3 py-2 border border-gray-300 rounded-lg hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-primary"
                          >
                            -
                          </button>
                          <input
                            type="number"
                            className="flex-1 px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-center"
                            value={defaultConfig.max_tokens || 2000}
                            onChange={(e) => setDefaultConfig({ ...defaultConfig, max_tokens: parseInt(e.target.value) || 0 })}
                          />
                          <button
                            type="button"
                            onClick={() => {
                              const current = defaultConfig.max_tokens || 2000
                              setDefaultConfig({ ...defaultConfig, max_tokens: current + 100 })
                            }}
                            className="px-3 py-2 border border-gray-300 rounded-lg hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-primary"
                          >
                            +
                          </button>
                        </div>
                        <p className="mt-1 text-xs text-gray-500">Maximum number of tokens in the response</p>
                      </div>

                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-2">
                          Temperature
                        </label>
                        <div className="space-y-2">
                          <div className="text-center">
                            <span className="text-lg font-semibold text-gray-900">
                              {toNum(defaultConfig?.temperature).toFixed(2)}
                            </span>
                          </div>
                          <input
                            type="range"
                            min="0"
                            max="1"
                            step="0.01"
                            className="w-full h-2 bg-gray-200 rounded-lg appearance-none cursor-pointer accent-primary"
                            style={{
                              background: `linear-gradient(to right, #2563EB 0%, #2563EB ${toNum(defaultConfig?.temperature) * 100}%, #e5e7eb ${toNum(defaultConfig?.temperature) * 100}%, #e5e7eb 100%)`
                            }}
                            value={toNum(defaultConfig?.temperature)}
                            onChange={(e) => setDefaultConfig({ ...defaultConfig, temperature: parseFloat(e.target.value) })}
                          />
                        </div>
                        <p className="mt-1 text-xs text-gray-500">Controls randomness (0 = deterministic, 1 = very creative)</p>
                      </div>
                    </>
                  )}

                  <div className="flex gap-2">
                    <button
                      onClick={() => {
                        const modelType = defaultConfig.model_type || 'openai'
                        const modelParams = modelType === 'openai' ? {
                          model: defaultConfig.primary_model,
                          temperature: defaultConfig.temperature,
                          max_tokens: defaultConfig.max_tokens
                        } : {
                          model_id: defaultConfig.claude_model_id,
                          region_name: defaultConfig.aws_region || claudeConfig?.default_region || 'ap-south-1',
                          temperature: defaultConfig.temperature,
                          max_tokens: defaultConfig.max_tokens
                        }
                        handleTestConnection(modelType, modelParams)
                      }}
                      disabled={testing.default}
                      className="px-4 py-2 bg-gradient-to-r from-blue-300 to-blue-400 hover:from-blue-400 hover:to-blue-500 text-blue-800 rounded-lg flex items-center gap-2 disabled:opacity-50"
                    >
                      {testing.default ? (
                        <Loader className="animate-spin h-4 w-4" />
                      ) : (
                        <TestTube className="h-4 w-4" />
                      )}
                      Test Connection
                    </button>
                    <button
                      onClick={handleSaveDefault}
                      disabled={saving}
                      className="px-6 py-2 bg-gradient-to-r from-blue-200 to-blue-300 hover:from-blue-300 hover:to-blue-400 text-blue-800 rounded-lg font-medium disabled:opacity-50 flex items-center gap-2"
                    >
                      {saving ? (
                        <Loader className="animate-spin h-5 w-5" />
                      ) : (
                        <Save className="h-5 w-5" />
                      )}
                      Save Default Configuration
                    </button>
                  </div>
                </>
              )}
            </div>
          )}

          {activeTab === 'modules' && (
            <div>
              <div className="mb-4">
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Select Module
                </label>
                <select
                  className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
                  value={selectedModule || ''}
                  onChange={(e) => {
                    setSelectedModule(e.target.value)
                    if (e.target.value && !moduleConfigs[e.target.value]) {
                      loadModuleConfig(e.target.value)
                    }
                  }}
                >
                  <option value="">Select a module...</option>
                  {modules.map((module) => (
                    <option key={module} value={module}>
                      {module.replace(/_/g, ' ').replace(/\b\w/g, l => l.toUpperCase())}
                    </option>
                  ))}
                </select>
              </div>

              {selectedModule && moduleConfigs[selectedModule] && (
                <div className="space-y-6 border-t pt-6">
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      Model Type
                    </label>
                    <select
                      className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
                      value={moduleConfigs[selectedModule].type || 'openai'}
                      onChange={(e) => updateModuleConfig(selectedModule, 'type', e.target.value)}
                    >
                      <option value="openai">OpenAI</option>
                      <option value="claude">Claude (AWS Bedrock)</option>
                    </select>
                  </div>

                  {moduleConfigs[selectedModule].type === 'openai' && (
                    <>
                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-2">
                          Model
                        </label>
                        <select
                          className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
                          value={moduleConfigs[selectedModule].params?.model || 'gpt-4-32k'}
                          onChange={(e) => updateModuleParams(selectedModule, 'model', e.target.value)}
                        >
                          {availableModels.openai?.map((model) => (
                            <option key={model.model} value={model.model}>
                              {model.name}
                            </option>
                          ))}
                        </select>
                      </div>

                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-2">
                          Max Tokens
                        </label>
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() => {
                              const current = moduleConfigs[selectedModule].params?.max_tokens || 3000
                              if (current > 0) {
                                updateModuleParams(selectedModule, 'max_tokens', current - 100)
                              }
                            }}
                            className="px-3 py-2 border border-gray-300 rounded-lg hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-primary"
                          >
                            -
                          </button>
                          <input
                            type="number"
                            className="flex-1 px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-center"
                            value={moduleConfigs[selectedModule].params?.max_tokens || 3000}
                            onChange={(e) => updateModuleParams(selectedModule, 'max_tokens', parseInt(e.target.value) || 0)}
                          />
                          <button
                            type="button"
                            onClick={() => {
                              const current = moduleConfigs[selectedModule].params?.max_tokens || 3000
                              updateModuleParams(selectedModule, 'max_tokens', current + 100)
                            }}
                            className="px-3 py-2 border border-gray-300 rounded-lg hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-primary"
                          >
                            +
                          </button>
                        </div>
                      </div>

                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-2">
                          Temperature
                        </label>
                        <div className="space-y-2">
                          <div className="text-center">
                            <span className="text-lg font-semibold text-gray-900">
                              {toNum(moduleConfigs[selectedModule]?.params?.temperature).toFixed(2)}
                            </span>
                          </div>
                          <input
                            type="range"
                            min="0"
                            max="1"
                            step="0.01"
                            className="w-full h-2 bg-gray-200 rounded-lg appearance-none cursor-pointer accent-primary"
                            style={{
                              background: `linear-gradient(to right, #2563EB 0%, #2563EB ${toNum(moduleConfigs[selectedModule]?.params?.temperature) * 100}%, #e5e7eb ${toNum(moduleConfigs[selectedModule]?.params?.temperature) * 100}%, #e5e7eb 100%)`
                            }}
                            value={toNum(moduleConfigs[selectedModule]?.params?.temperature)}
                            onChange={(e) => updateModuleParams(selectedModule, 'temperature', parseFloat(e.target.value))}
                          />
                        </div>
                      </div>
                    </>
                  )}

                  {moduleConfigs[selectedModule].type === 'claude' && claudeConfig && (
                    <>
                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-2">
                          AWS Region
                        </label>
                        <select
                          className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
                          value={moduleConfigs[selectedModule].params?.region_name || claudeConfig.default_region}
                          onChange={(e) => updateModuleParams(selectedModule, 'region_name', e.target.value)}
                        >
                          {claudeConfig.available_regions?.map((region) => (
                            <option key={region} value={region}>
                              {region}
                            </option>
                          ))}
                        </select>
                      </div>

                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-2">
                          Claude Model
                        </label>
                        <select
                          className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
                          value={moduleConfigs[selectedModule].params?.model_id || ''}
                          onChange={(e) => updateModuleParams(selectedModule, 'model_id', e.target.value)}
                        >
                          <option value="">Select Claude model...</option>
                          {availableModels.claude?.map((model) => (
                            <option key={model.model} value={model.model}>
                              {model.model}
                            </option>
                          ))}
                        </select>
                      </div>

                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-2">
                          Max Tokens
                        </label>
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() => {
                              const current = moduleConfigs[selectedModule].params?.max_tokens || 3000
                              if (current > 0) {
                                updateModuleParams(selectedModule, 'max_tokens', current - 100)
                              }
                            }}
                            className="px-3 py-2 border border-gray-300 rounded-lg hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-primary"
                          >
                            -
                          </button>
                          <input
                            type="number"
                            className="flex-1 px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-center"
                            value={moduleConfigs[selectedModule].params?.max_tokens || 3000}
                            onChange={(e) => updateModuleParams(selectedModule, 'max_tokens', parseInt(e.target.value) || 0)}
                          />
                          <button
                            type="button"
                            onClick={() => {
                              const current = moduleConfigs[selectedModule].params?.max_tokens || 3000
                              updateModuleParams(selectedModule, 'max_tokens', current + 100)
                            }}
                            className="px-3 py-2 border border-gray-300 rounded-lg hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-primary"
                          >
                            +
                          </button>
                        </div>
                      </div>

                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-2">
                          Temperature
                        </label>
                        <div className="space-y-2">
                          <div className="text-center">
                            <span className="text-lg font-semibold text-gray-900">
                              {toNum(moduleConfigs[selectedModule]?.params?.temperature).toFixed(2)}
                            </span>
                          </div>
                          <input
                            type="range"
                            min="0"
                            max="1"
                            step="0.01"
                            className="w-full h-2 bg-gray-200 rounded-lg appearance-none cursor-pointer accent-primary"
                            style={{
                              background: `linear-gradient(to right, #2563EB 0%, #2563EB ${toNum(moduleConfigs[selectedModule]?.params?.temperature) * 100}%, #e5e7eb ${toNum(moduleConfigs[selectedModule]?.params?.temperature) * 100}%, #e5e7eb 100%)`
                            }}
                            value={toNum(moduleConfigs[selectedModule]?.params?.temperature)}
                            onChange={(e) => updateModuleParams(selectedModule, 'temperature', parseFloat(e.target.value))}
                          />
                        </div>
                      </div>
                    </>
                  )}

                  <div className="flex gap-2">
                    <button
                      onClick={() => handleTestConnection(
                        moduleConfigs[selectedModule].type,
                        moduleConfigs[selectedModule].params,
                        selectedModule
                      )}
                      disabled={testing[selectedModule]}
                      className="px-4 py-2 bg-gradient-to-r from-blue-300 to-blue-400 hover:from-blue-400 hover:to-blue-500 text-blue-800 rounded-lg flex items-center gap-2 disabled:opacity-50"
                    >
                      {testing[selectedModule] ? (
                        <Loader className="animate-spin h-4 w-4" />
                      ) : (
                        <TestTube className="h-4 w-4" />
                      )}
                      Test Connection
                    </button>
                    <button
                      onClick={() => handleSaveModule(selectedModule)}
                      disabled={saving}
                      className="px-6 py-2 bg-gradient-to-r from-blue-200 to-blue-300 hover:from-blue-300 hover:to-blue-400 text-blue-800 rounded-lg font-medium disabled:opacity-50 flex items-center gap-2"
                    >
                      {saving ? (
                        <Loader className="animate-spin h-5 w-5" />
                      ) : (
                        <Save className="h-5 w-5" />
                      )}
                      Save Module Configuration
                    </button>
                    <button
                      onClick={() => handleResetModule(selectedModule)}
                      className="px-4 py-2 bg-gradient-to-r from-blue-200 to-blue-300 hover:from-blue-300 hover:to-blue-400 text-blue-800 rounded-lg flex items-center gap-2"
                    >
                      <RefreshCw className="h-4 w-4" />
                      Reset to Default
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}

          {activeTab === 'models' && (
            <div className="space-y-6">
              <h3 className="text-xl font-semibold text-gray-800 mb-4">Available Models</h3>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                <div className="border border-gray-200 rounded-lg p-4">
                  <div className="flex items-center gap-2 mb-4">
                    <div className="w-6 h-6 bg-green-200 rounded flex items-center justify-center text-green-800 text-xs font-bold">O</div>
                    <h4 className="text-lg font-medium text-gray-700">OpenAI Models</h4>
                  </div>
                  {availableModels && availableModels.openai && Array.isArray(availableModels.openai) && availableModels.openai.length > 0 ? (
                    <div className="space-y-3">
                      {availableModels.openai.map((model, index) => (
                        <div key={index} className="p-4 bg-gray-50 rounded-lg border border-gray-200">
                          <div className="font-semibold text-gray-800 mb-2">{model?.name || 'Unknown Model'}</div>
                          {model?.description && (
                            <div className="text-sm text-gray-600 mb-2">
                              <span className="font-medium">Description:</span> {model.description}
                            </div>
                          )}
                          {model?.best_for && (
                            <div className="text-sm text-gray-700">
                              <span className="font-medium">Best for:</span> {model.best_for}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className="flex items-center justify-center py-4">
                      <p className="text-gray-500">Loading OpenAI models...</p>
                    </div>
                  )}
                </div>

                <div className="border border-gray-200 rounded-lg p-4">
                  <div className="flex items-center gap-2 mb-4">
                    <div className="w-6 h-6 bg-orange-500 rounded flex items-center justify-center text-white text-xs font-bold">C</div>
                    <h4 className="text-lg font-medium text-gray-700">Claude Models</h4>
                  </div>
                  {availableModels && availableModels.claude && Array.isArray(availableModels.claude) && availableModels.claude.length > 0 ? (
                    <div className="space-y-3">
                      {availableModels.claude.map((model, index) => (
                        <div key={index} className="p-4 bg-gray-50 rounded-lg border border-gray-200">
                          <div className="font-semibold text-gray-800 mb-2">{model?.name || 'Unknown Model'}</div>
                          {model?.description && (
                            <div className="text-sm text-gray-600 mb-2">
                              <span className="font-medium">Description:</span> {model.description}
                            </div>
                          )}
                          {model?.best_for && (
                            <div className="text-sm text-gray-700">
                              <span className="font-medium">Best for:</span> {model.best_for}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className="flex items-center justify-center py-4">
                      <p className="text-gray-500">Loading Claude models...</p>
                    </div>
                  )}
                </div>
              </div>

              <div className="mt-8 border-t border-gray-200 pt-6">
                <div className="flex items-center gap-2 mb-4">
                  <Lightbulb className="h-5 w-5 text-yellow-500" />
                  <h3 className="text-xl font-semibold text-gray-800">Recommendations</h3>
                </div>

                <div className="space-y-4">
                  <div className="bg-blue-50 border-l-4 border-blue-400 p-4 rounded">
                    <h4 className="font-semibold text-gray-800 mb-2">For Test Case Generation:</h4>
                    <ul className="list-disc list-inside space-y-1 text-sm text-gray-700">
                      <li>Use GPT 4 32K or Claude Sonnet 4.5 for complex scenarios</li>
                      <li>Use GPT 4 or Claude Sonnet 3 for standard test cases</li>
                      <li>Use GPT 3.5 Turbo or Claude Haiku for simple test cases</li>
                    </ul>
                  </div>

                  <div className="bg-green-50 border-l-4 border-green-400 p-4 rounded">
                    <h4 className="font-semibold text-gray-800 mb-2">For User Story Generation:</h4>
                    <ul className="list-disc list-inside space-y-1 text-sm text-gray-700">
                      <li>Use GPT 4 or Claude Sonnet 3 for detailed user stories</li>
                      <li>Use GPT 3.5 Turbo or Claude Haiku for simple stories</li>
                    </ul>
                  </div>

                  <div className="bg-purple-50 border-l-4 border-purple-400 p-4 rounded">
                    <h4 className="font-semibold text-gray-800 mb-2">For Jira Integration:</h4>
                    <ul className="list-disc list-inside space-y-1 text-sm text-gray-700">
                      <li>Use GPT 4 32K or Claude Sonnet 4.5 for complex issue processing</li>
                      <li>Use GPT 4 or Claude Sonnet 3 for standard integration</li>
                    </ul>
                  </div>

                  <div className="bg-orange-50 border-l-4 border-orange-400 p-4 rounded">
                    <h4 className="font-semibold text-gray-800 mb-2">For Similarity Analysis:</h4>
                    <ul className="list-disc list-inside space-y-1 text-sm text-gray-700">
                      <li>Use GPT 3.5 Turbo or Claude Haiku for fast analysis</li>
                      <li>Use GPT 4 or Claude Sonnet 3 for detailed analysis</li>
                    </ul>
                  </div>
                </div>
              </div>
            </div>
          )}

          {activeTab === 'storage' && (
            <div className="space-y-6">
              <h3 className="text-xl font-semibold text-gray-800 mb-4">Storage Provider Configuration</h3>

              {!storageProvider && (
                <div className="flex items-center justify-center py-8">
                  <Loader className="animate-spin h-6 w-6 text-primary" />
                </div>
              )}

              {storageProvider && (
                <>
                  <div className="space-y-4">
                    <div className="flex gap-6">
                      <label className="flex items-center gap-2 cursor-pointer">
                        <input
                          type="radio"
                          name="storage_provider"
                          value="azure"
                          checked={storageProvider.storage_provider === 'azure'}
                          onChange={(e) => setStorageProvider({
                            ...storageProvider,
                            storage_provider: e.target.value
                          })}
                          className="w-4 h-4 text-blue-600 focus:ring-blue-500"
                        />
                        <span className="text-gray-700 font-medium">azure</span>
                      </label>
                      <label className="flex items-center gap-2 cursor-pointer">
                        <input
                          type="radio"
                          name="storage_provider"
                          value="aws"
                          checked={storageProvider.storage_provider === 'aws'}
                          onChange={(e) => setStorageProvider({
                            ...storageProvider,
                            storage_provider: e.target.value
                          })}
                          className="w-4 h-4 text-blue-600 focus:ring-blue-500"
                        />
                        <span className="text-gray-700 font-medium">aws</span>
                      </label>
                    </div>

                    <div className="bg-green-50 border border-green-200 rounded-lg p-4 flex items-center gap-2">
                      <CheckCircle className="h-5 w-5 text-green-600" />
                      <span className="text-green-800 font-medium">
                        Selected: {storageProvider.storage_provider?.toUpperCase() || 'AZURE'} Storage Provider
                      </span>
                    </div>
                  </div>

                  <div className="space-y-4 border border-gray-200 rounded-lg p-4 bg-gray-50">
                    <h4 className="text-lg font-medium text-gray-700">Default OpenSearch Settings</h4>
                    <div>
                      <label className="block text-sm font-medium text-gray-700 mb-2">
                        Default OpenSearch Index
                      </label>
                      <div className="flex gap-2">
                        <select
                          className="flex-1 px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
                          value={defaultOpenSearchIndex}
                          onChange={(e) => setDefaultOpenSearchIndex(e.target.value)}
                        >
                          <option value="">Select Default Index</option>
                          {awsOptions?.opensearch_indexes?.map((index) => (
                            <option key={index} value={index}>
                              {index}
                            </option>
                          ))}
                        </select>
                        <button
                          onClick={handleSaveOpenSearchIndex}
                          disabled={savingIndex || !defaultOpenSearchIndex}
                          className="px-4 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-lg font-medium disabled:opacity-50 flex items-center gap-2"
                        >
                          {savingIndex ? (
                            <Loader className="animate-spin h-4 w-4" />
                          ) : (
                            <Save className="h-4 w-4" />
                          )}
                          Set Default
                        </button>
                      </div>
                      <p className="mt-1 text-xs text-gray-500">This index will be used as the default for all operations if not overridden.</p>
                    </div>
                  </div>

                  {storageProvider.storage_provider === 'aws' && (
                    <div className="space-y-4 border border-gray-200 rounded-lg p-4">
                      <h4 className="text-lg font-medium text-gray-700">AWS Configuration</h4>
                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-2">
                          Region
                        </label>
                        <select
                          className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
                          value={storageProvider.aws_config?.region || ''}
                          onChange={(e) => setStorageProvider({
                            ...storageProvider,
                            aws_config: {
                              ...storageProvider.aws_config,
                              region: e.target.value
                            }
                          })}
                        >
                          <option value="">Select Region</option>
                          {awsOptions?.regions?.map((region) => (
                            <option key={region} value={region}>
                              {region}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-2">
                          Bedrock Model
                        </label>
                        <select
                          className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
                          value={storageProvider.aws_config?.bedrock_model || ''}
                          onChange={(e) => setStorageProvider({
                            ...storageProvider,
                            aws_config: {
                              ...storageProvider.aws_config,
                              bedrock_model: e.target.value
                            }
                          })}
                        >
                          <option value="">Select Bedrock Model</option>
                          {awsOptions?.bedrock_models?.map((model) => (
                            <option key={model} value={model}>
                              {model}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-2">
                          OpenSearch Endpoint
                        </label>
                        <input
                          type="text"
                          className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
                          value={storageProvider.aws_config?.opensearch_endpoint || ''}
                          onChange={(e) => setStorageProvider({
                            ...storageProvider,
                            aws_config: {
                              ...storageProvider.aws_config,
                              opensearch_endpoint: e.target.value
                            }
                          })}
                          placeholder="https://..."
                        />
                      </div>
                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-2">
                          OpenSearch Index
                        </label>
                        <select
                          className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent"
                          value={storageProvider.aws_config?.opensearch_index || ''}
                          onChange={(e) => setStorageProvider({
                            ...storageProvider,
                            aws_config: {
                              ...storageProvider.aws_config,
                              opensearch_index: e.target.value
                            }
                          })}
                        >
                          <option value="">Select OpenSearch Index</option>
                          {awsOptions?.opensearch_indexes?.map((index) => (
                            <option key={index} value={index}>
                              {index}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>
                  )}

                  {storageProvider.storage_provider === 'azure' && (
                    <div className="space-y-4 border border-gray-200 rounded-lg p-4">
                      <div className="flex items-center gap-2 mb-4">
                        <Wrench className="h-5 w-5 text-gray-600" />
                        <h4 className="text-lg font-medium text-gray-700">Azure Configuration</h4>
                      </div>
                      <div className="bg-blue-50 border border-blue-200 rounded-lg p-4 flex items-start gap-2">
                        <Info className="h-5 w-5 text-blue-600 mt-0.5 flex-shrink-0" />
                        <p className="text-sm text-blue-800">
                          Azure configuration is managed through the existing Azure settings in the configuration file.
                        </p>
                      </div>
                    </div>
                  )}

                  <div className="flex gap-2">
                    <button
                      onClick={async () => {
                        setSaving(true)
                        try {
                          await apiService.updateStorageProvider(storageProvider)
                          setMessage({ type: 'success', text: 'Storage provider configuration saved successfully' })
                        } catch (err) {
                          setMessage({ type: 'error', text: 'Failed to save storage provider configuration' })
                        } finally {
                          setSaving(false)
                        }
                      }}
                      disabled={saving}
                      className="px-6 py-2 bg-blue-200 hover:bg-blue-300 text-blue-800 rounded-lg font-medium disabled:opacity-50 flex items-center gap-2"
                    >
                      {saving ? (
                        <Loader className="animate-spin h-5 w-5" />
                      ) : (
                        <Save className="h-5 w-5" />
                      )}
                      Save Storage Provider Configuration
                    </button>
                    <button
                      onClick={async () => {
                        const provider = storageProvider.storage_provider || 'azure'
                        console.log('Testing storage connection for:', provider)
                        setTesting({ ...testing, storage: true })
                        try {
                          const result = await apiService.testStorageConnection(provider)
                          console.log('Storage connection test result:', result)
                          if (result && result.success) {
                            setMessage({
                              type: 'success',
                              text: result.message || `${provider.toUpperCase()} storage connection test successful`
                            })
                          } else {
                            setMessage({
                              type: 'error',
                              text: result?.message || `${provider.toUpperCase()} storage connection test failed`
                            })
                          }
                        } catch (err) {
                          console.error('Storage connection test error:', err)
                          const errorMessage = err.response?.data?.detail || err.response?.data?.message || err.message || 'Storage connection test failed'
                          setMessage({ type: 'error', text: errorMessage })
                        } finally {
                          setTesting({ ...testing, storage: false })
                        }
                      }}
                      disabled={testing.storage || !storageProvider}
                      className="px-6 py-2 bg-gray-200 hover:bg-gray-300 text-gray-800 rounded-lg font-medium disabled:opacity-50 flex items-center gap-2"
                    >
                      {testing.storage ? (
                        <Loader className="animate-spin h-5 w-5" />
                      ) : (
                        <Wrench className="h-5 w-5" />
                      )}
                      Test Storage Connection
                    </button>
                  </div>
                </>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

export default ModelConfiguration
