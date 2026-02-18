// src/kg/KGApi.jsx
// Fetch-and-transform API for KG context

import { buildModelFromGraphContext, collectCountsFromModel } from './KgUtils'

/**
 * Query the KG service and convert the response into a renderable model.
 * Does not mutate caller state; returns raw context + model + counts.
 *
 * @param {string} requirementText
 * @param {string} [endpoint='http://localhost:9000/api/kg-data']
 * @returns {Promise<{ rawGraphContext: string, kgModel: any|null, counts: {features:number,userStories:number,testCases:number,defects:number} }>}
 */
export async function getKnowledgeGraphModel(requirementText, endpoint = 'http://localhost:9000/api/kg-data') {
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
  const graphContext = data?.graph_context || ''
  if (!graphContext.trim()) {
    return { rawGraphContext: '', kgModel: null, counts: { features: 0, userStories: 0, testCases: 0, defects: 0 } }
  }

  const kgModel = buildModelFromGraphContext(graphContext)
  const counts = collectCountsFromModel(kgModel)
  return { rawGraphContext: graphContext, kgModel, counts }
}