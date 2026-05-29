import { ChevronDown, ChevronUp, Trash2 } from 'lucide-react'
import { useState } from 'react'
import logger from '../utils/logger'

function TestCaseTable({ results, preset, onTestCaseEdit, onTestCaseDelete, editedTestCases = {} }) {
  const [expandedStories, setExpandedStories] = useState({})
  // Parse the results to extract test cases with user story information
  const getTestCases = () => {
    if (!results) return []

    const allTestCases = []
    const seenTestCaseIds = new Set() // Track seen test case IDs to prevent duplicates

    // Helper function to extract test cases from user_stories array
    const extractFromUserStories = (userStories, source = null) => {
      if (!Array.isArray(userStories)) return

      userStories.forEach(story => {
        const storyId = story.user_story_id || story.id || ''
        const storyTitle = story.title || story.user_story_title || ''
        const storyDescription = story.description || story.user_story_description || ''

        if (story.test_cases && Array.isArray(story.test_cases)) {
          story.test_cases.forEach(testCase => {
            // Check for duplicates using test_case_id
            const testCaseId = testCase.test_case_id || testCase['Test Case ID'] || ''
            if (testCaseId && seenTestCaseIds.has(testCaseId)) {
              logger.info(`Skipping duplicate test case: ${testCaseId}`, null, { component: 'TestCaseTable.jsx' })
              return // Skip duplicate
            }
            if (testCaseId) {
              seenTestCaseIds.add(testCaseId)
            }

            // Enrich test case with user story information
            const enrichedTestCase = {
              ...testCase,
              user_story_id: testCase.user_story_id || storyId,
              user_story_title: testCase.user_story_title || storyTitle,
              user_story_description: testCase.user_story_description || storyDescription,
              user_story_acceptance_criteria: testCase.user_story_acceptance_criteria || story.acceptance_criteria || [],
            }
            allTestCases.push(enrichedTestCase)
          })
        }
      })
    }

    // Priority order: test_case_json > test_case > user_story > user_stories > template_format > test_cases
    // Only extract from the first available source to avoid duplicates

    let extracted = false

    // Handle test_case_json (highest priority - this is the main source)
    if (results.test_case_json && !extracted) {
      let testCaseData = results.test_case_json
      if (typeof testCaseData === 'string') {
        try {
          testCaseData = JSON.parse(testCaseData)
        } catch (e) {
          logger.error('Failed to parse test_case_json:', { error: String(e) }, { component: 'TestCaseTable.jsx' })
        }
      }

      if (testCaseData && typeof testCaseData === 'object') {
        // Priority: user_stories > template_format > direct array
        if (testCaseData.user_stories && Array.isArray(testCaseData.user_stories)) {
          extractFromUserStories(testCaseData.user_stories, 'test_case_json')
          extracted = true
        } else if (testCaseData.template_format && testCaseData.template_format.test_cases) {
          // Only use template_format if user_stories doesn't exist
          testCaseData.template_format.test_cases.forEach(testCase => {
            const testCaseId = testCase.test_case_id || ''
            if (testCaseId && seenTestCaseIds.has(testCaseId)) return
            if (testCaseId) seenTestCaseIds.add(testCaseId)
            allTestCases.push(testCase)
          })
          extracted = true
        } else if (Array.isArray(testCaseData)) {
          // If it's directly an array of test cases
          testCaseData.forEach(testCase => {
            const testCaseId = testCase.test_case_id || ''
            if (testCaseId && seenTestCaseIds.has(testCaseId)) return
            if (testCaseId) seenTestCaseIds.add(testCaseId)
            allTestCases.push(testCase)
          })
          extracted = true
        }
      }
    }

    // Handle test_case object (only if test_case_json wasn't used)
    if (results.test_case && !extracted) {
      let testCaseData = results.test_case
      if (typeof testCaseData === 'string') {
        try {
          testCaseData = JSON.parse(testCaseData)
        } catch (e) {
          logger.error('Failed to parse test_case:', { error: String(e) }, { component: 'TestCaseTable.jsx' })
        }
      }

      if (testCaseData && typeof testCaseData === 'object') {
        // Priority: user_stories > template_format > direct array
        if (testCaseData.user_stories && Array.isArray(testCaseData.user_stories)) {
          extractFromUserStories(testCaseData.user_stories, 'test_case')
          extracted = true
        } else if (testCaseData.template_format && testCaseData.template_format.test_cases) {
          testCaseData.template_format.test_cases.forEach(testCase => {
            const testCaseId = testCase.test_case_id || ''
            if (testCaseId && seenTestCaseIds.has(testCaseId)) return
            if (testCaseId) seenTestCaseIds.add(testCaseId)
            allTestCases.push(testCase)
          })
          extracted = true
        } else if (Array.isArray(testCaseData)) {
          testCaseData.forEach(testCase => {
            const testCaseId = testCase.test_case_id || ''
            if (testCaseId && seenTestCaseIds.has(testCaseId)) return
            if (testCaseId) seenTestCaseIds.add(testCaseId)
            allTestCases.push(testCase)
          })
          extracted = true
        }
      }
    }

    // Handle user_story object (only if not extracted yet)
    if (results.user_story && !extracted) {
      if (results.user_story.user_stories && Array.isArray(results.user_story.user_stories)) {
        extractFromUserStories(results.user_story.user_stories, 'user_story')
        extracted = true
      }
    }

    // Handle direct user_stories array (only if not extracted yet)
    if (results.user_stories && Array.isArray(results.user_stories) && !extracted) {
      extractFromUserStories(results.user_stories, 'user_stories')
      extracted = true
    }

    // Handle direct test_cases array (only if not extracted yet)
    if (results.test_cases && Array.isArray(results.test_cases) && !extracted) {
      results.test_cases.forEach(testCase => {
        const testCaseId = testCase.test_case_id || ''
        if (testCaseId && seenTestCaseIds.has(testCaseId)) return
        if (testCaseId) seenTestCaseIds.add(testCaseId)
        allTestCases.push(testCase)
      })
      extracted = true
    }

    // Handle formatted_test_cases (only if not extracted yet)
    if (results.formatted_test_cases && Array.isArray(results.formatted_test_cases) && !extracted) {
      results.formatted_test_cases.forEach(testCase => {
        const testCaseId = testCase.test_case_id || ''
        if (testCaseId && seenTestCaseIds.has(testCaseId)) return
        if (testCaseId) seenTestCaseIds.add(testCaseId)
        allTestCases.push(testCase)
      })
      extracted = true
    }

    // If results is directly an array (last resort)
    if (Array.isArray(results) && !extracted) {
      results.forEach(testCase => {
        const testCaseId = testCase.test_case_id || ''
        if (testCaseId && seenTestCaseIds.has(testCaseId)) return
        if (testCaseId) seenTestCaseIds.add(testCaseId)
        allTestCases.push(testCase)
      })
    }

    logger.info(` Extracted ${allTestCases.length} unique test cases (after deduplication)`, null, { component: 'TestCaseTable.jsx' })
    return allTestCases
  }

  const testCases = getTestCases()
  const userStoryInfo = results?.user_story || {}

  // Debug: Log test cases structure
  if (testCases.length > 0) {
    logger.info('Extracted test cases:', testCases.length, { component: 'TestCaseTable.jsx' })
    logger.info('First test case structure:', testCases[0], { component: 'TestCaseTable.jsx' })
  } else if (results) {
    logger.info('No test cases extracted. Results structure:', Object.keys(results), { component: 'TestCaseTable.jsx' })
    logger.info('Sample results:', JSON.stringify(results, null, 2).substring(0, 1000), { component: 'TestCaseTable.jsx' })
  }

  // Extract user story title from results
  const getUserStoryTitle = (testCase) => {
    if (testCase.user_story_title) return testCase.user_story_title
    if (results.formatted_user_stories?.title) return results.formatted_user_stories.title
    if (results.formatted_user_stories?.Summary) return results.formatted_user_stories.Summary
    if (userStoryInfo.title) return userStoryInfo.title
    // Try to get from test_case_json structure
    if (results.test_case_json) {
      let testCaseData = results.test_case_json
      if (typeof testCaseData === 'string') {
        try {
          testCaseData = JSON.parse(testCaseData)
        } catch (e) {
          // ignore
        }
      }
      if (testCaseData?.user_stories?.[0]?.title) {
        return testCaseData.user_stories[0].title
      }
    }
    return 'N/A'
  }

  const subTypeSortOrder = {
    'Positive': 1,
    'positive': 1,
    'Negative': 2,
    'negative': 2,
    'Edge Case': 3,
    'edge case': 3,
    'Boundary': 4,
    'boundary': 4,
    'Error Handling': 5,
    'error handling': 5,
    'Regression': 6,
    'regression': 6,
    'Smoke': 7,
    'smoke': 7,
    'Sanity': 8,
    'sanity': 8
  }

  const sortTestCasesBySubType = (testCases) => {
    return [...testCases].sort((a, b) => {
      const subTypeA = a.sub_type || a['Sub Type'] || a.subType || ''
      const subTypeB = b.sub_type || b['Sub Type'] || b.subType || ''
      const orderA = subTypeSortOrder[subTypeA] || 99
      const orderB = subTypeSortOrder[subTypeB] || 99
      return orderA - orderB
    })
  }

  // Group test cases by user story ID
  const groupTestCasesByUserStory = () => {
    const grouped = {}

    testCases.forEach((testCase) => {
      const userStoryId = testCase.user_story_id || testCase['User Story ID'] || 'unknown'
      const userStoryTitle = getUserStoryTitle(testCase)
      const userStoryDescription = testCase.user_story_description || testCase['User Story Description'] || ''
      const userStoryAcceptanceCriteria = testCase.user_story_acceptance_criteria || []

      if (!grouped[userStoryId]) {
        grouped[userStoryId] = {
          user_story_id: userStoryId,
          user_story_title: userStoryTitle,
          user_story_description: userStoryDescription,
          user_story_acceptance_criteria: userStoryAcceptanceCriteria,
          test_cases: []
        }
      }

      grouped[userStoryId].test_cases.push(testCase)
    })

    const result = Object.values(grouped)
    result.forEach(story => {
      story.test_cases = sortTestCasesBySubType(story.test_cases)
    })

    return result
  }

  const groupedUserStories = groupTestCasesByUserStory()

  const toggleStory = (storyId) => {
    setExpandedStories(prev => ({
      ...prev,
      [storyId]: !prev[storyId]
    }))
  }

  if (testCases.length === 0 && results) {
    return (
      <div className="bg-white rounded-lg shadow-md p-6">
        <div className="bg-yellow-50 border-l-4 border-yellow-400 p-4 mb-4">
          <div className="flex">
            <div className="ml-3">
              <p className="text-sm text-yellow-700 font-medium">No test cases found in the response</p>
              <p className="text-sm text-yellow-600 mt-1">
                Debug: Check console for response structure. Expected formats: user_stories, test_cases, test_case_json, or array.
              </p>
            </div>
          </div>
        </div>
      </div>
    )
  }

  if (testCases.length === 0) {
    return (
      <div className="bg-yellow-50 border-l-4 border-yellow-400 p-4">
        <p className="text-yellow-700">No test cases found in the response.</p>
      </div>
    )
  }

  return (
    <div className="space-y-4">
      {/* Preset Configuration Info */}
      {preset && (
        <div className="bg-gradient-to-r from-purple-300 to-pink-300 p-5 rounded-lg shadow-lg border-2 border-purple-200">
          <div className="flex items-center justify-between">
            <div className="flex-1">
              <div className="flex items-center mb-3">
                <div className="bg-white rounded-full p-2 mr-3">
                  <svg className="w-6 h-6 text-purple-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
                  </svg>
                </div>
                <div>
                  <h4 className="text-lg font-bold text-purple-900 mb-1">Preset Configuration Applied</h4>
                  <p className="text-purple-700 text-sm">Following the selected preset configuration for test case generation</p>
                </div>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-4 gap-4 mt-4 bg-white/30 rounded-lg p-4 backdrop-blur-sm">
                <div className="bg-white/40 rounded-lg p-3">
                  <div className="text-xs text-purple-700 font-medium mb-1">Preset Name</div>
                  <div className="text-lg font-bold text-purple-900">{preset.name}</div>
                </div>
                <div className="bg-white/30 rounded-lg p-3">
                  <div className="text-xs text-purple-700 font-medium mb-1">Target Test Cases</div>
                  <div className="text-lg font-bold text-purple-900">{preset.testCases}</div>
                </div>
                <div className="bg-white/30 rounded-lg p-3">
                  <div className="text-xs text-purple-700 font-medium mb-1">Test Types</div>
                  <div className="text-sm font-semibold text-purple-900">{preset.types}</div>
                </div>
                <div className="bg-white/30 rounded-lg p-3">
                  <div className="text-xs text-purple-700 font-medium mb-1">Sub Types</div>
                  <div className="text-sm font-semibold text-purple-900">{preset.subTypes}</div>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Render separate table for each user story */}
      {groupedUserStories.map((userStory, storyIndex) => {
        const storyId = userStory.user_story_id || `story_${storyIndex}`
        const isExpanded = expandedStories[storyId] || false

        return (
          <div key={storyId} className="mb-8">
            {/* User Story Info Header - Clickable Dropdown */}
            <div
              className="bg-gradient-to-r from-blue-300 to-indigo-300 p-5 rounded-lg shadow-lg border-2 border-blue-200 cursor-pointer hover:shadow-xl transition-all duration-200"
              onClick={(e) => {
                e.preventDefault()
                e.stopPropagation()
                toggleStory(storyId)
              }}
            >
              <div className="flex items-start justify-between">
                <div className="flex-1">
                  <div className="flex items-center justify-between mb-2">
                    <div className="flex items-center">
                      <div className="bg-white rounded-full p-2 mr-3">
                        <svg className="w-5 h-5 text-blue-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
                        </svg>
                      </div>
                      <div>
                        <h3 className="text-lg font-bold text-blue-900">User Story {storyIndex + 1}</h3>
                        <p className="text-blue-700 text-sm mt-1">{userStory.user_story_id}</p>
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <div className="bg-white/30 rounded-lg p-2 backdrop-blur-sm">
                        <span className="text-xs text-blue-700 font-medium">Test Cases: </span>
                        <span className="text-base font-bold text-blue-900">{userStory.test_cases.length}</span>
                      </div>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.preventDefault()
                          e.stopPropagation()
                          toggleStory(storyId)
                        }}
                        className="p-1 hover:bg-white/20 rounded transition-colors cursor-pointer focus:outline-none focus:ring-2 focus:ring-blue-500 focus:ring-offset-2"
                        aria-label={isExpanded ? "Collapse test cases" : "Expand test cases"}
                        aria-expanded={isExpanded}
                      >
                        {isExpanded ? (
                          <ChevronUp className="h-6 w-6 text-blue-900 pointer-events-none" />
                        ) : (
                          <ChevronDown className="h-6 w-6 text-blue-900 pointer-events-none" />
                        )}
                      </button>
                    </div>
                  </div>
                  {userStory.user_story_title && (
                    <div className="mt-3 bg-white/30 rounded-lg p-3 backdrop-blur-sm">
                      <div className="text-xs text-blue-700 font-medium mb-1">Title</div>
                      <div className="text-base font-semibold text-blue-900">{userStory.user_story_title}</div>
                    </div>
                  )}
                  {userStory.user_story_description && (
                    <div className="mt-2 bg-white/30 rounded-lg p-3 backdrop-blur-sm">
                      <div className="text-xs text-blue-700 font-medium mb-1">Description</div>
                      <div className="text-sm text-blue-800 line-clamp-2">{userStory.user_story_description}</div>
                    </div>
                  )}
                  {userStory.user_story_acceptance_criteria && userStory.user_story_acceptance_criteria.length > 0 && (
                    <div className="mt-2 bg-white/30 rounded-lg p-3 backdrop-blur-sm">
                      <div className="text-xs text-blue-700 font-medium mb-1">Acceptance Criteria</div>
                      <ul className="list-disc list-inside text-sm text-blue-800">
                        {userStory.user_story_acceptance_criteria.map((criteria, idx) => (
                          <li key={idx} className="line-clamp-1">{criteria}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              </div>
            </div>

            {/* Per-Story Statistics Block */}
            <div className="mt-4 bg-gray-50 rounded-lg p-4 border border-gray-200">
              <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                <div className="text-center">
                  <div className="text-2xl font-bold text-gray-800">{userStory.test_cases.length}</div>
                  <div className="text-xs text-gray-600 mt-1">Total Generated</div>
                </div>
                <div className="text-center">
                  <div className="text-2xl font-bold text-indigo-600">1</div>
                  <div className="text-xs text-gray-600 mt-1">User Stories</div>
                </div>
                {preset && (
                  <>
                    <div className="text-center">
                      <div className="text-2xl font-bold text-blue-600">{preset.testCases}</div>
                      <div className="text-xs text-gray-600 mt-1">Preset Target</div>
                    </div>
                    <div className="text-center">
                      <div className={`text-2xl font-bold ${userStory.test_cases.length >= preset.testCases ? 'text-green-600' : 'text-orange-600'}`}>
                        {Math.round((userStory.test_cases.length / preset.testCases) * 100)}%
                      </div>
                      <div className="text-xs text-gray-600 mt-1">Target Met</div>
                    </div>
                  </>
                )}
                {!preset && (
                  <>
                    <div className="text-center">
                      <div className="text-2xl font-bold text-purple-600">
                        {userStory.test_cases.filter(tc => (tc.test_priority || tc.priority) === 'High').length}
                      </div>
                      <div className="text-xs text-gray-600 mt-1">High Priority</div>
                    </div>
                    <div className="text-center">
                      <div className="text-2xl font-bold text-gray-600">
                        {userStory.test_cases.filter(tc => (tc.test_priority || tc.priority) === 'Medium').length}
                      </div>
                      <div className="text-xs text-gray-600 mt-1">Medium Priority</div>
                    </div>
                  </>
                )}
              </div>
            </div>

            {/* Test Cases Table for this User Story - Collapsible */}
            {isExpanded && (
              <div className="mt-4 bg-white rounded-lg border border-gray-200 overflow-hidden shadow-md">
                <div className="overflow-x-auto">
                  <table className="min-w-full divide-y divide-gray-200">
                    <thead className="bg-gradient-to-r from-blue-100 to-blue-200">
                      <tr>
                        <th className="px-3 py-3 text-left text-xs font-bold text-gray-800 uppercase tracking-wider w-12 sticky left-0 bg-blue-100 z-10">
                          #
                        </th>
                        <th className="px-3 py-3 text-left text-xs font-bold text-gray-800 uppercase tracking-wider min-w-[120px]">
                          Test Case ID
                        </th>
                        <th className="px-3 py-3 text-left text-xs font-bold text-gray-800 uppercase tracking-wider min-w-[200px]">
                          Title
                        </th>
                        <th className="px-3 py-3 text-left text-xs font-bold text-gray-800 uppercase tracking-wider min-w-[200px]">
                          Description
                        </th>
                        <th className="px-3 py-3 text-left text-xs font-bold text-gray-800 uppercase tracking-wider w-24">
                          Priority
                        </th>
                        <th className="px-3 py-3 text-left text-xs font-bold text-gray-800 uppercase tracking-wider w-28">
                          Type
                        </th>
                        <th className="px-3 py-3 text-left text-xs font-bold text-gray-800 uppercase tracking-wider w-32">
                          Tag
                        </th>
                        <th className="px-3 py-3 text-left text-xs font-bold text-gray-800 uppercase tracking-wider w-28">
                          Sub Type
                        </th>
                        <th className="px-3 py-3 text-left text-xs font-bold text-gray-800 uppercase tracking-wider w-24">
                          Status
                        </th>
                        <th className="px-3 py-3 text-left text-xs font-bold text-gray-800 uppercase tracking-wider min-w-[200px]">
                          Pre-conditions
                        </th>
                        <th className="px-3 py-3 text-left text-xs font-bold text-gray-800 uppercase tracking-wider min-w-[200px]">
                          Test Data
                        </th>
                        <th className="px-3 py-3 text-left text-xs font-bold text-gray-800 uppercase tracking-wider min-w-[250px]">
                          Test Steps
                        </th>
                        <th className="px-3 py-3 text-left text-xs font-bold text-gray-800 uppercase tracking-wider min-w-[250px]">
                          Test Steps BDD format
                        </th>
                        <th className="px-3 py-3 text-left text-xs font-bold text-gray-800 uppercase tracking-wider min-w-[200px]">
                          Expected Result
                        </th>
                        <th className="px-3 py-3 w-12" />
                      </tr>
                    </thead>
                    <tbody className="bg-white divide-y divide-gray-200">
                      {userStory.test_cases.map((testCase, index) => {
                        // Extract all fields with multiple fallback options
                        const testCaseId = testCase.test_case_id || testCase['Test Case ID'] || testCase.id || `TC_${index + 1}`
                        const priority = testCase.test_priority || testCase.priority || testCase['Priority'] || 'Medium'
                        const type = testCase.test_type || testCase.type || testCase['Type'] || testCase.testType || 'Functional'
                        const tag = testCase.test_tag || testCase.tag || testCase['Tag'] || 'functional'
                        const subType = testCase.sub_type || testCase['Sub Type'] || testCase.subType || 'positive'
                        const status = testCase.status || testCase['Status'] || testCase.state || 'Pending'

                        // Create unique key for this test case
                        const editKey = `table_${storyId}_${index}`
                        const edits = editedTestCases[editKey] || {}

                        // Helper to get string value with edits
                        const getEditedValue = (field, defaultValue) => {
                          if (edits[field] !== undefined) return edits[field]
                          if (Array.isArray(defaultValue)) return defaultValue.join('\n')
                          if (typeof defaultValue === 'object') return JSON.stringify(defaultValue, null, 2)
                          return String(defaultValue || '')
                        }

                        const title = getEditedValue('test_case_title', testCase.test_case_title || testCase.title || testCase['Title'] || testCase.name || '')
                        const description = getEditedValue('test_case_description', testCase.test_case_description || testCase.description || testCase['Description'] || testCase.summary || '')
                        const preconditions = getEditedValue('preconditions', testCase.preconditions || testCase['Pre-conditions'] || testCase.precondition || '')
                        const testData = getEditedValue('test_data', testCase.test_data || testCase['Test Data'] || testCase.testData || {})
                        const testSteps = getEditedValue('test_steps', testCase.test_steps?.plain_english || testCase.test_steps?.steps || testCase['Test Steps'] || testCase.steps || '')
                        const testStepsBDD = getEditedValue('test_steps_bdd', testCase.test_steps?.bdd || testCase.test_steps?.bdd_format || testCase['Test Steps BDD format'] || testCase.bdd_steps || '')
                        const expectedResult = getEditedValue('expected_result', testCase.expected_result || testCase['Expected Result'] || testCase.expectedResult || testCase.expected_output || testCase.expected || '')

                        const handleEdit = (field, value) => {
                          if (onTestCaseEdit) {
                            onTestCaseEdit(storyId, index, field, value, testCase)
                          }
                        }

                        return (
                          <tr key={index} className="hover:bg-gray-50 transition-colors">
                            <td className="px-3 py-3 text-sm font-medium text-gray-900 sticky left-0 bg-white z-10 border-r border-gray-200">
                              {index + 1}
                            </td>
                            <td className="px-3 py-3 text-sm text-gray-900 font-medium">
                              {testCaseId}
                            </td>
                            <td className="px-3 py-3 text-sm text-gray-900">
                              <textarea
                                value={title}
                                onChange={(e) => handleEdit('test_case_title', e.target.value)}
                                className="w-full min-w-[200px] px-2 py-1 border border-gray-300 rounded text-sm focus:ring-2 focus:ring-blue-500 focus:border-transparent resize-none"
                                rows="2"
                                placeholder="Enter title"
                              />
                            </td>
                            <td className="px-3 py-3 text-sm text-gray-700">
                              <textarea
                                value={description}
                                onChange={(e) => handleEdit('test_case_description', e.target.value)}
                                className="w-full min-w-[200px] px-2 py-1 border border-gray-300 rounded text-sm focus:ring-2 focus:ring-blue-500 focus:border-transparent resize-none"
                                rows="3"
                                placeholder="Enter description"
                              />
                            </td>
                            <td className="px-3 py-3 text-sm">
                              <span className={`px-2 py-1 rounded text-xs font-medium ${priority === 'High' ? 'bg-blue-50 text-blue-700' :
                                priority === 'Medium' ? 'bg-yellow-50 text-yellow-700' :
                                  'bg-green-50 text-green-700'
                                }`}>
                                {priority}
                              </span>
                            </td>
                            <td className="px-3 py-3 text-sm text-gray-700">
                              {type}
                            </td>
                            <td className="px-3 py-3 text-sm">
                              <span className="px-2 py-1 rounded text-xs font-medium bg-purple-50 text-purple-700">
                                {tag}
                              </span>
                            </td>
                            <td className="px-3 py-3 text-sm text-gray-700">
                              {subType}
                            </td>
                            <td className="px-3 py-3 text-sm">
                              <span className={`px-2 py-1 rounded text-xs font-medium ${status === 'Passed' || status === 'Done' ? 'bg-green-50 text-green-700' :
                                status === 'Failed' ? 'bg-blue-50 text-blue-700' :
                                  status === 'In Progress' ? 'bg-blue-50 text-blue-700' :
                                    'bg-gray-50 text-gray-700'
                                }`}>
                                {status}
                              </span>
                            </td>
                            <td className="px-3 py-3 text-sm text-gray-700">
                              <textarea
                                value={preconditions}
                                onChange={(e) => handleEdit('preconditions', e.target.value)}
                                className="w-full min-w-[200px] px-2 py-1 border border-gray-300 rounded text-xs focus:ring-2 focus:ring-blue-500 focus:border-transparent resize-none"
                                rows="3"
                                placeholder="Enter preconditions"
                              />
                            </td>
                            <td className="px-3 py-3 text-sm text-gray-700">
                              <textarea
                                value={testData}
                                onChange={(e) => handleEdit('test_data', e.target.value)}
                                className="w-full min-w-[200px] px-2 py-1 border border-gray-300 rounded text-xs focus:ring-2 focus:ring-blue-500 focus:border-transparent resize-none"
                                rows="3"
                                placeholder="Enter test data (JSON format)"
                              />
                            </td>
                            <td className="px-3 py-3 text-sm text-gray-700">
                              <textarea
                                value={testSteps}
                                onChange={(e) => handleEdit('test_steps', e.target.value)}
                                className="w-full min-w-[250px] px-2 py-1 border border-gray-300 rounded text-xs focus:ring-2 focus:ring-blue-500 focus:border-transparent resize-none"
                                rows="4"
                                placeholder="Enter test steps (one per line)"
                              />
                            </td>
                            <td className="px-3 py-3 text-sm text-gray-700">
                              <textarea
                                value={testStepsBDD}
                                onChange={(e) => handleEdit('test_steps_bdd', e.target.value)}
                                className="w-full min-w-[250px] px-2 py-1 border border-gray-300 rounded text-xs focus:ring-2 focus:ring-blue-500 focus:border-transparent resize-none"
                                rows="4"
                                placeholder="Enter BDD steps (Given/When/Then)"
                              />
                            </td>
                            <td className="px-3 py-3 text-sm text-gray-700">
                              <textarea
                                value={expectedResult}
                                onChange={(e) => handleEdit('expected_result', e.target.value)}
                                className="w-full min-w-[200px] px-2 py-1 border border-gray-300 rounded text-xs focus:ring-2 focus:ring-blue-500 focus:border-transparent resize-none"
                                rows="3"
                                placeholder="Enter expected result"
                              />
                            </td>
                            <td className="px-3 py-3 w-12">
                              {onTestCaseDelete && (
                                <button
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation()
                                    onTestCaseDelete(storyId, index)
                                  }}
                                  className="p-1 text-red-600 hover:bg-red-50 rounded transition-colors"
                                  aria-label="Delete test case"
                                >
                                  <Trash2 className="h-5 w-5" />
                                </button>
                              )}
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}

export default TestCaseTable
