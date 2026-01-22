const mammoth = require('mammoth')

async function extractDocxContent(fileBuffer) {
  const result = await mammoth.extractRawText({ buffer: fileBuffer })
  return result.value
}

function isStandardFormat(text) {
  const testCasePattern = /Test Case_[\w_]+:/i
  const stepPattern = /^\d+\.\s+.+:/m
  const expectedResultPattern = /Expected Result:/i
  const separatorPattern = /-{20,}/

  const hasTestCaseHeader = testCasePattern.test(text)
  const hasNumberedSteps = stepPattern.test(text)
  const hasExpectedResults = expectedResultPattern.test(text)
  const hasSeparators = separatorPattern.test(text)

  return hasTestCaseHeader && hasNumberedSteps && hasExpectedResults
}

function parseStandardFormat(text) {
  const testCases = []
  const testCaseBlocks = text.split(/-{20,}/).filter(block => block.trim())

  for (const block of testCaseBlocks) {
    const titleMatch = block.match(/Test Case_([\w_]+):/i)
    if (!titleMatch) continue

    const testCaseTitle = titleMatch[1].replace(/_/g, ' ')
    const steps = []
    const expectedResults = []

    const stepMatches = block.matchAll(/(\d+)\.\s+(.+?):\s*(?:\n|$)(?:Expected Result:\s*(.+?)(?=\n\d+\.|\n*$))?/gs)

    for (const match of stepMatches) {
      const stepNumber = match[1]
      const stepText = match[2].trim()
      const expectedResult = match[3] ? match[3].trim() : ''

      steps.push(stepText)
      if (expectedResult) {
        expectedResults.push(expectedResult)
      }
    }

    const lastExpectedResult = expectedResults.length > 0 ? expectedResults[expectedResults.length - 1] : ''

    testCases.push({
      test_case_id: `TC_${Date.now()}_${testCases.length + 1}`,
      test_case_title: testCaseTitle,
      test_case_description: `Test case for ${testCaseTitle}`,
      test_priority: 'Medium',
      test_type: 'Functional',
      sub_type: 'Positive',
      preconditions: [],
      test_data: {},
      test_steps: {
        plain_english: steps
      },
      expected_result: lastExpectedResult,
      status: 'Pending'
    })
  }

  return {
    user_stories: [{
      user_story_id: `US_${Date.now()}`,
      title: 'Imported Test Cases',
      description: 'Test cases imported from uploaded document',
      acceptance_criteria: [],
      test_cases: testCases
    }]
  }
}

function parseNonStandardFormat(text) {
  const testCases = []
  const lines = text.split('\n').map(line => line.trim()).filter(line => line)

  let currentTestCase = null
  let currentSection = null
  let stepBuffer = []
  let preconditions = []

  const testCaseStartPatterns = [
    /^(?:Test Case|TC|Scenario|Test)\s*[:\-]?\s*(.+)/i,
    /^(?:Title|Name)\s*[:\-]?\s*(.+)/i,
    /^\d+\)\s*(.+)/,
    /^[A-Z][A-Z0-9_]+\s*[:\-]\s*(.+)/
  ]

  const sectionPatterns = {
    steps: /^(?:Steps?|Test Steps?|Actions?|Procedure)\s*[:\-]?\s*/i,
    expected: /^(?:Expected|Expected Result|Expected Outcome|Result)\s*[:\-]?\s*/i,
    preconditions: /^(?:Preconditions?|Prerequisites?|Pre-conditions?)\s*[:\-]?\s*/i,
    description: /^(?:Description|Summary|Details?)\s*[:\-]?\s*/i,
    priority: /^(?:Priority|Severity)\s*[:\-]?\s*/i,
    type: /^(?:Type|Category|Test Type)\s*[:\-]?\s*/i
  }

  const saveCurrentTestCase = () => {
    if (currentTestCase) {
      if (stepBuffer.length > 0) {
        currentTestCase.test_steps.plain_english = stepBuffer
      }
      if (preconditions.length > 0) {
        currentTestCase.preconditions = preconditions
      }
      testCases.push(currentTestCase)
    }
    stepBuffer = []
    preconditions = []
  }

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i]

    let isNewTestCase = false
    let testCaseTitle = null

    for (const pattern of testCaseStartPatterns) {
      const match = line.match(pattern)
      if (match && match[1] && match[1].length > 3) {
        isNewTestCase = true
        testCaseTitle = match[1].trim()
        break
      }
    }

    if (isNewTestCase && testCaseTitle) {
      saveCurrentTestCase()
      currentTestCase = {
        test_case_id: `TC_${Date.now()}_${testCases.length + 1}`,
        test_case_title: testCaseTitle,
        test_case_description: '',
        test_priority: 'Medium',
        test_type: 'Functional',
        sub_type: 'Positive',
        preconditions: [],
        test_data: {},
        test_steps: {
          plain_english: []
        },
        expected_result: '',
        status: 'Pending'
      }
      currentSection = null
      continue
    }

    if (!currentTestCase) {
      const hasSubstantialContent = lines.slice(i, Math.min(i + 10, lines.length))
        .some(l => /step|expected|verify|click|enter|navigate/i.test(l))

      if (hasSubstantialContent && line.length > 5) {
        currentTestCase = {
          test_case_id: `TC_${Date.now()}_1`,
          test_case_title: line.substring(0, 100),
          test_case_description: '',
          test_priority: 'Medium',
          test_type: 'Functional',
          sub_type: 'Positive',
          preconditions: [],
          test_data: {},
          test_steps: {
            plain_english: []
          },
          expected_result: '',
          status: 'Pending'
        }
      }
      continue
    }

    for (const [section, pattern] of Object.entries(sectionPatterns)) {
      if (pattern.test(line)) {
        currentSection = section
        const content = line.replace(pattern, '').trim()
        if (content) {
          switch (section) {
            case 'steps':
              stepBuffer.push(content)
              break
            case 'expected':
              currentTestCase.expected_result = content
              break
            case 'preconditions':
              preconditions.push(content)
              break
            case 'description':
              currentTestCase.test_case_description = content
              break
            case 'priority':
              currentTestCase.test_priority = content
              break
            case 'type':
              currentTestCase.test_type = content
              break
          }
        }
        break
      }
    }

    if (currentSection === 'steps') {
      const stepMatch = line.match(/^(?:\d+[.)]\s*|\*\s*|-\s*|Step\s*\d*[.:)]\s*)(.+)/i)
      if (stepMatch) {
        stepBuffer.push(stepMatch[1].trim())
      } else if (line.length > 5 && !Object.values(sectionPatterns).some(p => p.test(line))) {
        stepBuffer.push(line)
      }
    } else if (currentSection === 'expected') {
      if (!currentTestCase.expected_result) {
        currentTestCase.expected_result = line
      } else {
        currentTestCase.expected_result += ' ' + line
      }
    } else if (currentSection === 'preconditions') {
      preconditions.push(line.replace(/^[-*]\s*/, ''))
    } else if (currentSection === 'description') {
      currentTestCase.test_case_description += ' ' + line
    } else if (!currentSection && currentTestCase) {
      const stepMatch = line.match(/^(?:\d+[.)]\s*|\*\s*|-\s*)(.+)/i)
      if (stepMatch) {
        stepBuffer.push(stepMatch[1].trim())
        currentSection = 'steps'
      }
    }
  }

  saveCurrentTestCase()

  if (testCases.length === 0) {
    const allSteps = lines.filter(line =>
      line.length > 10 &&
      !Object.values(sectionPatterns).some(p => p.test(line))
    )

    if (allSteps.length > 0) {
      testCases.push({
        test_case_id: `TC_${Date.now()}_1`,
        test_case_title: 'Imported Test Case',
        test_case_description: 'Test case imported from document',
        test_priority: 'Medium',
        test_type: 'Functional',
        sub_type: 'Positive',
        preconditions: [],
        test_data: {},
        test_steps: {
          plain_english: allSteps.slice(0, 20)
        },
        expected_result: 'Verify the expected behavior',
        status: 'Pending'
      })
    }
  }

  return {
    user_stories: [{
      user_story_id: `US_${Date.now()}`,
      title: 'Imported Test Cases',
      description: 'Test cases imported from uploaded document',
      acceptance_criteria: [],
      test_cases: testCases
    }]
  }
}

function convertToStandardText(jsonData) {
  let output = ''
  const userStories = jsonData.user_stories || [{ test_cases: jsonData.test_cases || [] }]

  for (const story of userStories) {
    const testCases = story.test_cases || []

    for (const tc of testCases) {
      const title = (tc.test_case_title || 'Untitled').replace(/\s+/g, '_')
      output += `Test Case_${title}:\n`

      const steps = tc.test_steps?.plain_english || tc.test_steps || []
      const stepsArray = Array.isArray(steps) ? steps : [steps]
      const expectedResult = tc.expected_result || ''

      for (let i = 0; i < stepsArray.length; i++) {
        const step = String(stepsArray[i]).replace(/^\d+[.)]\s*/, '').trim()
        output += `${i + 1}. ${step}:\n`

        if (i < stepsArray.length - 1) {
          output += `Expected Result: The system should properly handle the ${step.toLowerCase()} action.\n\n`
        } else {
          output += `Expected Result: ${expectedResult || 'Verify the expected outcome.'}\n\n`
        }
      }

      output += `${'-'.repeat(80)}\n\n`
    }
  }

  return output
}

async function checkAndConvertFormat(fileBuffer, fileName) {
  let text = ''
  let isJson = false
  let jsonData = null

  if (fileName.endsWith('.json')) {
    isJson = true
    const jsonString = fileBuffer.toString('utf8').trim()
    jsonData = JSON.parse(jsonString)
    text = convertToStandardText(jsonData)
    return {
      isStandard: true,
      convertedText: text,
      originalData: jsonData,
      wasConverted: true,
      format: 'json'
    }
  }

  if (fileName.endsWith('.doc') || fileName.endsWith('.docx')) {
    text = await extractDocxContent(fileBuffer)
  } else {
    return {
      isStandard: false,
      convertedText: null,
      originalData: null,
      wasConverted: false,
      error: 'Unsupported file format'
    }
  }

  const isStandard = isStandardFormat(text)

  if (isStandard) {
    return {
      isStandard: true,
      convertedText: text,
      originalData: parseStandardFormat(text),
      wasConverted: false,
      format: 'standard_docx'
    }
  }

  const parsedData = parseNonStandardFormat(text)
  const convertedText = convertToStandardText(parsedData)

  return {
    isStandard: false,
    convertedText: convertedText,
    originalData: parsedData,
    wasConverted: true,
    format: 'converted_docx'
  }
}

function getFormattedTestCases(conversionResult) {
  if (!conversionResult.originalData) {
    return []
  }

  const userStories = conversionResult.originalData.user_stories || []
  const allTestCases = []

  for (const story of userStories) {
    const testCases = story.test_cases || []
    allTestCases.push(...testCases)
  }

  return allTestCases
}

module.exports = {
  extractDocxContent,
  isStandardFormat,
  parseStandardFormat,
  parseNonStandardFormat,
  convertToStandardText,
  checkAndConvertFormat,
  getFormattedTestCases
}
