// src/kg/KGUtils.jsx
// All the pure logic in one place: parsers, model builder, selectors

/** ---------------------------
 * Parsers (APIGRAPH -> Buckets)
 * --------------------------- */
export function isBullet(line) {
  const t = (line || '').trim()
  return t.startsWith('• ') || t.startsWith('- ') || t.startsWith('* ')
}
export function stripBullet(line) {
  return (line || '').trim().replace(/^([•\-\*]\s+)/, '').trim()
}
export function isNumbered(line) {
  return /^\s*\d+\.\s+/.test(line || '')
}
export function stripNumber(line) {
  return (line || '').replace(/^\s*\d+\.\s+/, '').trim()
}

export function normalizeSectionName(line) {
  const lower = (line || '').toLowerCase()
  if (lower.startsWith('epic:')) return 'epic'
  if (lower.startsWith('features')) return 'features'
  if (lower.startsWith('feature')) return 'features'
  if (lower.startsWith('user stories')) return 'userStories'
  if (lower.startsWith('user story')) return 'userStories'
  if (lower.startsWith('test cases')) return 'testCases'
  if (lower.startsWith('test case')) return 'testCases'
  if (lower.startsWith('test steps')) return 'testSteps'
  if (lower.startsWith('defects')) return 'defects'
  if (lower.startsWith('defect')) return 'defects'
  return null
}

export function parseGraphContextToBuckets(text) {
  const lines = (text || '').split('\n')
  const buckets = {
    epicTitle: '',
    features: [],
    userStories: [],
    testCases: [],
    testSteps: [],
    defects: [],
  }
  let currentSection = null

  for (const raw of lines) {
    const line = (raw || '').trim()
    if (!line) continue

    const maybeSection = normalizeSectionName(line)
    if (maybeSection) {
      currentSection = maybeSection
      if (currentSection === 'epic') {
        const title = line.split(':').slice(1).join(':').trim()
        if (title) buckets.epicTitle = title
      }
      continue
    }

    if (!currentSection) continue

    if (currentSection === 'epic') {
      if (!buckets.epicTitle && line.toLowerCase().startsWith('epic:')) {
        const t = line.split(':').slice(1).join(':').trim()
        if (t) buckets.epicTitle = t
      }
    } else if (currentSection === 'features') {
      if (isBullet(line)) buckets.features.push(stripBullet(line))
      else if (line) buckets.features.push(line)
    } else if (currentSection === 'userStories') {
      if (isBullet(line)) buckets.userStories.push(stripBullet(line))
      else if (line) buckets.userStories.push(line)
    } else if (currentSection === 'testCases') {
      if (isBullet(line)) buckets.testCases.push(stripBullet(line))
      else if (line) buckets.testCases.push(line)
    } else if (currentSection === 'testSteps') {
      if (isNumbered(line)) buckets.testSteps.push(stripNumber(line))
      else if (isBullet(line)) buckets.testSteps.push(stripBullet(line))
      else if (line) buckets.testSteps.push(line)
    } else if (currentSection === 'defects') {
      if (isBullet(line)) buckets.defects.push(stripBullet(line))
      else if (line) buckets.defects.push(line)
    }
  }

  return buckets
}

/** ---------------------------
 * Model Builder
 * --------------------------- */
export function distributeUserStoriesToFeatures(featureTitles, userStoryTitles) {
  const features = (featureTitles && featureTitles.length > 0) ? featureTitles : ['General']
  const result = features.map((ft, i) => ({
    id: `FEAT-${i + 1}`,
    title: ft || `Feature ${i + 1}`,
    user_stories: [],
  }))

  if (!userStoryTitles || userStoryTitles.length === 0) {
    result[0].user_stories.push({
      id: 'US-1',
      title: 'Untitled User Story',
      description: '',
      test_cases: [],
    })
    return result
  }

  userStoryTitles.forEach((ust, idx) => {
    const fIdx = idx % result.length
    result[fIdx].user_stories.push({
      id: `US-${idx + 1}`,
      title: ust || `User Story ${idx + 1}`,
      description: '',
      test_cases: [],
    })
  })
  return result
}

export function buildModelFromGraphContext(text) {
  const b = parseGraphContextToBuckets(text)
  const epicTitle = b.epicTitle || 'Untitled Epic'
  const features = distributeUserStoriesToFeatures(b.features, b.userStories)

  const tcTitles = b.testCases && b.testCases.length > 0 ? b.testCases : []
  const steps = b.testSteps || []

  const allStories = []
  features.forEach(f => (f.user_stories || []).forEach(us => allStories.push(us)))

  if (allStories.length === 0) {
    features[0].user_stories.push({
      id: 'US-1',
      title: 'Untitled User Story',
      description: '',
      test_cases: [],
    })
  }

  const stories = allStories.length > 0 ? allStories : features[0].user_stories

  if (tcTitles.length === 0) {
    if (steps.length > 0) {
      stories[0].test_cases.push({
        id: 'TC-1',
        title: 'Scenario',
        description: '',
        priority: '',
        type: '',
        sub_type: '',
        steps: steps,
      })
    }
  } else {
    tcTitles.forEach((tct, idx) => {
      const sIdx = idx % stories.length
      stories[sIdx].test_cases.push({
        id: `TC-${idx + 1}`,
        title: tct || `Test Case ${idx + 1}`,
        description: '',
        priority: '',
        type: '',
        sub_type: '',
        steps: (idx === 0 && steps.length > 0) ? steps : [],
      })
    })
  }

  const defects = (b.defects || []).map((d, i) => {
    const lower = (d || '').toLowerCase()
    let linkedId = undefined
    for (const st of stories) {
      for (const tc of st.test_cases || []) {
        if (lower && tc.title && lower.includes(tc.title.toLowerCase().slice(0, 8))) {
          linkedId = tc.id
          break
        }
      }
      if (linkedId) break
    }
    return {
      id: `BUG-${i + 1}`,
      title: d || `Defect ${i + 1}`,
      severity: '',
      linked_tc_id: linkedId,
    }
  })

  return {
    requirement_title: epicTitle,
    epic: {
      id: 'EPIC-1',
      title: `Epic: ${epicTitle}`,
      description: '',
      features,
    },
    defects,
  }
}

/** ---------------------------
 * Selectors (Counts, Flattening)
 * --------------------------- */
export function collectCountsFromModel(model) {
  const features = model?.epic?.features || []
  let userStories = 0
  let testCases = 0
  features.forEach(f => {
    (f.user_stories || []).forEach(us => {
      userStories += 1
      testCases += (us.test_cases || []).length
    })
  })
  const defects = (model?.defects || []).length
  return { features: features.length, userStories, testCases, defects }
}

export function flattenTestCasesFromModel(model) {
  const rows = []
  const epic = model?.epic
  if (!epic) return rows
  ;(epic.features || []).forEach(f => {
    ;(f.user_stories || []).forEach(us => {
      ;(us.test_cases || []).forEach(tc => {
        rows.push({
          epic_id: epic.id,
          epic_title: epic.title,
          feature_id: f.id,
          feature_title: f.title,
          user_story_id: us.id,
          user_story_title: us.title,
          test_case_id: tc.id,
          test_case_title: tc.title,
          test_case_description: tc.description || '',
          priority: tc.priority || '',
          type: tc.type || '',
          sub_type: tc.sub_type || '',
          steps: Array.isArray(tc.steps) ? tc.steps : [],
        })
      })
    })
  })
  return rows
}

export function collectDefectsWithLinksFromModel(model) {
  const tcs = flattenTestCasesFromModel(model)
  const mapById = new Map(tcs.map(r => [r.test_case_id, r]))
  return (model?.defects || []).map(d => ({
    id: d.id,
    title: d.title,
    severity: d.severity || '',
    linked_tc_id: d.linked_tc_id,
    linked_tc_title: mapById.get(d.linked_tc_id)?.test_case_title || '—',
    linked_us_title: mapById.get(d.linked_tc_id)?.user_story_title || '—',
    linked_feature_title: mapById.get(d.linked_tc_id)?.feature_title || '—',
  }))
}