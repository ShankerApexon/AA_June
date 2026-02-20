// src/kg/KGUtils.jsx
// All the pure logic in one place: parsers, model builder, selectors

/** ---------------------------
 * Parsers (APIGRAPH -> Buckets)
 * --------------------------- */

/** Returns true if the line is a bullet item. */
export function isBullet(line) {
  const t = (line || '').trim()
  return t.startsWith('• ') || t.startsWith('- ') || t.startsWith('* ')
}

/** Removes the bullet prefix from a line. */
export function stripBullet(line) {
  return (line || '').trim().replace(/^([•\-\*]\s+)/, '').trim()
}

/** Returns true if the line is a numbered list item (e.g., "1. Step"). */
export function isNumbered(line) {
  return /^\s*\d+\.\s+/.test(line || '')
}

/** Removes the leading numbering from a line. */
export function stripNumber(line) {
  return (line || '').replace(/^\s*\d+\.\s+/, '').trim()
}

/** Skip meta/count lines inside sections (e.g., "Total: 1" or "1"). */
function isCountMetaLine(line) {
  const t = (line || '').trim()
  if (!t) return false
  if (/^total\s*:\s*\d+\s*$/i.test(t)) return true
  if (/^\d+$/.test(t)) return true
  return false
}

/** Normalizes section header lines to section keys. */
export function normalizeSectionName(line) {
  const lower = (line || '').toLowerCase().trim()
  // Accept "Epic" and "Epic: ..."
  if (lower === 'epic' || lower.startsWith('epic:')) return 'epic'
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

/**
 * Parses the raw graph context text into buckets (epicTitle, features, userStories, etc.)
 */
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
      // Inline epic title e.g. "Epic: My epic"
      if (currentSection === 'epic') {
        const title = line.split(':').slice(1).join(':').trim()
        if (title) buckets.epicTitle = title
      }
      continue
    }

    if (!currentSection) continue

    // Avoid counting obvious totals/bare numbers inside sections
    if (isCountMetaLine(line)) continue

    if (currentSection === 'epic') {
      // Capture epic title lines like "Epic: ..." or "Epic Title: ..." or "Title: ..."
      const lower = line.toLowerCase()
      if (!buckets.epicTitle) {
        if (lower.startsWith('epic:')) {
          const t = line.split(':').slice(1).join(':').trim()
          if (t) buckets.epicTitle = t
        } else if (/^(epic\s+title|title)\s*:/i.test(line)) {
          const t = line.split(':').slice(1).join(':').trim()
          if (t) buckets.epicTitle = t
        }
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

/**
 * Distribute user stories to features, only if features exist.
 * - NO fabrication (no default "General" feature or "Untitled User Story").
 */
export function distributeUserStoriesToFeatures(featureTitles, userStoryTitles) {
  const features = Array.isArray(featureTitles) ? featureTitles.filter(Boolean) : []
  if (features.length === 0) {
    // No features available -> return empty list
    return []
  }

  const result = features.map((ft, i) => ({
    id: `FEAT-${i + 1}`,
    title: ft || `Feature ${i + 1}`,
    user_stories: [],
  }))

  // Only distribute real user stories if provided
  if (Array.isArray(userStoryTitles) && userStoryTitles.length > 0) {
    userStoryTitles.forEach((ust, idx) => {
      const fIdx = idx % result.length
      result[fIdx].user_stories.push({
        id: `US-${idx + 1}`,
        title: ust || `User Story ${idx + 1}`,
        description: '',
        test_cases: [],
      })
    })
  }

  return result
}

/**
 * STRICT build: uses ONLY what backend provides (no inference, no defaults).
 * - If there are features, user stories attach under them (as provided).
 * - If there are NO features but "User Stories" exist, they become standalone user stories.
 * - Test cases attach ONLY if at least one user story exists (feature-attached or standalone).
 * - Steps alone do not fabricate test cases.
 */
export function buildModelFromGraphContext(text) {
  const b = parseGraphContextToBuckets(text)
  const epicTitle = (b.epicTitle || '').trim()

  // 1) Build feature-attached stories (no defaults)
  const features = distributeUserStoriesToFeatures(b.features, b.userStories)

  // 2) Build standalone user stories ONLY if there are user stories in backend and no features
  const standalone_user_stories = []
  if ((!features || features.length === 0) && Array.isArray(b.userStories) && b.userStories.length > 0) {
    b.userStories.forEach((ust, idx) => {
      standalone_user_stories.push({
        id: `US-${idx + 1}`,
        title: ust || `User Story ${idx + 1}`,
        description: '',
        test_cases: [],
      })
    })
  }

  // 3) Attach test cases ONLY if we have user stories (feature-attached or standalone)
  const tcTitles = Array.isArray(b.testCases) ? b.testCases : []
  const steps = Array.isArray(b.testSteps) ? b.testSteps : []

  const featureStories = []
  features.forEach(f => (f.user_stories || []).forEach(us => featureStories.push(us)))

  const attachTargets = featureStories.length > 0
    ? featureStories
    : (standalone_user_stories.length > 0 ? standalone_user_stories : [])

  if (attachTargets.length > 0 && tcTitles.length > 0) {
    tcTitles.forEach((tct, idx) => {
      const sIdx = idx % attachTargets.length
      attachTargets[sIdx].test_cases.push({
        id: `TC-${idx + 1}`,
        title: tct || `Test Case ${idx + 1}`,
        description: '',
        priority: '',
        type: '',
        sub_type: '',
        // Only the first TC gets steps if provided; do not fabricate TCs from steps alone
        steps: (idx === 0 && steps.length > 0) ? steps : [],
      })
    })
  }
  // If only steps exist but no TC titles and no stories, do nothing (no fabrication).

  // 4) Build defects and try to link to any test case (feature or standalone)
  const allStoriesForLinking = [...featureStories, ...standalone_user_stories]
  const defects = (b.defects || []).map((d, i) => {
    const lower = (d || '').toLowerCase()
    let linkedId
    for (const st of allStoriesForLinking) {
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

  const epicTitleStr = epicTitle ? `Epic: ${epicTitle}` : ''

  return {
    requirement_title: epicTitle,
    epic: {
      id: 'EPIC-1',
      title: epicTitleStr, // empty string if no epic title -> UI can hide Epic button
      description: '',
      features,
    },
    // Standalone stories only when BACKEND provided user stories and no features were present
    standalone_user_stories,
    defects,
  }
}

/** ---------------------------
 * Selectors (Counts, Flattening)
 * --------------------------- */

/**
 * Returns counts for Features, User Stories, Test Cases, and Defects.
 * - User Stories/Test Cases include BOTH feature-attached and standalone (backend-provided) items.
 * - If backend didn't provide user stories at all, counts for US/TC will be 0.
 */
export function collectCountsFromModel(model) {
  const features = model?.epic?.features || []
  let userStories = 0
  let testCases = 0

  // Feature-attached
  features.forEach(f => {
    (f.user_stories || []).forEach(us => {
      userStories += 1
      testCases += (us.test_cases || []).length
    })
  })

  // Standalone (backend-provided only in strict mode)
  const sus = model?.standalone_user_stories || []
  userStories += sus.length
  sus.forEach(us => {
    testCases += (us.test_cases || []).length
  })

  const defects = (model?.defects || []).length
  return { features: features.length, userStories, testCases, defects }
}

/**
 * Flattens test cases into row objects, merging feature-attached and standalone stories.
 */
export function flattenTestCasesFromModel(model) {
  const rows = []
  const epic = model?.epic

  // From feature-attached stories
  if (epic) {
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
  }

  // From standalone stories (no feature)
  const sus = model?.standalone_user_stories || []
  sus.forEach(us => {
    ;(us.test_cases || []).forEach(tc => {
      rows.push({
        epic_id: epic?.id || '',
        epic_title: epic?.title || '',
        feature_id: '', // no feature
        feature_title: '', // no feature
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

  return rows
}

/**
 * Collect defects with resolved links to test case/user story/feature titles.
 */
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

/**
 * Build unified rows for the "User Stories" table.
 * Returns: [{ id, title, featureTitle, tcCount }]
 * NOTE: In strict mode this only returns backend-provided stories (either feature-attached or standalone).
 */
export function collectUserStoriesForTable(model) {
  const rows = []

  // Feature-attached stories
  const features = model?.epic?.features || []
  features.forEach(f => {
    (f.user_stories || []).forEach(us => {
      rows.push({
        id: us.id,
        title: us.title,
        featureTitle: f.title || '',
        tcCount: (us.test_cases || []).length,
      })
    })
  })

  // Standalone stories (backend-only; no inference)
  const sus = model?.standalone_user_stories || []
  sus.forEach(us => {
    rows.push({
      id: us.id,
      title: us.title,
      featureTitle: '',
      tcCount: (us.test_cases || []).length,
    })
  })

  return rows
}