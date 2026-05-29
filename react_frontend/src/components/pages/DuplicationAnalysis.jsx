import { AlertCircle, AlertTriangle, Check, CheckCircle, Download, GitCompare, Info, Loader, Trash2, X, Users, ChevronDown } from 'lucide-react'
import { useEffect, useState } from 'react'
import { apiService } from '../../services/api'
import Toast from '../Toast'
import logger from '../../utils/logger'

function DuplicationAnalysis() {
  const [similarityThreshold, setSimilarityThreshold] = useState(70)
  const [maxResults, setMaxResults] = useState(20)
  const [indexName, setIndexName] = useState('')
  const [availableIndexes, setAvailableIndexes] = useState([])
  const [loadingIndexes, setLoadingIndexes] = useState(true)
  const [debugMode, setDebugMode] = useState(false)
  const [loading, setLoading] = useState(false)
  const [results, setResults] = useState(null)
  const [error, setError] = useState('')
  const [toast, setToast] = useState({ message: '', type: '', show: false })
  const [expandedGroups, setExpandedGroups] = useState({})
  const [selectedForComparison, setSelectedForComparison] = useState(null)
  const [showInfoTooltip, setShowInfoTooltip] = useState(false)

  const [comparisonMode, setComparisonMode] = useState(false)
  const [availableUserStories, setAvailableUserStories] = useState([])
  const [selectedUserStories, setSelectedUserStories] = useState([])
  const [loadingUserStories, setLoadingUserStories] = useState(false)
  const [comparisonResults, setComparisonResults] = useState(null)
  const [expandedComparisons, setExpandedComparisons] = useState({})

  useEffect(() => {
    logger.info('DuplicationAnalysis page loaded', null, { component: 'DuplicationAnalysis.jsx', action: 'mount' })
    loadIndexSettings()
  }, [])

  const loadIndexSettings = async () => {
    setLoadingIndexes(true)
    try {
      const [indexesResponse, defaultIndexResponse] = await Promise.all([
        apiService.getAvailableIndexes(),
        apiService.getDefaultIndex()
      ])

      if (indexesResponse.success) {
        setAvailableIndexes(indexesResponse.indexes || [])
      }

      if (defaultIndexResponse.success && defaultIndexResponse.default_index) {
        setIndexName(defaultIndexResponse.default_index)
      } else if (indexesResponse.indexes && indexesResponse.indexes.length > 0) {
        // Fallback to first available index if no default is set
        setIndexName(indexesResponse.indexes[0].name)
      }
    } catch (err) {
      logger.error('Error loading index settings:', { error: String(err) }, { component: 'DuplicationAnalysis.jsx' })
      const errorMessage = 'Failed to load index settings'
      setError(errorMessage)
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'DuplicationAnalysis.jsx' })
      setToast({ message: errorMessage, type: 'error', show: true })
    } finally {
      setLoadingIndexes(false)
    }
  }

  const handleAnalyze = async () => {
    logger.info('Running duplication analysis', null, { component: 'DuplicationAnalysis.jsx', action: 'handleAnalyze' })
    setLoading(true)
    setError('')

    try {
      // Use poc similarity analysis - simple cosine similarity approach
      // Send similarity_threshold: 0.0 to show ALL pairs (like old branch)
      // The similarityThreshold is used only for UI classification, not backend filtering
      const response = await apiService.getDuplicationAnalysis({
        index_name: indexName.split('__')[0],
        similarity_threshold: similarityThreshold / 100, // Show all pairs (filtering happens in UI based on similarityThreshold)
        max_results: maxResults,
        debug_mode: debugMode
      })

      if (response.success) {
        setResults(response)
        const successMessage = 'Analysis completed successfully!'
        logger.info('[UI] SUCCESS', { message: String(successMessage) }, { component: 'DuplicationAnalysis.jsx' })
        setToast({ message: successMessage, type: 'success', show: true })
      } else {
        const errorMessage = response.error || 'Analysis failed'
        setError(errorMessage)
        logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'DuplicationAnalysis.jsx' })
        setToast({ message: errorMessage, type: 'error', show: true })
      }
    } catch (err) {
      const errorMessage = err.response?.data?.detail || err.message || 'Failed to analyze duplicates'
      setError(errorMessage)
      logger.error('[UI] ERROR', { message: String('Analysis failed') }, { component: 'DuplicationAnalysis.jsx' })
      setToast({ message: 'Analysis failed', type: 'error', show: true })
    } finally {
      setLoading(false)
    }
  }

  const toggleGroup = (groupId) => {
    setExpandedGroups(prev => ({
      ...prev,
      [groupId]: !prev[groupId]
    }))
  }

  const handleCompare = (testCase1, testCase2, similarityData = null, groupIndex = null, duplicateIndex = null) => {
    setSelectedForComparison({ testCase1, testCase2, similarityData, groupIndex, duplicateIndex })
  }

  const closeComparison = () => {
    setSelectedForComparison(null)
  }

  const getSimilarityColor = (score) => {
    if (score >= 90) return 'bg-blue-100 text-blue-800 border-blue-300'
    if (score >= 75) return 'bg-orange-100 text-orange-800 border-orange-300'
    if (score >= 60) return 'bg-yellow-100 text-yellow-800 border-yellow-300'
    return 'bg-green-100 text-green-800 border-green-300'
  }

  const getSimilarityLabel = (score) => {
    if (score >= 90) return 'Very High'
    if (score >= 75) return 'High'
    if (score >= 60) return 'Medium'
    return 'Low'
  }

  const handleKeep = (groupIndex, duplicateIndex) => {
    if (!results) return

    const newResults = { ...results }
    // Remove the duplicate from the group
    newResults.duplicate_groups[groupIndex].duplicates.splice(duplicateIndex, 1)

    // If no duplicates left in group, remove the group
    if (newResults.duplicate_groups[groupIndex].duplicates.length === 0) {
      newResults.duplicate_groups.splice(groupIndex, 1)
      // Clean up expanded state
      const newExpandedGroups = { ...expandedGroups }
      delete newExpandedGroups[groupIndex]
      setExpandedGroups(newExpandedGroups)
    }

    setResults(newResults)
    logger.info('[UI] SUCCESS', { message: String('Duplicate ignored (kept as separate)') }, { component: 'DuplicationAnalysis.jsx' })
    setToast({ message: 'Duplicate ignored (kept as separate)', type: 'success', show: true })
  }

  const handleDelete = (groupIndex, duplicateIndex) => {
    if (!results) return

    // In a real implementation, this would call the backend to delete the test case
    // await apiService.deleteTestCase(id)

    const newResults = { ...results }
    // Remove the duplicate from the group
    newResults.duplicate_groups[groupIndex].duplicates.splice(duplicateIndex, 1)

    // If no duplicates left in group, remove the group
    if (newResults.duplicate_groups[groupIndex].duplicates.length === 0) {
      newResults.duplicate_groups.splice(groupIndex, 1)
      // Clean up expanded state
      const newExpandedGroups = { ...expandedGroups }
      delete newExpandedGroups[groupIndex]
      setExpandedGroups(newExpandedGroups)
    }

    setResults(newResults)
    logger.info('[UI] SUCCESS', { message: String('Duplicate deleted') }, { component: 'DuplicationAnalysis.jsx' })
    setToast({ message: 'Duplicate deleted', type: 'success', show: true })
  }

  const handleExport = () => {
    if (!results || !results.duplicate_groups) return

    let csvContent = 'Group ID,Type,ID,User Story ID,Title,Description,Similarity Score\n'

    results.duplicate_groups.forEach((group, index) => {
      const groupId = index + 1

      // Original
      if (group.original) {
        csvContent += `${groupId},Original,${group.original.test_case_id || ''},${group.original.user_story_id || ''},"${(group.original.test_case_title || group.original.title || '').replace(/"/g, '""')}","${(group.original.test_case_description || group.original.description || '').replace(/"/g, '""')}",N/A\n`
      }

      // Duplicates
      if (group.duplicates) {
        group.duplicates.forEach(dup => {
          csvContent += `${groupId},Duplicate,${dup.test_case_id || ''},${dup.user_story_id || ''},"${(dup.test_case_title || dup.title || '').replace(/"/g, '""')}","${(dup.test_case_description || dup.description || '').replace(/"/g, '""')}",${dup.similarity_score || (group.cosine_similarity * 100).toFixed(1) || ''}\n`
        })
      }
    })

    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.setAttribute('href', url)
    link.setAttribute('download', `duplication_analysis_${new Date().toISOString()}.csv`)
    link.style.visibility = 'hidden'
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
  }

  const renderTextDiff = (text1, text2) => {
    // Simple word-based diff highlighting
    const words1 = text1?.split(' ') || []
    const words2 = text2?.split(' ') || []

    return (
      <div className="grid grid-cols-2 gap-4">
        <div className="bg-blue-50 rounded p-3">
          <div className="text-xs font-medium text-blue-700 mb-2">Original</div>
          <div className="text-sm text-gray-800">{text1}</div>
        </div>
        <div className="bg-green-50 rounded p-3">
          <div className="text-xs font-medium text-green-700 mb-2">Duplicate</div>
          <div className="text-sm text-gray-800">{text2}</div>
        </div>
      </div>
    )
  }

  const loadUserStories = async () => {
    if (!indexName) return
    setLoadingUserStories(true)
    try {
      const response = await apiService.getUserStoriesList(indexName.split('__')[0])
      if (response.success) {
        setAvailableUserStories(response.user_stories || [])
      }
    } catch (err) {
      logger.error('Error loading user stories:', { error: String(err) }, { component: 'DuplicationAnalysis.jsx' })
      logger.error('[UI] ERROR', { message: String('Failed to load user stories') }, { component: 'DuplicationAnalysis.jsx' })
      setToast({ message: 'Failed to load user stories', type: 'error', show: true })
    } finally {
      setLoadingUserStories(false)
    }
  }

  const handleToggleComparisonMode = () => {
    const newMode = !comparisonMode
    setComparisonMode(newMode)
    if (newMode && availableUserStories.length === 0) {
      loadUserStories()
    }
    setComparisonResults(null)
    setSelectedUserStories([])
  }

  const handleUserStorySelect = (userStoryId) => {
    setSelectedUserStories(prev => {
      if (prev.includes(userStoryId)) {
        return prev.filter(id => id !== userStoryId)
      } else {
        return [...prev, userStoryId]
      }
    })
  }

  const handleCompareUserStories = async () => {
    logger.info('Comparing user stories for duplication', null, { component: 'DuplicationAnalysis.jsx', action: 'handleCompareUserStories' })
    if (selectedUserStories.length < 2) {
      logger.error('[UI] ERROR', { message: String('Please select at least 2 user stories to compare') }, { component: 'DuplicationAnalysis.jsx' })
      setToast({ message: 'Please select at least 2 user stories to compare', type: 'error', show: true })
      return
    }

    setLoading(true)
    setError('')

    try {
      const response = await apiService.compareUserStories({
        user_story_ids: selectedUserStories,
        index_name: indexName.split('__')[0],
        debug_mode: debugMode
      })

      if (response.success) {
        setComparisonResults(response)
        logger.info('[UI] SUCCESS', { message: String('User story comparison completed!') }, { component: 'DuplicationAnalysis.jsx' })
        setToast({ message: 'User story comparison completed!', type: 'success', show: true })
      } else {
        const errorMessage = response.error || 'Comparison failed'
        setError(errorMessage)
        logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'DuplicationAnalysis.jsx' })
        setToast({ message: errorMessage, type: 'error', show: true })
      }
    } catch (err) {
      const errorMessage = err.response?.data?.detail || err.message || 'Failed to compare user stories'
      setError(errorMessage)
      logger.error('[UI] ERROR', { message: String('Comparison failed') }, { component: 'DuplicationAnalysis.jsx' })
      setToast({ message: 'Comparison failed', type: 'error', show: true })
    } finally {
      setLoading(false)
    }
  }

  const toggleComparison = (comparisonId) => {
    setExpandedComparisons(prev => ({
      ...prev,
      [comparisonId]: !prev[comparisonId]
    }))
  }

  const handleExportComparisonResults = () => {
    if (!comparisonResults || !comparisonResults.comparison_results) return

    let csvContent = 'User Story 1,User Story 2,Test Cases 1,Test Cases 2,Avg Similarity,Max Similarity,High Similarity Pairs\n'

    comparisonResults.comparison_results.forEach(result => {
      csvContent += `${result.user_story_1},${result.user_story_2},${result.test_case_count_1},${result.test_case_count_2},${result.average_similarity}%,${result.max_similarity}%,${result.high_similarity_pairs}\n`
    })

    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.setAttribute('href', url)
    link.setAttribute('download', `user_story_comparison_${new Date().toISOString()}.csv`)
    link.style.visibility = 'hidden'
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
  }

  return (
    <div className="max-w-7xl mx-auto">
      <div className="flex items-center gap-3 mb-2">
        <h2 className="text-3xl font-bold text-gray-800">Duplication Analysis</h2>

        {/* Info Icon with Tooltip */}
        <div className="relative">
          <button
            onMouseEnter={() => setShowInfoTooltip(true)}
            onMouseLeave={() => setShowInfoTooltip(false)}
            onClick={() => setShowInfoTooltip(!showInfoTooltip)}
            className="text-blue-600 hover:text-blue-800 focus:outline-none transition-colors"
            aria-label="About Simple Cosine Similarity Analysis"
          >
            <Info className="h-6 w-6" />
          </button>

          {/* Tooltip */}
          {showInfoTooltip && (
            <div className="absolute left-0 top-8 z-50 w-[600px] bg-white border-2 border-blue-300 rounded-lg shadow-2xl p-5">
              <div className="text-sm text-gray-800 space-y-3">
                <h3 className="font-bold text-blue-900 text-base mb-2">About Simple Cosine Similarity Analysis</h3>

                <div>
                  <p className="font-semibold text-gray-900 mb-1">How it works:</p>
                  <ul className="list-disc list-inside space-y-1 ml-3 text-gray-700">
                    <li><strong>Embedding Retrieval:</strong> Gets embeddings from the specified index</li>
                    <li><strong>Cosine Similarity:</strong> Compares each document with each other using cosine similarity</li>
                    <li><strong>Simple Logic:</strong> No complex field comparisons - just direct embedding comparison</li>
                    <li><strong>Complete Data:</strong> Shows all test case data for each comparison</li>
                  </ul>
                </div>

                <div>
                  <p className="font-semibold text-gray-900 mb-1">What you get:</p>
                  <ul className="list-disc list-inside space-y-1 ml-3 text-gray-700">
                    <li><strong>Test Case IDs:</strong> Easy identification of compared documents</li>
                    <li><strong>Cosine Similarity Scores:</strong> Mathematical similarity (0-1 scale)</li>
                    <li><strong>Complete Data:</strong> Title, description, test steps, expected results</li>
                    <li><strong>Sorted Results:</strong> Highest similarity first</li>
                  </ul>
                </div>

                <div>
                  <p className="font-semibold text-gray-900 mb-1">Similarity Categories:</p>
                  <ul className="list-disc list-inside space-y-1 ml-3 text-gray-700">
                    <li><strong>Very High (&gt;90%):</strong> Nearly identical test cases</li>
                    <li><strong>High (70-90%):</strong> Very similar test cases</li>
                    <li><strong>Medium (50-70%):</strong> Somewhat similar test cases</li>
                    <li><strong>Low (&lt;50%):</strong> Different test cases</li>
                  </ul>
                </div>

                <button
                  onClick={() => setShowInfoTooltip(false)}
                  className="mt-2 px-3 py-1 bg-blue-600 text-white text-xs rounded hover:bg-blue-700 transition-colors"
                >
                  Close
                </button>
              </div>
            </div>
          )}
        </div>
      </div>

      <p className="text-gray-600 mb-6">Simple cosine similarity analysis using embeddings from the index</p>

      {/* Control Panel */}
      <div className="bg-white rounded-lg shadow-md p-6 mb-6">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-6 mb-6">
          {/* Similarity Threshold */}
          <div>
            <div className="flex items-center justify-between mb-3">
              <label className="block text-sm font-medium text-gray-700">
                Similarity Threshold
              </label>
              <span className="text-2xl font-bold text-primary">{similarityThreshold}%</span>
            </div>
            <input
              type="range"
              min="0"
              max="100"
              step="1"
              value={similarityThreshold}
              onChange={(e) => setSimilarityThreshold(parseInt(e.target.value))}
              className="w-full h-2 bg-gray-200 rounded-lg appearance-none cursor-pointer accent-primary"
            />
            <div className="flex justify-between text-xs text-gray-500 mt-1">
              <span>0%</span>
              <span>50%</span>
              <span>100%</span>
            </div>
            <p className="text-xs text-gray-600 mt-2">
              Pairs with overlap percentage above this threshold will be classified as duplicates. Default: 70%
            </p>
          </div>

          {/* Max Results */}
          <div>
            <div className="flex items-center justify-between mb-3">
              <label className="block text-sm font-medium text-gray-700">
                Max Results
              </label>
              <span className="text-xl font-bold text-primary">{maxResults}</span>
            </div>
            <input
              type="range"
              min="5"
              max="50"
              step="5"
              value={maxResults}
              onChange={(e) => setMaxResults(parseInt(e.target.value))}
              className="w-full h-2 bg-gray-200 rounded-lg appearance-none cursor-pointer accent-primary"
            />
            <div className="flex justify-between text-xs text-gray-500 mt-1">
              <span>5</span>
              <span>25</span>
              <span>50</span>
            </div>
            <p className="text-xs text-gray-600 mt-2">
              Maximum number of similarity pairs to display
            </p>
          </div>

          {/* Index Name & Debug */}
          <div>
            <div className="mb-4">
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
                    <option key={`${idx.name}_${idx.type || ''}`} value={`${idx.name}__${idx.type || ''}`}>
                      {idx.name} {idx.type ? `(${idx.type})` : ''}
                    </option>
                  ))}
                </select>
              )}
              {availableIndexes.length === 0 && !loadingIndexes && (
                <p className="text-xs text-gray-500 mt-2">No indexes available. Please check your storage provider configuration.</p>
              )}
            </div>
            <div className="flex items-center">
              <input
                type="checkbox"
                id="debugMode"
                checked={debugMode}
                onChange={(e) => setDebugMode(e.target.checked)}
                className="h-4 w-4 text-primary focus:ring-primary border-gray-300 rounded"
              />
              <label htmlFor="debugMode" className="ml-2 text-sm text-gray-700">
                Debug Mode
              </label>
            </div>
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

        <button
          onClick={handleAnalyze}
          disabled={loading || !indexName || loadingIndexes}
          className="w-full bg-gradient-to-r from-blue-200 to-blue-300 hover:from-blue-300 hover:to-blue-400 text-blue-800 px-6 py-3 rounded-lg font-medium disabled:opacity-50 disabled:cursor-not-allowed transition-all flex items-center justify-center"
        >
          {loading ? (
            <>
              <Loader className="animate-spin h-5 w-5 mr-2" />
              Analyzing Duplicates...
            </>
          ) : (
            <>
              <GitCompare className="h-5 w-5 mr-2" />
              Analyze Duplicates
            </>
          )}
        </button>
      </div>

      {/* User Story Comparison Section */}
      <div className="bg-white rounded-lg shadow-md p-6 mb-6">
        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-2">
            <Users className="h-5 w-5 text-purple-600" />
            <h3 className="text-lg font-semibold text-gray-800">Compare User Stories</h3>
          </div>
          <button
            onClick={handleToggleComparisonMode}
            className={`px-4 py-2 rounded-lg font-medium transition-all flex items-center gap-2 ${comparisonMode
              ? 'bg-purple-600 text-white hover:bg-purple-700'
              : 'bg-purple-100 text-purple-700 hover:bg-purple-200'
              }`}
          >
            <GitCompare className="h-4 w-4" />
            {comparisonMode ? 'Close Comparison' : 'Compare Specific Stories'}
          </button>
        </div>

        {comparisonMode && (
          <div className="space-y-4">
            <p className="text-sm text-gray-600">
              Select two or more user stories to identify duplicate test cases between them.
            </p>

            {loadingUserStories ? (
              <div className="flex items-center justify-center py-8">
                <Loader className="animate-spin h-6 w-6 text-purple-600 mr-2" />
                <span className="text-gray-600">Loading user stories...</span>
              </div>
            ) : availableUserStories.length === 0 ? (
              <div className="text-center py-8 bg-gray-50 rounded-lg">
                <AlertCircle className="h-8 w-8 text-gray-400 mx-auto mb-2" />
                <p className="text-gray-600">No user stories found in the selected index.</p>
                <button
                  onClick={loadUserStories}
                  className="mt-2 text-purple-600 hover:text-purple-800 text-sm font-medium"
                >
                  Refresh User Stories
                </button>
              </div>
            ) : (
              <>
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 max-h-64 overflow-y-auto p-2 border border-gray-200 rounded-lg bg-gray-50">
                  {availableUserStories.map((story) => (
                    <div
                      key={story.user_story_id}
                      onClick={() => handleUserStorySelect(story.user_story_id)}
                      className={`p-3 rounded-lg border-2 cursor-pointer transition-all ${selectedUserStories.includes(story.user_story_id)
                        ? 'border-purple-500 bg-purple-50'
                        : 'border-gray-200 bg-white hover:border-purple-300 hover:bg-purple-25'
                        }`}
                    >
                      <div className="flex items-start justify-between">
                        <div className="flex-1 min-w-0">
                          <div className="font-medium text-gray-900 truncate">{story.user_story_id}</div>
                          {story.user_story_title && (
                            <div className="text-xs text-gray-500 truncate mt-1">{story.user_story_title}</div>
                          )}
                        </div>
                        <div className="flex items-center ml-2">
                          <span className="px-2 py-1 bg-gray-100 text-gray-600 text-xs rounded-full">
                            {story.test_case_count} TCs
                          </span>
                          {selectedUserStories.includes(story.user_story_id) && (
                            <Check className="h-4 w-4 text-purple-600 ml-2" />
                          )}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>

                <div className="flex items-center justify-between">
                  <div className="text-sm text-gray-600">
                    <span className="font-medium text-purple-600">{selectedUserStories.length}</span> user stories selected
                    {selectedUserStories.length >= 2 && (
                      <span className="text-green-600 ml-2">✓ Ready to compare</span>
                    )}
                  </div>
                  <div className="flex gap-2">
                    {selectedUserStories.length > 0 && (
                      <button
                        onClick={() => setSelectedUserStories([])}
                        className="px-3 py-2 text-sm text-gray-600 hover:text-gray-800 hover:bg-gray-100 rounded-lg transition-colors"
                      >
                        Clear Selection
                      </button>
                    )}
                    <button
                      onClick={handleCompareUserStories}
                      disabled={loading || selectedUserStories.length < 2}
                      className="px-6 py-2 bg-gradient-to-r from-purple-500 to-purple-600 hover:from-purple-600 hover:to-purple-700 text-white rounded-lg font-medium disabled:opacity-50 disabled:cursor-not-allowed transition-all flex items-center gap-2"
                    >
                      {loading ? (
                        <>
                          <Loader className="animate-spin h-4 w-4" />
                          Comparing...
                        </>
                      ) : (
                        <>
                          <GitCompare className="h-4 w-4" />
                          Compare Selected
                        </>
                      )}
                    </button>
                  </div>
                </div>
              </>
            )}

            {/* Comparison Results */}
            {comparisonResults && (
              <div className="mt-6 space-y-4">
                <div className="flex items-center justify-between">
                  <h4 className="font-semibold text-gray-800">Comparison Results</h4>
                  <button
                    onClick={handleExportComparisonResults}
                    className="flex items-center gap-2 px-3 py-1.5 bg-green-600 text-white text-sm rounded-lg hover:bg-green-700 transition-colors"
                  >
                    <Download className="h-4 w-4" />
                    Export
                  </button>
                </div>

                {/* Summary Stats */}
                <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
                  <div className="bg-purple-50 border border-purple-200 rounded-lg p-3">
                    <div className="text-2xl font-bold text-purple-700">{comparisonResults.summary?.total_user_stories || 0}</div>
                    <div className="text-xs text-purple-600">User Stories</div>
                  </div>
                  <div className="bg-blue-50 border border-blue-200 rounded-lg p-3">
                    <div className="text-2xl font-bold text-blue-700">{comparisonResults.summary?.total_test_cases || 0}</div>
                    <div className="text-xs text-blue-600">Test Cases</div>
                  </div>
                  <div className="bg-orange-50 border border-orange-200 rounded-lg p-3">
                    <div className="text-2xl font-bold text-orange-700">{comparisonResults.summary?.total_cross_comparisons || 0}</div>
                    <div className="text-xs text-orange-600">Comparisons</div>
                  </div>
                  <div className="bg-red-50 border border-red-200 rounded-lg p-3">
                    <div className="text-2xl font-bold text-red-700">{comparisonResults.summary?.potential_duplicates || 0}</div>
                    <div className="text-xs text-red-600">Potential Duplicates</div>
                  </div>
                  <div className="bg-green-50 border border-green-200 rounded-lg p-3">
                    <div className="text-2xl font-bold text-green-700">{comparisonResults.comparison_results?.length || 0}</div>
                    <div className="text-xs text-green-600">Story Pairs</div>
                  </div>
                </div>

                {/* Comparison Results List */}
                {comparisonResults.comparison_results && comparisonResults.comparison_results.length > 0 ? (
                  <div className="space-y-3">
                    {comparisonResults.comparison_results.map((result, idx) => (
                      <div key={idx} className="bg-white border border-gray-200 rounded-lg overflow-hidden">
                        <div
                          className="px-4 py-3 bg-gray-50 cursor-pointer hover:bg-gray-100 transition-colors"
                          onClick={() => toggleComparison(idx)}
                        >
                          <div className="flex items-center justify-between">
                            <div className="flex items-center gap-4">
                              <div className="flex items-center gap-2">
                                <span className="font-medium text-gray-800">{result.user_story_1}</span>
                                <span className="text-gray-400">↔</span>
                                <span className="font-medium text-gray-800">{result.user_story_2}</span>
                              </div>
                            </div>
                            <div className="flex items-center gap-4">
                              <div className="text-sm text-gray-600">
                                <span className="font-medium">{result.test_case_count_1}</span> × <span className="font-medium">{result.test_case_count_2}</span> TCs
                              </div>
                              <span className={`px-3 py-1 rounded-full text-xs font-medium border ${getSimilarityColor(result.max_similarity)}`}>
                                Max: {result.max_similarity}%
                              </span>
                              {result.high_similarity_pairs > 0 && (
                                <span className="px-2 py-1 bg-red-100 text-red-700 text-xs rounded-full">
                                  {result.high_similarity_pairs} duplicates
                                </span>
                              )}
                              <ChevronDown className={`h-5 w-5 text-gray-400 transition-transform ${expandedComparisons[idx] ? 'rotate-180' : ''}`} />
                            </div>
                          </div>
                        </div>

                        {expandedComparisons[idx] && result.duplicate_pairs && (
                          <div className="p-4 space-y-3 border-t border-gray-200">
                            {result.duplicate_pairs.slice(0, 10).map((pair, pairIdx) => (
                              <div key={pairIdx} className="bg-gray-50 rounded-lg p-3">
                                <div className="flex items-center justify-between mb-2">
                                  <span className={`px-2 py-1 rounded text-xs font-medium border ${getSimilarityColor(pair.similarity_score)}`}>
                                    {pair.similarity_score}% Similar
                                  </span>
                                  <button
                                    onClick={() => handleCompare(pair.doc1, pair.doc2, pair, null, null)}
                                    className="text-xs text-blue-600 hover:text-blue-800 font-medium"
                                  >
                                    View Details
                                  </button>
                                </div>
                                <div className="grid grid-cols-2 gap-3 text-sm">
                                  <div className="bg-blue-50 p-2 rounded">
                                    <div className="text-xs text-blue-600 mb-1">{pair.doc1.user_story_id}</div>
                                    <div className="font-medium text-gray-800 truncate">{pair.doc1.test_case_title || 'Untitled'}</div>
                                  </div>
                                  <div className="bg-purple-50 p-2 rounded">
                                    <div className="text-xs text-purple-600 mb-1">{pair.doc2.user_story_id}</div>
                                    <div className="font-medium text-gray-800 truncate">{pair.doc2.test_case_title || 'Untitled'}</div>
                                  </div>
                                </div>
                              </div>
                            ))}
                            {result.duplicate_pairs.length > 10 && (
                              <div className="text-center text-sm text-gray-500 py-2">
                                ... and {result.duplicate_pairs.length - 10} more pairs
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="text-center py-8 bg-green-50 rounded-lg">
                    <CheckCircle className="h-10 w-10 text-green-500 mx-auto mb-2" />
                    <p className="text-gray-700 font-medium">No significant duplicates found between the selected user stories!</p>
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Results Section */}
      {results && (
        <div className="space-y-6">
          {/* Export Button */}
          <div className="flex justify-end">
            <button
              onClick={handleExport}
              className="flex items-center gap-2 px-4 py-2 bg-green-600 text-white rounded-lg hover:bg-green-700 transition-colors shadow-sm"
            >
              <Download className="h-4 w-4" />
              Export Results
            </button>
          </div>

          {/* Summary Stats */}
          <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
            <div className="bg-gradient-to-br from-blue-50 to-blue-100 border-2 border-blue-200 rounded-lg p-5">
              <div className="text-3xl font-bold text-blue-700">{results.total_documents || results.total_test_cases || 0}</div>
              <div className="text-sm text-blue-600 font-medium mt-1">Total Documents</div>
            </div>

            <div className="bg-gradient-to-br from-purple-50 to-purple-100 border-2 border-purple-200 rounded-lg p-5">
              <div className="text-3xl font-bold text-purple-700">{results.total_comparisons || 0}</div>
              <div className="text-sm text-purple-600 font-medium mt-1">Total Comparisons</div>
            </div>

            <div className="bg-gradient-to-br from-orange-50 to-orange-100 border-2 border-orange-200 rounded-lg p-5">
              <div className="text-3xl font-bold text-orange-700">{results.similarities_shown || results.total_duplicates || results.duplicate_groups?.length || 0}</div>
              <div className="text-sm text-orange-600 font-medium mt-1">Results Shown</div>
            </div>

            <div className="bg-gradient-to-br from-green-50 to-green-100 border-2 border-green-200 rounded-lg p-5">
              <div className="text-3xl font-bold text-green-700">
                {results.success ? 'Success' : 'Warning'}
              </div>
              <div className="text-sm text-green-600 font-medium mt-1">
                {results.success ? 'Working' : 'No results'}
              </div>
            </div>
          </div>

          {/* Duplicate Groups */}
          {results.duplicate_groups && results.duplicate_groups.length > 0 ? (
            <div className="space-y-4">
              {results.duplicate_groups.map((group, groupIndex) => {
                const groupKey = group.original?.id || group.original?.test_case_id || `group-${groupIndex}`
                return (
                  <div key={groupKey} className="bg-white rounded-lg shadow-md overflow-hidden">
                    <div
                      className="bg-gray-50 px-6 py-4 cursor-pointer hover:bg-gray-100 transition-colors"
                      onClick={() => toggleGroup(groupIndex)}
                    >
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-3">
                          <AlertTriangle className="h-5 w-5 text-orange-500" />
                          <div>
                            <h3 className="font-semibold text-gray-800">
                              Group #{groupIndex + 1}
                            </h3>
                            <p className="text-sm text-gray-600">
                              {group.duplicates?.length || 0} duplicate{group.duplicates?.length !== 1 ? 's' : ''} found
                            </p>
                          </div>
                        </div>
                        <div className="flex items-center gap-3">
                          <span className={`px-3 py-1 rounded-full text-xs font-medium border ${getSimilarityColor(group.max_similarity || group.cosine_similarity * 100 || 0)}`}>
                            {group.cosine_similarity !== undefined
                              ? `${(group.cosine_similarity * 100).toFixed(1)}% Similar`
                              : `${getSimilarityLabel(group.max_similarity || 0)} Similarity`}
                          </span>
                          <span className="text-gray-500">
                            {expandedGroups[groupIndex] ? '▼' : '▶'}
                          </span>
                        </div>
                      </div>
                    </div>

                    {expandedGroups[groupIndex] && (
                      <div className="p-6 space-y-4">
                        {/* Original Test Case */}
                        {group.original && (
                          <div className="bg-blue-50 border-2 border-blue-200 rounded-lg p-4">
                            <div className="flex items-center justify-between mb-2">
                              <span className="text-xs font-medium text-blue-700 uppercase">Original Test Case</span>
                              <span className="px-2 py-1 bg-blue-500 text-white rounded text-xs font-medium">
                                Reference
                              </span>
                            </div>
                            <div className="mb-2 space-y-1">
                              {group.original.user_story_id && (
                                <div className="text-xs text-gray-600">
                                  <span className="font-medium">User Story ID:</span> {group.original.user_story_id}
                                </div>
                              )}
                              {group.original.test_case_id && (
                                <div className="text-xs text-gray-600">
                                  <span className="font-medium">Test Case ID:</span> {group.original.test_case_id}
                                </div>
                              )}
                              {!group.original.user_story_id && !group.original.test_case_id && (
                                <div className="text-xs text-gray-500 italic">No IDs available</div>
                              )}
                            </div>
                            {(group.original.test_case_title || group.original.title) && (
                              <h4 className="font-semibold text-gray-900 mb-2">
                                {group.original.test_case_title || group.original.title}
                              </h4>
                            )}
                            {(group.original.test_case_description || group.original.description) && (
                              <p className="text-sm text-gray-700">
                                {group.original.test_case_description || group.original.description}
                              </p>
                            )}
                            {!group.original.test_case_title && !group.original.title && !group.original.test_case_description && !group.original.description && (
                              <p className="text-sm text-gray-500 italic">No content available for this test case</p>
                            )}
                          </div>
                        )}
                        {!group.original && (
                          <div className="bg-blue-50 border-2 border-blue-200 rounded-lg p-4">
                            <p className="text-sm text-gray-500 italic">Original test case data not available</p>
                          </div>
                        )}

                        {/* Duplicates */}
                        {group.duplicates && group.duplicates.length > 0 ? (
                          group.duplicates.map((duplicate, dupIndex) => (
                            <div key={dupIndex} className="bg-orange-50 border-2 border-orange-200 rounded-lg p-4">
                              <div className="flex items-center justify-between mb-3">
                                <div className="flex items-center gap-2">
                                  <span className="text-xs font-medium text-orange-700 uppercase">
                                    Duplicate #{dupIndex + 1}
                                  </span>
                                  <span className={`px-2 py-1 rounded text-xs font-medium border ${getSimilarityColor(duplicate.similarity_score || 0)}`}>
                                    {duplicate.similarity_score !== undefined
                                      ? `${duplicate.similarity_score}% Similar`
                                      : group.cosine_similarity !== undefined
                                        ? `${(group.cosine_similarity * 100).toFixed(1)}% Similar`
                                        : '0% Similar'}
                                  </span>
                                </div>
                                <div className="flex gap-2">
                                  <button
                                    onClick={() => handleCompare(group.original, duplicate, {
                                      similarity_score: duplicate.similarity_score,
                                      cosine_similarity: group.cosine_similarity,
                                      component_similarities: duplicate.component_similarities
                                    }, groupIndex, dupIndex)}
                                    className="px-3 py-1 bg-blue-500 hover:bg-blue-600 text-white text-xs rounded transition-colors flex items-center gap-1"
                                  >
                                    <GitCompare className="h-3 w-3" />
                                    Compare
                                  </button>
                                  <button
                                    onClick={() => handleKeep(groupIndex, dupIndex)}
                                    className="px-3 py-1 bg-green-500 hover:bg-green-600 text-white text-xs rounded transition-colors flex items-center gap-1"
                                  >
                                    <Check className="h-3 w-3" />
                                    Keep
                                  </button>
                                  <button
                                    onClick={() => handleDelete(groupIndex, dupIndex)}
                                    className="px-3 py-1 bg-red-500 hover:bg-red-600 text-white text-xs rounded transition-colors flex items-center gap-1"
                                  >
                                    <Trash2 className="h-3 w-3" />
                                    Delete
                                  </button>
                                </div>
                              </div>
                              <div className="mb-2 space-y-1">
                                {duplicate.user_story_id && (
                                  <div className="text-xs text-gray-600">
                                    <span className="font-medium">User Story ID:</span> {duplicate.user_story_id}
                                  </div>
                                )}
                                {duplicate.test_case_id && (
                                  <div className="text-xs text-gray-600">
                                    <span className="font-medium">Test Case ID:</span> {duplicate.test_case_id}
                                  </div>
                                )}
                                {!duplicate.user_story_id && !duplicate.test_case_id && (
                                  <div className="text-xs text-gray-500 italic">No IDs available</div>
                                )}
                              </div>
                              {(duplicate.test_case_title || duplicate.title) && (
                                <h4 className="font-semibold text-gray-900 mb-2">
                                  {duplicate.test_case_title || duplicate.title}
                                </h4>
                              )}
                              {(duplicate.test_case_description || duplicate.description) && (
                                <p className="text-sm text-gray-700">
                                  {duplicate.test_case_description || duplicate.description}
                                </p>
                              )}
                              {!duplicate.test_case_title && !duplicate.title && !duplicate.test_case_description && !duplicate.description && (
                                <p className="text-sm text-gray-500 italic">No content available for this duplicate</p>
                              )}
                            </div>
                          ))
                        ) : (
                          <div className="bg-orange-50 border-2 border-orange-200 rounded-lg p-4">
                            <p className="text-sm text-gray-500 italic">No duplicates data available</p>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          ) : (
            <div className="bg-white rounded-lg shadow-md p-12 text-center">
              <CheckCircle className="h-16 w-16 text-green-500 mx-auto mb-4" />
              <h3 className="text-xl font-bold text-gray-800 mb-2">No Duplicates Found!</h3>
              <p className="text-gray-600">
                No test cases with similarity above {similarityThreshold}% were detected. Try lowering the threshold or check if documents have embeddings.
              </p>
            </div>
          )}

          {/* Debug Information */}
          {debugMode && results.debug_info && (
            <div className="bg-gray-50 border border-gray-200 rounded-lg p-6">
              <h4 className="font-semibold text-gray-900 mb-3 flex items-center">
                🔧 Debug Information
              </h4>
              <pre className="bg-gray-800 text-green-400 p-4 rounded-lg overflow-x-auto text-xs">
                {JSON.stringify(results.debug_info, null, 2)}
              </pre>
            </div>
          )}

          {/* Recommendations */}
          {(results.total_duplicates > 0 || results.similarities_shown > 0) && (
            <div className="bg-blue-50 border border-blue-200 rounded-lg p-6">
              <h4 className="font-semibold text-blue-900 mb-3 flex items-center">
                <AlertTriangle className="h-5 w-5 mr-2" />
                Recommendations
              </h4>
              <ul className="text-sm text-blue-800 space-y-2">
                <li className="flex items-start">
                  <span className="mr-2">•</span>
                  <span>Review {results.similarities_shown || results.total_duplicates || 0} potential duplicate{results.similarities_shown !== 1 ? 's' : ''}</span>
                </li>
                <li className="flex items-start">
                  <span className="mr-2">•</span>
                  <span>Use "Compare" to see side-by-side differences</span>
                </li>
                <li className="flex items-start">
                  <span className="mr-2">•</span>
                  <span>Keep unique test cases and delete confirmed duplicates</span>
                </li>
                <li className="flex items-start">
                  <span className="mr-2">•</span>
                  <span>This analysis uses simple cosine similarity on embeddings - much faster than complex field-by-field comparison</span>
                </li>
              </ul>
            </div>
          )}
        </div>
      )}

      {/* Comparison Modal */}
      {selectedForComparison && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-lg shadow-xl max-w-5xl w-full max-h-[90vh] overflow-y-auto">
            <div className="sticky top-0 bg-white border-b border-gray-200 px-6 py-4 flex items-center justify-between">
              <h3 className="text-xl font-bold text-gray-800">
                Side-by-Side Comparison
              </h3>
              <button
                onClick={closeComparison}
                className="text-gray-400 hover:text-gray-600 transition-colors"
              >
                <X className="h-6 w-6" />
              </button>
            </div>

            <div className="p-6 space-y-6">
              {/* Similarity Metrics Header */}
              {selectedForComparison.similarityData && (
                <div className="bg-gradient-to-br from-blue-50 to-blue-100 rounded-lg p-6 border-2 border-blue-300">
                  <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-4">
                    <div className="bg-white rounded-lg p-3 border border-blue-200">
                      <div className="text-xs font-medium text-blue-700 mb-1">Overlap %</div>
                      <div className="text-2xl font-bold text-blue-900">
                        {selectedForComparison.similarityData.similarity_score !== undefined
                          ? `${selectedForComparison.similarityData.similarity_score.toFixed(2)}%`
                          : selectedForComparison.similarityData.cosine_similarity !== undefined
                            ? `${(selectedForComparison.similarityData.cosine_similarity * 100).toFixed(2)}%`
                            : 'N/A'}
                      </div>
                    </div>
                    <div className="bg-white rounded-lg p-3 border border-blue-200">
                      <div className="text-xs font-medium text-blue-700 mb-1">Cosine Similarity</div>
                      <div className="text-xl font-bold text-blue-900">
                        {selectedForComparison.similarityData.cosine_similarity !== undefined
                          ? selectedForComparison.similarityData.cosine_similarity.toFixed(4)
                          : 'N/A'}
                      </div>
                    </div>
                    <div className="bg-white rounded-lg p-3 border border-blue-200">
                      <div className="text-xs font-medium text-blue-700 mb-1">Category</div>
                      <div className="text-lg font-semibold text-blue-900">
                        {selectedForComparison.similarityData.similarity_score !== undefined
                          ? getSimilarityLabel(selectedForComparison.similarityData.similarity_score)
                          : selectedForComparison.similarityData.cosine_similarity !== undefined
                            ? getSimilarityLabel(selectedForComparison.similarityData.cosine_similarity * 100)
                            : 'Unknown'}
                      </div>
                    </div>
                    <div className="bg-white rounded-lg p-3 border border-blue-200">
                      <div className="text-xs font-medium text-blue-700 mb-1">Status</div>
                      <div className={`px-3 py-1 rounded text-sm font-medium border inline-block ${selectedForComparison.similarityData.similarity_score !== undefined
                        ? getSimilarityColor(selectedForComparison.similarityData.similarity_score)
                        : selectedForComparison.similarityData.cosine_similarity !== undefined
                          ? getSimilarityColor(selectedForComparison.similarityData.cosine_similarity * 100)
                          : 'bg-gray-100 text-gray-800 border-gray-300'
                        }`}>
                        {selectedForComparison.similarityData.similarity_score !== undefined
                          ? `${selectedForComparison.similarityData.similarity_score.toFixed(1)}% Similar`
                          : selectedForComparison.similarityData.cosine_similarity !== undefined
                            ? `${(selectedForComparison.similarityData.cosine_similarity * 100).toFixed(1)}% Similar`
                            : 'N/A'}
                      </div>
                    </div>
                  </div>

                  {/* Component-wise Similarities - Enhanced Display */}
                  {selectedForComparison.similarityData.component_similarities &&
                    Object.keys(selectedForComparison.similarityData.component_similarities).length > 0 && (
                      <div className="mt-4 pt-4 border-t-2 border-blue-300">
                        <div className="text-sm font-semibold text-blue-900 mb-3">Component-wise Overlap Percentages</div>
                        <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
                          {['title', 'description', 'expected_result', 'preconditions', 'test_steps'].map((componentKey) => {
                            const score = selectedForComparison.similarityData.component_similarities[componentKey] ||
                              selectedForComparison.similarityData.component_similarities[componentKey.replace('_', '_')] ||
                              selectedForComparison.similarityData.component_similarities[componentKey === 'test_steps' ? 'steps' : componentKey]
                            const componentName = componentKey === 'test_steps' ? 'Test Steps' :
                              componentKey === 'expected_result' ? 'Expected Result' :
                                componentKey.replace(/_/g, ' ').replace(/\b\w/g, l => l.toUpperCase())
                            const componentPct = score !== undefined ? (score * 100).toFixed(2) : 'N/A'
                            return (
                              <div key={componentKey} className="bg-white rounded-lg p-3 border-2 border-blue-200">
                                <div className="text-xs font-medium text-blue-600 mb-1">{componentName} %</div>
                                <div className="text-lg font-bold text-blue-900">{componentPct}{score !== undefined ? '%' : ''}</div>
                              </div>
                            )
                          })}
                        </div>
                      </div>
                    )}
                </div>
              )}

              {/* IDs */}
              <div className="bg-gray-50 rounded-lg p-4">
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <div className="text-xs font-medium text-gray-500 mb-1">Document 1</div>
                    <div className="text-sm font-semibold text-gray-800 mb-2">ID: {selectedForComparison.testCase1?.id || selectedForComparison.testCase1?.test_case_id || 'N/A'}</div>
                    {selectedForComparison.testCase1?.test_case_id && (
                      <div className="text-sm text-gray-700 mb-1">
                        <span className="font-medium">Test Case ID:</span> {selectedForComparison.testCase1.test_case_id}
                      </div>
                    )}
                    {selectedForComparison.testCase1?.user_story_id && (
                      <div className="text-sm text-gray-700">
                        <span className="font-medium">User Story ID:</span> {selectedForComparison.testCase1.user_story_id}
                      </div>
                    )}
                  </div>
                  <div>
                    <div className="text-xs font-medium text-gray-500 mb-1">Document 2</div>
                    <div className="text-sm font-semibold text-gray-800 mb-2">ID: {selectedForComparison.testCase2?.id || selectedForComparison.testCase2?.test_case_id || 'N/A'}</div>
                    {selectedForComparison.testCase2?.test_case_id && (
                      <div className="text-sm text-gray-700 mb-1">
                        <span className="font-medium">Test Case ID:</span> {selectedForComparison.testCase2.test_case_id}
                      </div>
                    )}
                    {selectedForComparison.testCase2?.user_story_id && (
                      <div className="text-sm text-gray-700">
                        <span className="font-medium">User Story ID:</span> {selectedForComparison.testCase2.user_story_id}
                      </div>
                    )}
                  </div>
                </div>
              </div>

              {/* Titles */}
              <div>
                <div className="text-sm font-medium text-gray-600 mb-2">Title</div>
                {renderTextDiff(
                  selectedForComparison.testCase1?.test_case_title || selectedForComparison.testCase1?.title || '(Empty)',
                  selectedForComparison.testCase2?.test_case_title || selectedForComparison.testCase2?.title || '(Empty)'
                )}
              </div>

              {/* Descriptions */}
              <div>
                <div className="text-sm font-medium text-gray-600 mb-2">Description</div>
                {renderTextDiff(
                  selectedForComparison.testCase1?.test_case_description || selectedForComparison.testCase1?.description || '(Empty)',
                  selectedForComparison.testCase2?.test_case_description || selectedForComparison.testCase2?.description || '(Empty)'
                )}
              </div>

              {/* Preconditions */}
              <div>
                <div className="text-sm font-medium text-gray-600 mb-2">
                  Preconditions
                  {selectedForComparison.testCase1?.preconditions_text || selectedForComparison.testCase1?.preconditions ?
                    ` (${Array.isArray(selectedForComparison.testCase1?.preconditions) ? selectedForComparison.testCase1.preconditions.length :
                      selectedForComparison.testCase2?.preconditions_text || selectedForComparison.testCase2?.preconditions ?
                        (Array.isArray(selectedForComparison.testCase2?.preconditions) ? selectedForComparison.testCase2.preconditions.length : 1) : 0})` : ''}
                </div>
                <div className="grid grid-cols-2 gap-4">
                  <div className="bg-blue-50 rounded p-3">
                    <div className="text-xs font-medium text-blue-700 mb-2">Document 1</div>
                    {selectedForComparison.testCase1?.preconditions_text ? (
                      <div className="text-sm text-gray-800 whitespace-pre-wrap">{selectedForComparison.testCase1.preconditions_text}</div>
                    ) : selectedForComparison.testCase1?.preconditions ? (
                      <div className="text-sm text-gray-800">
                        {Array.isArray(selectedForComparison.testCase1.preconditions) ? (
                          <ol className="list-decimal list-inside space-y-1">
                            {selectedForComparison.testCase1.preconditions.map((pre, idx) => (
                              <li key={idx}>{pre}</li>
                            ))}
                          </ol>
                        ) : (
                          <div>{selectedForComparison.testCase1.preconditions}</div>
                        )}
                      </div>
                    ) : (
                      <div className="text-sm text-gray-500 italic">(Empty)</div>
                    )}
                  </div>
                  <div className="bg-green-50 rounded p-3">
                    <div className="text-xs font-medium text-green-700 mb-2">Document 2</div>
                    {selectedForComparison.testCase2?.preconditions_text ? (
                      <div className="text-sm text-gray-800 whitespace-pre-wrap">{selectedForComparison.testCase2.preconditions_text}</div>
                    ) : selectedForComparison.testCase2?.preconditions ? (
                      <div className="text-sm text-gray-800">
                        {Array.isArray(selectedForComparison.testCase2.preconditions) ? (
                          <ol className="list-decimal list-inside space-y-1">
                            {selectedForComparison.testCase2.preconditions.map((pre, idx) => (
                              <li key={idx}>{pre}</li>
                            ))}
                          </ol>
                        ) : (
                          <div>{selectedForComparison.testCase2.preconditions}</div>
                        )}
                      </div>
                    ) : (
                      <div className="text-sm text-gray-500 italic">(Empty)</div>
                    )}
                  </div>
                </div>
              </div>

              {/* Test Steps */}
              <div>
                <div className="text-sm font-medium text-gray-600 mb-2">
                  Test Steps
                  {selectedForComparison.testCase1?.test_steps_plain_english || selectedForComparison.testCase1?.test_steps ?
                    ` (${Array.isArray(selectedForComparison.testCase1?.test_steps_plain_english) ? selectedForComparison.testCase1.test_steps_plain_english.length :
                      Array.isArray(selectedForComparison.testCase1?.test_steps) ? selectedForComparison.testCase1.test_steps.length :
                        selectedForComparison.testCase2?.test_steps_plain_english || selectedForComparison.testCase2?.test_steps ?
                          (Array.isArray(selectedForComparison.testCase2?.test_steps_plain_english) ? selectedForComparison.testCase2.test_steps_plain_english.length :
                            Array.isArray(selectedForComparison.testCase2?.test_steps) ? selectedForComparison.testCase2.test_steps.length : 1) : 0})` : ''}
                </div>
                <div className="grid grid-cols-2 gap-4">
                  <div className="bg-blue-50 rounded p-3">
                    <div className="text-xs font-medium text-blue-700 mb-2">Document 1</div>
                    {selectedForComparison.testCase1?.test_steps_plain_english ? (
                      <div className="text-sm text-gray-800">
                        {Array.isArray(selectedForComparison.testCase1.test_steps_plain_english) ? (
                          <ol className="list-decimal list-inside space-y-1">
                            {selectedForComparison.testCase1.test_steps_plain_english.map((step, idx) => (
                              <li key={idx}>{step}</li>
                            ))}
                          </ol>
                        ) : (
                          <div>{selectedForComparison.testCase1.test_steps_plain_english}</div>
                        )}
                      </div>
                    ) : selectedForComparison.testCase1?.test_steps ? (
                      <div className="text-sm text-gray-800">
                        {Array.isArray(selectedForComparison.testCase1.test_steps) ? (
                          <ol className="list-decimal list-inside space-y-1">
                            {selectedForComparison.testCase1.test_steps.map((step, idx) => (
                              <li key={idx}>{typeof step === 'string' ? step : JSON.stringify(step)}</li>
                            ))}
                          </ol>
                        ) : (
                          <div>{typeof selectedForComparison.testCase1.test_steps === 'string' ? selectedForComparison.testCase1.test_steps : JSON.stringify(selectedForComparison.testCase1.test_steps)}</div>
                        )}
                      </div>
                    ) : (
                      <div className="text-sm text-gray-500 italic">(Empty)</div>
                    )}
                  </div>
                  <div className="bg-green-50 rounded p-3">
                    <div className="text-xs font-medium text-green-700 mb-2">Document 2</div>
                    {selectedForComparison.testCase2?.test_steps_plain_english ? (
                      <div className="text-sm text-gray-800">
                        {Array.isArray(selectedForComparison.testCase2.test_steps_plain_english) ? (
                          <ol className="list-decimal list-inside space-y-1">
                            {selectedForComparison.testCase2.test_steps_plain_english.map((step, idx) => (
                              <li key={idx}>{step}</li>
                            ))}
                          </ol>
                        ) : (
                          <div>{selectedForComparison.testCase2.test_steps_plain_english}</div>
                        )}
                      </div>
                    ) : selectedForComparison.testCase2?.test_steps ? (
                      <div className="text-sm text-gray-800">
                        {Array.isArray(selectedForComparison.testCase2.test_steps) ? (
                          <ol className="list-decimal list-inside space-y-1">
                            {selectedForComparison.testCase2.test_steps.map((step, idx) => (
                              <li key={idx}>{typeof step === 'string' ? step : JSON.stringify(step)}</li>
                            ))}
                          </ol>
                        ) : (
                          <div>{typeof selectedForComparison.testCase2.test_steps === 'string' ? selectedForComparison.testCase2.test_steps : JSON.stringify(selectedForComparison.testCase2.test_steps)}</div>
                        )}
                      </div>
                    ) : (
                      <div className="text-sm text-gray-500 italic">(Empty)</div>
                    )}
                  </div>
                </div>
              </div>

              {/* Expected Result */}
              <div>
                <div className="text-sm font-medium text-gray-600 mb-2">Expected Result</div>
                {renderTextDiff(
                  selectedForComparison.testCase1?.expected_result || '(Empty)',
                  selectedForComparison.testCase2?.expected_result || '(Empty)'
                )}
              </div>

              {/* Actions */}
              <div className="flex gap-4 pt-4 border-t">
                <button
                  onClick={() => {
                    if (selectedForComparison.groupIndex !== null && selectedForComparison.duplicateIndex !== null) {
                      handleDelete(selectedForComparison.groupIndex, selectedForComparison.duplicateIndex)
                      closeComparison()
                    }
                  }}
                  className="flex-1 bg-green-200 hover:bg-green-300 text-green-800 px-4 py-2 rounded-lg font-medium transition-colors"
                >
                  Keep Original
                </button>
                <button
                  onClick={() => {
                    logger.info('[UI] INFO', { message: String('Merge functionality coming soon') }, { component: 'DuplicationAnalysis.jsx' })
                    setToast({ message: 'Merge functionality coming soon', type: 'info', show: true })
                    closeComparison()
                  }}
                  className="flex-1 bg-blue-200 hover:bg-blue-300 text-blue-800 px-4 py-2 rounded-lg font-medium transition-colors"
                >
                  Merge Both
                </button>
                <button
                  onClick={() => {
                    // "Keep Duplicate" implies deleting the original. 
                    // Since our logic is built around removing duplicates from the list, 
                    // we'll simulate this by removing the duplicate from the list (keeping it) 
                    // and showing a message that the original would be deleted.
                    if (selectedForComparison.groupIndex !== null && selectedForComparison.duplicateIndex !== null) {
                      handleKeep(selectedForComparison.groupIndex, selectedForComparison.duplicateIndex)
                      logger.info('[UI] SUCCESS', { message: String('Duplicate kept (Original would be deleted)') }, { component: 'DuplicationAnalysis.jsx' })
                      setToast({ message: 'Duplicate kept (Original would be deleted)', type: 'success', show: true })
                      closeComparison()
                    }
                  }}
                  className="flex-1 bg-orange-200 hover:bg-orange-300 text-orange-800 px-4 py-2 rounded-lg font-medium transition-colors"
                >
                  Keep Duplicate
                </button>
              </div>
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

export default DuplicationAnalysis
