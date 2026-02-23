// src/kg/KGUtils.jsx
// Utilities to build a UI model from NEW structured KG API and provide selectors.

/* ------------------------------
 * Small helpers
 * ------------------------------ */

function decodeHtmlEntities(s = '') {
  // Multi-pass decode in case of double-encoding (&amp;, -&gt;, etc)
  let out = String(s || '')
  for (let i = 0; i < 3; i++) {
    const dec = out
      .replace(/&amp;/g, '&')
      .replace(/&lt;/g, '<')
      .replace(/&gt;/g, '>')
      .replace(/&quot;/g, '"')
      .replace(/&#39;/g, "'")
    if (dec === out) break
    out = dec
  }
  return out
}

function normStr(v) {
  return decodeHtmlEntities(String(v || '').trim())
}

/* ------------------------------
 * UI Model Builder (from structured backend graph)
 * ------------------------------ */

export function buildUIModelFromEpicBundle(bundle) {
  if (!bundle || typeof bundle !== 'object') return null

  const epic = bundle.epic || null
  const features = Array.isArray(bundle.features) ? bundle.features : []
  const stories = Array.isArray(bundle.user_stories) ? bundle.user_stories : []
  const tests = Array.isArray(bundle.test_cases) ? bundle.test_cases : []
  const defects = Array.isArray(bundle.defects) ? bundle.defects : []

  // Indexes
  const featureById = new Map()
  const storyById = new Map()

  // 1) Features
  features.forEach((f) => {
    const id = String(f?.id || '').trim()
    if (!id) return
    featureById.set(id, {
      id,
      title: normStr(f.name || id),
      description: normStr(f.description || ''),
      user_stories: [],
    })
  })

  // 2) Stories (keep feature_id to attach later)
  stories.forEach((us) => {
    const id = String(us?.id || '').trim()
    if (!id) return
    storyById.set(id, {
      id,
      title: normStr(us.name || id),
      description: normStr(us.description || ''),
      test_cases: [],
      __feature_id: us.feature_id ? String(us.feature_id) : null,
    })
  })

  // 3) Tests -> attach to story
  tests.forEach((tc) => {
    const tcid = String(tc?.id || '').trim()
    if (!tcid) return
    const sid = tc?.story_id ? String(tc.story_id) : null
    if (!sid || !storyById.has(sid)) return

    const story = storyById.get(sid)
    const steps = Array.isArray(tc.test_steps) ? tc.test_steps.map(normStr) : []
    const exp   = Array.isArray(tc.expected_result)
      ? tc.expected_result.map(normStr)
      : (tc.expected_result ? [normStr(tc.expected_result)] : [])

    story.test_cases.push({
      id: tcid,
      title: normStr(tc.name || tcid),
      description: normStr(tc.description || ''),
      steps,
      expected_result: exp, // keep on Test Case
    })
  })

  // 4) Build epic.features[] with nested user_stories
  const uiFeatures = []
  storyById.forEach((story) => {
    const fid = story.__feature_id
    if (fid && featureById.has(fid)) {
      featureById.get(fid).user_stories.push({
        id: story.id,
        title: story.title,
        description: story.description,
        test_cases: story.test_cases,
      })
    }
  })
  featureById.forEach((f) => uiFeatures.push(f))

  // 5) Standalone stories (no feature_id)
  const standalone_user_stories = []
  storyById.forEach((s) => {
    if (!s.__feature_id) {
      standalone_user_stories.push({
        id: s.id,
        title: s.title,
        description: s.description,
        test_cases: s.test_cases,
      })
    }
  })

  // 6) Defects (no expected_result here)
  const uiDefects = defects.map((d) => ({
    id: String(d?.id || '').trim(),
    title: normStr(d?.name || d?.id || ''),
    description: normStr(d?.description || ''),
    severity: normStr(d?.attributes?.severity || ''),
    linked_tc_id: d?.lined_workitem ? String(d.lined_workitem) : undefined,
  }))

  // 7) Epic block
  const epicId = epic?.id ? String(epic.id) : 'EPIC-1'
  const epicName = normStr(epic?.name || '')
  const epicDesc = normStr(epic?.description || '')

  return {
    requirement_title: epicName,
    epic: {
      id: epicId,
      title: epicName ? `Epic: ${epicName}` : '',
      description: epicDesc,
      features: uiFeatures,
    },
    standalone_user_stories,
    defects: uiDefects,
  }
}

/* ------------------------------
 * Selectors / Counts
 * ------------------------------ */

export function collectCountsFromModel(model) {
  const features = model?.epic?.features || []
  let userStories = 0
  let testCases = 0

  features.forEach((f) => {
    (f.user_stories || []).forEach((us) => {
      userStories += 1
      testCases += (us.test_cases || []).length
    })
  })

  const sus = model?.standalone_user_stories || []
  userStories += sus.length
  sus.forEach((us) => (testCases += (us.test_cases || []).length))

  const defects = Array.isArray(model?.defects) ? model.defects.length : 0
  return { features: features.length, userStories, testCases, defects }
}

/**
 * Flatten for Test Cases table.
 * Adds IDs you need in UI and exposes expected_result as joined string (for table view).
 */
export function flattenTestCasesFromModel(model) {
  const rows = []
  const epic = model?.epic

  const pushRow = (f, us, tc) => {
    const expectedResult = Array.isArray(tc.expected_result)
      ? tc.expected_result.join('\n')
      : (tc.expected_result || '')

    rows.push({
      epic_id: epic?.id || '',
      epic_title: epic?.title || '',
      feature_id: f?.id || '',
      feature_title: f?.title || '',
      user_story_id: us.id,
      user_story_title: us.title,
      test_case_id: tc.id,
      test_case_title: tc.title,
      test_case_description: tc.description || '',
      priority: '', // not shown
      type: '',     // not shown
      sub_type: '', // not shown
      expected_result: expectedResult,
      steps: Array.isArray(tc.steps) ? tc.steps : [],
    })
  }

  if (epic) {
    ;(epic.features || []).forEach((f) => {
      ;(f.user_stories || []).forEach((us) => {
        ;(us.test_cases || []).forEach((tc) => pushRow(f, us, tc))
      })
    })
  }

  ;(model?.standalone_user_stories || []).forEach((us) => {
    ;(us.test_cases || []).forEach((tc) => pushRow(null, us, tc))
  })

  return rows
}

/**
 * Defects with link info (NO expected_result here).
 */
export function collectDefectsWithLinksFromModel(model) {
  const tcs = flattenTestCasesFromModel(model)
  const byId = new Map(tcs.map((r) => [r.test_case_id, r]))
  return (model?.defects || []).map((d) => {
    const tc = byId.get(d.linked_tc_id)
    return {
      id: d.id,
      title: d.title,
      description: d.description || '',
      severity: d.severity || '',
      linked_tc_id: d.linked_tc_id,
      linked_tc_title: tc?.test_case_title || '—',
      linked_user_story_id: tc?.user_story_id || undefined,
      linked_feature_id: tc?.feature_id || undefined,
      // expected_result intentionally removed from defects
    }
  })
}