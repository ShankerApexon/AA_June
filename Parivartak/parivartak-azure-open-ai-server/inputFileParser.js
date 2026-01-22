const mammoth = require('mammoth')
const path = require('path')
const fs = require('fs')
const rimraf = require('rimraf')
const { execSync } = require('child_process')
const xlsx = require('xlsx')
const { checkAndConvertFormat, convertToStandardText } = require('./docxFormatConverter')

// Retrieve the file name, delete the existing file if present, and create a folder with that name
function generateScriptFolder(emailToCheck, fileName, projectPath) {
  // Use 'output' folder instead of user-specific email prefix
  const outputFolder = 'output'
  const baseName = path.basename(fileName, path.extname(fileName))
  const newName = baseName.replace('.docs', '')
  const destinationFolder = path.join(outputFolder, projectPath, newName)

  if (fs.existsSync(destinationFolder)) {
    console.log(`Repository already exists at "${destinationFolder}". Removing the existing folder....`)
  }
  rimraf.sync(destinationFolder)
  return { destinationFolder, newName }
}

// Create folder
function createFolder(folderPath) {
  fs.mkdirSync(folderPath, { recursive: true }, (err) => {
    if (err) {
      console.error(
        `Error creating folder ${folderPath}: ${err.message}`
      )
    } else {
      console.log(`Folder ${folderPath} created successfully.`)
    }
  })
}

// Delete Files
async function deleteFiles(filesToDelete) {
  filesToDelete.forEach((filePath) => {
    if (fs.existsSync(filePath)) {
      fs.unlink(filePath, (err) => {
        if (err) {
          console.error(`Error deleting the file ${filePath}: ${err}`)
        } else {
          console.log(`File ${filePath} has been deleted`)
        }
      })
    } else {
      console.log(`File ${filePath} does not exist.`)
    }
  })
}

async function createBlankProject(destinationFolder, req, newName) {
  try {
    const downloadURL = 'https://github.com/qmetry/qaf-blank-project-maven'
    execSync(`git clone ${downloadURL} ${destinationFolder}`)
    console.log('Folder Created Successfully!')
  } catch (error) {
    console.log(error.message)
  }
  if (!req.file) {
    return res.status(400).json({ error: 'No document file provided.' })
  }

  const filesToDelete = [
    destinationFolder + '/resources/search.properties',
    destinationFolder + '/scenarios/suite1.feature',
    destinationFolder + '/src/test/java/com/qmetry/qaf/example/steps/StepsLibrary.java',
    destinationFolder + '/src/test/java/com/qmetry/qaf/example/test/SampleTest.java'
  ]

  await deleteFiles(filesToDelete)

  const folderPath = destinationFolder + '/src/test/java/com/qmetry/qaf/example/pages'
  createFolder(folderPath)

  const pomPath = destinationFolder + '/pom.xml'
  fs.readFile(pomPath, 'utf8', (err, data) => {
    if (err) {
      console.error(`Error reading the ${pomPath} file:`, err)
      return
    }
    const qafVersion = '4.0.0-RC2'
    const seleniumVersion = '4.12.1'
    const webDriverVersion = '5.6.1'
    const addArtifactName = data.replaceAll('qaf-blank-project-maven', `${newName}`)
    const addQafVersion = addArtifactName.replace('LATEST', `${qafVersion}`)
    const addSeleniumVersion = addQafVersion.replace('LATEST', `${seleniumVersion}`)
    const addWebDriverVersion = addSeleniumVersion.replace('LATEST', `${webDriverVersion}`)
    const addReportName = addWebDriverVersion.replace('QAF Demo', `${newName}`)
    fs.writeFile(pomPath, addReportName, (err) => {
      if (err) {
        console.error(err)
        return
      }
      console.log('Feature file generated successfully!')
    })
  })

  const configPath = destinationFolder + '/config/testrun_config.xml'
  fs.readFile(configPath, 'utf8', (err, data) => {
    if (err) {
      console.error(`Error reading the ${configPath} file:`, err)
      return
    }
    const testRegex = /(?=<test name="j)([\s\S]*?)(?<=<\/test>)/g
    const removeTestRegex = data.replace(testRegex, '')
    fs.writeFile(configPath, removeTestRegex, (err) => {
      if (err) {
        console.error(err)
        return
      }
      console.log('XML file generated successfully!')
    })
  })
}

function generateFolders(destinationFolder) {
  return [
    destinationFolder + '/scenarios',
    destinationFolder + '/steps',
    destinationFolder + '/pages',
    destinationFolder + '/resources'
  ]
}

async function extractInformationFromDocument(fileBuffer, fileName) {
  // const result = await mammoth.extractRawText({ buffer: document })
  // const text = result.value // Extracted text from the document
  let text = '';
  try {
    let firstStep = '';

    if (fileName.endsWith('.doc') || fileName.endsWith('.docx')) {
      const result = await mammoth.extractRawText({ buffer: fileBuffer });
      text = result.value;
    } else if (fileName.endsWith('.xls') || fileName.endsWith('.xlsx')) {
      const workbook = xlsx.read(fileBuffer, { type: 'buffer' });
      const firstSheetName = workbook.SheetNames[0];
      const worksheet = workbook.Sheets[firstSheetName];
      const sheetData = xlsx.utils.sheet_to_json(worksheet, { header: 1 });

      if (sheetData.length > 1) {
        const firstStepRow = sheetData[0];
        firstStep = firstStepRow.join('\n');
      }

      let secondStep = '';
      if (sheetData.length > 1) {
        const secondRow = sheetData[1]; // Fetch the second row (index 1)
        const columnIndex = 0; // Replace with the index of the desired column
        secondStep = secondRow[columnIndex];
      }

      const headers = sheetData[1];
      const stepNameIndex = headers.indexOf(secondStep);

      if (stepNameIndex === -1) {
        return res.status(400).send(`Required header ${secondStep} not found`);
      }

      const isRowSameAsHeaders = (row) => row.every((cell, index) => cell === headers[index]);

      let headersPrinted = false;

      for (let i = 2; i < sheetData.length; i++) {
        const row = sheetData[i];

        // Check if the row contains at least one non-empty cell and is not identical to headers
        if (row.some(cell => cell !== undefined && cell !== null && cell !== '') && !isRowSameAsHeaders(row)) {
          // Print headers before each row except the first row
          if (!headersPrinted) {
            headersPrinted = true;
          }

          // Add row values
          row.forEach((cellValue, index) => {
            // Print the content of "Step Name" header without repeating the header
            if (index === stepNameIndex) {
              text += `${cellValue}\n`;
            } else if (headersPrinted) {
              text += `${headers[index]}\n${cellValue}\n`;
            }
          });
          text += '\n'; // Separate rows with a newline for clarity
        }
      }
      text = `${firstStep}\n\n${text}`;
    } else if (fileName.endsWith('.json')) {
      const jsonString = fileBuffer.toString('utf8').trim(); // Ensure UTF-8 encoding and trim spaces
      const jsonData = JSON.parse(jsonString);
      text += JSON.stringify(jsonData, null, 2); // Convert JSON to a pretty-printed string
    } else {
      return res.status(400).send('Unsupported file type');
    }
  } catch (error) {
    console.error('Error processing document:', error);
    res.status(500).send('Error processing document');
  }

  // Function to extract the last match from a regex search
  function getLastMatch(text, regex) {
    let lastMatch
    let match
    while ((match = regex.exec(text)) !== null) {
      lastMatch = match
    }
    return lastMatch ? lastMatch[1] : null
  }

  // Extract Expected Outcome
  const expectRegex = /Expected Outcome:\s*(.*)/g
  const expectText = getLastMatch(text, expectRegex)

  // Extract Description
  const descRegex =
    /((?<=Description)|(?<=Description:))([\s\S]*?)((?=Steps)|(?=Step 1 :)(?=Step Description:))/g
  const descText = text.match(descRegex)
  const modDescText = descText ? descText.join('\n').trim() : null

  // Extract Keywords
  const matchRegex = /(User Story_(\w+):)|(Test Case_\S+:)|("User Story_(\w+)":)|("Test Case_\S+":)|(Test Step_\S+:)|(Acceptance Criteria:)|(API Test Case:)|(TC_(\w+))/g
  const searchKeyword = text.match(matchRegex)

  // Extract information based on keywords
  const regex = new RegExp(
    `(?<=^|\\n)(${searchKeyword.join(
      '|'
    )})[\\s\\S]*?(?=(?:^|\\n)(${searchKeyword.join('|')}|$))`,
    'g'
  )
  const matches = text.match(regex)

  // Return the extracted information
  return {
    expectText,
    modDescText,
    matches,
    text,
    searchKeyword
  }
}

// After uploading the document, extracting file/folder Name
let artifactDoc
function retrievingName(newName, content, text, singleUserStory) {
  const userStoryRegex = /(User Story_(\w+):)/g
  const userStoryMatches = content.match(userStoryRegex)
  const testStepRegex = /(Test Step_\S+:)/g
  const testStepMatches = content.match(testStepRegex)
  const testCaseRegex = /(TC_(\w+))/g
  const testCaseMatches = content.match(testCaseRegex)
  if (userStoryMatches) {
    const name = /(?<=User Story_)([\s\S]*?)(?=:)/g
    const keyword = singleUserStory.match(name)
    artifactDoc = keyword.join('\n')
  } else if (testStepMatches) {
    const testStepNameRegex = /(?<=Test Step_)([\s\S]*?)(?=:)/g
    const testStepName = singleUserStory.match(testStepNameRegex)
    artifactDoc = testStepName.join('\n')
  } else if (testCaseMatches) {
    const testCaseNameRegex = /(?<=TC_)(\S*)/g
    const testCaseName = singleUserStory.match(testCaseNameRegex)
    artifactDoc = testCaseName.join('\n')
  } else {
    const splitNewName = newName.split('_TestCase')
    const beforeSplit = splitNewName[0]
    artifactDoc = beforeSplit
  }
  return artifactDoc
}

// Filtering the Content of User Story and Test Case

function filteringContent(newName, singleUserStory, text, prompt) {
  const userStoryCount = []
  const lines = singleUserStory.split('\n').filter((value) => value.trim() !== '')
  const userContent = lines[0]
  userStoryCount.push(userContent)
  artifactDoc = retrievingName(newName, userContent, text, singleUserStory)
  const userStoryDescription = lines.slice(1).join('\n').trim()
  const combined = userContent + '\n' + userStoryDescription
  const combinedRegex =
    /(User Story_(\w+):)|((?=Steps)([\s\S]*?)(?<=Step Description:)|(?=Input Data:)([\s\S]*?)(?<=Step Description:)|(?=Input Data:)([\s\S]*))|(Test Step:)|(Acceptance Criteria:)|(NOTES:[\s\S]*)|(Test Step_(\w+):)|(Test Case ID.*)|(Scenario Name.*)|(TC_(\w+))/g
  const filteredContent = combined.replace(combinedRegex, '')
  const promptMsg = prompt + `\n${filteredContent}`
  return { userStoryCount, artifactDoc, promptMsg }
}

function removeExtraContent(content, regexPattern) {
  return content.replace(regexPattern, '').trim();
}

async function checkAndConvertDocxFormat(fileBuffer, fileName) {
  try {
    const result = await checkAndConvertFormat(fileBuffer, fileName)
    return result
  } catch (error) {
    console.error('Error checking/converting document format:', error)
    return {
      isStandard: false,
      convertedText: null,
      originalData: null,
      wasConverted: false,
      error: error.message
    }
  }
}

async function extractWithFormatConversion(fileBuffer, fileName) {
  const conversionResult = await checkAndConvertDocxFormat(fileBuffer, fileName)

  if (conversionResult.wasConverted) {
    console.log(`Document format converted: ${conversionResult.format}`)
  } else if (conversionResult.isStandard) {
    console.log('Document already in standard format')
  }

  if (conversionResult.convertedText) {
    const text = conversionResult.convertedText

    function getLastMatch(text, regex) {
      let lastMatch
      let match
      while ((match = regex.exec(text)) !== null) {
        lastMatch = match
      }
      return lastMatch ? lastMatch[1] : null
    }

    const expectRegex = /Expected Outcome:\s*(.*)/g
    const expectText = getLastMatch(text, expectRegex)

    const descRegex = /((?<=Description)|(?<=Description:))([\s\S]*?)((?=Steps)|(?=Step 1 :)(?=Step Description:))/g
    const descText = text.match(descRegex)
    const modDescText = descText ? descText.join('\n').trim() : null

    const matchRegex = /(User Story_(\w+):)|(Test Case_\S+:)|("User Story_(\w+)":)|("Test Case_\S+":)|(Test Step_\S+:)|(Acceptance Criteria:)|(API Test Case:)|(TC_(\w+))/g
    const searchKeyword = text.match(matchRegex)

    let matches = null
    if (searchKeyword && searchKeyword.length > 0) {
      const regex = new RegExp(
        `(?<=^|\\n)(${searchKeyword.join('|')})[\\s\\S]*?(?=(?:^|\\n)(${searchKeyword.join('|')}|$))`,
        'g'
      )
      matches = text.match(regex)
    }

    if (!matches && conversionResult.originalData) {
      matches = []
      const userStories = conversionResult.originalData.user_stories || []
      for (const story of userStories) {
        const testCases = story.test_cases || []
        for (const tc of testCases) {
          const formattedTitle = (tc.test_case_title || 'Untitled').replace(/\s+/g, '_')
          let testCaseText = `Test Case_${formattedTitle}:\n`

          const steps = tc.test_steps?.plain_english || []
          for (let i = 0; i < steps.length; i++) {
            const step = String(steps[i]).replace(/^\d+[.)]\s*/, '').trim()
            testCaseText += `${i + 1}. ${step}:\n`

            if (i < steps.length - 1) {
              testCaseText += `Expected Result: The system should properly handle the ${step.toLowerCase()} action.\n\n`
            } else {
              testCaseText += `Expected Result: ${tc.expected_result || 'Verify the expected outcome.'}\n\n`
            }
          }

          matches.push(testCaseText)
        }
      }
    }

    return {
      expectText,
      modDescText,
      matches,
      text,
      searchKeyword,
      conversionResult
    }
  }

  return await extractInformationFromDocument(fileBuffer, fileName)
}

module.exports = {
  generateScriptFolder,
  createFolder,
  generateFolders,
  extractInformationFromDocument,
  filteringContent,
  deleteFiles,
  createBlankProject,
  removeExtraContent,
  checkAndConvertDocxFormat,
  extractWithFormatConversion
}
