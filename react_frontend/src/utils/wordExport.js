/**
 * Utility functions for generating proper .docx files
 */
import { Document, HeadingLevel, Packer, Paragraph, TextRun } from 'docx'
import { saveAs } from 'file-saver'
import logger from '../utils/logger'

/**
 * Helper function to safely convert value to string
 */
const safeString = (value) => {
    if (value === null || value === undefined) return ''
    if (typeof value === 'object') return JSON.stringify(value)
    return String(value)
}

/**
 * Export test cases to a .docx file
 * @param {Object} testCaseJson - The test case data
 * @param {string} fileNamePrefix - Prefix for the downloaded file name
 */
export const exportTestCasesToDocx = async (testCaseJson, fileNamePrefix = 'test-cases') => {
    try {
        const children = []

        // Title
        children.push(new Paragraph({
            text: 'Test Cases',
            heading: HeadingLevel.HEADING_1,
            spacing: { after: 200 }
        }))

        // Add generation timestamp
        children.push(new Paragraph({
            children: [
                new TextRun({ text: 'Generated: ', bold: true }),
                new TextRun(new Date().toLocaleString())
            ],
            spacing: { after: 400 }
        }))

        if (testCaseJson && testCaseJson.user_stories && Array.isArray(testCaseJson.user_stories)) {
            testCaseJson.user_stories.forEach((story, storyIdx) => {
                // User Story Heading
                children.push(new Paragraph({
                    text: `User Story ${storyIdx + 1}: ${safeString(story.title || story.user_story_id)}`,
                    heading: HeadingLevel.HEADING_2,
                    spacing: { before: 400, after: 100 }
                }))

                // Description
                if (story.description) {
                    children.push(new Paragraph({
                        children: [
                            new TextRun({ text: 'Description: ', bold: true }),
                            new TextRun(safeString(story.description))
                        ],
                        spacing: { after: 100 }
                    }))
                }

                // Acceptance Criteria
                if (story.acceptance_criteria && Array.isArray(story.acceptance_criteria) && story.acceptance_criteria.length > 0) {
                    children.push(new Paragraph({
                        children: [new TextRun({ text: 'Acceptance Criteria:', bold: true })],
                        spacing: { before: 100 }
                    }))
                    story.acceptance_criteria.forEach(criteria => {
                        children.push(new Paragraph({
                            text: safeString(criteria),
                            bullet: { level: 0 }
                        }))
                    })
                }

                // Test Cases
                if (story.test_cases && Array.isArray(story.test_cases) && story.test_cases.length > 0) {
                    children.push(new Paragraph({
                        text: 'Test Cases',
                        heading: HeadingLevel.HEADING_3,
                        spacing: { before: 200, after: 100 }
                    }))

                    story.test_cases.forEach((tc, tcIdx) => {
                        children.push(new Paragraph({
                            text: `Test Case ${tcIdx + 1}: ${safeString(tc.test_case_title || tc.test_case_id || 'Untitled')}`,
                            heading: HeadingLevel.HEADING_4,
                            spacing: { before: 200 }
                        }))

                        // ID
                        if (tc.test_case_id) {
                            children.push(new Paragraph({
                                children: [
                                    new TextRun({ text: 'ID: ', bold: true }),
                                    new TextRun(safeString(tc.test_case_id))
                                ]
                            }))
                        }

                        // Description
                        if (tc.test_case_description) {
                            children.push(new Paragraph({
                                children: [
                                    new TextRun({ text: 'Description: ', bold: true }),
                                    new TextRun(safeString(tc.test_case_description))
                                ]
                            }))
                        }

                        // Priority
                        if (tc.test_priority) {
                            children.push(new Paragraph({
                                children: [
                                    new TextRun({ text: 'Priority: ', bold: true }),
                                    new TextRun(safeString(tc.test_priority))
                                ]
                            }))
                        }

                        // Type
                        if (tc.test_type) {
                            children.push(new Paragraph({
                                children: [
                                    new TextRun({ text: 'Type: ', bold: true }),
                                    new TextRun(safeString(tc.test_type))
                                ]
                            }))
                        }

                        // Sub Type
                        if (tc.sub_type) {
                            children.push(new Paragraph({
                                children: [
                                    new TextRun({ text: 'Sub Type: ', bold: true }),
                                    new TextRun(safeString(tc.sub_type))
                                ]
                            }))
                        }

                        // Preconditions
                        if (tc.preconditions && Array.isArray(tc.preconditions) && tc.preconditions.length > 0) {
                            children.push(new Paragraph({
                                children: [new TextRun({ text: 'Preconditions:', bold: true })],
                                spacing: { before: 100 }
                            }))
                            tc.preconditions.forEach(pre => {
                                children.push(new Paragraph({
                                    text: safeString(pre),
                                    bullet: { level: 0 }
                                }))
                            })
                        }

                        // Test Steps
                        const testSteps = tc.test_steps?.plain_english || tc.test_steps
                        if (testSteps && Array.isArray(testSteps) && testSteps.length > 0) {
                            children.push(new Paragraph({
                                children: [new TextRun({ text: 'Test Steps:', bold: true })],
                                spacing: { before: 100 }
                            }))
                            testSteps.forEach((step, stepIdx) => {
                                children.push(new Paragraph({
                                    text: `${stepIdx + 1}. ${safeString(step)}`,
                                }))
                            })
                        }

                        // Expected Result
                        if (tc.expected_result) {
                            children.push(new Paragraph({
                                children: [
                                    new TextRun({ text: 'Expected Result: ', bold: true }),
                                    new TextRun(safeString(tc.expected_result))
                                ],
                                spacing: { before: 100 }
                            }))
                        }

                        // Status
                        if (tc.status) {
                            children.push(new Paragraph({
                                children: [
                                    new TextRun({ text: 'Status: ', bold: true }),
                                    new TextRun(safeString(tc.status))
                                ],
                                spacing: { after: 200 }
                            }))
                        }
                    })
                }
            })
        } else {
            // Handle case where data structure is different
            children.push(new Paragraph({
                text: 'No test cases found in the expected format.',
                spacing: { after: 200 }
            }))

            // Try to export raw data
            if (testCaseJson) {
                children.push(new Paragraph({
                    text: 'Raw Data:',
                    heading: HeadingLevel.HEADING_2,
                    spacing: { before: 200, after: 100 }
                }))
                children.push(new Paragraph({
                    text: JSON.stringify(testCaseJson, null, 2).substring(0, 5000),
                    spacing: { after: 200 }
                }))
            }
        }

        const doc = new Document({
            sections: [{
                properties: {},
                children: children
            }]
        })

        const blob = await Packer.toBlob(doc)
        saveAs(blob, `${fileNamePrefix}-${Date.now()}.docx`)
    } catch (error) {
        logger.error('Error in exportTestCasesToDocx:', { error: String(error) }, { component: 'wordExport.js' })
        throw error
    }
}

/**
 * Export generic content to a .docx file
 * @param {Array} sections - Array of content sections with {title, content} or {title, items}
 * @param {string} fileNamePrefix - Prefix for the downloaded file name
 * @param {string} mainTitle - Main title for the document
 */
export const exportToDocx = async (sections, fileNamePrefix, mainTitle = 'Document') => {
    try {
        const children = []

        // Main Title
        children.push(new Paragraph({
            text: safeString(mainTitle),
            heading: HeadingLevel.HEADING_1,
            spacing: { after: 200 }
        }))

        // Generation timestamp
        children.push(new Paragraph({
            children: [
                new TextRun({ text: 'Generated: ', bold: true }),
                new TextRun(new Date().toLocaleString())
            ],
            spacing: { after: 400 }
        }))

        // Process each section
        if (sections && Array.isArray(sections)) {
            sections.forEach(section => {
                if (section.title) {
                    // Determine heading level
                    let headingLevel = HeadingLevel.HEADING_2
                    if (section.headingLevel === 'HEADING_3' || section.headingLevel === HeadingLevel.HEADING_3) {
                        headingLevel = HeadingLevel.HEADING_3
                    } else if (section.headingLevel === 'HEADING_4' || section.headingLevel === HeadingLevel.HEADING_4) {
                        headingLevel = HeadingLevel.HEADING_4
                    }

                    children.push(new Paragraph({
                        text: safeString(section.title),
                        heading: headingLevel,
                        spacing: { before: 200, after: 100 }
                    }))
                }

                if (section.content) {
                    children.push(new Paragraph({
                        text: safeString(section.content),
                        spacing: { after: 100 }
                    }))
                }

                if (section.items && Array.isArray(section.items)) {
                    section.items.forEach(item => {
                        if (typeof item === 'string') {
                            children.push(new Paragraph({
                                text: safeString(item),
                                bullet: { level: 0 }
                            }))
                        } else if (item && item.label !== undefined && item.value !== undefined) {
                            children.push(new Paragraph({
                                children: [
                                    new TextRun({ text: `${safeString(item.label)}: `, bold: true }),
                                    new TextRun(safeString(item.value))
                                ]
                            }))
                        }
                    })
                }
            })
        }

        const doc = new Document({
            sections: [{
                properties: {},
                children: children
            }]
        })

        const blob = await Packer.toBlob(doc)
        saveAs(blob, `${fileNamePrefix}-${Date.now()}.docx`)
    } catch (error) {
        logger.error('Error in exportToDocx:', { error: String(error) }, { component: 'wordExport.js' })
        throw error
    }
}
