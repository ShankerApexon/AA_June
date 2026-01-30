import { AlertCircle, CheckCircle, Download, Loader } from 'lucide-react'
import React, { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { apiService } from '../../services/api'
import Toast from '../Toast'

function ExportTestCases() {
  const [exportFormat, setExportFormat] = useState('json')
  const [loading, setLoading] = useState(false)
  const [message, setMessage] = useState({ type: '', text: '' })
  const [toast, setToast] = useState({ message: '', type: '', show: false })
  const [includeMetadata, setIncludeMetadata] = useState(true)
  const [indexName, setIndexName] = useState('')
  const [filterOptions, setFilterOptions] = useState({
    testType: 'all',
    scenario: 'all',
    priority: 'all'
  })

  const { data: indexSettings, isLoading: loadingIndexes } = useQuery({
    queryKey: ['export-index-settings'],
    queryFn: async () => {
      const [indexesResponse, defaultIndexResponse] = await Promise.all([
        apiService.getAvailableIndexes(),
        apiService.getDefaultIndex()
      ])
      const indexes = indexesResponse.success ? (indexesResponse.indexes || []) : []
      const defaultIndex = defaultIndexResponse.success && defaultIndexResponse.default_index
        ? defaultIndexResponse.default_index
        : (indexes.length > 0 ? indexes[0].name : '')
      return { indexes, defaultIndex }
    },
  })

  const availableIndexes = indexSettings?.indexes ?? []

  useEffect(() => {
    if (indexSettings?.defaultIndex != null) setIndexName(indexSettings.defaultIndex)
    else if (indexSettings?.indexes?.length && !indexName) setIndexName(indexSettings.indexes[0].name ?? '')
  }, [indexSettings])


  const handleExport = async () => {
    setLoading(true)
    setMessage({ type: '', text: '' })

    try {
      if (!indexName) {
        setMessage({ type: 'error', text: 'Please select an index' })
        return
      }

      const response = await apiService.exportTestCases({
        format: exportFormat,
        include_metadata: includeMetadata,
        filters: filterOptions,
        index_name: indexName
      })

      const blob = new Blob([response.data], {
        type: exportFormat === 'json' ? 'application/json' :
          exportFormat === 'csv' ? 'text/csv' :
            exportFormat === 'excel' ? 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' :
              exportFormat === 'pdf' ? 'application/pdf' :
                'text/plain'
      })

      const url = window.URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      const extension = exportFormat === 'excel' ? 'xlsx' : exportFormat
      link.download = `test_cases_${new Date().toISOString().split('T')[0]}.${extension}`
      document.body.appendChild(link)
      link.click()
      document.body.removeChild(link)
      window.URL.revokeObjectURL(url)

      const successMessage = 'Successfully exported test cases!'
      setMessage({ type: 'success', text: successMessage })
      setToast({ message: successMessage, type: 'success', show: true })
    } catch (err) {
      console.error('Export error:', err)
      let errorMessage = 'Failed to export test cases'
      if (err.response) {
        if (err.response.data instanceof Blob) {
          const text = await err.response.data.text()
          try {
            const errorData = JSON.parse(text)
            errorMessage = errorData.detail || errorData.error || errorMessage
          } catch {
            errorMessage = text || errorMessage
          }
        } else {
          errorMessage = err.response.data?.detail || err.response.data?.error || errorMessage
        }
      } else if (err.message) {
        errorMessage = err.message
      }
      setMessage({
        type: 'error',
        text: errorMessage
      })
      setToast({ message: errorMessage, type: 'error', show: true })
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="max-w-6xl mx-auto">
      <h2 className="text-3xl font-bold text-gray-800 mb-2">Export Test Cases</h2>
      <p className="text-gray-600 mb-6">Export test cases in various formats:</p>

      {/* Message */}
      {message.text && (
        <div className={`mb-6 border-l-4 p-4 ${message.type === 'success'
          ? 'bg-green-50 border-green-400'
          : 'bg-red-50 border-red-400'
          }`}>
          <div className="flex">
            {message.type === 'success' ? (
              <CheckCircle className="h-5 w-5 text-green-400 flex-shrink-0" />
            ) : (
              <AlertCircle className="h-5 w-5 text-red-400 flex-shrink-0" />
            )}
            <p className={`ml-3 text-sm ${message.type === 'success' ? 'text-green-700' : 'text-red-700'
              }`}>
              {message.text}
            </p>
          </div>
        </div>
      )}

      <div className="space-y-6">
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {/* Format Selection */}
          <div className="bg-white rounded-lg shadow-md p-6">
            <h3 className="font-semibold text-gray-800 mb-4">
              Export Format
            </h3>

            <div className="space-y-3">
              {[
                { value: 'json', label: 'JSON', desc: 'Machine-readable format' },
                { value: 'csv', label: 'CSV', desc: 'Spreadsheet compatible' },
                { value: 'excel', label: 'Excel', desc: 'XLSX format' },
                { value: 'pdf', label: 'PDF', desc: 'Printable document' }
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

            <div className="mt-4 pt-4 border-t">
              <label className="flex items-center cursor-pointer">
                <input
                  type="checkbox"
                  checked={includeMetadata}
                  onChange={(e) => setIncludeMetadata(e.target.checked)}
                  className="rounded"
                />
                <span className="ml-2 text-sm text-gray-700">Include metadata</span>
              </label>
            </div>
          </div>

          {/* Filters */}
          <div className="bg-white rounded-lg shadow-md p-6">
            <h3 className="font-semibold text-gray-800 mb-4">
              Filters
            </h3>

            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Index Name
                </label>
                {loadingIndexes ? (
                  <div className="flex items-center">
                    <Loader className="animate-spin h-5 w-5 text-primary mr-2" />
                    <span className="text-gray-600 text-sm">Loading indexes...</span>
                  </div>
                ) : (
                  <select
                    value={indexName}
                    onChange={(e) => setIndexName(e.target.value)}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white"
                  >
                    <option value="">Select an index</option>
                    {availableIndexes.map((idx) => (
                      <option key={idx.name} value={idx.name}>
                        {idx.name} {idx.type ? `(${idx.type})` : ''}
                      </option>
                    ))}
                  </select>
                )}
                {availableIndexes.length === 0 && !loadingIndexes && (
                  <p className="text-xs text-gray-500 mt-2">No indexes available. Please check your storage provider configuration.</p>
                )}
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Test Type
                </label>
                <select
                  value={filterOptions.testType}
                  onChange={(e) => setFilterOptions({ ...filterOptions, testType: e.target.value })}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white"
                >
                  <option value="all">All Types</option>
                  <option value="Functional">Functional</option>
                  <option value="Integration">Integration</option>
                  <option value="E2E">End-to-End</option>
                  <option value="API">API</option>
                </select>
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Scenario
                </label>
                <select
                  value={filterOptions.scenario}
                  onChange={(e) => setFilterOptions({ ...filterOptions, scenario: e.target.value })}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white"
                >
                  <option value="all">All Scenarios</option>
                  <option value="Positive">Positive</option>
                  <option value="Negative">Negative</option>
                  <option value="Edge">Edge Case</option>
                  <option value="Security">Security</option>
                </select>
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Priority
                </label>
                <select
                  value={filterOptions.priority}
                  onChange={(e) => setFilterOptions({ ...filterOptions, priority: e.target.value })}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white"
                >
                  <option value="all">All Priorities</option>
                  <option value="High">High</option>
                  <option value="Medium">Medium</option>
                  <option value="Low">Low</option>
                </select>
              </div>
            </div>
          </div>
        </div>

        {/* Export Button */}
        <button
          onClick={handleExport}
          disabled={loading || !indexName || loadingIndexes}
          className="w-full bg-gradient-to-r from-blue-200 to-blue-300 hover:from-blue-300 hover:to-blue-400 text-blue-800 px-6 py-3 rounded-lg font-medium disabled:opacity-50 disabled:cursor-not-allowed transition-all flex items-center justify-center"
        >
          {loading ? (
            <>
              <Loader className="animate-spin h-5 w-5 mr-2" />
              Exporting...
            </>
          ) : (
            <>
              <Download className="h-5 w-5 mr-2" />
              Export
            </>
          )}
        </button>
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

export default ExportTestCases
