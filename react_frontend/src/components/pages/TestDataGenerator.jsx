import { AlertCircle, BarChart3, Brain, CheckCircle, ChevronDown, ChevronRight, Copy, Download, Eye, FileText, FolderOpen, Info, Loader, Save, Search, Settings, Sparkles, Table, Tag, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { apiService } from '../../services/api'
import { exportToDocx } from '../../utils/wordExport'
import logger from '../../utils/logger'

function TestDataGenerator() {
  const [schema, setSchema] = useState('')
  const [recordCount, setRecordCount] = useState(10)
  const [exportFormat, setExportFormat] = useState('json')
  const [loading, setLoading] = useState(false)
  const [results, setResults] = useState(null)
  const [error, setError] = useState('')
  const [showTemplates, setShowTemplates] = useState(false)
  const [showPreview, setShowPreview] = useState(false)
  const [showAdvancedOptions, setShowAdvancedOptions] = useState(false)
  const [advancedOptions, setAdvancedOptions] = useState({
    dataValidation: false,
    uniqueConstraints: false,
    customPatterns: '',
    dataMasking: false,
    batchSize: 100,
    seedValue: '',
    locale: 'en-US',
    includeNulls: false,
    nullPercentage: 0,
    aiApiKey: '',
    generationMethod: 'auto',
    domainContext: '',
    enablePatternAnalysis: true,
    enableAiEnhancement: false,
    selectedUserStory: '',
    availableUserStories: []
  })
  const [testCasesData, setTestCasesData] = useState(null)
  const [fieldAnalysis, setFieldAnalysis] = useState(null)
  const [selectedFields, setSelectedFields] = useState([])
  const [fieldConfigs, setFieldConfigs] = useState({})
  const [expandedFields, setExpandedFields] = useState({})
  const [generatedEnhancedData, setGeneratedEnhancedData] = useState(null)
  const [showDebugInfo, setShowDebugInfo] = useState(false)
  const [generationStatus, setGenerationStatus] = useState('')

  const schemaTemplates = {
    user: {
      name: 'User Profile',
      schema: {
        id: "uuid",
        username: "string",
        email: "email",
        first_name: "string",
        last_name: "string",
        age: "integer",
        phone: "phone",
        address: "address",
        city: "string",
        country: "string",
        created_at: "datetime"
      }
    },
    ecommerce: {
      name: 'E-commerce Order',
      schema: {
        order_id: "uuid",
        customer_name: "string",
        customer_email: "email",
        product_name: "string",
        quantity: "integer",
        price: "float",
        total: "float",
        payment_method: "string",
        shipping_address: "address",
        order_date: "datetime",
        status: "string"
      }
    },
    employee: {
      name: 'Employee Record',
      schema: {
        employee_id: "string",
        full_name: "string",
        email: "email",
        department: "string",
        position: "string",
        salary: "float",
        hire_date: "date",
        manager: "string",
        office_location: "string",
        is_active: "boolean"
      }
    },
    product: {
      name: 'Product Catalog',
      schema: {
        product_id: "string",
        product_name: "string",
        description: "text",
        category: "string",
        price: "float",
        stock_quantity: "integer",
        sku: "string",
        manufacturer: "string",
        weight: "float",
        is_available: "boolean"
      }
    }
  }

  const useTemplate = (template) => {
    setSchema(JSON.stringify(template.schema, null, 2))
    setShowTemplates(false)
  }

  useEffect(() => {
    logger.info('TestDataGenerator page loaded', null, { component: 'TestDataGenerator.jsx', action: 'mount' })
    if (showAdvancedOptions) {
      loadAvailableUserStories()
    }
  }, [showAdvancedOptions])

  useEffect(() => {
    if (advancedOptions.selectedUserStory) {
      loadTestCases()
    }
  }, [advancedOptions.selectedUserStory])

  useEffect(() => {
    if (testCasesData && testCasesData.test_cases) {
      analyzeData()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [testCasesData])

  useEffect(() => {
    if (fieldAnalysis) {
      setSelectedFields(Object.keys(fieldAnalysis))
      const configs = {}
      Object.keys(fieldAnalysis).forEach(field => {
        configs[field] = {
          data_type: fieldAnalysis[field].data_type,
          rows: 100,
          existing_values: fieldAnalysis[field].values
        }
      })
      setFieldConfigs(configs)
    }
  }, [fieldAnalysis])

  const loadAvailableUserStories = async () => {
    setLoading(true)
    setError('')
    try {
      const response = await apiService.getUserStoriesFromFiles()
      if (response.success && response.user_stories && response.user_stories.length > 0) {
        setAdvancedOptions(prev => ({ ...prev, availableUserStories: response.user_stories }))
      } else {
        setAdvancedOptions(prev => ({ ...prev, availableUserStories: [] }))
        logger.warn('[UI] ERROR', { message: String('No user stories found in local JSON files') }, { component: 'TestDataGenerator.jsx' })
        setError('No user stories found in local JSON files')
      }
    } catch (err) {
      logger.error('Failed to load user stories:', { error: String(err) }, { component: 'TestDataGenerator.jsx' })
      logger.warn('[UI] ERROR', { message: String(err.response?.data?.detail || 'Failed to load user stories from files') }, { component: 'TestDataGenerator.jsx' })
      setError(err.response?.data?.detail || 'Failed to load user stories from files')
      setAdvancedOptions(prev => ({ ...prev, availableUserStories: [] }))
    } finally {
      setLoading(false)
    }
  }

  const loadTestCases = async () => {
    if (!advancedOptions.selectedUserStory) return

    setLoading(true)
    setError('')
    try {
      const userStoryId = advancedOptions.selectedUserStory
      const filename = `${userStoryId}_final_testcases_output.json`
      const response = await apiService.loadTestCases(filename)
      if (response.success) {
        setTestCasesData(response)
      } else {
        logger.warn('[UI] ERROR', { message: String('Failed to load test cases') }, { component: 'TestDataGenerator.jsx' })
        setError('Failed to load test cases')
      }
    } catch (err) {
      logger.warn('[UI] ERROR', { message: String(err.response?.data?.detail || 'Failed to load test cases') }, { component: 'TestDataGenerator.jsx' })
      setError(err.response?.data?.detail || 'Failed to load test cases')
    } finally {
      setLoading(false)
    }
  }

  const analyzeData = async () => {
    if (!testCasesData || !testCasesData.test_cases) return

    setLoading(true)
    try {
      const response = await apiService.analyzeTestData(testCasesData.test_cases)
      if (response.success) {
        setFieldAnalysis(response.field_analysis)
      }
    } catch (err) {
      logger.warn('[UI] ERROR', { message: String(err.response?.data?.detail || 'Failed to analyze test data') }, { component: 'TestDataGenerator.jsx' })
      setError(err.response?.data?.detail || 'Failed to analyze test data')
    } finally {
      setLoading(false)
    }
  }

  const handleGenerateEnhanced = async () => {
    logger.info('Generating enhanced test data', null, { component: 'TestDataGenerator.jsx', action: 'handleGenerateEnhanced' })
    if (selectedFields.length === 0) {
      logger.warn('[UI] ERROR', { message: String('Please select at least one field to generate data for') }, { component: 'TestDataGenerator.jsx' })
      setError('Please select at least one field to generate data for')
      return
    }

    if (!showAdvancedOptions) {
      logger.warn('[UI] ERROR', { message: String('Advanced Options must be visible to generate enhanced test data') }, { component: 'TestDataGenerator.jsx' })
      setError('Advanced Options must be visible to generate enhanced test data')
      return
    }

    setLoading(true)
    setError('')
    setGenerationStatus('')
    setResults(null)
    setShowPreview(false)
    try {
      const configsToSend = {}
      selectedFields.forEach(field => {
        if (fieldConfigs[field]) {
          configsToSend[field] = fieldConfigs[field]
        }
      })

      setGenerationStatus(`Generating ${selectedFields[0]} using ${advancedOptions.generationMethod} method....`)

      const response = await apiService.generateEnhancedTestData(configsToSend, recordCount, advancedOptions.domainContext)
      if (response.success) {
        setGeneratedEnhancedData(response)
        setGenerationStatus('')
      }
    } catch (err) {
      logger.warn('[UI] ERROR', { message: String(err.response?.data?.detail || 'Failed to generate enhanced test data') }, { component: 'TestDataGenerator.jsx' })
      setError(err.response?.data?.detail || 'Failed to generate enhanced test data')
      setGenerationStatus('')
    } finally {
      setLoading(false)
    }
  }

  const handleGenerate = async () => {
    logger.info('Generating test data', null, { component: 'TestDataGenerator.jsx', action: 'handleGenerate' })
    if (!schema.trim()) {
      logger.warn('[UI] ERROR', { message: String('Please enter a schema definition') }, { component: 'TestDataGenerator.jsx' })
      setError('Please enter a schema definition')
      return
    }

    if (showAdvancedOptions) {
      logger.warn('[UI] ERROR', { message: String('Please hide Advanced Options first to use the default generator') }, { component: 'TestDataGenerator.jsx' })
      setError('Please hide Advanced Options first to use the default generator')
      return
    }

    setLoading(true)
    setError('')
    setGeneratedEnhancedData(null)

    try {
      const response = await apiService.generateTestData({
        data_schema: schema,
        record_count: recordCount,
      })

      setResults(response)
      setShowPreview(true)
    } catch (err) {
      logger.warn('[UI] ERROR', { message: String(err.response?.data?.detail || 'Failed to generate test data') }, { component: 'TestDataGenerator.jsx' })
      setError(err.response?.data?.detail || 'Failed to generate test data')
    } finally {
      setLoading(false)
    }
  }

  const handleDownload = () => {
    if (!results) return

    let dataStr = ''
    let mimeType = ''
    let extension = ''

    switch (exportFormat) {
      case 'json':
        dataStr = JSON.stringify(results, null, 2)
        mimeType = 'application/json'
        extension = 'json'
        break
      case 'csv':
        // Convert to CSV
        if (results.test_data && results.test_data.length > 0) {
          const headers = Object.keys(results.test_data[0])
          const csvRows = [
            headers.join(','),
            ...results.test_data.map(row =>
              headers.map(header =>
                JSON.stringify(row[header] || '')
              ).join(',')
            )
          ]
          dataStr = csvRows.join('\n')
        }
        mimeType = 'text/csv'
        extension = 'csv'
        break
      case 'xml':
        // Convert to XML
        dataStr = '<?xml version="1.0" encoding="UTF-8"?>\n<data>\n'
        results.test_data?.forEach((item, index) => {
          dataStr += `  <record id="${index + 1}">\n`
          Object.entries(item).forEach(([key, value]) => {
            dataStr += `    <${key}>${value}</${key}>\n`
          })
          dataStr += '  </record>\n'
        })
        dataStr += '</data>'
        mimeType = 'application/xml'
        extension = 'xml'
        break
      case 'sql':
        // Convert to SQL INSERT statements
        if (results.test_data && results.test_data.length > 0) {
          const headers = Object.keys(results.test_data[0])
          dataStr = `-- Generated test data\n-- Table: test_data\n\n`
          results.test_data.forEach(row => {
            const values = headers.map(h => `'${row[h]}'`).join(', ')
            dataStr += `INSERT INTO test_data (${headers.join(', ')}) VALUES (${values});\n`
          })
        }
        mimeType = 'application/sql'
        extension = 'sql'
        break
    }

    const dataBlob = new Blob([dataStr], { type: mimeType })
    const url = URL.createObjectURL(dataBlob)
    const link = document.createElement('a')
    link.href = url
    link.download = `test-data-${new Date().toISOString().split('T')[0]}.${extension}`
    link.click()
    URL.revokeObjectURL(url)
  }

  const copyToClipboard = () => {
    const dataStr = JSON.stringify(results, null, 2)
    navigator.clipboard.writeText(dataStr)
    setError('')
  }

  const handleDownloadEnhancedCSV = () => {
    if (!generatedEnhancedData || !generatedEnhancedData.generated_data) return

    const fields = Object.keys(generatedEnhancedData.generated_data)
    const rowCount = generatedEnhancedData.generated_data[fields[0]]?.length || 0

    const headers = fields.join(',')
    const rows = []
    for (let i = 0; i < rowCount; i++) {
      const row = fields.map(field => {
        const value = generatedEnhancedData.generated_data[field][i]
        if (Array.isArray(value)) {
          return JSON.stringify(value)
        }
        return JSON.stringify(value)
      })
      rows.push(row.join(','))
    }

    const csvContent = [headers, ...rows].join('\n')
    const blob = new Blob([csvContent], { type: 'text/csv' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `enhanced_test_data_${new Date().toISOString().split('T')[0]}.csv`
    link.click()
    URL.revokeObjectURL(url)
  }

  const handleDownloadEnhancedJSON = () => {
    if (!generatedEnhancedData || !generatedEnhancedData.generated_data) return

    const fields = Object.keys(generatedEnhancedData.generated_data)
    const rowCount = generatedEnhancedData.generated_data[fields[0]]?.length || 0

    const records = []
    for (let i = 0; i < rowCount; i++) {
      const record = {}
      fields.forEach(field => {
        record[field] = generatedEnhancedData.generated_data[field][i]
      })
      records.push(record)
    }

    const jsonContent = JSON.stringify(records, null, 2)
    const blob = new Blob([jsonContent], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `enhanced_test_data_${new Date().toISOString().split('T')[0]}.json`
    link.click()
    URL.revokeObjectURL(url)
  }

  const handleDownloadEnhancedExcel = () => {
    if (!generatedEnhancedData || !generatedEnhancedData.generated_data) return

    try {
      const fields = Object.keys(generatedEnhancedData.generated_data)
      const rowCount = generatedEnhancedData.generated_data[fields[0]]?.length || 0

      let csvContent = ''
      csvContent += fields.join(',') + '\n'

      for (let i = 0; i < rowCount; i++) {
        const row = fields.map(field => {
          const value = generatedEnhancedData.generated_data[field][i]
          if (Array.isArray(value)) {
            return `"${JSON.stringify(value).replace(/"/g, '""')}"`
          }
          if (typeof value === 'string' && (value.includes(',') || value.includes('"') || value.includes('\n'))) {
            return `"${value.replace(/"/g, '""')}"`
          }
          return value
        })
        csvContent += row.join(',') + '\n'
      }

      const blob = new Blob(['\ufeff' + csvContent], { type: 'text/csv;charset=utf-8;' })
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `enhanced_test_data_${new Date().toISOString().split('T')[0]}.csv`
      link.click()
      URL.revokeObjectURL(url)
    } catch (err) {
      logger.error('Error downloading Excel:', { error: String(err) }, { component: 'TestDataGenerator.jsx' })
      logger.warn('[UI] ERROR', { message: String('Failed to download Excel file') }, { component: 'TestDataGenerator.jsx' })
      setError('Failed to download Excel file')
    }
  }

  const handleDownloadEnhancedWord = async () => {
    if (!generatedEnhancedData || !generatedEnhancedData.generated_data) return

    try {
      const fields = Object.keys(generatedEnhancedData.generated_data)
      const rowCount = generatedEnhancedData.generated_data[fields[0]]?.length || 0

      // Build sections for the document
      const sections = [
        {
          title: 'Summary',
          items: [
            { label: 'Total Records', value: rowCount },
            { label: 'Total Fields', value: fields.length },
            { label: 'Generation Method', value: advancedOptions.generationMethod },
            { label: 'Generated At', value: new Date().toLocaleString() }
          ]
        },
        {
          title: 'Fields',
          items: fields.map(f => f)
        }
      ]

      // Add data rows (first 100 rows max to avoid huge documents)
      const maxRows = Math.min(rowCount, 100)
      for (let i = 0; i < maxRows; i++) {
        const rowData = fields.map(field => {
          const value = generatedEnhancedData.generated_data[field][i]
          let displayValue = ''
          if (Array.isArray(value)) {
            displayValue = value.join(', ')
          } else {
            displayValue = String(value)
          }
          return { label: field, value: displayValue }
        })

        sections.push({
          title: `Record ${i + 1}`,
          items: rowData
        })
      }

      if (rowCount > 100) {
        sections.push({
          title: 'Note',
          content: `Only first 100 of ${rowCount} records shown. Download CSV or JSON for full data.`
        })
      }

      await exportToDocx(sections, `enhanced_test_data_${new Date().toISOString().split('T')[0]}`, 'Generated Test Data')
    } catch (err) {
      logger.error('Error downloading Word:', { error: String(err) }, { component: 'TestDataGenerator.jsx' })
      logger.warn('[UI] ERROR', { message: String('Failed to download Word file') }, { component: 'TestDataGenerator.jsx' })
      setError('Failed to download Word file')
    }
  }

  return (
    <div className="max-w-6xl mx-auto">
      <h2 className="text-3xl font-bold text-gray-800 mb-2">Test Data Generator</h2>
      <p className="text-gray-600 mb-6">Generate synthetic test data based on your schema:</p>

      {/* Action Buttons */}
      <div className="mb-4 flex gap-3">
        <button
          onClick={() => setShowTemplates(!showTemplates)}
          className="bg-gradient-to-r from-purple-200 to-purple-300 hover:from-purple-300 hover:to-purple-400 text-purple-800 px-4 py-2 rounded-lg font-medium transition-colors flex items-center gap-2"
        >
          <Sparkles className="h-5 w-5" />
          {showTemplates ? 'Hide Templates' : 'Show Templates'}
        </button>
        <button
          onClick={() => {
            if (showAdvancedOptions) {
              setGeneratedEnhancedData(null)
              setTestCasesData(null)
              setFieldAnalysis(null)
              setSelectedFields([])
              setFieldConfigs({})
              setGenerationStatus('')
              setError('')
              setAdvancedOptions(prev => ({ ...prev, selectedUserStory: '', availableUserStories: [] }))
            }
            setShowAdvancedOptions(!showAdvancedOptions)
          }}
          className="bg-gradient-to-r from-blue-200 to-blue-300 hover:from-blue-300 hover:to-blue-400 text-blue-800 px-4 py-2 rounded-lg font-medium transition-colors flex items-center gap-2"
        >
          <Settings className="h-5 w-5" />
          {showAdvancedOptions ? 'Hide Advanced Options' : 'Advanced Options'}
        </button>
      </div>

      {/* Templates Grid */}
      {showTemplates && (
        <div className="bg-white rounded-lg shadow-md p-6 mb-6">
          <h3 className="font-semibold text-gray-800 mb-4">Choose a Template</h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {Object.entries(schemaTemplates).map(([key, template]) => (
              <div
                key={key}
                onClick={() => useTemplate(template)}
                className="border-2 border-gray-200 rounded-lg p-4 cursor-pointer hover:border-primary hover:bg-primary-light transition-colors"
              >
                <h4 className="font-semibold text-gray-800 mb-2">{template.name}</h4>
                <div className="text-xs text-gray-600 space-y-1">
                  {Object.keys(template.schema).slice(0, 5).map(field => (
                    <div key={field}>• {field}</div>
                  ))}
                  {Object.keys(template.schema).length > 5 && (
                    <div className="text-primary">+ {Object.keys(template.schema).length - 5} more fields</div>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Advanced Options Panel */}
      {showAdvancedOptions && (
        <div className="bg-white rounded-lg shadow-lg p-6 mb-6">
          <div className="flex items-center justify-between mb-6">
            <h3 className="text-xl font-bold text-gray-800">Test Data Generator</h3>
            <button
              onClick={() => setShowAdvancedOptions(false)}
              className="text-gray-500 hover:text-gray-700 transition-colors"
            >
              <X className="h-5 w-5" />
            </button>
          </div>

          {error && (
            <div className="mb-6 bg-red-50 border-l-4 border-red-400 p-4">
              <div className="flex">
                <AlertCircle className="h-5 w-5 text-red-400" />
                <p className="ml-3 text-sm text-red-700">{error}</p>
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            {/* Left Column */}
            <div className="lg:col-span-2 space-y-6">
              {/* Select User Story */}
              <div className="bg-white rounded-lg border border-gray-200 p-4">
                <h4 className="font-semibold text-gray-700 mb-4 flex items-center gap-2">
                  <FolderOpen className="h-5 w-5 text-blue-600" />
                  Select User Story
                </h4>

                <div className="mb-3">
                  <button
                    onClick={() => setShowDebugInfo(!showDebugInfo)}
                    className="text-sm text-gray-600 hover:text-gray-800 flex items-center gap-1"
                  >
                    {showDebugInfo ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                    Debug Information
                  </button>
                  {showDebugInfo && (
                    <div className="mt-2 p-3 bg-gray-50 rounded text-xs text-gray-600">
                      <p>Looking for test cases in: backend/jsonfiles/final_test_cases_jsons/</p>
                      <p>Available user stories count: {advancedOptions.availableUserStories.length}</p>
                    </div>
                  )}
                </div>

                <div>
                  <label className="block text-sm text-gray-700 mb-2">Choose a User Story:</label>
                  <select
                    value={advancedOptions.selectedUserStory}
                    onChange={(e) => {
                      setAdvancedOptions({ ...advancedOptions, selectedUserStory: e.target.value })
                      setTestCasesData(null)
                      setFieldAnalysis(null)
                    }}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
                    disabled={loading}
                  >
                    <option value="">Choose a user story...</option>
                    {advancedOptions.availableUserStories.map((story) => (
                      <option key={story.Key} value={story.Key}>
                        {story.Key} - {story.Summary || 'No description'}
                      </option>
                    ))}
                  </select>
                </div>

                {testCasesData && testCasesData.test_cases && (
                  <div className="mt-3 bg-green-50 border border-green-200 rounded p-3 flex items-center gap-2">
                    <CheckCircle className="h-5 w-5 text-green-600" />
                    <span className="text-sm text-green-700">
                      Loaded {testCasesData.test_cases.length} test cases from {advancedOptions.selectedUserStory}
                    </span>
                  </div>
                )}
              </div>

              {/* Test Data Analysis */}
              {fieldAnalysis && (
                <>
                  <div className="bg-white rounded-lg border border-gray-200 p-4">
                    <h4 className="font-semibold text-gray-700 mb-4 flex items-center gap-2">
                      <Search className="h-5 w-5 text-blue-600" />
                      Test Data Analysis
                    </h4>
                    <div className="bg-green-50 border border-green-200 rounded p-3 flex items-center gap-2">
                      <CheckCircle className="h-5 w-5 text-green-600" />
                      <span className="text-sm text-green-700">
                        Found {Object.keys(fieldAnalysis).length} test data fields
                      </span>
                    </div>
                  </div>

                  {/* Field Analysis */}
                  <div className="bg-white rounded-lg border border-gray-200 p-4">
                    <h4 className="font-semibold text-gray-700 mb-4 flex items-center gap-2">
                      <BarChart3 className="h-5 w-5 text-blue-600" />
                      Field Analysis
                    </h4>
                    <div className="space-y-2">
                      {Object.entries(fieldAnalysis).map(([field, analysis]) => (
                        <div key={field} className="border border-gray-200 rounded p-3">
                          <button
                            onClick={() => setExpandedFields(prev => ({ ...prev, [field]: !prev[field] }))}
                            className="w-full flex items-center justify-between text-left"
                          >
                            <div className="flex items-center gap-2">
                              <FileText className="h-4 w-4 text-gray-500" />
                              <span className="font-medium text-gray-700">{field}</span>
                              <span className="text-sm text-gray-500">({analysis.data_type})</span>
                            </div>
                            {expandedFields[field] ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                          </button>
                          {expandedFields[field] && (
                            <div className="mt-3 grid grid-cols-3 gap-4 text-sm">
                              <div>
                                <span className="text-gray-600">Total Values:</span>
                                <span className="ml-2 font-medium">{analysis.count}</span>
                              </div>
                              <div>
                                <span className="text-gray-600">Unique Values:</span>
                                <span className="ml-2 font-medium">{analysis.unique_count}</span>
                              </div>
                              <div>
                                <span className="text-gray-600">Data Type:</span>
                                <span className="ml-2 font-medium">{analysis.data_type}</span>
                              </div>
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>

                  {/* Data Generation Configuration */}
                  <div className="bg-white rounded-lg border border-gray-200 p-4">
                    <h4 className="font-semibold text-gray-700 mb-4 flex items-center gap-2">
                      <Settings className="h-5 w-5 text-blue-600" />
                      Data Generation Configuration
                    </h4>
                    <div className="mb-3">
                      <label className="block text-sm text-gray-700 mb-2">Select fields to generate data for:</label>
                      <div className="flex flex-wrap gap-2">
                        {Object.keys(fieldAnalysis).map(field => (
                          <button
                            key={field}
                            onClick={() => {
                              if (selectedFields.includes(field)) {
                                setSelectedFields(prev => prev.filter(f => f !== field))
                              } else {
                                setSelectedFields(prev => [...prev, field])
                              }
                            }}
                            className={`px-3 py-1 rounded flex items-center gap-2 text-sm ${selectedFields.includes(field)
                              ? 'bg-red-100 text-red-700 border border-red-300'
                              : 'bg-gray-100 text-gray-700 border border-gray-300'
                              }`}
                          >
                            <Tag className="h-3 w-3" />
                            {field}
                            {selectedFields.includes(field) && (
                              <X className="h-3 w-3" onClick={(e) => {
                                e.stopPropagation()
                                setSelectedFields(prev => prev.filter(f => f !== field))
                              }} />
                            )}
                          </button>
                        ))}
                      </div>
                    </div>
                  </div>

                  {/* Generation Settings (Field Specific) */}
                  {selectedFields.length > 0 && (
                    <div className="bg-white rounded-lg border border-gray-200 p-4">
                      <h4 className="font-semibold text-gray-700 mb-4 flex items-center gap-2">
                        <Settings className="h-5 w-5 text-blue-600" />
                        Generation Settings
                      </h4>
                      <div className="space-y-3">
                        {selectedFields.map(field => (
                          <div key={field} className="border border-gray-200 rounded p-3">
                            <button
                              onClick={() => setExpandedFields(prev => ({ ...prev, [`config_${field}`]: !prev[`config_${field}`] }))}
                              className="w-full flex items-center justify-between text-left"
                            >
                              <div className="flex items-center gap-2">
                                <Settings className="h-4 w-4 text-gray-500" />
                                <span className="font-medium text-gray-700">Configure {field}</span>
                              </div>
                              {expandedFields[`config_${field}`] ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                            </button>
                            {expandedFields[`config_${field}`] && fieldConfigs[field] && (
                              <div className="mt-3 grid grid-cols-2 gap-4">
                                <div>
                                  <label className="block text-sm text-gray-700 mb-1">Data Type</label>
                                  <select
                                    value={fieldConfigs[field].data_type}
                                    onChange={(e) => setFieldConfigs(prev => ({
                                      ...prev,
                                      [field]: { ...prev[field], data_type: e.target.value }
                                    }))}
                                    className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm"
                                  >
                                    <option value="string">string</option>
                                    <option value="email">email</option>
                                    <option value="phone">phone</option>
                                    <option value="date">date</option>
                                    <option value="number">number</option>
                                    <option value="boolean">boolean</option>
                                    <option value="list">list</option>
                                    <option value="object">object</option>
                                  </select>
                                </div>
                                <div>
                                  <label className="block text-sm text-gray-700 mb-1">Number of rows</label>
                                  <input
                                    type="number"
                                    min="1"
                                    max="10000"
                                    value={fieldConfigs[field].rows}
                                    onChange={(e) => setFieldConfigs(prev => ({
                                      ...prev,
                                      [field]: { ...prev[field], rows: parseInt(e.target.value) || 100 }
                                    }))}
                                    className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm"
                                  />
                                </div>
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                      <button
                        onClick={handleGenerateEnhanced}
                        disabled={loading || selectedFields.length === 0}
                        className="mt-4 w-full bg-gradient-to-r from-blue-200 to-blue-300 hover:from-blue-300 hover:to-blue-400 text-blue-800 px-6 py-3 rounded-lg font-medium disabled:opacity-50 disabled:cursor-not-allowed transition-all flex items-center justify-center"
                      >
                        {loading ? (
                          <>
                            <Loader className="animate-spin h-5 w-5 mr-2" />
                            Generating Enhanced Test Data...
                          </>
                        ) : (
                          <>
                            <Sparkles className="h-5 w-5 mr-2" />
                            Generate Enhanced Test Data
                          </>
                        )}
                      </button>
                    </div>
                  )}

                  {/* Generation Status */}
                  {loading && generationStatus && (
                    <div className="bg-white rounded-lg border border-gray-200 p-4 mt-6">
                      <p className="text-sm text-gray-700">{generationStatus}</p>
                    </div>
                  )}

                  {/* Generated Test Data Display */}
                  {generatedEnhancedData && generatedEnhancedData.generated_data && (
                    <div className="bg-white rounded-lg border border-gray-200 p-4 mt-6">
                      <div className="mb-4 bg-green-50 border border-green-200 rounded p-3 flex items-center gap-2">
                        <CheckCircle className="h-5 w-5 text-green-600" />
                        <span className="text-sm text-green-700 font-medium">
                          Generated test data for {generatedEnhancedData.field_count} fields!
                        </span>
                      </div>

                      <div className="mb-6">
                        <h4 className="font-semibold text-gray-700 mb-4 flex items-center gap-2">
                          <Table className="h-5 w-5 text-blue-600" />
                          Generated Test Data
                        </h4>
                        <div className="overflow-x-auto border border-gray-200 rounded">
                          <table className="min-w-full divide-y divide-gray-200">
                            <thead className="bg-gray-50">
                              <tr>
                                <th className="px-4 py-3 text-left text-xs font-medium text-gray-700 uppercase tracking-wider"></th>
                                {Object.keys(generatedEnhancedData.generated_data).map(field => (
                                  <th key={field} className="px-4 py-3 text-left text-xs font-medium text-gray-700 uppercase tracking-wider">
                                    {field}
                                  </th>
                                ))}
                              </tr>
                            </thead>
                            <tbody className="bg-white divide-y divide-gray-200">
                              {Array.from({ length: Math.min(10, generatedEnhancedData.record_count) }).map((_, idx) => {
                                const displayIdx = idx + 1
                                return (
                                  <tr key={idx} className="hover:bg-gray-50">
                                    <td className="px-4 py-3 text-sm text-gray-500 font-medium">{displayIdx}</td>
                                    {Object.keys(generatedEnhancedData.generated_data).map(field => (
                                      <td key={field} className="px-4 py-3 text-sm text-gray-900">
                                        {Array.isArray(generatedEnhancedData.generated_data[field][idx]) ? (
                                          <div className="flex flex-wrap gap-1">
                                            {generatedEnhancedData.generated_data[field][idx].map((item, itemIdx) => (
                                              <span
                                                key={itemIdx}
                                                className="px-2 py-1 bg-gray-100 text-gray-700 rounded text-xs border border-gray-200"
                                              >
                                                {String(item)}
                                              </span>
                                            ))}
                                          </div>
                                        ) : (
                                          String(generatedEnhancedData.generated_data[field][idx])
                                        )}
                                      </td>
                                    ))}
                                  </tr>
                                )
                              })}
                            </tbody>
                          </table>
                        </div>
                      </div>

                      <div className="mb-6">
                        <h4 className="font-semibold text-gray-700 mb-4 flex items-center gap-2">
                          <BarChart3 className="h-5 w-5 text-blue-600" />
                          Enhanced Generation Statistics
                        </h4>
                        <div className="grid grid-cols-5 gap-4 mb-4">
                          <div className="bg-blue-50 border border-blue-200 rounded-lg p-4 text-center">
                            <div className="text-2xl font-bold text-blue-700">
                              {generatedEnhancedData.record_count}
                            </div>
                            <div className="text-xs text-blue-600 font-medium mt-1">Total Rows</div>
                          </div>
                          <div className="bg-purple-50 border border-purple-200 rounded-lg p-4 text-center">
                            <div className="text-2xl font-bold text-purple-700">
                              {generatedEnhancedData.field_count}
                            </div>
                            <div className="text-xs text-purple-600 font-medium mt-1">Total Fields</div>
                          </div>
                          <div className="bg-green-50 border border-green-200 rounded-lg p-4 text-center">
                            <div className="text-lg font-bold text-green-700">
                              {advancedOptions.generationMethod}
                            </div>
                            <div className="text-xs text-green-600 font-medium mt-1">Generation Method</div>
                          </div>
                          <div className="bg-red-50 border border-red-200 rounded-lg p-4 text-center">
                            <div className="text-lg font-bold text-red-700 flex items-center justify-center gap-1">
                              {advancedOptions.aiApiKey && advancedOptions.enableAiEnhancement ? (
                                <>
                                  <CheckCircle className="h-4 w-4" />
                                  AI Enhanced
                                </>
                              ) : (
                                <>
                                  <X className="h-4 w-4" />
                                  Standard
                                </>
                              )}
                            </div>
                            <div className="text-xs text-red-600 font-medium mt-1">AI Status</div>
                          </div>
                          <div className="bg-orange-50 border border-orange-200 rounded-lg p-4 text-center">
                            <div className="text-lg font-bold text-orange-700 flex items-center justify-center gap-1">
                              {advancedOptions.domainContext ? (
                                <>
                                  <CheckCircle className="h-4 w-4" />
                                  Provided
                                </>
                              ) : (
                                <>
                                  <X className="h-4 w-4" />
                                  None
                                </>
                              )}
                            </div>
                            <div className="text-xs text-orange-600 font-medium mt-1">Context</div>
                          </div>
                        </div>
                        {advancedOptions.generationMethod === 'auto' && (
                          <div className="bg-blue-50 border border-blue-200 rounded p-3 flex items-start gap-2">
                            <Info className="h-4 w-4 text-blue-600 mt-0.5" />
                            <span className="text-sm text-blue-700">
                              Auto-selected generation method based on available data and context
                            </span>
                          </div>
                        )}
                      </div>

                      <div>
                        <h4 className="font-semibold text-gray-700 mb-4 flex items-center gap-2">
                          <Save className="h-5 w-5 text-blue-600" />
                          Export Options
                        </h4>
                        <div className="grid grid-cols-2 gap-4">
                          <button
                            onClick={handleDownloadEnhancedExcel}
                            className="flex items-center justify-center gap-2 px-4 py-3 bg-green-200 hover:bg-green-300 text-green-800 rounded-lg font-medium transition-colors"
                          >
                            <Download className="h-5 w-5" />
                            Download Excel
                          </button>
                          <button
                            onClick={handleDownloadEnhancedWord}
                            className="flex items-center justify-center gap-2 px-4 py-3 bg-blue-200 hover:bg-blue-300 text-blue-800 rounded-lg font-medium transition-colors"
                          >
                            <Download className="h-5 w-5" />
                            Download Word
                          </button>
                          <button
                            onClick={handleDownloadEnhancedCSV}
                            className="flex items-center justify-center gap-2 px-4 py-3 bg-blue-500 hover:bg-blue-600 text-white rounded-lg font-medium transition-colors"
                          >
                            <FileText className="h-5 w-5" />
                            Download CSV
                          </button>
                          <button
                            onClick={handleDownloadEnhancedJSON}
                            className="flex items-center justify-center gap-2 px-4 py-3 bg-green-500 hover:bg-green-600 text-white rounded-lg font-medium transition-colors"
                          >
                            <FileText className="h-5 w-5" />
                            Download JSON
                          </button>
                        </div>
                      </div>
                    </div>
                  )}
                </>
              )}
            </div>

            {/* Right Column */}
            <div className="lg:col-span-1 space-y-6">
              {/* AI Configuration */}
              <div className="bg-white rounded-lg border border-gray-200 p-4">
                <h4 className="font-semibold text-gray-700 mb-4 flex items-center gap-2">
                  <Brain className="h-5 w-5 text-blue-600" />
                  AI Configuration
                </h4>
                <div>
                  <label className="block text-sm text-gray-700 mb-2">OpenAI API Key (Optional)</label>
                  <div className="relative">
                    <input
                      type="password"
                      value={advancedOptions.aiApiKey}
                      onChange={(e) => setAdvancedOptions({ ...advancedOptions, aiApiKey: e.target.value })}
                      placeholder="Enter your OpenAI API key"
                      className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent font-mono text-sm"
                    />
                  </div>
                  {!advancedOptions.aiApiKey && (
                    <div className="mt-2 bg-blue-50 border border-blue-200 rounded p-2 flex items-start gap-2">
                      <Info className="h-4 w-4 text-blue-600 mt-0.5" />
                      <span className="text-xs text-blue-700">AI features disabled without API key</span>
                    </div>
                  )}
                </div>
              </div>

              {/* Generation Settings (Global) */}
              <div className="bg-white rounded-lg border border-gray-200 p-4">
                <h4 className="font-semibold text-gray-700 mb-4 flex items-center gap-2">
                  <Settings className="h-5 w-5 text-blue-600" />
                  Generation Settings
                </h4>
                <div className="space-y-4">
                  <div>
                    <label className="block text-sm text-gray-700 mb-2">Generation Method</label>
                    <select
                      value={advancedOptions.generationMethod}
                      onChange={(e) => setAdvancedOptions({ ...advancedOptions, generationMethod: e.target.value })}
                      className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
                    >
                      <option value="auto">auto</option>
                      <option value="ai_enhanced">ai_enhanced</option>
                      <option value="pattern_based">pattern_based</option>
                      <option value="statistical">statistical</option>
                      <option value="template_based">template_based</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-sm text-gray-700 mb-2">Domain Context (Optional)</label>
                    <textarea
                      value={advancedOptions.domainContext}
                      onChange={(e) => setAdvancedOptions({ ...advancedOptions, domainContext: e.target.value })}
                      placeholder="e.g., e-commerce, user management, financial system"
                      rows="3"
                      className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent text-sm"
                    />
                  </div>
                  <div className="border-t pt-3">
                    <button
                      onClick={() => setExpandedFields(prev => ({ ...prev, advancedOptions: !prev.advancedOptions }))}
                      className="w-full flex items-center justify-between text-sm text-gray-700"
                    >
                      <span className="flex items-center gap-2">
                        <Settings className="h-4 w-4" />
                        Advanced Options
                      </span>
                      {expandedFields.advancedOptions ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                    </button>
                  </div>
                </div>
              </div>

              {/* Method Info */}
              <div className="bg-white rounded-lg border border-gray-200 p-4">
                <h4 className="font-semibold text-gray-700 mb-4 flex items-center gap-2">
                  <BarChart3 className="h-5 w-5 text-blue-600" />
                  Method Info
                </h4>
                <div className="bg-blue-50 border border-blue-200 rounded p-3 flex items-start gap-2">
                  <Info className="h-4 w-4 text-blue-600 mt-0.5" />
                  <span className="text-sm text-blue-700">
                    {advancedOptions.generationMethod === 'auto' && 'Auto selects best method'}
                    {advancedOptions.generationMethod === 'ai_enhanced' && 'AI-enhanced generation with GPT-4'}
                    {advancedOptions.generationMethod === 'pattern_based' && 'Pattern-based generation from existing data'}
                    {advancedOptions.generationMethod === 'statistical' && 'Statistical generation using mathematical models'}
                    {advancedOptions.generationMethod === 'template_based' && 'Template-based generation for domain-specific data'}
                  </span>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {!showAdvancedOptions && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Input Section */}
          <div className="lg:col-span-2 space-y-6">
            <div className="bg-white rounded-lg shadow-md p-6">
              <div className="mb-6">
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Schema Definition <span className="text-blue-500">*</span>
                </label>
                <textarea
                  className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent resize-none font-mono text-sm text-gray-900 bg-white placeholder-gray-400"
                  rows="16"
                  placeholder={`Enter your schema (JSON format):
{
  "name": "string",
  "email": "email",
  "age": "integer",
  "city": "string",
  "is_active": "boolean"
}

Supported types:
string, integer, float, boolean, email, phone, 
address, date, datetime, uuid, text`}
                  value={schema}
                  onChange={(e) => setSchema(e.target.value)}
                />
              </div>

              <div className="mb-6">
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Number of Records
                </label>
                <input
                  type="number"
                  className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white"
                  min="1"
                  max="1000"
                  value={recordCount}
                  onChange={(e) => setRecordCount(parseInt(e.target.value))}
                />
                <p className="text-xs text-gray-500 mt-1">Max: 1000 records</p>
              </div>

              {error && (
                <div className="mb-6 bg-red-50 border-l-4 border-red-400 p-4">
                  <div className="flex">
                    <AlertCircle className="h-5 w-5 text-red-400" />
                    <p className="ml-3 text-sm text-red-700">{error}</p>
                  </div>
                </div>
              )}

              <button
                onClick={handleGenerate}
                disabled={loading}
                className="w-full bg-gradient-to-r from-blue-200 to-blue-300 hover:from-blue-300 hover:to-blue-400 text-blue-800 px-6 py-3 rounded-lg font-medium disabled:opacity-50 disabled:cursor-not-allowed transition-all flex items-center justify-center"
              >
                {loading ? (
                  <>
                    <Loader className="animate-spin h-5 w-5 mr-2" />
                    Generating Test Data...
                  </>
                ) : (
                  <>
                    <Sparkles className="h-5 w-5 mr-2" />
                    Generate Test Data
                  </>
                )}
              </button>
            </div>
          </div>

          {/* Export Options */}
          <div className="lg:col-span-1">
            <div className="bg-white rounded-lg shadow-md p-6 sticky top-6">
              <h3 className="font-semibold text-gray-800 mb-4">
                Export Format
              </h3>

              <div className="space-y-3 mb-6">
                {[
                  { value: 'json', label: 'JSON', desc: 'Machine-readable' },
                  { value: 'csv', label: 'CSV', desc: 'Spreadsheet format' },
                  { value: 'xml', label: 'XML', desc: 'Markup format' },
                  { value: 'sql', label: 'SQL', desc: 'Database inserts' }
                ].map((format) => (
                  <label
                    key={format.value}
                    className={`flex items-start p-3 border-2 rounded-lg cursor-pointer transition-colors ${exportFormat === format.value
                      ? 'border-primary bg-primary-light'
                      : 'border-gray-200 hover:border-gray-300'
                      }`}
                  >
                    <input
                      type="radio"
                      name="format"
                      value={format.value}
                      checked={exportFormat === format.value}
                      onChange={(e) => setExportFormat(e.target.value)}
                      className="mt-1"
                    />
                    <div className="ml-3">
                      <div className="font-medium text-gray-800">{format.label}</div>
                      <div className="text-xs text-gray-600">{format.desc}</div>
                    </div>
                  </label>
                ))}
              </div>

              <button
                onClick={handleDownload}
                disabled={!results}
                className="w-full bg-blue-500 hover:bg-blue-600 text-white px-4 py-3 rounded-lg font-medium transition-colors disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center"
              >
                <Download className="h-5 w-5 mr-2" />
                Download Data
              </button>

              <button
                onClick={copyToClipboard}
                disabled={!results}
                className="w-full mt-3 bg-gray-500 hover:bg-gray-600 text-white px-4 py-3 rounded-lg font-medium transition-colors disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center"
              >
                <Copy className="h-5 w-5 mr-2" />
                Copy to Clipboard
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Results Preview */}
      {!showAdvancedOptions && results && showPreview && (
        <div className="mt-6 bg-white rounded-lg shadow-md p-6">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center">
              <CheckCircle className="h-6 w-6 text-green-500 mr-2" />
              <h3 className="text-xl font-bold text-gray-800">Data Generated Successfully!</h3>
            </div>
            <button
              onClick={() => setShowPreview(false)}
              className="text-gray-500 hover:text-gray-700"
            >
              <Eye className="h-5 w-5" />
            </button>
          </div>

          {/* Stats */}
          <div className="grid grid-cols-3 gap-4 mb-6">
            <div className="bg-blue-50 border border-blue-200 rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-blue-700">
                {results.test_data?.length || 0}
              </div>
              <div className="text-xs text-blue-600 font-medium">Records Generated</div>
            </div>
            <div className="bg-purple-50 border border-purple-200 rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-purple-700">
                {results.test_data?.[0] ? Object.keys(results.test_data[0]).length : 0}
              </div>
              <div className="text-xs text-purple-600 font-medium">Fields Per Record</div>
            </div>
            <div className="bg-green-50 border border-green-200 rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-green-700">
                {exportFormat.toUpperCase()}
              </div>
              <div className="text-xs text-green-600 font-medium">Export Format</div>
            </div>
          </div>

          {/* Data Preview */}
          <div>
            <div className="flex items-center justify-between mb-2">
              <h4 className="font-semibold text-gray-800">Preview (First 5 Records)</h4>
              <span className="text-sm text-gray-600">
                Showing {Math.min(5, results.test_data?.length || 0)} of {results.test_data?.length || 0}
              </span>
            </div>
            <div className="bg-gray-50 rounded-lg p-4 overflow-x-auto">
              <pre className="text-sm text-gray-700 whitespace-pre-wrap max-h-96 overflow-y-auto">
                {JSON.stringify(results.test_data?.slice(0, 5), null, 2)}
              </pre>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

export default TestDataGenerator
