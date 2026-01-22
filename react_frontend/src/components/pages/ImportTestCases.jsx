import { AlertCircle, Check, CheckCircle, Eye, FileText, Loader, Upload } from 'lucide-react'
import React, { useRef, useState } from 'react'
import { apiService } from '../../services/api'

function ImportTestCases() {
  const [file, setFile] = useState(null)
  const [isDragging, setIsDragging] = useState(false)
  const [loading, setLoading] = useState(false)
  const [message, setMessage] = useState({ type: '', text: '' })
  const [previewData, setPreviewData] = useState(null)
  const [fieldMapping, setFieldMapping] = useState({})
  const [importStep, setImportStep] = useState('upload') // upload, preview, mapping, confirm
  const fileInputRef = useRef(null)

  const handleFileSelect = (selectedFile) => {
    if (!selectedFile) return

    const validTypes = [
      'application/json',
      'text/csv',
      'application/vnd.ms-excel',
      'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    ]

    if (!validTypes.includes(selectedFile.type) &&
      !selectedFile.name.match(/\.(json|csv|xlsx|xls)$/i)) {
      setMessage({ type: 'error', text: 'Please upload a JSON, CSV, or Excel file' })
      return
    }

    setFile(selectedFile)
    setMessage({ type: '', text: '' })
    handlePreview(selectedFile)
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

    const droppedFile = e.dataTransfer.files[0]
    handleFileSelect(droppedFile)
  }

  const handleBoxClick = () => {
    fileInputRef.current?.click()
  }

  const handlePreview = async (fileToPreview) => {
    setLoading(true)
    try {
      const formData = new FormData()
      formData.append('file', fileToPreview)

      const response = await apiService.previewImportFile(formData)
      setPreviewData(response)
      setImportStep('preview')

      // Auto-detect field mappings
      if (response.headers) {
        const defaultMapping = {}
        response.headers.forEach(header => {
          const lowerHeader = header.toLowerCase()
          if (lowerHeader.includes('title') || lowerHeader.includes('name')) {
            defaultMapping[header] = 'title'
          } else if (lowerHeader.includes('description') || lowerHeader.includes('desc')) {
            defaultMapping[header] = 'description'
          } else if (lowerHeader.includes('step')) {
            defaultMapping[header] = 'steps'
          } else if (lowerHeader.includes('expected') || lowerHeader.includes('result')) {
            defaultMapping[header] = 'expected_result'
          } else if (lowerHeader.includes('type')) {
            defaultMapping[header] = 'test_type'
          } else if (lowerHeader.includes('scenario')) {
            defaultMapping[header] = 'scenario'
          } else if (lowerHeader.includes('priority')) {
            defaultMapping[header] = 'priority'
          }
        })
        setFieldMapping(defaultMapping)
      }
    } catch (err) {
      setMessage({
        type: 'error',
        text: err.response?.data?.detail || 'Failed to preview file'
      })
    } finally {
      setLoading(false)
    }
  }

  const handleImport = async () => {
    setLoading(true)
    setMessage({ type: '', text: '' })

    try {
      const formData = new FormData()
      formData.append('file', file)
      formData.append('field_mapping', JSON.stringify(fieldMapping))

      const response = await apiService.importTestCases(formData)

      setMessage({
        type: 'success',
        text: `Successfully imported ${response.imported_count} test case${response.imported_count !== 1 ? 's' : ''}!`
      })

      // Reset
      setTimeout(() => {
        setFile(null)
        setPreviewData(null)
        setFieldMapping({})
        setImportStep('upload')
      }, 2000)
    } catch (err) {
      setMessage({
        type: 'error',
        text: err.response?.data?.detail || 'Failed to import test cases'
      })
    } finally {
      setLoading(false)
    }
  }

  const targetFields = [
    { value: 'title', label: 'Test Case Title' },
    { value: 'description', label: 'Description' },
    { value: 'steps', label: 'Test Steps' },
    { value: 'expected_result', label: 'Expected Result' },
    { value: 'test_type', label: 'Test Type' },
    { value: 'scenario', label: 'Scenario' },
    { value: 'priority', label: 'Priority' },
    { value: 'ignore', label: '-- Ignore --' }
  ]

  return (
    <div className="max-w-6xl mx-auto">
      <h2 className="text-3xl font-bold text-gray-800 mb-2">Import Test Cases</h2>
      <p className="text-gray-600 mb-6">Import test cases from external files:</p>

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

      {/* Step Indicator */}
      <div className="bg-white rounded-lg shadow-md p-6 mb-6">
        <div className="flex items-center justify-between">
          {[
            { key: 'upload', label: 'Upload File', icon: Upload },
            { key: 'preview', label: 'Preview Data', icon: Eye },
            { key: 'mapping', label: 'Field Mapping', icon: FileText },
            { key: 'confirm', label: 'Confirm Import', icon: Check }
          ].map((step, index) => {
            const Icon = step.icon
            const isActive = importStep === step.key
            const isCompleted = ['upload', 'preview', 'mapping', 'confirm'].indexOf(importStep) >
              ['upload', 'preview', 'mapping', 'confirm'].indexOf(step.key)

            return (
              <React.Fragment key={step.key}>
                <div className="flex flex-col items-center">
                  <div className={`w-12 h-12 rounded-full flex items-center justify-center ${isCompleted ? 'bg-green-500' :
                    isActive ? 'bg-primary' : 'bg-gray-300'
                    } text-white mb-2`}>
                    <Icon className="h-6 w-6" />
                  </div>
                  <div className={`text-sm font-medium ${isActive ? 'text-primary' : 'text-gray-600'
                    }`}>
                    {step.label}
                  </div>
                </div>
                {index < 3 && (
                  <div className={`flex-1 h-1 mx-4 ${isCompleted ? 'bg-green-500' : 'bg-gray-300'
                    }`} />
                )}
              </React.Fragment>
            )
          })}
        </div>
      </div>

      {/* Upload Step */}
      {importStep === 'upload' && (
        <div className="bg-white rounded-lg shadow-md p-6">
          <h3 className="font-semibold text-gray-800 mb-4">Select File to Import</h3>

          <div
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onDrop={handleDrop}
            onClick={handleBoxClick}
            className={`border-2 border-dashed rounded-lg p-12 text-center transition-all cursor-pointer hover:bg-gray-50 ${isDragging
              ? 'border-primary bg-primary-light'
              : 'border-gray-300'
              }`}
          >
            <input
              ref={fileInputRef}
              type="file"
              onChange={(e) => handleFileSelect(e.target.files[0])}
              accept=".json,.csv,.xlsx,.xls"
              className="hidden"
            />

            <Upload className={`h-16 w-16 mx-auto mb-4 pointer-events-none ${isDragging ? 'text-primary' : 'text-gray-400'
              }`} />

            {file ? (
              <div className="pointer-events-none">
                <p className="text-lg font-medium text-gray-800 mb-2">{file.name}</p>
                <p className="text-sm text-gray-600">
                  {(file.size / 1024).toFixed(2)} KB
                </p>
                <button
                  onClick={(e) => {
                    e.stopPropagation()
                    setFile(null)
                    setPreviewData(null)
                  }}
                  className="mt-4 px-4 py-2 bg-blue-500 text-white rounded-lg hover:bg-blue-600 transition-colors pointer-events-auto"
                >
                  Remove File
                </button>
              </div>
            ) : (
              <div className="pointer-events-none">
                <p className="text-lg font-medium text-gray-800 mb-2">
                  Drag and drop file here or click to browse
                </p>
                <p className="text-sm text-gray-600">
                  Supports JSON, CSV, and Excel formats
                </p>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Preview Step */}
      {importStep === 'preview' && previewData && (
        <div className="bg-white rounded-lg shadow-md p-6">
          <div className="flex items-center justify-between mb-4">
            <h3 className="font-semibold text-gray-800">Data Preview</h3>
            <span className="text-sm text-gray-600">
              {previewData.total_rows} row{previewData.total_rows !== 1 ? 's' : ''} found
            </span>
          </div>

          <div className="overflow-x-auto mb-6">
            <table className="min-w-full divide-y divide-gray-200">
              <thead className="bg-gray-50">
                <tr>
                  {previewData.headers?.map((header, index) => (
                    <th
                      key={index}
                      className="px-4 py-3 text-left text-xs font-medium text-gray-700 uppercase tracking-wider"
                    >
                      {header}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="bg-white divide-y divide-gray-200">
                {previewData.preview_rows?.slice(0, 5).map((row, rowIndex) => (
                  <tr key={rowIndex}>
                    {Object.values(row).map((cell, cellIndex) => (
                      <td
                        key={cellIndex}
                        className="px-4 py-3 text-sm text-gray-800 max-w-xs truncate"
                      >
                        {cell}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex gap-3">
            <button
              onClick={() => setImportStep('mapping')}
              className="flex-1 bg-primary text-white px-6 py-3 rounded-lg font-medium hover:bg-primary-dark transition-colors"
            >
              Continue to Field Mapping
            </button>
            <button
              onClick={() => {
                setImportStep('upload')
                setFile(null)
                setPreviewData(null)
              }}
              className="px-6 py-3 border-2 border-gray-300 text-gray-700 rounded-lg font-medium hover:bg-gray-50 transition-colors"
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {/* Mapping Step */}
      {importStep === 'mapping' && previewData && (
        <div className="bg-white rounded-lg shadow-md p-6">
          <h3 className="font-semibold text-gray-800 mb-4">Map Fields</h3>
          <p className="text-sm text-gray-600 mb-6">
            Map your file columns to test case fields:
          </p>

          <div className="space-y-4 mb-6">
            {previewData.headers?.map((header, index) => (
              <div key={index} className="grid grid-cols-2 gap-4 items-center">
                <div className="bg-gray-50 rounded-lg px-4 py-3">
                  <div className="text-xs text-gray-500 mb-1">Source Column</div>
                  <div className="font-medium text-gray-800">{header}</div>
                </div>
                <div>
                  <select
                    value={fieldMapping[header] || 'ignore'}
                    onChange={(e) => setFieldMapping({
                      ...fieldMapping,
                      [header]: e.target.value
                    })}
                    className="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white"
                  >
                    {targetFields.map(field => (
                      <option key={field.value} value={field.value}>
                        {field.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            ))}
          </div>

          <div className="flex gap-3">
            <button
              onClick={() => setImportStep('confirm')}
              className="flex-1 bg-primary text-white px-6 py-3 rounded-lg font-medium hover:bg-primary-dark transition-colors"
            >
              Review & Confirm
            </button>
            <button
              onClick={() => setImportStep('preview')}
              className="px-6 py-3 border-2 border-gray-300 text-gray-700 rounded-lg font-medium hover:bg-gray-50 transition-colors"
            >
              Back
            </button>
          </div>
        </div>
      )}

      {/* Confirm Step */}
      {importStep === 'confirm' && previewData && (
        <div className="bg-white rounded-lg shadow-md p-6">
          <h3 className="font-semibold text-gray-800 mb-4">Confirm Import</h3>

          <div className="bg-blue-50 border border-blue-200 rounded-lg p-4 mb-6">
            <div className="grid grid-cols-2 gap-4 text-sm">
              <div>
                <div className="text-gray-600">File:</div>
                <div className="font-medium text-gray-800">{file?.name}</div>
              </div>
              <div>
                <div className="text-gray-600">Total Rows:</div>
                <div className="font-medium text-gray-800">{previewData.total_rows}</div>
              </div>
              <div>
                <div className="text-gray-600">Mapped Fields:</div>
                <div className="font-medium text-gray-800">
                  {Object.values(fieldMapping).filter(v => v !== 'ignore').length}
                </div>
              </div>
              <div>
                <div className="text-gray-600">Ignored Fields:</div>
                <div className="font-medium text-gray-800">
                  {Object.values(fieldMapping).filter(v => v === 'ignore').length}
                </div>
              </div>
            </div>
          </div>

          <div className="bg-yellow-50 border border-yellow-200 rounded-lg p-4 mb-6">
            <div className="flex">
              <AlertCircle className="h-5 w-5 text-yellow-600 flex-shrink-0" />
              <div className="ml-3 text-sm text-yellow-800">
                <p className="font-medium mb-1">Important:</p>
                <ul className="list-disc list-inside space-y-1">
                  <li>This will import {previewData.total_rows} test case{previewData.total_rows !== 1 ? 's' : ''}</li>
                  <li>Existing test cases with the same title will be skipped</li>
                  <li>This action cannot be undone</li>
                </ul>
              </div>
            </div>
          </div>

          <div className="flex gap-3">
            <button
              onClick={handleImport}
              disabled={loading}
              className="flex-1 bg-gradient-to-r from-green-500 to-green-600 text-white px-6 py-3 rounded-lg font-medium hover:opacity-90 disabled:opacity-50 disabled:cursor-not-allowed transition-all flex items-center justify-center"
            >
              {loading ? (
                <>
                  <Loader className="animate-spin h-5 w-5 mr-2" />
                  Importing...
                </>
              ) : (
                <>
                  <Check className="h-5 w-5 mr-2" />
                  Confirm Import
                </>
              )}
            </button>
            <button
              onClick={() => setImportStep('mapping')}
              disabled={loading}
              className="px-6 py-3 border-2 border-gray-300 text-gray-700 rounded-lg font-medium hover:bg-gray-50 transition-colors disabled:opacity-50"
            >
              Back
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

export default ImportTestCases
