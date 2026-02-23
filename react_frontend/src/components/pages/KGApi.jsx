// src/kg/KGApi.jsx
// Fetch-and-transform API for KG context based on the NEW structured backend response

import { buildUIModelFromEpicBundle, collectCountsFromModel } from './KgUtils'

/**
 * Query the KG service (/api/kg-data) which returns the reshaped bundle:
 * {
 *   epic: {id,name,description}|null,
 *   features: [{id,name,description}],
 *   user_stories: [{id,name,description,feature_id}],
 *   test_cases: [{id,name,description,test_steps,story_id}],
 *   defects: [{id,name,description,lined_workitem,attributes:{severity,status}}]
 * }
 *
 * Returns UI-ready model + counts.
 *
 * @param {string} requirementText
 * @param {string} [endpoint='/api/kg-data']
 * @returns {Promise<{ rawGraphContext: string, kgModel: any|null, counts: {features:number,userStories:number,testCases:number,defects:number} }>}
 */
export async function getKnowledgeGraphModel(requirementText, endpoint = '/api/kg-data') {
  if (!requirementText || !requirementText.trim()) {
    throw new Error('Requirement text is required')
  }

  const res = await fetch(endpoint, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ query: requirementText }),
  })

  if (!res.ok) {
    const txt = await res.text().catch(() => '')
    throw new Error(`KG API error (${res.status}): ${txt || res.statusText}`)
  }

  const data = await res.json()

  // Build nested UI model from JSON (NOT from text/graph_context)
  const kgModel = buildUIModelFromEpicBundle(data)

  if (!kgModel) {
    return {
      rawGraphContext: '',
      kgModel: null,
      counts: { features: 0, userStories: 0, testCases: 0, defects: 0 },
    }
  }

  const counts = collectCountsFromModel(kgModel)
  // rawGraphContext kept for compatibility; with new API it's unused (empty)
  return { rawGraphContext: '', kgModel, counts }
}