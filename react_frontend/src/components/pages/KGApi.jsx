// src/kg/KGApi.jsx
// Fetch-and-transform API for KG context

import { buildModelFromGraphContext, collectCountsFromModel } from './KgUtils'

/**
 * Query the KG service and convert the response into a renderable model.
 * Does not mutate caller state; returns raw context + model + counts.
 *
 * @param {string} requirementText
 * @param {string} [endpoint='/api/kg-data']  // default: same-origin API path (no localhost)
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

  // Network / transport error handling (HTTP != 2xx)
  if (!res.ok) {
    const txt = await res.text().catch(() => '')
    throw new Error(`KG API error (${res.status}): ${txt || res.statusText}`)
  }

  // Parse JSON
  const data = await res.json()

  // Support Jira-style envelope: { status, message, graph, graph_context }
  // If your backend already returns plain { graph_context }, this still works.
  const status = data?.status
  const message = data?.message

  // If backend uses status/message, ensure it's "success"
  if (typeof status === 'string' && status !== 'success') {
    throw new Error(message || 'KG query failed')
  }

  const graphContext = (data?.graph_context || '').trim()

  if (!graphContext) {
    return {
      rawGraphContext: '',
      kgModel: null,
      counts: { features: 0, userStories: 0, testCases: 0, defects: 0 },
    }
  }

  const kgModel = buildModelFromGraphContext(graphContext)
  const counts = collectCountsFromModel(kgModel)

  return { rawGraphContext: graphContext, kgModel, counts }
}