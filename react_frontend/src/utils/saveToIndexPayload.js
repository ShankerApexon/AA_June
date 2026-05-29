function mergeTestCaseWithEdits(tc, editKey, editedTestCases) {
  const edits = editedTestCases[editKey] || {}
  const mergedTestCase = { ...tc }

  if (edits.test_case_title !== undefined) mergedTestCase.test_case_title = edits.test_case_title
  if (edits.test_case_description !== undefined) mergedTestCase.test_case_description = edits.test_case_description

  if (edits.preconditions !== undefined) {
    mergedTestCase.preconditions = typeof edits.preconditions === 'string'
      ? edits.preconditions.split('\n').filter(s => s.trim())
      : edits.preconditions
  }

  if (edits.expected_result !== undefined) mergedTestCase.expected_result = edits.expected_result

  if (edits.test_data !== undefined) {
    try {
      mergedTestCase.test_data = typeof edits.test_data === 'string' ? JSON.parse(edits.test_data) : edits.test_data
    } catch {
      mergedTestCase.test_data = edits.test_data
    }
  }

  if (edits.test_steps !== undefined) {
    mergedTestCase.test_steps = {
      ...(mergedTestCase.test_steps || {}),
      plain_english: typeof edits.test_steps === 'string'
        ? edits.test_steps.split('\n').filter(s => s.trim())
        : edits.test_steps
    }
  }

  if (edits.test_steps_bdd !== undefined) {
    if (!mergedTestCase.test_steps) mergedTestCase.test_steps = {}
    mergedTestCase.test_steps.bdd = typeof edits.test_steps_bdd === 'string'
      ? edits.test_steps_bdd.split('\n').filter(s => s.trim())
      : edits.test_steps_bdd
  }

  return mergedTestCase
}

function resolveUserStoryIdFromTestCase(tc) {
  if (tc.user_story_id) return tc.user_story_id
  if (tc.test_case_id && String(tc.test_case_id).startsWith('TC_US_')) {
    const parts = String(tc.test_case_id).split('_')
    if (parts.length >= 3) return `US_${parts[2]}`
  }
  return null
}

function groupTestCasesByStory(testCases, defaultTitle) {
  const groups = new Map()
  testCases.forEach((tc) => {
    const sid = resolveUserStoryIdFromTestCase(tc) || 'unknown'
    if (!groups.has(sid)) groups.set(sid, [])
    groups.get(sid).push(tc)
  })
  return Array.from(groups.entries()).map(([storyId, cases]) => ({
    user_story_id: storyId,
    title: storyId === 'unknown' ? defaultTitle : storyId,
    description: '',
    test_cases: cases
  }))
}

function extractStoriesFromParsed(parsedData, editedTestCases, defaultTitle, formattedUserStories) {
  const stories = []

  if (parsedData.user_stories && Array.isArray(parsedData.user_stories)) {
    parsedData.user_stories.forEach((story, storyIndex) => {
      const storyId = story.user_story_id || story.id || `story_${storyIndex}`
      const title = story.title || story.name
        || formattedUserStories?.title
        || formattedUserStories?.Summary
        || defaultTitle
      const description = story.description || formattedUserStories?.description || ''
      const testCases = []

      if (story.test_cases && Array.isArray(story.test_cases)) {
        story.test_cases.forEach((tc, idx) => {
          const editKey = `table_${storyId}_${idx}`
          testCases.push(mergeTestCaseWithEdits(tc, editKey, editedTestCases))
        })
      }

      if (testCases.length > 0) {
        stories.push({
          user_story_id: storyId,
          title,
          description,
          test_cases: testCases
        })
      }
    })
    return stories
  }

  let flatCases = []
  if (Array.isArray(parsedData)) {
    flatCases = parsedData
  } else if (parsedData && typeof parsedData === 'object') {
    flatCases = [parsedData]
  }

  if (flatCases.length === 0) return stories

  const grouped = groupTestCasesByStory(flatCases, defaultTitle)
  if (grouped.length === 1 && grouped[0].user_story_id === 'unknown') {
    grouped[0].title = defaultTitle
  }
  return grouped
}

export function buildSaveToIndexPayload(results, editedTestCases, options = {}) {
  const {
    source = 'upload_requirements',
    defaultTitle = 'Uploaded Requirements',
    contextContent = '',
    indexName = 'test_jira',
    uniqueId = null
  } = options

  const formattedUserStories = results.formatted_user_stories
  let stories = []

  if (results.test_case_json) {
    const parsedData = typeof results.test_case_json === 'string'
      ? JSON.parse(results.test_case_json)
      : results.test_case_json
    stories = extractStoriesFromParsed(parsedData, editedTestCases, defaultTitle, formattedUserStories)
  } else if (results.test_cases) {
    const parsedData = typeof results.test_cases === 'string'
      ? JSON.parse(results.test_cases)
      : results.test_cases
    if (parsedData && typeof parsedData === 'object' && parsedData.user_stories) {
      stories = extractStoriesFromParsed(parsedData, editedTestCases, defaultTitle, formattedUserStories)
    } else {
      const raw = Array.isArray(parsedData) ? parsedData : [parsedData]
      stories = groupTestCasesByStory(raw, defaultTitle)
    }
  } else if (results.user_stories && Array.isArray(results.user_stories)) {
    stories = extractStoriesFromParsed(
      { user_stories: results.user_stories },
      editedTestCases,
      defaultTitle,
      formattedUserStories
    )
  } else if (results.test_case) {
    const raw = typeof results.test_case === 'string'
      ? JSON.parse(results.test_case)
      : results.test_case
    if (raw && typeof raw === 'object' && raw.user_stories) {
      stories = extractStoriesFromParsed(raw, editedTestCases, defaultTitle, formattedUserStories)
    } else {
      const cases = Array.isArray(raw) ? raw : [raw]
      stories = groupTestCasesByStory(cases, defaultTitle)
    }
  } else if (results.formatted_test_cases) {
    const raw = Array.isArray(results.formatted_test_cases)
      ? results.formatted_test_cases
      : [results.formatted_test_cases]
    stories = groupTestCasesByStory(raw, defaultTitle)
  }

  if (stories.length === 0) {
    throw new Error('No test case data available to save')
  }

  if (stories.length === 1 && uniqueId) {
    stories[0].user_story_id = uniqueId
  }

  return {
    user_stories: stories,
    context_content: contextContent,
    metadata: { source },
    index_name: indexName
  }
}
