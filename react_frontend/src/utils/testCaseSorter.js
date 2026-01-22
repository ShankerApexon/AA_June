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

export const sortTestCasesBySubType = (testCases) => {
    if (!Array.isArray(testCases)) return testCases
    return [...testCases].sort((a, b) => {
        const subTypeA = a.sub_type || a['Sub Type'] || a.subType || ''
        const subTypeB = b.sub_type || b['Sub Type'] || b.subType || ''
        const orderA = subTypeSortOrder[subTypeA] || 99
        const orderB = subTypeSortOrder[subTypeB] || 99
        return orderA - orderB
    })
}
