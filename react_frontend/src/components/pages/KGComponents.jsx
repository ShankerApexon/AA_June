// src/kg/KGComponents.jsx
import React from 'react'
import { ChevronDown, ChevronUp } from 'lucide-react'

/**
 * Toggle buttons for Epic/Feature/UserStory/TestCase/Defects.
 */
export function ToggleButtons({ show, setShow, counts, hasEpic }) {
  const items = []
  if (hasEpic) items.push({ id: 'epic', label: 'Epic' })
  if (counts.features > 0) items.push({ id: 'feature', label: `Feature • ${counts.features}` })
  if (counts.userStories > 0) items.push({ id: 'userStory', label: `User Story • ${counts.userStories}` })
  if (counts.testCases > 0) items.push({ id: 'testCase', label: `Test Case (with Steps) • ${counts.testCases}` })
  if (counts.defects > 0) items.push({ id: 'defects', label: `Defects • ${counts.defects}` })

  if (items.length === 0) return null

  return (
    <div className="flex items-center gap-3 mb-4 flex-wrap">
      {items.map(item => {
        const on = !!show[item.id]
        return (
          <button
            key={item.id}
            type="button"
            aria-pressed={on}
            onClick={() => setShow(prev => ({ ...prev, [item.id]: !prev[item.id] }))}
            className={[
              'px-4 py-2 rounded-md shadow text-sm font-semibold transition focus:outline-none',
              on ? 'bg-[#17485F] text-white' : 'bg-[#1F5A78] hover:bg-[#17485F] text-white opacity-80',
            ].join(' ')}
            title={on ? 'Click to turn OFF' : 'Click to turn ON'}
          >
            {on ? '● ' : '○ '}{item.label}
          </button>
        )
      })}
    </div>
  )
}

/**
 * Simple collapsible container with optional right-hand content.
 */
export function Collapsible({ title, open, onToggle, right, children }) {
  return (
    <div className="bg-white rounded-md shadow mb-4">
      <button
        type="button"
        className="w-full flex items-center justify-between px-4 py-3 border-b"
        onClick={onToggle}
        aria-expanded={open}
      >
        <span className="text-lg font-semibold text-gray-800">{title}</span>
        <div className="flex items-center gap-3">
          {right}
          {open ? <ChevronUp className="h-5 w-5 text-gray-600" /> : <ChevronDown className="h-5 w-5 text-gray-600" />}
        </div>
      </button>
      {open && (
        <div className="p-4">
          <div className="max-h-72 overflow-y-auto">
            {children}
          </div>
        </div>
      )}
    </div>
  )
}