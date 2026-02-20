// src/kg/KGUtils.jsx
// Utilities to build a UI model from KG API responses and provide selectors.

// -------------------------------------------------------------
// Small helpers
// -------------------------------------------------------------
function decodeHtmlEntities(s = '') {
  if (!s || typeof s !== 'string') return s
  return s
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
}

function normalizeStringArray(arr) {
  if (!Array.isArray(arr)) return []
  const seen = new Set()
  const out = []
  for (const raw of arr) {
    const val = decodeHtmlEntities(
      (typeof raw === 'string' ? raw : (raw?.title || raw?.name || '')).trim()
    )
    if (!val) continue
    const key = val.toLowerCase()
    if (!seen.has(key)) {
      seen.add(key)
      out.push(val)
    }
  }
  return out
}

// -------------------------------------------------------------
// TEXT parsing (graph_context) -> buckets
// -------------------------------------------------------------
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
function isCountMetaLine(line) {
  const t = (line || '').trim()
  if (!t) return false
  if (/^total\s*:\s*\d+\s*$/i.test(t)) return true
  if (/^\d+$/.test(t)) return true
  return false
}
export function normalizeSectionName(line) {
  const lower = (line || '').toLowerCase().trim()
  if (lower === 'epic' || lower.startsWith('epic:')) return 'epic'
  if (lower.startsWith('features') || lower.startsWith('feature')) return 'features'
  if (lower.startsWith('user stories') || lower.startsWith('user story')) return 'userStories'
  if (lower.startsWith('test cases') || lower.startsWith('test case')) return 'testCases'
  if (lower.startsWith('test steps')) return 'testSteps'
  if (lower.startsWith('defects') || lower.startsWith('defect')) return 'defects'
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
  let current = null

  for (const raw of lines) {
    const line = decodeHtmlEntities((raw || '').trim())
    if (!line) continue

    const maybe = normalizeSectionName(line)
    if (maybe) {
      current = maybe
      if (current === 'epic') {
        const t = line.split(':').slice(1).join(':').trim()
        if (t) buckets.epicTitle = decodeHtmlEntities(t)
      }
      continue
    }

    if (!current) continue
    if (isCountMetaLine(line)) continue

    if (current === 'epic') {
      const lower = line.toLowerCase()
      if (!buckets.epicTitle) {
        if (lower.startsWith('epic:') || /^(epic\s+title|title)\s*:/i.test(line)) {
          const t = line.split(':').slice(1).join(':').trim()
          if (t) buckets.epicTitle = decodeHtmlEntities(t)
        }
      }
    } else if (current === 'features') {
      buckets.features.push(isBullet(line) ? stripBullet(line) : line)
    } else if (current === 'userStories') {
      buckets.userStories.push(isBullet(line) ? stripBullet(line) : line)
    } else if (current === 'testCases') {
      buckets.testCases.push(isBullet(line) ? stripBullet(line) : line)
    } else if (current === 'testSteps') {
      if (isNumbered(line)) buckets.testSteps.push(stripNumber(line))
      else buckets.testSteps.push(isBullet(line) ? stripBullet(line) : line)
    } else if (current === 'defects') {
      buckets.defects.push(isBullet(line) ? stripBullet(line) : line)
    }
  }

  // Deduplicate/trim/decode
  buckets.epicTitle   = decodeHtmlEntities((buckets.epicTitle || '').trim())
  buckets.features    = normalizeStringArray(buckets.features)
  buckets.userStories = normalizeStringArray(buckets.userStories)
  buckets.testCases   = normalizeStringArray(buckets.testCases)
  buckets.testSteps   = normalizeStringArray(buckets.testSteps)
  buckets.defects     = normalizeStringArray(buckets.defects)

  return buckets
}

// -------------------------------------------------------------
// Model Builder (no fabrication)
// -------------------------------------------------------------
export function distributeUserStoriesToFeatures(featureTitles, userStoryTitles) {
  const features = Array.isArray(featureTitles) ? featureTitles.filter(Boolean) : []
  if (features.length === 0) return []

  const result = features.map((ft, i) => ({
    id: `FEAT-${i + 1}`,
    title: ft || `Feature ${i + 1}`,
    user_stories: [],
  }))

  const stories = Array.isArray(userStoryTitles) ? userStoryTitles.filter(Boolean) : []
  stories.forEach((ust, idx) => {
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

/** Try to extract "As a/As an ..." phrase from TC line (only if inference is enabled) */
function extractUserStoryFromTcLine(line) {
  if (!line) return null
  const t = String(line)

  // Inline
  let m = t.match(/\bAs\s+(?:a|an)\b[^|\t]{0,500}?(?=(?:\t| {2,}|\||$))/i)
  if (m && m[0]) return m[0].trim()

  // Split and scan
  const cols = t.split(/\t+|\s{2,}|\s?\|\s?/).map(c => c.trim()).filter(Boolean)
  for (const col of cols) {
    const mm = col.match(/\bAs\s+(?:a|an)\b.{0,500}$/i)
    if (mm && mm[0]) return mm[0].trim()
  }
  return null
}

/** TEXT path builder (fallback) */
export function buildModelFromGraphContext(text, opts = {}) {
  const { inferUserStoriesFromTC = false } = opts
  const b = parseGraphContextToBuckets(text)
  const epicTitle = (b.epicTitle || '').trim()
  const features = distributeUserStoriesToFeatures(b.features, b.userStories)

  const tcTitles = Array.isArray(b.testCases) ? b.testCases : []
  const steps    = Array.isArray(b.testSteps) ? b.testSteps : []

  let inferredUserStories = []
  if (inferUserStoriesFromTC && !(Array.isArray(b.userStories) && b.userStories.length > 0)) {
    const inferredSet = new Map()
    tcTitles.forEach(line => {
      const us = extractUserStoryFromTcLine(line)
      if (us && !inferredSet.has(us)) inferredSet.set(us, true)
    })
    inferredUserStories = Array.from(inferredSet.keys())
  }

  const standalone_user_stories = []
  const shouldUseStandalone =
    (!features || features.length === 0) &&
    ((Array.isArray(b.userStories) && b.userStories.length > 0) ||
      (inferUserStoriesFromTC && inferredUserStories.length > 0))

  if (shouldUseStandalone) {
    const source = (Array.isArray(b.userStories) && b.userStories.length > 0) ? b.userStories : inferredUserStories
    source.forEach((ust, idx) => {
      standalone_user_stories.push({
        id: `US-${idx + 1}`,
        title: ust || `User Story ${idx + 1}`,
        description: '',
        test_cases: [],
      })
    })
  }

  const featureStories = []
  features.forEach(f => (f.user_stories || []).forEach(us => featureStories.push(us)))

  const targets =
    featureStories.length > 0 ? featureStories :
    standalone_user_stories.length > 0 ? standalone_user_stories : []

  if (targets.length > 0 && tcTitles.length > 0) {
    const byTitle = new Map(targets.map(s => [(s.title || '').toLowerCase(), s]))
    tcTitles.forEach((tct, idx) => {
      let target = null
      if (inferUserStoriesFromTC) {
        const extracted = extractUserStoryFromTcLine(tct)
        if (extracted) target = byTitle.get(extracted.toLowerCase()) || null
      }
      if (!target) target = targets[idx % targets.length]
      target.test_cases.push({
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

  const epicTitleStr = epicTitle ? `Epic: ${epicTitle}` : ''
  return {
    requirement_title: epicTitle,
    epic: { id: 'EPIC-1', title: epicTitleStr, description: '', features },
    standalone_user_stories,
    defects: (b.defects || []).map((d, i) => ({
      id: `BUG-${i + 1}`,
      title: d || `Defect ${i + 1}`,
      severity: '',
      linked_tc_id: undefined,
    })),
  }
}

/** STRUCTURED path builder (backend graph) */
export function buildModelFromStructuredGraph(graph, opts = {}) {
  const { inferUserStoriesFromTC = false } = opts

  // epic can be string or object
  const epicTitle = (typeof graph?.epic === 'string')
    ? decodeHtmlEntities(graph.epic.trim())
    : decodeHtmlEntities((graph?.epic?.title || graph?.epic?.name || '').trim())

  const featureTitles = normalizeStringArray(graph?.features)

  // Some payloads echo the feature title in user_stories; filter duplicate titles
  const allUserStoryTitles = normalizeStringArray(graph?.user_stories)
  const featureSet = new Set(featureTitles.map(t => t.toLowerCase()))
  const userStoryTitles = allUserStoryTitles.filter(t => !featureSet.has(t.toLowerCase()))

  const tcItems  = Array.isArray(graph?.test_cases) ? graph.test_cases : []
  const tcTitles = tcItems.map(t => decodeHtmlEntities(
    typeof t === 'string' ? t : (t?.title || t?.name || '')
  ).trim()).filter(Boolean)

  const stepsFromGraph = Array.isArray(graph?.test_steps) ? normalizeStringArray(graph.test_steps) : []

  const features = distributeUserStoriesToFeatures(featureTitles, userStoryTitles)

  const standalone_user_stories = []
  if ((!features || features.length === 0) && userStoryTitles.length > 0) {
    userStoryTitles.forEach((ust, idx) => {
      standalone_user_stories.push({
        id: `US-${idx + 1}`,
        title: ust,
        description: '',
        test_cases: [],
      })
    })
  }

  const featureStories = []
  features.forEach(f => (f.user_stories || []).forEach(us => featureStories.push(us)))

  const targets =
    featureStories.length > 0 ? featureStories :
    standalone_user_stories.length > 0 ? standalone_user_stories : []

  if (targets.length > 0 && tcTitles.length > 0) {
    const byTitle = new Map(targets.map(s => [(s.title || '').toLowerCase(), s]))
    tcTitles.forEach((tct, idx) => {
      let target = null
      if (inferUserStoriesFromTC) {
        const extracted = extractUserStoryFromTcLine(tct)
        if (extracted) target = byTitle.get(extracted.toLowerCase()) || null
      }
      if (!target) target = targets[idx % targets.length]

      const maybeSteps =
        (typeof tcItems[idx] === 'object' && Array.isArray(tcItems[idx]?.test_steps))
          ? normalizeStringArray(tcItems[idx].test_steps)
          : []

      target.test_cases.push({
        id: `TC-${idx + 1}`,
        title: tct || `Test Case ${idx + 1}`,
        description: '',
        priority: '',
        type: '',
        sub_type: '',
        steps: maybeSteps.length > 0 ? maybeSteps : (idx === 0 ? stepsFromGraph : []),
      })
    })
  }

  const defects = Array.isArray(graph?.defects)
    ? graph.defects.map((d, i) => {
        const title = decodeHtmlEntities(
          typeof d === 'object' ? (d.title || d.name || `Defect ${i + 1}`) : String(d)
        )
        return {
          id: typeof d === 'object' ? (d.id || `BUG-${i + 1}`) : `BUG-${i + 1}`,
          title,
          severity: '',
          linked_tc_id: undefined,
        }
      })
    : []

  return {
    requirement_title: epicTitle,
    epic: {
      id: typeof graph?.epic === 'object' ? (graph?.epic?.id || 'EPIC-1') : 'EPIC-1',
      title: epicTitle ? `Epic: ${epicTitle}` : '',
      description: '',
      features,
    },
    standalone_user_stories,
    defects,
  }
}

/** Preferred entry-point for UI */
export function buildModelFromGraphPayload(payload, opts = {}) {
  // Plain text fallback
  if (typeof payload === 'string') {
    return buildModelFromGraphContext(payload, opts)
  }

  const graph      = payload?.graph
  const graphText  = payload?.graph_context

  const hasStructuredData = graph && (
    (Array.isArray(graph.user_stories) && graph.user_stories.length > 0) ||
    (Array.isArray(graph.features) && graph.features.length > 0) ||
    (Array.isArray(graph.test_cases) && graph.test_cases.length > 0) ||
    (typeof graph.epic === 'string' ? !!graph.epic.trim() : !!(graph.epic && (graph.epic.title || graph.epic.name)))
  )

  if (hasStructuredData) {
    return buildModelFromStructuredGraph(graph, opts)
  }

  if (typeof graphText === 'string' && graphText.trim().length > 0) {
    return buildModelFromGraphContext(graphText, opts)
  }

  return {
    requirement_title: '',
    epic: { id: 'EPIC-1', title: '', description: '', features: [] },
    standalone_user_stories: [],
    defects: [],
  }
}

// -------------------------------------------------------------
// Selectors
// -------------------------------------------------------------
export function collectCountsFromModel(model) {
  const features = model?.epic?.features || []
  let userStories = 0
  let testCases   = 0

  // Feature-attached
  features.forEach(f => {
    (f.user_stories || []).forEach(us => {
      userStories += 1
      testCases   += (us.test_cases || []).length
    })
  })

  // Standalone
  const sus = model?.standalone_user_stories || []
  userStories += sus.length
  sus.forEach(us => {
    testCases += (us.test_cases || []).length
  })

  const defects = (model?.defects || []).length
  return { features: features.length, userStories, testCases, defects }
}

export function collectUserStoriesForTable(model) {
  const rows = []

  // Feature-attached
  ;(model?.epic?.features || []).forEach(f => {
    ;(f.user_stories || []).forEach(us => {
      rows.push({
        id: us.id,
        title: us.title,
        featureTitle: f.title || '',
        tcCount: (us.test_cases || []).length,
      })
    })
  })

  // Standalone
  ;(model?.standalone_user_stories || []).forEach(us => {
    rows.push({
      id: us.id,
      title: us.title,
      featureTitle: '',
      tcCount: (us.test_cases || []).length,
    })
  })

  return rows
}

export function flattenTestCasesFromModel(model) {
  const rows = []
  const epic = model?.epic

  // Feature-attached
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

  // Standalone
  ;(model?.standalone_user_stories || []).forEach(us => {
    ;(us.test_cases || []).forEach(tc => {
      rows.push({
        epic_id: epic?.id || '',
        epic_title: epic?.title || '',
        feature_id: '',
        feature_title: '',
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

export function collectDefectsWithLinksFromModel(model) {
  const tcs = flattenTestCasesFromModel(model)
  const byId = new Map(tcs.map(r => [r.test_case_id, r]))
  return (model?.defects || []).map(d => ({
    id: d.id,
    title: d.title,
    severity: d.severity || '',
    linked_tc_id: d.linked_tc_id,
    linked_tc_title: byId.get(d.linked_tc_id)?.test_case_title || '—',
    linked_us_title: byId.get(d.linked_tc_id)?.user_story_title || '—',
    linked_feature_title: byId.get(d.linked_tc_id)?.feature_title || '—',
  }))
}