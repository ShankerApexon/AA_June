import { AlertCircle, BarChart3, ChevronsLeftRight, Download, FileText, Loader, PieChart, Pin, Table2, Tag, Target, Wrench } from 'lucide-react'
import { useMemo, useState } from 'react'
import { apiService } from '../../services/api'
import Toast from '../Toast'
import { useQuery } from '@tanstack/react-query'
import logger from '../../utils/logger'

function CoverageAnalysis() {
  const [userStoryId, setUserStoryId] = useState('')
  const [loading, setLoading] = useState(false)
  const [results, setResults] = useState(null)
  const [error, setError] = useState('')
  const [toast, setToast] = useState({ message: '', type: '', show: false })
  const [activeTab, setActiveTab] = useState('priority-status')
  const [searchQuery, setSearchQuery] = useState('')

  const { data: indexSettings } = useQuery({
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
  
  const indexName = indexSettings?.defaultIndex ?? indexSettings?.indexes?.[0]?.name ?? ''

  const handleAnalyze = async () => {
    logger.info('Running coverage analysis', null, { component: 'CoverageAnalysis.jsx', action: 'handleAnalyze' })
    if (!userStoryId.trim()) {
      const errorMessage = 'Please enter a valid User Story ID'
      setError(errorMessage)
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'CoverageAnalysis.jsx' })
      setToast({ message: errorMessage, type: 'error', show: true })
      return
    }

    setLoading(true)
    setError('')
    setResults(null)

    try {
      logger.info('indexName:', indexName, { component: 'CoverageAnalysis.jsx' })
      const response = await apiService.getCoverageAnalysis(userStoryId, indexName)

      if (response.success === false) {
        const errorMessage = response.message || 'No data found for this User Story ID'
        setError(errorMessage)
        logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'CoverageAnalysis.jsx' })
        setToast({ message: errorMessage, type: 'error', show: true })
        setResults(null)
      } else {
        setResults(response)
        setActiveTab('priority-status')
        const successMessage = 'Coverage analysis completed successfully!'
        logger.info('[UI] SUCCESS', { message: String(successMessage) }, { component: 'CoverageAnalysis.jsx' })
        setToast({ message: successMessage, type: 'success', show: true })
      }
    } catch (err) {
      logger.error('Coverage analysis error:', { error: String(err) }, { component: 'CoverageAnalysis.jsx' })
      const errorMessage = err.response?.data?.detail || err.message || 'Failed to analyze coverage'
      setError(errorMessage)
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'CoverageAnalysis.jsx' })
      setToast({ message: errorMessage, type: 'error', show: true })
    } finally {
      setLoading(false)
    }
  }

  const handleDownloadJSON = () => {
    if (!results) return

    const dataStr = JSON.stringify(results, null, 2)
    const dataUri = 'data:application/json;charset=utf-8,' + encodeURIComponent(dataStr)
    const exportFileDefaultName = `coverage-analysis-${userStoryId}-${Date.now()}.json`

    const linkElement = document.createElement('a')
    linkElement.setAttribute('href', dataUri)
    linkElement.setAttribute('download', exportFileDefaultName)
    linkElement.click()
  }

  const handleDownloadExcel = () => {
    if (!results || !metrics) return

    try {
      let csvContent = ''
      const headers = ['Type', 'Requirement', 'Test Cases', 'Status']
      csvContent += headers.join(',') + '\n'

      if (results.covered_requirements && results.covered_requirements.length > 0) {
        results.covered_requirements.forEach(req => {
          const requirement = typeof req === 'string' ? req : (req.requirement || req.title || '')
          const testCases = req.test_cases
            ? (Array.isArray(req.test_cases) ? req.test_cases.join('; ') : req.test_cases)
            : ''
          const row = [
            'Covered',
            `"${requirement.replace(/"/g, '""')}"`,
            `"${testCases.replace(/"/g, '""')}"`,
            'Covered'
          ]
          csvContent += row.join(',') + '\n'
        })
      }

      if (results.not_covered_requirements && results.not_covered_requirements.length > 0) {
        results.not_covered_requirements.forEach(req => {
          const requirement = typeof req === 'string' ? req : (req.requirement || req.title || '')
          const row = [
            'Not Covered',
            `"${requirement.replace(/"/g, '""')}"`,
            '',
            'Not Covered'
          ]
          csvContent += row.join(',') + '\n'
        })
      }

      const blob = new Blob(['\ufeff' + csvContent], { type: 'text/csv;charset=utf-8;' })
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `coverage-analysis-${userStoryId}-${Date.now()}.csv`
      link.click()
      URL.revokeObjectURL(url)
    } catch (err) {
      logger.error('Error downloading Excel:', { error: String(err) }, { component: 'CoverageAnalysis.jsx' })
      const errorMessage = 'Failed to download Excel file'
      setError(errorMessage)
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'CoverageAnalysis.jsx' })
      setToast({ message: errorMessage, type: 'error', show: true })
    }
  }

  const handleDownloadWord = async () => {
    if (!results || !metrics) return

    try {
      const children = []

      // Title
      children.push(new Paragraph({
        text: 'Coverage Analysis Report',
        heading: HeadingLevel.HEADING_1,
        spacing: { after: 200 }
      }))

      // Metadata
      children.push(new Paragraph({
        children: [
          new TextRun({ text: 'User Story ID: ', bold: true }),
          new TextRun(userStoryId)
        ]
      }))
      children.push(new Paragraph({
        children: [
          new TextRun({ text: 'Generated: ', bold: true }),
          new TextRun(new Date().toLocaleString())
        ],
        spacing: { after: 400 }
      }))

      // Coverage Summary
      children.push(new Paragraph({
        text: 'Coverage Summary',
        heading: HeadingLevel.HEADING_2,
        spacing: { before: 200, after: 100 }
      }))

      children.push(new Paragraph({
        children: [new TextRun({ text: `Total Requirements: ${metrics.total}`, bold: true })],
        bullet: { level: 0 }
      }))
      children.push(new Paragraph({
        children: [new TextRun({ text: `Covered: ${metrics.covered}`, bold: true })],
        bullet: { level: 0 }
      }))
      children.push(new Paragraph({
        children: [new TextRun({ text: `Not Covered: ${metrics.notCovered}`, bold: true })],
        bullet: { level: 0 }
      }))
      children.push(new Paragraph({
        children: [new TextRun({ text: `Coverage Percentage: ${metrics.percentage}%`, bold: true })],
        bullet: { level: 0 },
        spacing: { after: 400 }
      }))

      // Covered Requirements
      if (results.covered_requirements && results.covered_requirements.length > 0) {
        children.push(new Paragraph({
          text: 'Covered Requirements',
          heading: HeadingLevel.HEADING_2,
          spacing: { before: 200, after: 100 }
        }))

        results.covered_requirements.forEach((req, idx) => {
          const requirement = typeof req === 'string' ? req : (req.requirement || req.title || 'N/A')
          children.push(new Paragraph({
            text: `Requirement ${idx + 1}: ${requirement}`,
            heading: HeadingLevel.HEADING_3,
            spacing: { before: 200 }
          }))

          if (req.test_cases) {
            const testCases = Array.isArray(req.test_cases) ? req.test_cases : [req.test_cases]
            children.push(new Paragraph({
              children: [new TextRun({ text: 'Test Cases:', bold: true })]
            }))
            testCases.forEach(tc => {
              children.push(new Paragraph({
                text: String(tc),
                bullet: { level: 0 }
              }))
            })
          }
        })
      }

      // Not Covered Requirements
      if (results.not_covered_requirements && results.not_covered_requirements.length > 0) {
        children.push(new Paragraph({
          text: 'Not Covered Requirements',
          heading: HeadingLevel.HEADING_2,
          spacing: { before: 400, after: 100 }
        }))

        results.not_covered_requirements.forEach((req, idx) => {
          const requirement = typeof req === 'string' ? req : (req.requirement || req.title || 'N/A')
          children.push(new Paragraph({
            text: `Requirement ${idx + 1}: ${requirement}`,
            heading: HeadingLevel.HEADING_3,
            spacing: { before: 200 }
          }))
          children.push(new Paragraph({
            children: [
              new TextRun({ text: 'Status: ', bold: true }),
              new TextRun({ text: 'No test cases found - action required', color: 'FF0000' })
            ]
          }))
        })
      }

      const doc = new Document({
        sections: [{
          properties: {},
          children: children
        }]
      })

      const blob = await Packer.toBlob(doc)
      saveAs(blob, `coverage-analysis-${userStoryId}-${Date.now()}.docx`)
    } catch (err) {
      logger.error('Error downloading Word:', { error: String(err) }, { component: 'CoverageAnalysis.jsx' })
      const errorMessage = 'Failed to download Word file'
      setError(errorMessage)
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'CoverageAnalysis.jsx' })
      setToast({ message: errorMessage, type: 'error', show: true })
    }
  }

  const getCoverageMetrics = () => {
    if (!results) return null

    const covered = results.covered_requirements?.length || 0
    const notCovered = results.not_covered_requirements?.length || 0
    const total = covered + notCovered
    const percentage = total > 0 ? ((covered / total) * 100).toFixed(1) : 0

    return {
      covered,
      notCovered,
      total,
      percentage: parseFloat(percentage)
    }
  }

  const getAllTestCases = useMemo(() => {
    if (!results) return []

    const testCases = []

    if (results.all_test_cases && Array.isArray(results.all_test_cases)) {
      return results.all_test_cases
    }

    if (results.covered_requirements) {
      results.covered_requirements.forEach(req => {
        if (req.test_cases) {
          const cases = Array.isArray(req.test_cases) ? req.test_cases : [req.test_cases]
          cases.forEach(tc => {
            if (typeof tc === 'object' && tc !== null && !Array.isArray(tc)) {
              testCases.push(tc)
            } else if (typeof tc === 'string') {
              testCases.push({
                test_case_title: tc,
                test_case_id: tc,
                test_priority: 'Medium',
                test_type: 'Functional',
                test_tag: 'functional',
                sub_type: 'positive',
                status: 'Pending'
              })
            }
          })
        }
      })
    }

    return testCases
  }, [results])

  const filteredTestCases = useMemo(() => {
    if (!searchQuery.trim()) return getAllTestCases

    const query = searchQuery.toLowerCase()
    return getAllTestCases.filter(tc => {
      const title = (tc.test_case_title || tc.title || '').toLowerCase()
      const id = (tc.test_case_id || tc.id || '').toLowerCase()
      const description = (tc.test_case_description || tc.description || '').toLowerCase()
      return title.includes(query) || id.includes(query) || description.includes(query)
    })
  }, [getAllTestCases, searchQuery])

  const priorityDistribution = useMemo(() => {
    const distribution = {}
    getAllTestCases.forEach(tc => {
      const priority = tc.test_priority || tc.priority || 'Medium'
      distribution[priority] = (distribution[priority] || 0) + 1
    })
    return distribution
  }, [getAllTestCases])

  const statusDistribution = useMemo(() => {
    const distribution = {}
    getAllTestCases.forEach(tc => {
      const status = tc.status || 'Pending'
      distribution[status] = (distribution[status] || 0) + 1
    })
    return distribution
  }, [getAllTestCases])

  const testTypeDistribution = useMemo(() => {
    const distribution = {}
    getAllTestCases.forEach(tc => {
      const type = tc.test_type || tc.type || 'Functional'
      distribution[type] = (distribution[type] || 0) + 1
    })
    return distribution
  }, [getAllTestCases])

  const tagDistribution = useMemo(() => {
    const distribution = {}
    getAllTestCases.forEach(tc => {
      const tag = tc.test_tag || tc.tag || 'functional'
      distribution[tag] = (distribution[tag] || 0) + 1
    })
    return distribution
  }, [getAllTestCases])

  const subTypeDistribution = useMemo(() => {
    const distribution = {}
    getAllTestCases.forEach(tc => {
      const subType = tc.sub_type || 'positive'
      distribution[subType] = (distribution[subType] || 0) + 1
    })
    return distribution
  }, [getAllTestCases])

  const metrics = getCoverageMetrics()

  const renderHorizontalBarChart = (data, title, icon, maxValue = null) => {
    const entries = Object.entries(data).sort((a, b) => b[1] - a[1])
    const chartMax = maxValue || Math.max(...Object.values(data), 1)

    if (entries.length === 0) {
      return (
        <div className="bg-white rounded-lg shadow-md p-6">
          <div className="flex items-center mb-4">
            {icon}
            <h4 className="text-lg font-semibold text-gray-800 ml-2">{title}</h4>
          </div>
          <p className="text-gray-500 text-sm">No data available</p>
        </div>
      )
    }

    const yAxisLabels = []
    const step = Math.ceil(chartMax / 8)
    for (let i = 0; i <= chartMax; i += step) {
      yAxisLabels.push(i)
    }

    return (
      <div className="bg-white rounded-lg shadow-md p-6">
        <div className="flex items-center mb-4">
          {icon}
          <h4 className="text-lg font-semibold text-gray-800 ml-2">{title}</h4>
        </div>
        <div className="flex">
          <div className="flex flex-col justify-between pr-4 border-r border-gray-300" style={{ minWidth: '40px' }}>
            {yAxisLabels.reverse().map((label, idx) => (
              <span key={idx} className="text-xs text-gray-600" style={{ height: `${100 / yAxisLabels.length}%` }}>
                {label}
              </span>
            ))}
          </div>
          <div className="flex-1 pl-4">
            <div className="space-y-2">
              {entries.map(([key, value]) => {
                const percentage = (value / chartMax) * 100
                return (
                  <div key={key} className="flex items-center">
                    <div className="w-24 text-sm text-gray-700 mr-4" style={{ writingMode: 'vertical-rl', textOrientation: 'mixed' }}>
                      {key}
                    </div>
                    <div className="flex-1 relative">
                      <div className="w-full bg-gray-200 rounded h-3">
                        <div
                          className="bg-blue-500 h-3 rounded transition-all duration-500 flex items-center justify-end pr-1"
                          style={{ width: `${percentage}%` }}
                        >
                          {value > 0 && (
                            <span className="text-white text-xs font-bold">{value}</span>
                          )}
                        </div>
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        </div>
      </div>
    )
  }

  const renderVerticalBarChart = (data, title, icon) => {
    const entries = Object.entries(data).sort((a, b) => b[1] - a[1])
    const maxValue = Math.max(...Object.values(data), 1)

    if (entries.length === 0) {
      return (
        <div className="bg-white rounded-lg shadow-md p-6">
          <div className="flex items-center mb-4">
            {icon}
            <h4 className="text-lg font-semibold text-gray-800 ml-2">{title}</h4>
          </div>
          <p className="text-gray-500 text-sm">No data available</p>
        </div>
      )
    }

    const yAxisLabels = []
    const step = Math.ceil(maxValue / 7)
    for (let i = 0; i <= maxValue; i += step) {
      yAxisLabels.push(i)
    }

    return (
      <div className="bg-white rounded-lg shadow-md p-6">
        <div className="flex items-center mb-4">
          {icon}
          <h4 className="text-lg font-semibold text-gray-800 ml-2">{title}</h4>
        </div>
        <div className="flex items-end space-x-4 h-64">
          <div className="flex flex-col justify-between h-full pr-2 border-r border-gray-300">
            {yAxisLabels.reverse().map((label, idx) => (
              <span key={idx} className="text-xs text-gray-600">
                {label}
              </span>
            ))}
          </div>
          <div className="flex-1 flex items-end justify-around">
            {entries.map(([key, value]) => {
              const percentage = (value / maxValue) * 100
              return (
                <div key={key} className="flex flex-col items-center flex-1">
                  <div className="w-full flex flex-col items-center justify-end" style={{ height: '240px' }}>
                    <div
                      className="w-full bg-blue-500 rounded-t transition-all duration-500 flex items-end justify-center pb-1"
                      style={{ height: `${percentage}%` }}
                    >
                      <span className="text-white text-xs font-bold">{value}</span>
                    </div>
                  </div>
                  <div className="mt-2 text-xs text-gray-700" style={{ writingMode: 'vertical-rl', textOrientation: 'mixed', maxWidth: '60px', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                    {key}
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      </div>
    )
  }

  const renderPieChart = (data) => {
    const entries = Object.entries(data)
    const total = Object.values(data).reduce((sum, val) => sum + val, 0)

    if (entries.length === 0 || total === 0) {
      return <p className="text-gray-500 text-sm">No data available</p>
    }

    let currentAngle = 0
    const colors = ['#3B82F6', '#10B981', '#F59E0B', '#2563EB', '#8B5CF6', '#EC4899']

    return (
      <div className="flex items-center justify-center">
        <svg width="300" height="300" viewBox="0 0 300 300" className="transform -rotate-90">
          {entries.map(([key, value], idx) => {
            const percentage = (value / total) * 100
            const angle = (value / total) * 360
            const startAngle = currentAngle
            const endAngle = currentAngle + angle
            currentAngle = endAngle

            const x1 = 150 + 120 * Math.cos((startAngle * Math.PI) / 180)
            const y1 = 150 + 120 * Math.sin((startAngle * Math.PI) / 180)
            const x2 = 150 + 120 * Math.cos((endAngle * Math.PI) / 180)
            const y2 = 150 + 120 * Math.sin((endAngle * Math.PI) / 180)
            const largeArc = angle > 180 ? 1 : 0

            const pathData = `M 150 150 L ${x1} ${y1} A 120 120 0 ${largeArc} 1 ${x2} ${y2} Z`

            return (
              <path
                key={key}
                d={pathData}
                fill={colors[idx % colors.length]}
                className="transition-all duration-300 hover:opacity-80"
              />
            )
          })}
        </svg>
        <div className="ml-8 space-y-2">
          {entries.map(([key, value], idx) => {
            const percentage = ((value / total) * 100).toFixed(1)
            return (
              <div key={key} className="flex items-center">
                <div
                  className="w-4 h-4 rounded mr-2"
                  style={{ backgroundColor: colors[idx % colors.length] }}
                />
                <span className="text-sm text-gray-700">{key}: {value} ({percentage}%)</span>
              </div>
            )
          })}
        </div>
      </div>
    )
  }

  const getCoverageSummaryMetrics = () => {
    if (!getAllTestCases.length) return null

    const highPriority = getAllTestCases.filter(tc => (tc.test_priority || tc.priority) === 'High').length
    const functionalTests = getAllTestCases.filter(tc => (tc.test_type || tc.type) === 'Functional').length
    const securityTests = getAllTestCases.filter(tc => (tc.test_type || tc.type) === 'Security').length
    const smokeTests = getAllTestCases.filter(tc => {
      const tag = (tc.test_tag || tc.tag || '').toLowerCase()
      return tag.includes('smoke')
    }).length
    const regressionTests = getAllTestCases.filter(tc => {
      const tag = (tc.test_tag || tc.tag || '').toLowerCase()
      return tag.includes('regression')
    }).length
    const pendingCases = getAllTestCases.filter(tc => (tc.status || 'Pending') === 'Pending').length

    return {
      totalTestCases: getAllTestCases.length,
      highPriority,
      functionalTests,
      securityTests,
      smokeTests,
      regressionTests,
      pendingCases,
      coveragePercentage: metrics ? metrics.percentage : 0
    }
  }

  const summaryMetrics = getCoverageSummaryMetrics()

  return (
    <div className="max-w-7xl mx-auto">
      <h2 className="text-3xl font-bold text-gray-800 mb-2">Coverage Analysis</h2>
      <p className="text-gray-600 mb-6">Analyze test coverage for your requirements:</p>

      <div className="bg-white rounded-lg shadow-md p-6 mb-6">
        <div className="mb-6">
          <label className="block text-sm font-medium text-gray-700 mb-2">
            User Story ID <span className="text-blue-500">*</span>
          </label>
          <div className="flex gap-3">
            <input
              type="text"
              className="flex-1 px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white placeholder-gray-400"
              placeholder="e.g., US-123, PROJ-456"
              value={userStoryId}
              onChange={(e) => setUserStoryId(e.target.value)}
              onKeyPress={(e) => e.key === 'Enter' && handleAnalyze()}
            />
            <button
              onClick={handleAnalyze}
              disabled={loading || !userStoryId}
              className="px-6 py-3 bg-gradient-to-r from-blue-200 to-blue-300 hover:from-blue-300 hover:to-blue-400 text-blue-800 rounded-lg font-medium disabled:opacity-50 disabled:cursor-not-allowed transition-all flex items-center gap-2"
            >
              {loading ? (
                <>
                  <Loader className="animate-spin h-5 w-5" />
                  <span className="hidden sm:inline">Analyzing...</span>
                </>
              ) : (
                <>
                  <BarChart3 className="h-5 w-5" />
                  <span>Analyze Coverage</span>
                </>
              )}
            </button>
          </div>
          <p className="text-xs text-gray-500 mt-1">Enter a user story ID to analyze its test coverage</p>
        </div>

        {error && (
          <div className="bg-red-50 border-l-4 border-red-400 p-4">
            <div className="flex">
              <AlertCircle className="h-5 w-5 text-red-400 flex-shrink-0" />
              <p className="ml-3 text-sm text-red-700">{error}</p>
            </div>
          </div>
        )}
      </div>

      {results && metrics && (
        <div className="bg-white rounded-lg shadow-md overflow-hidden">
          {results.message && results.success && (
            <div className="bg-yellow-50 border-l-4 border-yellow-400 p-4">
              <div className="flex">
                <AlertCircle className="h-5 w-5 text-yellow-400 flex-shrink-0" />
                <p className="ml-3 text-sm text-yellow-700">{results.message}</p>
              </div>
            </div>
          )}
          <div className="border-b border-gray-200">
            <nav className="flex -mb-px">
              <button
                onClick={() => setActiveTab('priority-status')}
                className={`px-6 py-3 border-b-2 font-medium text-sm transition-colors flex items-center ${activeTab === 'priority-status'
                  ? 'border-blue-500 text-blue-600'
                  : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
                  }`}
              >
                <Target className="h-4 w-4 mr-2" />
                Priority & Status
              </button>
              <button
                onClick={() => setActiveTab('test-types-tags')}
                className={`px-6 py-3 border-b-2 font-medium text-sm transition-colors flex items-center ${activeTab === 'test-types-tags'
                  ? 'border-blue-500 text-blue-600'
                  : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
                  }`}
              >
                <Tag className="h-4 w-4 mr-2" />
                Test Types & Tags
              </button>
              <button
                onClick={() => setActiveTab('sub-types')}
                className={`px-6 py-3 border-b-2 font-medium text-sm transition-colors flex items-center ${activeTab === 'sub-types'
                  ? 'border-blue-500 text-blue-600'
                  : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
                  }`}
              >
                <FileText className="h-4 w-4 mr-2" />
                Sub Types
              </button>
              <button
                onClick={() => setActiveTab('test-cases-table')}
                className={`px-6 py-3 border-b-2 font-medium text-sm transition-colors flex items-center ${activeTab === 'test-cases-table'
                  ? 'border-blue-500 text-blue-600'
                  : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
                  }`}
              >
                <Table2 className="h-4 w-4 mr-2" />
                Test Cases Table
              </button>
              <button
                onClick={() => setActiveTab('coverage-summary')}
                className={`px-6 py-3 border-b-2 font-medium text-sm transition-colors flex items-center ${activeTab === 'coverage-summary'
                  ? 'border-blue-500 text-blue-600'
                  : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
                  }`}
              >
                <BarChart3 className="h-4 w-4 mr-2" />
                Coverage Summary
              </button>
            </nav>
          </div>

          <div className="p-6">
            {activeTab === 'priority-status' && (
              <div className="space-y-6">
                {renderHorizontalBarChart(
                  priorityDistribution,
                  'Test Case Priority Distribution',
                  <Target className="h-5 w-5 text-gray-600" />
                )}
                {renderHorizontalBarChart(
                  statusDistribution,
                  'Execution Status Overview',
                  <Pin className="h-5 w-5 text-blue-600" />
                )}
              </div>
            )}

            {activeTab === 'test-types-tags' && (
              <div className="space-y-6">
                {renderHorizontalBarChart(
                  testTypeDistribution,
                  'Test Type Distribution',
                  <Wrench className="h-5 w-5 text-gray-600" />
                )}
                {renderHorizontalBarChart(
                  tagDistribution,
                  'Test Tag Distribution',
                  <Tag className="h-5 w-5 text-gray-600" />
                )}
              </div>
            )}

            {activeTab === 'sub-types' && (
              <div className="space-y-6">
                <div className="bg-white rounded-lg shadow-md p-6">
                  <div className="flex items-center justify-between mb-4">
                    <div className="flex items-center">
                      <BarChart3 className="h-5 w-5 text-gray-600 mr-2" />
                      <h4 className="text-lg font-semibold text-gray-800">Test Sub-Type Distribution</h4>
                    </div>
                    <ChevronsLeftRight className="h-5 w-5 text-gray-400" />
                  </div>
                  {renderHorizontalBarChart(
                    subTypeDistribution,
                    '',
                    null
                  )}
                </div>
                <div className="bg-white rounded-lg shadow-md p-6">
                  <div className="flex items-center mb-4">
                    <PieChart className="h-5 w-5 text-orange-500 mr-2" />
                    <h4 className="text-lg font-semibold text-gray-800">Sub-Type Distribution (Pie Chart)</h4>
                  </div>
                  {renderPieChart(subTypeDistribution)}
                </div>
              </div>
            )}

            {activeTab === 'test-cases-table' && (
              <div className="space-y-6">
                <h3 className="text-xl font-bold text-gray-800">Test Cases Table</h3>

                {getAllTestCases.length > 0 ? (
                  <div className="overflow-x-auto">
                    <table className="min-w-full divide-y divide-gray-200">
                      <thead className="bg-gradient-to-r from-blue-100 to-blue-200">
                        <tr>
                          <th className="px-4 py-3 text-left text-xs font-bold text-gray-800 uppercase">Test Case ID</th>
                          <th className="px-4 py-3 text-left text-xs font-bold text-gray-800 uppercase">Title</th>
                          <th className="px-4 py-3 text-left text-xs font-bold text-gray-800 uppercase">Priority</th>
                          <th className="px-4 py-3 text-left text-xs font-bold text-gray-800 uppercase">Type</th>
                          <th className="px-4 py-3 text-left text-xs font-bold text-gray-800 uppercase">Tag</th>
                          <th className="px-4 py-3 text-left text-xs font-bold text-gray-800 uppercase">Sub Type</th>
                          <th className="px-4 py-3 text-left text-xs font-bold text-gray-800 uppercase">Status</th>
                        </tr>
                      </thead>
                      <tbody className="bg-white divide-y divide-gray-200">
                        {getAllTestCases.map((tc, idx) => (
                          <tr key={idx} className="hover:bg-gray-50">
                            <td className="px-4 py-3 text-sm text-gray-900">{tc.test_case_id || tc.id || `TC-${idx + 1}`}</td>
                            <td className="px-4 py-3 text-sm text-gray-900">{tc.test_case_title || tc.title || 'N/A'}</td>
                            <td className="px-4 py-3 text-sm">
                              <span className={`px-2 py-1 rounded text-xs font-medium ${(tc.test_priority || tc.priority) === 'High' ? 'bg-blue-100 text-blue-800' :
                                (tc.test_priority || tc.priority) === 'Medium' ? 'bg-yellow-100 text-yellow-800' :
                                  'bg-green-100 text-green-800'
                                }`}>
                                {tc.test_priority || tc.priority || 'Medium'}
                              </span>
                            </td>
                            <td className="px-4 py-3 text-sm text-gray-700">{tc.test_type || tc.type || 'Functional'}</td>
                            <td className="px-4 py-3 text-sm">
                              <span className="px-2 py-1 rounded text-xs font-medium bg-purple-100 text-purple-800">
                                {tc.test_tag || tc.tag || 'functional'}
                              </span>
                            </td>
                            <td className="px-4 py-3 text-sm text-gray-700">{tc.sub_type || 'positive'}</td>
                            <td className="px-4 py-3 text-sm">
                              <span className={`px-2 py-1 rounded text-xs font-medium ${(tc.status || 'Pending') === 'Passed' ? 'bg-green-100 text-green-800' :
                                (tc.status || 'Pending') === 'Failed' ? 'bg-blue-100 text-blue-800' :
                                  'bg-gray-100 text-gray-800'
                                }`}>
                                {tc.status || 'Pending'}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <p className="text-gray-500 text-sm">No test cases found</p>
                )}
              </div>
            )}

            {activeTab === 'coverage-summary' && summaryMetrics && (
              <div className="space-y-6">
                <div className="grid grid-cols-4 gap-3">
                  <div className="bg-gradient-to-br from-blue-50 to-blue-100 border-2 border-blue-200 rounded-lg p-3">
                    <div className="flex items-center justify-between">
                      <div>
                        <div className="text-xl font-bold text-blue-700">{summaryMetrics.totalTestCases}</div>
                        <div className="text-xs text-blue-600 font-medium mt-1">Total Test Cases</div>
                      </div>
                      <FileText className="h-6 w-6 text-blue-500 opacity-50" />
                    </div>
                  </div>
                  <div className="bg-gradient-to-br from-purple-50 to-purple-100 border-2 border-purple-200 rounded-lg p-3">
                    <div className="flex items-center justify-between">
                      <div>
                        <div className="text-xl font-bold text-purple-700">{summaryMetrics.coveragePercentage.toFixed(2)}%</div>
                        <div className="text-xs text-purple-600 font-medium mt-1">Coverage Percentage</div>
                      </div>
                      <BarChart3 className="h-6 w-6 text-purple-500 opacity-50" />
                    </div>
                  </div>
                  <div className="bg-gradient-to-br from-blue-50 to-blue-100 border-2 border-blue-200 rounded-lg p-3">
                    <div className="flex items-center justify-between">
                      <div>
                        <div className="text-xl font-bold text-blue-700">{summaryMetrics.highPriority}</div>
                        <div className="text-xs text-blue-600 font-medium mt-1">High Priority Cases</div>
                      </div>
                      <Target className="h-6 w-6 text-blue-500 opacity-50" />
                    </div>
                  </div>
                  <div className="bg-gradient-to-br from-gray-50 to-gray-100 border-2 border-gray-200 rounded-lg p-3">
                    <div className="flex items-center justify-between">
                      <div>
                        <div className="text-xl font-bold text-gray-700">{summaryMetrics.pendingCases}</div>
                        <div className="text-xs text-gray-600 font-medium mt-1">Pending Cases</div>
                      </div>
                      <Pin className="h-6 w-6 text-gray-500 opacity-50" />
                    </div>
                  </div>
                  <div className="bg-gradient-to-br from-green-50 to-green-100 border-2 border-green-200 rounded-lg p-3">
                    <div className="flex items-center justify-between">
                      <div>
                        <div className="text-xl font-bold text-green-700">{summaryMetrics.functionalTests}</div>
                        <div className="text-xs text-green-600 font-medium mt-1">Functional Tests</div>
                      </div>
                      <Wrench className="h-6 w-6 text-green-500 opacity-50" />
                    </div>
                  </div>
                  <div className="bg-gradient-to-br from-indigo-50 to-indigo-100 border-2 border-indigo-200 rounded-lg p-3">
                    <div className="flex items-center justify-between">
                      <div>
                        <div className="text-xl font-bold text-indigo-700">{summaryMetrics.securityTests}</div>
                        <div className="text-xs text-indigo-600 font-medium mt-1">Security Tests</div>
                      </div>
                      <AlertCircle className="h-6 w-6 text-indigo-500 opacity-50" />
                    </div>
                  </div>
                  <div className="bg-gradient-to-br from-yellow-50 to-yellow-100 border-2 border-yellow-200 rounded-lg p-3">
                    <div className="flex items-center justify-between">
                      <div>
                        <div className="text-xl font-bold text-yellow-700">{summaryMetrics.smokeTests}</div>
                        <div className="text-xs text-yellow-600 font-medium mt-1">Smoke Tests</div>
                      </div>
                      <Tag className="h-6 w-6 text-yellow-500 opacity-50" />
                    </div>
                  </div>
                  <div className="bg-gradient-to-br from-pink-50 to-pink-100 border-2 border-pink-200 rounded-lg p-3">
                    <div className="flex items-center justify-between">
                      <div>
                        <div className="text-xl font-bold text-pink-700">{summaryMetrics.regressionTests}</div>
                        <div className="text-xs text-pink-600 font-medium mt-1">Regression Tests</div>
                      </div>
                      <BarChart3 className="h-6 w-6 text-pink-500 opacity-50" />
                    </div>
                  </div>
                </div>

                <div className="bg-white rounded-lg shadow-md p-6">
                  <h4 className="text-lg font-semibold text-gray-800 mb-4">Coverage Breakdown</h4>
                  {renderHorizontalBarChart(
                    {
                      'Execution Coverage': summaryMetrics.totalTestCases,
                      'Pass Rate': 0,
                      'Story Coverage': metrics.percentage
                    },
                    '',
                    null,
                    140
                  )}
                </div>

                <div className="bg-white rounded-lg shadow-md p-6">
                  <div className="flex items-center mb-4">
                    <Pin className="h-5 w-5 text-blue-600 mr-2" />
                    <h4 className="text-lg font-semibold text-gray-800">Execution Status Overview</h4>
                  </div>
                  {renderHorizontalBarChart(
                    statusDistribution,
                    '',
                    null,
                    16
                  )}
                </div>
              </div>
            )}
          </div>

          <div className="bg-white border-t border-gray-200 p-6">
            <div className="flex flex-wrap gap-4">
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
                  setResults(null)
                  setUserStoryId('')
                  setError('')
                  setSearchQuery('')
                }}
                className="flex-1 min-w-[200px] bg-gray-500 hover:bg-gray-600 text-white px-4 py-3 rounded-lg font-medium transition-colors flex items-center justify-center"
              >
                Analyze Another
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

export default CoverageAnalysis
