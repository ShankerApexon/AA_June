const fs = require('fs')

const { connectToMongoDB, isEmailPresent, fetchDataByName, addOrUpdateData, addOrUpdateDataField } = require('./dbservice')
const { gpt35Turbo, gpt4, gpt4_32k } = require('./aiModels/chatCompletions')
const { getOpenAIClientNew, getOpenAIClientNewSub } = require('./aiModels/openAIClientFactory')

const client = getOpenAIClientNewSub()
const newClient = getOpenAIClientNew()

async function incrementCountOnTheFlyInDb(emailToCheck, testCaseName, fieldName, sourceName, frameworkName){
  try{
    const { db } = await connectToMongoDB()
    collectionName = 'TestCases'
    await addOrUpdateDataField(emailToCheck, testCaseName, fieldName, collectionName, db)
    // Increment the onTheFly count
    const currentQAFData = await fetchDataByName(emailToCheck, sourceName, db)
    const qafCount = (currentQAFData && currentQAFData[sourceName]) ? currentQAFData[sourceName] + 1 : 1
    await addOrUpdateData(emailToCheck, sourceName, qafCount, db)

    const currentFrameworkData = await fetchDataByName(emailToCheck, frameworkName, db)
    const frameworkCount = (currentFrameworkData && currentFrameworkData[frameworkName]) ? currentFrameworkData[frameworkName] + 1 : 1
    await addOrUpdateData(emailToCheck, frameworkName, frameworkCount, db)
  } catch (error) {
    console.error('Error in incrementCountInDb:', error);
  }
}

async function incrementCountInDb(userStoryCount, artifactDoc, emailToCheck, fieldName, frameworkName){
  const modUserStory = userStoryCount.length > 0 ? userStoryCount.join('\n') : ''
    const userStoryRegex = /(User Story_(\w+):)/g
    const userStoryMatches = modUserStory.match(userStoryRegex);
    try {
      const { client, db } = await connectToMongoDB()

      const collectionName = 'TestCases'
      await addOrUpdateDataField(emailToCheck, artifactDoc, fieldName, collectionName, db)

      // Increment the Framework count
      const currentFrameworkData = await fetchDataByName(emailToCheck, frameworkName, db)
      const frameworkCount = currentFrameworkData && currentFrameworkData[frameworkName] ? currentFrameworkData[frameworkName] + 1 : 1
      await addOrUpdateData(emailToCheck, frameworkName, frameworkCount, db)

      if (userStoryMatches && userStoryMatches.length > 0) {
        // Increment the UserStory count
        const name = 'userStory'
        const currentData = await fetchDataByName(emailToCheck, name, db)
        const userStoryCount = currentData && currentData[name] ? currentData[name] + userStoryMatches.length : userStoryMatches.length
        await addOrUpdateData(emailToCheck, name, userStoryCount, db)
      } else {
        // If nothing matches the regex pattern, increase "Manual"
        const manualName = 'manual'
        const currentManualData = await fetchDataByName(emailToCheck, manualName, db)
        const manualCount = currentManualData && currentManualData[manualName] ? currentManualData[manualName] + 1 : 1
        await addOrUpdateData(emailToCheck, manualName, manualCount, db)
      }
      await client.close()
    } catch (error) {
      console.error('Error in incrementCountInDb:', error);
    }
}

async function stepDefContent (featurePrompt, pagePrompt, stepPrompt, stepDefFilePath, destFilePath, deContentfileLoc, artifactDoc) {
  const pagePromptmsg = '`' + pagePrompt + `\n${featurePrompt}` + '`'

  const pageResponseContent = await gpt35Turbo(client, pagePromptmsg)

  const locatorsRegex = /@FindBy(.*?)"(.*?)"/g
  const locators = pageResponseContent.match(locatorsRegex)
  const locatorDetails = locators.map((match) =>
    match.substring(19, match.length).replace('"', '={\\"locator\\":\\"Add Locators Here\\",\\"desc\\":\\"Comment\\"}')
  )
  const locatorsData = locatorDetails.join('\n')

  const deContentfilePath = deContentfileLoc + artifactDoc + '.properties'
  try {
    fs.access(deContentfilePath, fs.constants.F_OK, (err) => {
      if (err) {
        // File doesn't exist, write new content
        fs.writeFileSync(deContentfilePath, locatorsData, 'utf-8');
        console.log(`Locator details extracted and saved successfully in ${deContentfilePath}!`);
      } else {
        // File exists, append content
        fs.appendFile(deContentfilePath, `\n${locatorsData}`, 'utf-8', (appendErr) => {
          if (appendErr) {
            console.error(`Error appending to the ${deContentfilePath} file:`, appendErr);
          } else {
            console.log(`Locator details extracted and appended successfully in ${deContentfilePath}!`);
          }
        });
      }
    });
  } catch (err) {
    console.error(`Error writing to the ${deContentfilePath} file:`, err);
  }
  
  const classNameRegex = /(?<=public class )(\S+)/g
  const className = pageResponseContent.match(classNameRegex)
  const destinationFilePath = destFilePath + className + '.java'
  const filteredExtractContentRegex = /(```)(.*)|\n\s\n|package.*|\):\**|Based.*/g
  const filteredExtractContent = pageResponseContent.replaceAll(filteredExtractContentRegex, '')
  const bracketRegex = /(?=(?<!\})\})/g
  let lastMatchIndex = -1
  filteredExtractContent.replace(bracketRegex, (match, index) => {
    lastMatchIndex = index
    return match
  })
  const addContent = filteredExtractContent.substring(0, lastMatchIndex) + '\n\t@Override\n\tprotected void openPage(PageLocator locator, Object... args) {\n\t}\n}'
  const deleteAddExtendsRegex = /\s*extends\s+(\w+)/g
  const addExtendsRegex = /(?= {\s+@FindBy\(loc)|(?= {\s+@PageIdentifier)/g
  let singlePageContent
  if (deleteAddExtendsRegex.exec(addContent)) {
    singlePageContent = addContent.replace(deleteAddExtendsRegex, ' extends WebDriverBaseTestPage<WebDriverTestPage>')
  } else {
    singlePageContent = addContent.replace(addExtendsRegex, ' extends WebDriverBaseTestPage<WebDriverTestPage>')
  }
  
  let matchCount = 0
  const addQafWebElementRegex = /(?<=public )(\w+)/g
  const afterAddingQAFWebElement = singlePageContent.replace(addQafWebElementRegex, (match) => {
    matchCount++
    if (matchCount > 1) {
      return 'QAFWebElement'
    } else {
      return match
    }
  })
  
  try {
    fs.writeFileSync(destinationFilePath, afterAddingQAFWebElement);
    console.log(`Code successfully cut and stored in the ${destinationFilePath} file.`);
  } catch (err) {
    console.error(`Error writing to the ${destinationFilePath} file:`, err);
  }    

  const stepPromptmsg = '`' + `${featurePrompt}\n` + `${pageResponseContent}` + stepPrompt +'`'

  const stepResponseContent = await gpt35Turbo(client, stepPromptmsg)

  const filteringStepDefinitionContentRegex = /((Step Definition)|(Step definition))(.*)|(```)(.*)|package.*|This.*|Please.*/g
  const filteredStepDefinitionContent = stepResponseContent.replaceAll(filteringStepDefinitionContentRegex, '')
  const fetchStepClassNameRegex = /(?<=public class )(\S+)/g
  const fetchStepClassName = stepResponseContent.match(fetchStepClassNameRegex)
  const stepDefFileLoc = stepDefFilePath + fetchStepClassName + '.java'
  
  try {
    fs.writeFileSync(stepDefFileLoc, filteredStepDefinitionContent);
    console.log('Step definition file generated successfully!');
  } catch (err) {
    console.error(err);
  } 
}

async function javaSelenium(artifactDoc, prompt){
  const responseContent = await gpt35Turbo(client, prompt)
  const formatRegex =
      /(Please.*)|(Here.*)|(The code is generated.*)|(```)|(Note.*)|(java.*)|(\/\/ .*)|(This.*)/g
  const formatContent = responseContent.replace(formatRegex, '')
  // const classNameRegex = /(?<=class )([\s\S]*?)(?= {)/g
  // const stepContent = formatedContent.replace(classNameRegex, `${artifactDoc}`)
  const stepContent = formatContent.split("\n").map(line => line.trimEnd()).join("\n").replace(/\n{3,}/g, "\n\n");
  return stepContent
}

module.exports = {
incrementCountOnTheFlyInDb,
  stepDefContent,
  incrementCountInDb,
  javaSelenium
}
  