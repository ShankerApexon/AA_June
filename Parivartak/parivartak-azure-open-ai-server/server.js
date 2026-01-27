const express = require('express')
const dotenv = require('dotenv')
const cors = require('cors')
const multer = require('multer')
const fs = require('fs')
const puppeteer = require("puppeteer");
const { execSync } = require('child_process')
const prompt = require('./prompt.json')
const config = require('./config.json')
const bodyParser = require('body-parser')
const mammoth = require('mammoth')
const { GithubRepoLoader } = require("@langchain/community/document_loaders/web/github");

const { connectToMongoDB, isEmailPresent, fetchDataByName, addOrUpdateData, addOrUpdateDataField } = require('./dbservice')
const { gpt35Turbo, gpt4, gpt4_32k } = require('./aiModels/chatCompletions')
const { generateScriptFolder, createFolder, generateFolders, extractInformationFromDocument, filteringContent, deleteFiles, createBlankProject, removeExtraContent, extractWithFormatConversion } = require('./inputFileParser')
const { getOpenAIClientNew, getOpenAIClientNewSub } = require('./aiModels/openAIClientFactory')
const { incrementCountOnTheFlyInDb, stepDefContent, incrementCountInDb, javaSelenium } = require('./stepDefContent')
const { zipAndSendFolder } = require('./downloadFile')
const { performOpenAICall } = require('./aiModels/cognitiveSearch')
const { installGit } = require('./installGit')
const { log } = require('console')

const upload = multer()
const app = express()
dotenv.config()
app.use(cors())
app.use(express.json())
app.use(bodyParser.json())

const client = getOpenAIClientNewSub()
const newClient = getOpenAIClientNew()

const requestContexts = new Map();

const generateRequestId = () => `req_${Date.now()}_${Math.random().toString(36).substr(2, 9)}`;

setInterval(() => {
  const now = Date.now();
  for (const [id, ctx] of requestContexts.entries()) {
    if (now - ctx.createdAt > 30 * 60 * 1000) {
      requestContexts.delete(id);
    }
  }
}, 5 * 60 * 1000);

app.post('/email', async (req, res) => {
  res.status(200).send({
    message: 'Access granted',
    isAllowed: true,
    data: {}
  })
})

app.post('/qafProcess', upload.single('document'), async (req, res) => {
  const ctx = { createdAt: Date.now() };
  const reqId = generateRequestId();
  requestContexts.set(reqId, ctx);

  try {
    ctx.emailToCheck = req.body.email
    console.log('process api called...');
    const folderResult = generateScriptFolder(ctx.emailToCheck, req.body.fileName, config.qafFolderPath);
    ctx.destinationFolder = folderResult.destinationFolder;
    ctx.newName = folderResult.newName;

    await createBlankProject(ctx.destinationFolder, req, ctx.newName)

    const document = req.file.buffer
    const featureFiles = []

    const extractResult = await extractWithFormatConversion(document, req.body.fileName);
    ctx.expectText = extractResult.expectText;
    ctx.modDescText = extractResult.modDescText;
    ctx.matches = extractResult.matches;
    ctx.text = extractResult.text;
    ctx.searchKeyword = extractResult.searchKeyword;
    if (extractResult.conversionResult?.wasConverted) {
      console.log('Document was converted to standard format before processing')
    }

    if (ctx.matches && Array.isArray(ctx.matches)) {
      const CONCURRENCY_LIMIT = 5;
      console.log(`Processing ${ctx.matches.length} QAF test cases with concurrency limit: ${CONCURRENCY_LIMIT}`);
      const activePromises = new Set();
      let completedCount = 0;
      const startTime = Date.now();
      const results = new Array(ctx.matches.length);

      for (let i = 0; i < ctx.matches.length; i++) {
        if (activePromises.size >= CONCURRENCY_LIMIT) {
          await Promise.race(activePromises);
        }

        const task = (async (index) => {
          const match = ctx.matches[index];
          try {
            const filterResult = filteringContent(ctx.newName, match, ctx.text, prompt.modifiedTestCasePrompt);
            ctx.userStoryCount = filterResult.userStoryCount;
            const promptMsg = filterResult.promptMsg;

            const testCaseContentResponse = await gpt35Turbo(client, promptMsg)
            const testCaseContent = prompt.qafFeatureFilePrompt + testCaseContentResponse
            const responseContent = await gpt35Turbo(client, testCaseContent)
            results[index] = responseContent;
            console.log(`QAF feature file ${index + 1}/${ctx.matches.length} generated`);
          } catch (err) {
            console.error(`Error processing QAF case ${index}:`, err);
            results[index] = '';
          } finally {
            completedCount++;
            if (completedCount % 5 === 0 || completedCount === ctx.matches.length) {
              const elapsed = ((Date.now() - startTime) / 1000).toFixed(1);
              console.log(`QAF Progress: ${completedCount}/${ctx.matches.length} (${elapsed}s)`);
            }
          }
        })(i);

        const promise = task.then(() => activePromises.delete(promise));
        activePromises.add(promise);
      }

      await Promise.all(activePromises);
      results.filter(r => r).forEach(r => featureFiles.push(r));
      console.log(`QAF completed in ${((Date.now() - startTime) / 1000).toFixed(1)}s`);
    } else if (ctx.searchKeyword && Array.isArray(ctx.searchKeyword)) {
      for (const userContent of ctx.searchKeyword) {
        console.log(`User Story ${userContent} not found.`)
      }
    }

    const combinedText = featureFiles.join('\n')
    const filterCombinedTextRegex = /```.*|Please.*|In this feature file:|-.*/g
    const filterCombinedText = combinedText.replace(filterCombinedTextRegex, '')
    const featureFileLoc = ctx.destinationFolder + `/scenarios/${ctx.newName}.feature`

    fs.writeFile(featureFileLoc, filterCombinedText, (err) => {
      if (err) {
        console.error(err)
        return
      }
      console.log('Feature file generated successfully!')
    })

    ctx.featureFiles = featureFiles;

    res.status(200).send({
      newFileName: ctx.newName,
      bot: featureFiles,
      _reqId: reqId
    })
  } catch (error) {
    console.error(error)
    res.status(500).json({ error: 'Internal server error.' })
  }
})

app.post('/stepDef', async (req, res) => {
  try {
    console.log('stepDef API called...')
    const emailToCheck = req.body.email
    const body = JSON.stringify(req.body.featureFiles)
    const parsed = JSON.parse(body)
    const featureFiles = parsed?.bot || parsed || []

    if (!Array.isArray(featureFiles) || featureFiles.length === 0) {
      console.log('Warning: featureFiles is empty or not an array')
      return res.status(400).json({ error: 'No feature files provided for step generation' })
    }

    const reqId = req.body._reqId || req.body.featureFiles?._reqId;
    let ctx = reqId ? requestContexts.get(reqId) : null;

    if (!ctx) {
      ctx = { createdAt: Date.now() };
      const folderResult = generateScriptFolder(emailToCheck, req.body.fileName || 'generated', config.qafFolderPath);
      ctx.destinationFolder = folderResult.destinationFolder;
      ctx.newName = folderResult.newName;
    }

    const stepDefFilePath = ctx.destinationFolder + '/src/test/java/com/qmetry/qaf/example/steps/'
    const destFilePath = ctx.destinationFolder + '/src/test/java/com/qmetry/qaf/example/pages/'
    const deContentfileLoc = ctx.destinationFolder + '/resources/'
    const fieldName = 'qafFile'
    const frameworkName = 'qaf'

    const CONCURRENCY_LIMIT = 5;
    console.log(`Processing ${featureFiles.length} step definitions with concurrency limit: ${CONCURRENCY_LIMIT}`);
    const activePromises = new Set();
    let completedCount = 0;
    const startTime = Date.now();

    for (let i = 0; i < featureFiles.length; i++) {
      if (activePromises.size >= CONCURRENCY_LIMIT) {
        await Promise.race(activePromises);
      }

      const task = (async (index) => {
        const featurePrompt = featureFiles[index];
        try {
          await stepDefContent(featurePrompt, prompt.qafPageObjectFilePrompt, prompt.qafStepDefinitionPrompt, stepDefFilePath, destFilePath, deContentfileLoc, ctx.newName)
          console.log(`Step definition ${index + 1}/${featureFiles.length} generated`);
        } catch (err) {
          console.error(`Error processing step definition ${index}:`, err);
        } finally {
          completedCount++;
          if (completedCount % 5 === 0 || completedCount === featureFiles.length) {
            const elapsed = ((Date.now() - startTime) / 1000).toFixed(1);
            console.log(`StepDef Progress: ${completedCount}/${featureFiles.length} (${elapsed}s)`);
          }
        }
      })(i);

      const promise = task.then(() => activePromises.delete(promise));
      activePromises.add(promise);
    }

    await Promise.all(activePromises);
    console.log(`Step definitions completed in ${((Date.now() - startTime) / 1000).toFixed(1)}s`);

    await incrementCountInDb(ctx.userStoryCount || 1, ctx.newName, emailToCheck, fieldName, frameworkName)
    const zipFileName = 'project.zip';
    zipAndSendFolder(res, ctx.destinationFolder, zipFileName)
  } catch (error) {
    console.error('stepDef error:', error)
    res.status(500).json({ error: 'Internal server error.' })
  }
})


app.post('/javaSeleniumProcess', upload.single('document'), async (req, res) => {
  try {
    const emailToCheck = req.body.email
    console.log('Selenium TestNG process api called...');

    const folderResult = generateScriptFolder(emailToCheck, req.body.fileName, config.javaSeleniumFolderPath);
    const destinationFolder = folderResult.destinationFolder;
    const newName = folderResult.newName;

    createFolder(destinationFolder)

    // Create complete Maven project structure
    const folderNames = [
      destinationFolder + '/reports',
      destinationFolder + '/src',
      destinationFolder + '/src/main',
      destinationFolder + '/src/main/resources',
      destinationFolder + '/src/test',
      destinationFolder + '/src/test/java',
      destinationFolder + '/src/test/java/urbn',
      destinationFolder + '/src/test/java/urbn/nuuly',
      destinationFolder + '/src/test/java/urbn/nuuly/Tests',
      destinationFolder + '/src/test/java/urbn/nuuly/Tests/Generated',
      destinationFolder + '/test-runners'
    ]
    folderNames.forEach((folderName) => {
      createFolder(folderName)
    })

    const document = req.file.buffer

    const extractResult = await extractWithFormatConversion(document, req.body.fileName);
    const matches = extractResult.matches;
    const text = extractResult.text;
    const searchKeyword = extractResult.searchKeyword;
    if (extractResult.conversionResult?.wasConverted) {
      console.log('Document was converted to standard format before Selenium processing')
    }

    let userStoryCount = 0;
    // Extract just the numeric ID if the name follows pattern like 'test-cases-1234567890'
    let sanitizedName = newName;
    const numericIdMatch = newName.match(/(\d{10,})$/);  // Match 10+ digit ID at end
    if (numericIdMatch) {
      sanitizedName = numericIdMatch[1];  // Use just the numeric ID
    } else {
      // Replace hyphens with underscores and remove invalid chars
      sanitizedName = newName.replace(/-/g, '_').replace(/[^a-zA-Z0-9_]/g, '');
    }
    let generatedClassName = `Test_${sanitizedName}`;

    if (matches && Array.isArray(matches)) {
      const CONCURRENCY_LIMIT = 5;
      console.log(`Processing ${matches.length} Selenium test cases with concurrency limit: ${CONCURRENCY_LIMIT}`);
      const activePromises = new Set();
      let completedCount = 0;
      const startTime = Date.now();
      const results = new Array(matches.length);

      for (let i = 0; i < matches.length; i++) {
        if (activePromises.size >= CONCURRENCY_LIMIT) {
          await Promise.race(activePromises);
        }

        const task = (async (index) => {
          const match = matches[index];
          try {
            const filterResult = filteringContent(newName, match, text, prompt.seleniumJavaPrompt);
            const artifactDoc = filterResult.artifactDoc;
            const promptMsg = filterResult.promptMsg;

            const stepContent = await javaSelenium(artifactDoc, promptMsg);
            results[index] = { match, stepContent, userStories: filterResult.userStoryCount };
          } catch (err) {
            console.error(`Error processing Selenium case ${index}:`, err);
            results[index] = { match, stepContent: '', userStories: [] };
          } finally {
            completedCount++;
            if (completedCount % 5 === 0 || completedCount === matches.length) {
              const elapsed = ((Date.now() - startTime) / 1000).toFixed(1);
              console.log(`Selenium Progress: ${completedCount}/${matches.length} (${elapsed}s)`);
            }
          }
        })(i);

        const promise = task.then(() => activePromises.delete(promise));
        activePromises.add(promise);
      }

      await Promise.all(activePromises);
      console.log(`Selenium completed in ${((Date.now() - startTime) / 1000).toFixed(1)}s`);

      let allTestCaseContent = '';
      let allStepContent = '';
      for (const result of results) {
        if (!result) continue;
        allTestCaseContent += result.match + '\n';
        userStoryCount = result.userStories;
        const stepContent = result.stepContent;
        if (stepContent) {
          const methodBodyMatch = stepContent.match(/try\s*\{([\s\S]*?)(?=\}\s*catch|$)/);
          if (methodBodyMatch) {
            allStepContent += methodBodyMatch[1] + '\n';
          } else {
            const cleanedContent = stepContent
              .replace(/package\s+[\w.]+;/g, '')
              .replace(/import\s+[\w.]+;/g, '')
              .replace(/public\s+class\s+\w+\s*(extends\s+\w+)?\s*\{/g, '')
              .replace(/^\s*}\s*$/gm, '')
              .replace(/@\w+(\([^)]*\))?\s*/g, '')
              .replace(/public\s+void\s+\w+\([^)]*\)\s*\{?/g, '')
              .trim();
            if (cleanedContent) {
              allStepContent += cleanedContent + '\n';
            }
          }
        }
      }

      // Generate the TestNG test class content
      const testClassName = `Test_cases_${sanitizedName}`;
      generatedClassName = testClassName;

      // Build the test steps section - use AI-generated content if available, otherwise use default
      const testStepsSection = allStepContent.trim() || `// Framework-based test implementation
            // Step 1: Navigate to application
            getCommonPage().navigateToRentHomePage();
            getCommonPage().waitForPageToLoad();

            // Step 2: Perform test actions based on test case
            Assert.assertTrue(true, "Validation placeholder"); // TODO: Implement specific validation
            getCommonPage().waitForPageToLoad();

            // Step 3: Verify expected outcomes
            Assert.assertTrue(true, "Validation placeholder"); // TODO: Implement specific validation`;

      const testClassContent = `package urbn.nuuly.Tests.Generated;

import org.testng.Assert;
import org.testng.annotations.Test;
import urbn.nuuly.base.BaseTest;
import urbn.nuuly.utils.FrameworkAnnotation;
import urbn.nuuly.enums.UserType;
import urbn.nuuly.enums.MyAccountTabs;
import urbn.nuuly.enums.SortByOption;
import urbn.nuuly.base.Nuuly_UserDetailsPojo;
import urbn.nuuly.logger.Log;

/**
 * Test Class: ${testClassName}
 * Generated from DOCX test case document
 * 
 * This test follows NuulyUI_Automation framework patterns:
 * - Extends BaseTest for framework integration
 * - Uses existing page objects (getHomePage(), getSignInPage(), etc.)
 * - Implements proper error handling and reporting
 * - Follows framework conventions and best practices
 * 
 * Auto-generated by Parivartak DOCX to TestNG converter
 * @author Test Automation Framework
 */
public class ${testClassName} extends BaseTest {

    @FrameworkAnnotation(
        jiraTestCaseID = {"DOCX-GENERATED-${testClassName}"},
        tags = "Regression",
        author = "Parivartak Generator"
    )
    @Test(priority = 2, description = "Test generated from DOCX document")
    public void ${testClassName.toLowerCase().replace(/-/g, '_')}TestMethod() {
        try {
            Log.info("Starting test: ${testClassName}");
            
            /*
             * Original test case content from DOCX:
         ${allTestCaseContent.split('\n').map(line => '     * ' + line).join('\n')}
             */
            
            ${testStepsSection}
            
            // Final validation
            Log.info("Test ${testClassName} completed successfully");
            exReportPasswithoutScreenShot("✅ Test '${testClassName}' executed successfully");
            
        } catch (Exception e) {
            Log.error("Test ${testClassName} failed: " + e.getMessage());
            exReportFailwithScreenShot("❌ Test '${testClassName}' failed: " + e.getMessage());
            throw e;
        }
    }
}
`;

      const testClassPath = destinationFolder + `/src/test/java/urbn/nuuly/Tests/Generated/${testClassName}.java`;
      try {
        fs.writeFileSync(testClassPath, testClassContent);
        console.log('TestNG test class generated successfully!');
      } catch (err) {
        console.error('Error writing test class:', err);
      }

      // Generate TestNG XML suite file
      const testNgXmlContent = `<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE suite SYSTEM "http://testng.org/testng-1.0.dtd">
<suite name="Generated DOCX Test Suite" parallel="methods" thread-count="1">
    <listeners>
        <listener class-name="urbn.nuuly.listeners.ListenerClass"/>
        <listener class-name="urbn.nuuly.listeners.AnnotationTransformer"/>
    </listeners>
    
    <test name="DOCX Generated Tests">
        <groups>
            <run>
                <include name="Generated" />
                <include name="Smoke" />
                <include name="Regression" />
            </run>
        </groups>
        <classes>
            <class name="urbn.nuuly.Tests.Generated.${testClassName}" />
        </classes>
    </test>
</suite>`;

      const testNgXmlPath = destinationFolder + `/test-runners/${testClassName}_TestNG.xml`;
      try {
        fs.writeFileSync(testNgXmlPath, testNgXmlContent);
        console.log('TestNG XML suite generated successfully!');
      } catch (err) {
        console.error('Error writing TestNG XML:', err);
      }

    } else if (searchKeyword && Array.isArray(searchKeyword)) {
      for (const userContent of searchKeyword) {
        console.log(`User Story ${userContent} not found.`)
      }
    }

    // Generate pom.xml
    const pomXmlContent = `<project xmlns="http://maven.apache.org/POM/4.0.0"
    xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
    xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 http://maven.apache.org/xsd/maven-4.0.0.xsd">
    <modelVersion>4.0.0</modelVersion>
    <groupId>urbn.nuuly.automation</groupId>
    <artifactId>test-cases-${sanitizedName}</artifactId>
    <version>1.0.0</version>
    
    <properties>
        <project.build.sourceEncoding>UTF-8</project.build.sourceEncoding>
        <maven.compiler.release>21</maven.compiler.release>
        <selenium.java.version>4.35.0</selenium.java.version>
        <testng.version>7.9.0</testng.version>
        <extent.reports.version>5.0.9</extent.reports.version>
    </properties>
    
    <dependencies>
        <!-- Selenium WebDriver -->
        <dependency>
            <groupId>org.seleniumhq.selenium</groupId>
            <artifactId>selenium-java</artifactId>
            <version>\${selenium.java.version}</version>
        </dependency>
        
        <!-- TestNG -->
        <dependency>
            <groupId>org.testng</groupId>
            <artifactId>testng</artifactId>
            <version>\${testng.version}</version>
            <scope>test</scope>
        </dependency>
        
        <!-- Extent Reports -->
        <dependency>
            <groupId>com.aventstack</groupId>
            <artifactId>extentreports</artifactId>
            <version>\${extent.reports.version}</version>
        </dependency>
        
        <!-- WebDriverManager -->
        <dependency>
            <groupId>io.github.bonigarcia</groupId>
            <artifactId>webdrivermanager</artifactId>
            <version>5.6.1</version>
        </dependency>
        
        <!-- Apache Commons -->
        <dependency>
            <groupId>org.apache.commons</groupId>
            <artifactId>commons-lang3</artifactId>
            <version>3.7</version>
        </dependency>
        
        <!-- Logging -->
        <dependency>
            <groupId>org.apache.logging.log4j</groupId>
            <artifactId>log4j-core</artifactId>
            <version>2.24.3</version>
        </dependency>
    </dependencies>
    
    <build>
        <plugins>
            <plugin>
                <groupId>org.apache.maven.plugins</groupId>
                <artifactId>maven-compiler-plugin</artifactId>
                <version>3.13.0</version>
                <configuration>
                    <release>21</release>
                </configuration>
            </plugin>
            <plugin>
                <groupId>org.apache.maven.plugins</groupId>
                <artifactId>maven-surefire-plugin</artifactId>
                <version>3.5.3</version>
                <configuration>
                    <includes>
                        <include>**/*Test*.java</include>
                        <include>**/*Suite*.java</include>
                        <include>**/*Generated*.java</include>
                    </includes>
                    <testFailureIgnore>true</testFailureIgnore>
                </configuration>
            </plugin>
        </plugins>
    </build>
</project>`;

    fs.writeFileSync(destinationFolder + '/pom.xml', pomXmlContent);
    console.log('Generated pom.xml');

    // Generate .gitignore
    const gitignoreContent = `# Compiled class files
*.class

# Log files
*.log

# BlueJ files
*.ctxt

# Mobile Tools for Java (J2ME)
.mtj.tmp/

# Package Files
*.jar
*.war
*.nar
*.ear
*.zip
*.tar.gz
*.rar

# Maven
target/
pom.xml.tag
pom.xml.releaseBackup
pom.xml.versionsBackup
pom.xml.next
release.properties
dependency-reduced-pom.xml
buildNumber.properties
.mvn/timing.properties
.mvn/wrapper/maven-wrapper.jar

# TestNG
test-output/

# IDE
.idea/
*.iws
*.iml
*.ipr
.vscode/
.eclipse/
.metadata/

# OS
.DS_Store
Thumbs.db

# Reports and Logs
reports/
logs/
screenshots/
ExtentReports/

# Chrome driver
chromedriver
chromedriver.exe
geckodriver
geckodriver.exe
`;

    fs.writeFileSync(destinationFolder + '/.gitignore', gitignoreContent);
    console.log('Generated .gitignore');

    // Generate README.md
    const readmeContent = `# Generated Test: ${generatedClassName}

## NuulyUI_Automation Framework Integration

This test was generated from a DOCX document using Parivartak and follows NuulyUI_Automation framework patterns.

### Generated Assets

- **Test Class**: \`urbn.nuuly.Tests.Generated.${generatedClassName}\`
- **TestNG Suite**: \`${generatedClassName}_TestNG.xml\`
- **Maven POM**: Compatible with NuulyUI_Automation dependencies
- **Integration Guide**: Step-by-step integration instructions

### Quick Integration

1. **Copy Test Class**:
   \`\`\`bash
   cp src/test/java/urbn/nuuly/Tests/Generated/${generatedClassName}.java \\
      YOUR_NUULY_FRAMEWORK/src/test/java/urbn/nuuly/Tests/Generated/
   \`\`\`

2. **Copy TestNG Suite**:
   \`\`\`bash
   cp test-runners/${generatedClassName}_TestNG.xml \\
      YOUR_NUULY_FRAMEWORK/test-runners/
   \`\`\`

3. **Run Test**:
   \`\`\`bash
   cd YOUR_NUULY_FRAMEWORK
   mvn test -DsuiteXmlFile=test-runners/${generatedClassName}_TestNG.xml
   \`\`\`

### Framework Features Used

✅ Extends \`BaseTest\` for framework integration  
✅ Uses existing page objects (\`getHomePage()\`, \`getSignInPage()\`, etc.)  
✅ Implements \`@FrameworkAnnotation\` with proper tags  
✅ Uses framework reporting (\`exReportPasswithoutScreenShot\`)  
✅ Follows established naming conventions  

### Customization Required

The generated test includes intelligent mappings but may need manual refinement:

- **TODO Comments**: Replace with specific implementations
- **Search Terms**: Update placeholder search terms with actual values  
- **Validations**: Add specific assertions based on test requirements
- **Test Data**: Configure user data as needed

### Support

For questions or issues with the generated test, refer to:
- **Integration Guide**: \`INTEGRATION_GUIDE.md\`
- **NuulyUI_Automation**: Framework documentation
- **Parivartak**: Test generation documentation

Generated by Parivartak DOCX to TestNG converter v2.0
`;

    fs.writeFileSync(destinationFolder + '/README.md', readmeContent);
    console.log('Generated README.md');

    // Generate INTEGRATION_GUIDE.md
    const integrationGuideContent = `# Integration Instructions: ${generatedClassName}

## Step-by-Step Integration with NuulyUI_Automation

### Prerequisites

- NuulyUI_Automation framework setup and working
- Maven or Gradle build tool
- Java 21+ installed
- IDE with TestNG support

### Integration Process

#### 1. File Integration

\`\`\`bash
# Navigate to your NuulyUI_Automation framework directory
cd /path/to/your/NuulyUI_Automation

# Copy the generated test class
cp /path/to/generated/src/test/java/urbn/nuuly/Tests/Generated/${generatedClassName}.java \\
   src/test/java/urbn/nuuly/Tests/Generated/

# Copy the TestNG suite configuration
cp /path/to/generated/test-runners/${generatedClassName}_TestNG.xml \\
   test-runners/

# Ensure proper permissions (if needed)
chmod 644 src/test/java/urbn/nuuly/Tests/Generated/${generatedClassName}.java
chmod 644 test-runners/${generatedClassName}_TestNG.xml
\`\`\`

#### 2. Verification

\`\`\`bash
# Compile to verify integration
mvn compile

# Run syntax check
mvn test-compile
\`\`\`

#### 3. Test Execution

\`\`\`bash
# Run the specific generated test
mvn test -Dtest=${generatedClassName}

# Run using TestNG suite
mvn test -DsuiteXmlFile=test-runners/${generatedClassName}_TestNG.xml

# Run with specific browser (if configured)
mvn test -Dbrowser=chrome -DsuiteXmlFile=test-runners/${generatedClassName}_TestNG.xml
\`\`\`

### Framework Dependencies Verification

The generated test requires these NuulyUI_Automation components:

✅ **Base Classes**:
- \`urbn.nuuly.base.BaseTest\`
- \`urbn.nuuly.base.PageInitiation_Rent\`

✅ **Page Objects**:
- \`urbn.nuuly.Pages.NuulyHomePage\`
- \`urbn.nuuly.Pages.NuulySignInPage\`
- \`urbn.nuuly.Pages.NuulyProductDetailsPage\`
- \`urbn.nuuly.Pages.NuulyCommonPage\`
- \`urbn.nuuly.Pages.NuulyAccountsPage\`

✅ **Utilities**:
- \`urbn.nuuly.utils.FrameworkAnnotation\`
- \`urbn.nuuly.logger.Log\`
- \`urbn.nuuly.enums.*\`

✅ **Listeners**:
- \`urbn.nuuly.listeners.ListenerClass\`
- \`urbn.nuuly.listeners.AnnotationTransformer\`

### Customization Guide

#### Common TODO Items to Address:

1. **Search Terms**:
   \`\`\`java
   // Replace this:
   getHomePage().searchForProduct("test search term"); // TODO: Replace with actual search term
   
   // With this:
   getHomePage().searchForProduct("specific product name");
   \`\`\`

2. **User Data**:
   \`\`\`java
   // Add specific user details:
   Nuuly_UserDetailsPojo userDetails = new Nuuly_UserDetailsPojo();
   userDetails.setFirstName("TestUser");
   userDetails.setEmailID("test@example.com");
   \`\`\`

3. **Validations**:
   \`\`\`java
   // Replace generic validations:
   Assert.assertTrue(true, "Validation placeholder");
   
   // With specific checks:
   Assert.assertTrue(getProductDetailsPage().isProductDisplayed(), "Product should be displayed");
   \`\`\`

### Troubleshooting

#### Common Issues:

1. **Compilation Errors**:
   - Verify all NuulyUI_Automation dependencies are available
   - Check import statements match your framework structure
   - Ensure Java 21+ is being used

2. **Runtime Errors**:
   - Verify page objects are properly initialized
   - Check if WebDriver setup is correct
   - Ensure test data is available

3. **TestNG Suite Issues**:
   - Verify listener classes exist in your framework
   - Check TestNG version compatibility
   - Ensure proper group configurations

#### Getting Help:

- Check NuulyUI_Automation framework documentation
- Review existing working tests for patterns
- Contact framework maintainers for support

### Next Steps

1. Run the generated test to verify basic integration
2. Customize TODO items based on specific test requirements
3. Add to your regular test execution pipeline
4. Consider creating data providers for parameterized testing

Generated by Parivartak v2.0 - NuulyUI_Automation Integration
`;

    fs.writeFileSync(destinationFolder + '/INTEGRATION_GUIDE.md', integrationGuideContent);
    console.log('Generated INTEGRATION_GUIDE.md');

    const fieldName = 'seleniumFile'
    const frameworkName = 'selenium'
    await incrementCountInDb(userStoryCount, newName, emailToCheck, fieldName, frameworkName)
    const zipFileName = 'project.zip';
    zipAndSendFolder(res, destinationFolder, zipFileName)
  } catch (error) {
    console.error(error)
    res.status(500).json({ error: 'Internal server error.' })
  }
})


// Helper function to split multiple Java classes from a single response
function splitJavaClasses(content) {
  const classes = [];

  // Pattern to match complete class definitions including package and imports
  const classPattern = /(?:package\s+[\w.]+;\s*)?(?:import\s+[\w.*]+;\s*)*(?:\/\*[\s\S]*?\*\/\s*)?(?:\/\/[^\n]*\n\s*)*(?:@\w+(?:\([^)]*\))?\s*)*public\s+class\s+(\w+)(?:\s+extends\s+\w+)?(?:\s+implements\s+[\w,\s]+)?\s*\{/g;

  let match;
  const classPositions = [];

  // Find all class declaration positions
  while ((match = classPattern.exec(content)) !== null) {
    classPositions.push({
      name: match[1],
      start: match.index
    });
  }

  // If no classes found or only one, return original
  if (classPositions.length <= 1) {
    const classNameMatch = content.match(/public\s+class\s+(\w+)/);
    return [{
      name: classNameMatch ? classNameMatch[1] : 'GeneratedClass',
      content: content
    }];
  }

  // Split content between classes
  for (let i = 0; i < classPositions.length; i++) {
    const start = classPositions[i].start;
    const end = i < classPositions.length - 1 ? classPositions[i + 1].start : content.length;

    let classContent = content.substring(start, end).trim();

    // Clean up trailing content that doesn't belong
    const lastBraceIndex = classContent.lastIndexOf('}');
    if (lastBraceIndex !== -1) {
      classContent = classContent.substring(0, lastBraceIndex + 1);
    }

    classes.push({
      name: classPositions[i].name,
      content: classContent
    });
  }

  return classes;
}

// Helper function to clean Java content from AI junk
function cleanJavaContent(content) {
  // Remove markdown code blocks
  let cleaned = content.replace(/```(?:java)?\s*/g, '').replace(/```/g, '');

  // Remove common AI explanation patterns at the end
  cleaned = cleaned.replace(/\n\s*\d+\.\s*\*\*[\s\S]*$/gm, ''); // Numbered explanations
  cleaned = cleaned.replace(/\n\s*-\s+\*\*[\s\S]*$/gm, ''); // Bullet point explanations
  cleaned = cleaned.replace(/\n\s*Note:[\s\S]*$/gi, ''); // Note sections
  cleaned = cleaned.replace(/\n\s*Key Features:[\s\S]*$/gi, ''); // Key Features sections
  cleaned = cleaned.replace(/\n\s*Explanation:[\s\S]*$/gi, ''); // Explanation sections

  // Remove AI intro text at the beginning
  cleaned = cleaned.replace(/^Here\s+is[\s\S]*?(?=package|import|public|@)/i, '');
  cleaned = cleaned.replace(/^Sure[\s\S]*?(?=package|import|public|@)/i, '');
  cleaned = cleaned.replace(/^This[\s\S]*?(?=package|import|public|@)/i, '');
  cleaned = cleaned.replace(/^Please[\s\S]*?(?=package|import|public|@)/i, '');
  cleaned = cleaned.replace(/^Below[\s\S]*?(?=package|import|public|@)/i, '');

  // Remove any trailing non-Java text after the last closing brace
  const lastBraceIndex = cleaned.lastIndexOf('}');
  if (lastBraceIndex !== -1) {
    cleaned = cleaned.substring(0, lastBraceIndex + 1);
  }

  return cleaned.trim();
}

app.post('/appiumJava', upload.single('document'), async (req, res) => {
  try {
    const emailToCheck = req.body.email
    console.log('Appium Java process api called...');
    const folderResult = generateScriptFolder(emailToCheck, req.body.fileName, config.appiumJavaFolderPath);
    const destinationFolder = folderResult.destinationFolder;
    const newName = folderResult.newName;

    createFolder(destinationFolder)

    const folderNames = [
      destinationFolder + '/src',
      destinationFolder + '/src/test',
      destinationFolder + '/src/test/java',
      destinationFolder + '/src/test/java/pages',
      destinationFolder + '/src/test/java/tests'
    ]
    folderNames.forEach((folderName) => {
      createFolder(folderName)
    })

    if (!req.file) {
      return res.status(400).json({ error: 'No document file provided.' })
    }

    const document = req.file.buffer

    const extractResult = await extractWithFormatConversion(document, req.body.fileName);
    const matches = extractResult.matches;
    const text = extractResult.text;
    const searchKeyword = extractResult.searchKeyword;
    if (extractResult.conversionResult?.wasConverted) {
      console.log('Document was converted to standard format before Appium processing')
    }

    let userStoryCount = 0;

    if (matches && Array.isArray(matches)) {
      for (const match of matches) {
        const filterResult = filteringContent(newName, match, text, prompt.appiumJavaPagePrompt);
        userStoryCount = filterResult.userStoryCount;
        const artifactDoc = filterResult.artifactDoc;
        const pagePromptMsg = filterResult.promptMsg;

        console.log('Generating Appium Page Object...');
        const pageResponseContent = await gpt35Turbo(client, pagePromptMsg);

        // Clean and split the page response
        const cleanedPageResponse = cleanJavaContent(pageResponseContent);
        const pageClasses = splitJavaClasses(cleanedPageResponse);

        // Save each page class
        for (const pageClass of pageClasses) {
          // Determine if it's a Page or Test class
          const isTestClass = pageClass.name.toLowerCase().includes('test') ||
            pageClass.content.includes('@Test') ||
            pageClass.content.includes('@BeforeClass');

          const folder = isTestClass ? 'tests' : 'pages';
          const filePath = destinationFolder + `/src/test/java/${folder}/${pageClass.name}.java`;

          try {
            fs.writeFileSync(filePath, pageClass.content);
            console.log(`Appium ${folder} file ${pageClass.name}.java generated successfully!`);
          } catch (err) {
            console.error(`Error writing ${pageClass.name}.java:`, err);
          }
        }

        // Generate Test Class (only if not already generated from page response)
        const hasTestClass = pageClasses.some(c =>
          c.name.toLowerCase().includes('test') ||
          c.content.includes('@Test')
        );

        if (!hasTestClass) {
          console.log('Generating Appium Test Class...');
          const testPromptMsg = prompt.appiumJavaStepPrompt + '\n\nPage Object File:\n' + cleanedPageResponse + '\n\nTest Case:\n' + match;
          const testResponseContent = await gpt35Turbo(client, testPromptMsg);

          // Clean and split the test response
          const cleanedTestResponse = cleanJavaContent(testResponseContent);
          const testClasses = splitJavaClasses(cleanedTestResponse);

          // Save each test class
          for (const testClass of testClasses) {
            const isPageClass = testClass.name.toLowerCase().includes('page') &&
              !testClass.name.toLowerCase().includes('test');

            const folder = isPageClass ? 'pages' : 'tests';
            const filePath = destinationFolder + `/src/test/java/${folder}/${testClass.name}.java`;

            // Don't overwrite existing files
            if (!fs.existsSync(filePath)) {
              try {
                fs.writeFileSync(filePath, testClass.content);
                console.log(`Appium ${folder} file ${testClass.name}.java generated successfully!`);
              } catch (err) {
                console.error(`Error writing ${testClass.name}.java:`, err);
              }
            }
          }
        }
      }
    } else if (searchKeyword && Array.isArray(searchKeyword)) {
      for (const userContent of searchKeyword) {
        console.log(`User Story ${userContent} not found.`)
      }
    }

    // Generate pom.xml for Appium Maven project
    const pomXmlContent = `<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 http://maven.apache.org/xsd/maven-4.0.0.xsd">
    <modelVersion>4.0.0</modelVersion>
    <groupId>com.automation</groupId>
    <artifactId>appium-automation</artifactId>
    <version>1.0.0</version>
    <packaging>jar</packaging>
    <name>Appium Automation Project</name>
    
    <properties>
        <project.build.sourceEncoding>UTF-8</project.build.sourceEncoding>
        <maven.compiler.source>11</maven.compiler.source>
        <maven.compiler.target>11</maven.compiler.target>
    </properties>
    
    <dependencies>
        <dependency>
            <groupId>io.appium</groupId>
            <artifactId>java-client</artifactId>
            <version>9.0.0</version>
        </dependency>
        <dependency>
            <groupId>org.seleniumhq.selenium</groupId>
            <artifactId>selenium-java</artifactId>
            <version>4.15.0</version>
        </dependency>
        <dependency>
            <groupId>org.testng</groupId>
            <artifactId>testng</artifactId>
            <version>7.8.0</version>
        </dependency>
    </dependencies>
    
    <build>
        <plugins>
            <plugin>
                <groupId>org.apache.maven.plugins</groupId>
                <artifactId>maven-compiler-plugin</artifactId>
                <version>3.11.0</version>
                <configuration>
                    <source>11</source>
                    <target>11</target>
                </configuration>
            </plugin>
            <plugin>
                <groupId>org.apache.maven.plugins</groupId>
                <artifactId>maven-surefire-plugin</artifactId>
                <version>3.1.2</version>
            </plugin>
        </plugins>
    </build>
</project>
`;
    const pomPath = destinationFolder + '/pom.xml';
    fs.writeFileSync(pomPath, pomXmlContent);
    console.log('Generated pom.xml at: ' + pomPath);

    // Generate README.md
    const readmeContent = `# Appium Automation Project

## Prerequisites
- Java JDK 11 or higher
- Maven 3.6 or higher
- Appium Server installed and running
- Android SDK (for Android testing)
- Xcode (for iOS testing on Mac)

## Project Structure
\`\`\`
├── pom.xml
├── src/
│   └── test/
│       └── java/
│           ├── pages/      # Page Object classes
│           └── tests/      # TestNG test classes
\`\`\`

## Setup
1. Install dependencies:
\`\`\`bash
mvn clean install
\`\`\`

2. Start Appium server:
\`\`\`bash
appium
\`\`\`

3. Update DesiredCapabilities in test files with your device/emulator details.

## Running Tests
\`\`\`bash
mvn test
\`\`\`

## Notes
- Update the app path in DesiredCapabilities
- Modify locators as per your actual app element IDs
`;
    fs.writeFileSync(destinationFolder + '/README.md', readmeContent);
    console.log('Generated README.md');

    const fieldName = 'appiumFile'
    const frameworkName = 'appium'
    await incrementCountInDb(userStoryCount || 1, newName, emailToCheck, fieldName, frameworkName)

    const zipFileName = 'project.zip';
    zipAndSendFolder(res, destinationFolder, zipFileName)
  } catch (error) {
    console.error(error)
    res.status(500).json({ error: 'Internal server error.' })
  }
})

app.post('/appiumStepDef', async (req, res) => {
  try {
    console.log('Appium stepDef API called...')
    const emailToCheck = req.body.email
    const body = JSON.stringify(req.body.featureFiles)
    const parsed = JSON.parse(body)
    const pageFiles = parsed?.bot || parsed || []

    if (!Array.isArray(pageFiles) || pageFiles.length === 0) {
      console.log('Warning: pageFiles is empty or not an array')
      return res.status(400).json({ error: 'No page files provided for step generation' })
    }

    const reqId = req.body._reqId || req.body.featureFiles?._reqId;
    let ctx = reqId ? requestContexts.get(reqId) : null;

    if (!ctx) {
      ctx = { createdAt: Date.now() };
      const folderResult = generateScriptFolder(emailToCheck, req.body.fileName || 'generated', config.appiumJavaFolderPath);
      ctx.destinationFolder = folderResult.destinationFolder;
      ctx.newName = folderResult.newName;

      createFolder(ctx.destinationFolder)
      createFolder(ctx.destinationFolder + '/src')
      createFolder(ctx.destinationFolder + '/src/tests')
    }

    const fieldName = 'appiumFile'
    const frameworkName = 'appium'

    const CONCURRENCY_LIMIT = 5;
    console.log(`Processing ${pageFiles.length} Appium step defs with concurrency limit: ${CONCURRENCY_LIMIT}`);
    const activePromises = new Set();
    let completedCount = 0;
    const startTime = Date.now();

    for (let i = 0; i < pageFiles.length; i++) {
      if (activePromises.size >= CONCURRENCY_LIMIT) {
        await Promise.race(activePromises);
      }

      const task = (async (index) => {
        const pageContent = pageFiles[index];
        try {
          const stepPrompt = prompt.appiumJavaStepPrompt + '\n\nPage Object File:\n' + pageContent
          const stepResponseContent = await gpt35Turbo(client, stepPrompt)
          const removeExtraContentRegex = /```.*|Please.*|Sure.*|This.*|Here is.*|^---.*$|^###.*$|^Key Features.*$|^Import Statements.*$/gm;
          const cleanedStepContent = stepResponseContent.replace(removeExtraContentRegex, '');
          const classNameRegex = /(?<=class )([^\s{]+)/g;
          const classNameMatch = cleanedStepContent.match(classNameRegex);
          const className = classNameMatch ? classNameMatch[0] : ctx.newName + 'Test';
          const stepFilePath = ctx.destinationFolder + `/src/tests/${className}.java`
          fs.writeFileSync(stepFilePath, cleanedStepContent);
          console.log(`Appium Test file ${className}.java generated`);
        } catch (err) {
          console.error(`Error processing Appium step ${index}:`, err);
        } finally {
          completedCount++;
          if (completedCount % 5 === 0 || completedCount === pageFiles.length) {
            const elapsed = ((Date.now() - startTime) / 1000).toFixed(1);
            console.log(`Appium Progress: ${completedCount}/${pageFiles.length} (${elapsed}s)`);
          }
        }
      })(i);

      const promise = task.then(() => activePromises.delete(promise));
      activePromises.add(promise);
    }

    await Promise.all(activePromises);
    console.log(`Appium completed in ${((Date.now() - startTime) / 1000).toFixed(1)}s`);

    await incrementCountInDb(ctx.userStoryCount || 1, ctx.newName, emailToCheck, fieldName, frameworkName)

    const zipFileName = 'project.zip';
    zipAndSendFolder(res, ctx.destinationFolder, zipFileName)
  } catch (error) {
    console.error('appiumStepDef error:', error)
    res.status(500).json({ error: 'Internal server error.' })
  }
})


app.post('/cypress', upload.single('document'), async (req, res) => {
  try {
    const emailToCheck = req.body.email
    console.log('process api called...');

    const folderResult = generateScriptFolder(emailToCheck, req.body.fileName, config.cypressPath);
    const destinationFolder = folderResult.destinationFolder;
    const newName = folderResult.newName;

    createFolder(destinationFolder)
    const document = req.file.buffer

    const extractResult = await extractWithFormatConversion(document, req.body.fileName);
    const matches = extractResult.matches;
    const text = extractResult.text;
    const searchKeyword = extractResult.searchKeyword;
    if (extractResult.conversionResult?.wasConverted) {
      console.log('Document was converted to standard format before Cypress processing')
    }

    if (matches && Array.isArray(matches)) {
      const CONCURRENCY_LIMIT = 5;
      console.log(`Processing ${matches.length} Cypress test cases with concurrency limit: ${CONCURRENCY_LIMIT}`);
      const activePromises = new Set();
      let completedCount = 0;
      const startTime = Date.now();

      for (let i = 0; i < matches.length; i++) {
        if (activePromises.size >= CONCURRENCY_LIMIT) {
          await Promise.race(activePromises);
        }

        const task = (async (index) => {
          const match = matches[index];
          try {
            const filterResult = filteringContent(newName, match, text, prompt.cypressPrompt);
            const artifactDoc = filterResult.artifactDoc;
            const promptMsg = filterResult.promptMsg;

            const cypressResponseContent = await gpt35Turbo(client, promptMsg)
            const removeExtraContentRegex = /``.*|Please.*|Sure.*|This.*/g;
            const removeExtraContent = cypressResponseContent.replace(removeExtraContentRegex, '');

            const cypressFile = `${destinationFolder}/${artifactDoc}.js`;
            fs.writeFileSync(cypressFile, removeExtraContent);
            console.log(`Cypress file ${index + 1}/${matches.length} generated`);
          } catch (err) {
            console.error(`Error processing Cypress case ${index}:`, err);
          } finally {
            completedCount++;
            if (completedCount % 5 === 0 || completedCount === matches.length) {
              const elapsed = ((Date.now() - startTime) / 1000).toFixed(1);
              console.log(`Cypress Progress: ${completedCount}/${matches.length} (${elapsed}s)`);
            }
          }
        })(i);

        const promise = task.then(() => activePromises.delete(promise));
        activePromises.add(promise);
      }

      await Promise.all(activePromises);
      console.log(`Cypress completed in ${((Date.now() - startTime) / 1000).toFixed(1)}s`);
    } else if (searchKeyword && Array.isArray(searchKeyword)) {
      for (const userContent of searchKeyword) {
        console.log(`User Story ${userContent} not found.`)
      }
    }

    const zipFileName = 'project.zip';
    zipAndSendFolder(res, destinationFolder, zipFileName)
  } catch (error) {
    console.error(error)
    res.status(500).json({ error: 'Internal server error.' })
  }
})



app.post('/onTheFlySeleniumJava', async (req, res) => {
  try {
    const emailToCheck = req.body.email
    console.log('process api called...')

    const text = req.body.data
    if (!Array.isArray(text) || text.length === 0) {
      return res.status(400).json({ error: 'No data provided for script generation' })
    }

    const flyTestCaseName = req.body.name
    const formattedData = []
    for (const item of text) {
      const stepDesc = `Step Description:"${item.sDesc}"`
      const inputData = `Input Data:"${item.iData}"`
      const expectedOutcome = `Expected Outcome:"${item.eOutcome}"`

      const formattedItem = [stepDesc, inputData, expectedOutcome].join(';')
      formattedData.push(formattedItem)
    }
    const formattedResult = formattedData.join('\n')
    const promptMsg = '`' + prompt.seleniumJavaPrompt + `${formattedResult}` + '`'

    const stepContent = await javaSelenium(flyTestCaseName, promptMsg)

    console.log('Generated Successfully');
    const fieldName = 'seleniumFile'
    const frameworkName = 'selenium'
    const sourceName = 'fly'
    await incrementCountOnTheFlyInDb(emailToCheck, flyTestCaseName, fieldName, sourceName, frameworkName)
    res.status(200).send({
      bot: stepContent
    })
  } catch (error) {
    console.error(error)
    res.status(500).json({ error: 'Internal server error.' })
  }
})

app.post('/onTheFlyQaf', async (req, res) => {
  try {
    const emailToCheck = req.body.email;
    const folderResult = generateScriptFolder(emailToCheck, req.body.name, config.onFlyQAFFolderPath);
    const destinationFolder = folderResult.destinationFolder;

    const allQAFFolder = generateFolders(destinationFolder)
    allQAFFolder.forEach((folderName) => {
      createFolder(folderName)
    })

    const text = req.body.data
    if (!Array.isArray(text) || text.length === 0) {
      return res.status(400).json({ error: 'No data provided for script generation' })
    }

    const flyTestCaseName = req.body.name
    const formattedData = []
    for (const item of text) {
      const stepDesc = `Step Description:"${item.sDesc}"`
      const inputData = `Input Data:"${item.iData}"`
      const expectedOutcome = `Expected Outcome:"${item.eOutcome}"`

      const formattedItem = [stepDesc, inputData, expectedOutcome].join(';')
      formattedData.push(formattedItem)
    }
    const formattedResult = formattedData.join('\n')
    const promptMsg = '`' + prompt.modifiedTestCasePrompt + `${formattedResult}` + '`'
    const testCaseContentResponse = await gpt35Turbo(client, promptMsg)

    const testCaseContent = prompt.qafFeatureFilePrompt + testCaseContentResponse
    const responseContent = await gpt35Turbo(client, testCaseContent)
    const featureFileLoc = destinationFolder + `/scenarios/${flyTestCaseName}.feature`
    try {
      fs.writeFileSync(featureFileLoc, responseContent);
      console.log('Feature file generated successfully!');
    } catch (err) {
      console.error(err);
    }
    const stepDefFilePath = destinationFolder + '/steps/'
    const destFilePath = destinationFolder + '/pages/'
    const deContentfileLoc = destinationFolder + '/resources/'
    await stepDefContent(responseContent, prompt.qafPageObjectFilePrompt, prompt.qafStepDefinitionPrompt, stepDefFilePath, destFilePath, deContentfileLoc, flyTestCaseName)
    const fieldName = 'qafFile'
    const frameworkName = 'qaf'
    const sourceName = 'fly'
    await incrementCountOnTheFlyInDb(emailToCheck, flyTestCaseName, fieldName, sourceName, frameworkName)
    const zipFileName = 'project.zip'
    zipAndSendFolder(res, destinationFolder, zipFileName)
  } catch (error) {
    console.error(error)
    res.status(500).json({ error: 'Internal server error.' })
  }
})

app.post('/submit', async (req, res) => {
  try {
    const emailToCheck = req.body.email
    console.log('process api called...')

    const text = req.body.data
    if (!Array.isArray(text) || text.length === 0) {
      return res.status(400).json({ error: 'No data provided for submission' })
    }

    const flyTestCaseName = req.body.name
    const formattedData = []
    for (const item of text) {
      const stepDesc = `Step Description:"${item.sDesc}"`
      const inputData = `Input Data:"${item.iData}"`
      const expectedOutcome = `Expected Outcome:"${item.eOutcome}"\n`

      const formattedItem = [stepDesc, inputData, expectedOutcome].join('\n')
      formattedData.push(formattedItem)
    }
    const formattedResult = formattedData.join('\n')
    const testCaseContent = 'TestCase Name = ' + flyTestCaseName + '\n\n' + formattedResult
    const outputFolder = 'output'
    const testCaseFolderPath = `${outputFolder}/` + config.runTimeTestCasePath + `/${flyTestCaseName}.doc`
    createFolder(`${outputFolder}/` + config.runTimeTestCasePath)
    try {
      fs.writeFileSync(testCaseFolderPath, testCaseContent, {
        encoding: 'utf8',
        flag: 'w',
        mode: 0o666
      });
      console.log(
        `Additional content successfully added to the ${testCaseFolderPath} file.`
      );
    } catch (err) {
      console.error(
        `Error adding content to the ${testCaseFolderPath} file:`,
        err
      );
    }
    const zipFileName = 'project.zip'
    zipAndSendFolder(res, `${outputFolder}/` + config.runTimeTestCasePath, zipFileName)
  } catch (error) {
    console.error(error)
    res.status(500).json({ error: 'Internal server error.' })
  }
})



app.post('/testCase', upload.single('document'), async (req, res) => {
  try {
    const emailToCheck = req.body.email
    console.log('process api called...');
    const folderResult = generateScriptFolder(emailToCheck, req.body.fileName, config.testCasePath);
    const destinationFolder = folderResult.destinationFolder;
    const newName = folderResult.newName;

    createFolder(destinationFolder)

    if (!req.file) {
      return res.status(400).json({ error: 'No document file provided.' })
    }

    const document = req.file.buffer

    const extractResult = await extractWithFormatConversion(document, req.body.fileName);
    const matches = extractResult.matches;
    const text = extractResult.text;
    const searchKeyword = extractResult.searchKeyword;
    if (extractResult.conversionResult?.wasConverted) {
      console.log('Document was converted to standard format before Manual Test Case processing')
    }
    let userStoryCount = 0;

    if (matches && Array.isArray(matches)) {
      const CONCURRENCY_LIMIT = 5;
      console.log(`Processing ${matches.length} Manual Test Cases with concurrency limit: ${CONCURRENCY_LIMIT}`);
      const activePromises = new Set();
      let completedCount = 0;
      const startTime = Date.now();
      let allUserStories = [];

      for (let i = 0; i < matches.length; i++) {
        if (activePromises.size >= CONCURRENCY_LIMIT) {
          await Promise.race(activePromises);
        }

        const task = (async (index) => {
          const match = matches[index];
          try {
            const filterResult = filteringContent(newName, match, text, prompt.testCasePrompt);
            if (filterResult.userStoryCount) allUserStories.push(...(Array.isArray(filterResult.userStoryCount) ? filterResult.userStoryCount : [filterResult.userStoryCount]));
            const artifactDoc = filterResult.artifactDoc;
            const promptMsg = filterResult.promptMsg;

            const responseContent = await gpt35Turbo(client, promptMsg)
            const testCaseFolderPath = destinationFolder + `/${artifactDoc}.doc`
            fs.writeFileSync(testCaseFolderPath, responseContent, { encoding: 'utf8', flag: 'w', mode: 0o666 });
            console.log(`Manual TC ${index + 1}/${matches.length} generated`);
          } catch (err) {
            console.error(`Error processing Manual TC ${index}:`, err);
          } finally {
            completedCount++;
            if (completedCount % 5 === 0 || completedCount === matches.length) {
              const elapsed = ((Date.now() - startTime) / 1000).toFixed(1);
              console.log(`Manual TC Progress: ${completedCount}/${matches.length} (${elapsed}s)`);
            }
          }
        })(i);

        const promise = task.then(() => activePromises.delete(promise));
        activePromises.add(promise);
      }

      await Promise.all(activePromises);
      userStoryCount = allUserStories;
      console.log(`Manual TC completed in ${((Date.now() - startTime) / 1000).toFixed(1)}s`);

      const fieldName = 'manualTestCaseFile'
      const frameworkName = 'manualTestCase'
      await incrementCountInDb(userStoryCount, newName, emailToCheck, fieldName, frameworkName)
      const zipFileName = 'project.zip'
      zipAndSendFolder(res, destinationFolder, zipFileName)
    } else if (searchKeyword && Array.isArray(searchKeyword)) {
      for (const userContent of searchKeyword) {
        console.log(`User Story ${userContent} not found.`)
      }
      res.status(400).json({ error: 'No matching content found in document.' })
    }
  } catch (error) {
    console.error(error)
    res.status(500).json({ error: 'Internal server error.' })
  }
})


app.post('/apiTestCase', upload.single('document'), async (req, res) => {
  try {
    const emailToCheck = req.body.email
    console.log('process api called...');
    const folderResult = generateScriptFolder(emailToCheck, req.body.fileName, config.apiTestCasePath);
    const destinationFolder = folderResult.destinationFolder;
    const newName = folderResult.newName;

    createFolder(destinationFolder)

    if (!req.file) {
      return res.status(400).json({ error: 'No document file provided.' })
    }

    const document = req.file.buffer

    const extractResult = await extractWithFormatConversion(document, req.body.fileName);
    const matches = extractResult.matches;
    const text = extractResult.text;
    const searchKeyword = extractResult.searchKeyword;
    if (extractResult.conversionResult?.wasConverted) {
      console.log('Document was converted to standard format before API Test Case processing')
    }
    let userStoryCount = 0;

    if (matches && Array.isArray(matches)) {
      const CONCURRENCY_LIMIT = 5;
      console.log(`Processing ${matches.length} API Test Cases with concurrency limit: ${CONCURRENCY_LIMIT}`);
      const activePromises = new Set();
      let completedCount = 0;
      const startTime = Date.now();
      let allUserStories = [];

      for (let i = 0; i < matches.length; i++) {
        if (activePromises.size >= CONCURRENCY_LIMIT) {
          await Promise.race(activePromises);
        }

        const task = (async (index) => {
          const match = matches[index];
          try {
            const filterResult = filteringContent(newName, match, text, prompt.apiTestCase);
            if (filterResult.userStoryCount) allUserStories.push(...(Array.isArray(filterResult.userStoryCount) ? filterResult.userStoryCount : [filterResult.userStoryCount]));
            const artifactDoc = filterResult.artifactDoc;
            const promptMsg = filterResult.promptMsg;

            const responseContent = await gpt35Turbo(client, promptMsg)
            const removeRegex = /```.*/g
            const modResponseContent = responseContent.replace(removeRegex, '')
            const testCaseFolderPath = destinationFolder + `/${artifactDoc}.json`
            fs.writeFileSync(testCaseFolderPath, modResponseContent, { encoding: 'utf8', flag: 'w', mode: 0o666 });
            console.log(`API TC ${index + 1}/${matches.length} generated`);
          } catch (err) {
            console.error(`Error processing API TC ${index}:`, err);
          } finally {
            completedCount++;
            if (completedCount % 5 === 0 || completedCount === matches.length) {
              const elapsed = ((Date.now() - startTime) / 1000).toFixed(1);
              console.log(`API TC Progress: ${completedCount}/${matches.length} (${elapsed}s)`);
            }
          }
        })(i);

        const promise = task.then(() => activePromises.delete(promise));
        activePromises.add(promise);
      }

      await Promise.all(activePromises);
      userStoryCount = allUserStories;
      console.log(`API TC completed in ${((Date.now() - startTime) / 1000).toFixed(1)}s`);

      const fieldName = 'apiTestCaseFile'
      const frameworkName = 'apiTestCase'
      await incrementCountInDb(userStoryCount, newName, emailToCheck, fieldName, frameworkName)
      const zipFileName = 'project.zip'
      zipAndSendFolder(res, destinationFolder, zipFileName)
    } else if (searchKeyword && Array.isArray(searchKeyword)) {
      for (const userContent of searchKeyword) {
        console.log(`User Story ${userContent} not found.`)
      }
      res.status(400).json({ error: 'No matching content found in document.' })
    }
  } catch (error) {
    console.error(error)
    res.status(500).json({ error: 'Internal server error.' })
  }
})



app.post('/paf', upload.single('document'), async (req, res) => {
  try {
    const emailToCheck = req.body.email
    console.log('process api called...');
    const folderResult = generateScriptFolder(emailToCheck, req.body.fileName, config.pafFolderPath);
    const destinationFolder = folderResult.destinationFolder;
    const newName = folderResult.newName;

    const document = req.file.buffer

    const extractResult = await extractWithFormatConversion(document, req.body.fileName);
    const matches = extractResult.matches;
    const text = extractResult.text;
    const searchKeyword = extractResult.searchKeyword;
    if (extractResult.conversionResult?.wasConverted) {
      console.log('Document was converted to standard format before PAF processing')
    }

    if (matches && Array.isArray(matches)) {
      for (const match of matches) {
        const filterResult = filteringContent(newName, match, text, prompt.pafPrompt);
        const promptMsg = filterResult.promptMsg;

        const response = await performOpenAICall(promptMsg);
        console.log(1, response);
        const tagRegex = /(?<= `)([\\s\S]*?)(?=`\[)/gm
        const tag = response.match(tagRegex)
        let tags
        if (tag) {
          tags = tag.map(match => match.trim()).join('\n');

        } else {
          console.log("No tags found.");
        }
        console.log(2, tags);
      }
    } else if (searchKeyword && Array.isArray(searchKeyword)) {
      for (const userContent of searchKeyword) {
        console.log(`User Story ${userContent} not found.`)
      }
    }

    res.status(200).json({ message: 'PAF processing complete' })
  } catch (error) {
    console.error(error)
    res.status(500).json({ error: 'Internal server error.' })
  }
});



app.post('/playwright', upload.single('document'), async (req, res) => {
  try {
    const emailToCheck = req.body.email
    console.log('process api called...');
    const folderResult = generateScriptFolder(emailToCheck, req.body.fileName, config.playwrightPath);
    const destinationFolder = folderResult.destinationFolder;
    const newName = folderResult.newName;

    createFolder(destinationFolder);
    const srcRegression = `${destinationFolder}/src-regression`;
    createFolder(srcRegression);
    const testsFolder = `${srcRegression}/tests`;
    const pageFolder = `${srcRegression}/page-object`;
    const fixturesFolder = `${srcRegression}/fixtures`;
    const configFolder = `${srcRegression}/config`;
    const utilsFolder = `${srcRegression}/utils`;
    const apiUtilsFolder = `${utilsFolder}/api`;

    createFolder(testsFolder);
    createFolder(pageFolder);
    createFolder(fixturesFolder);
    createFolder(configFolder);
    createFolder(utilsFolder);
    createFolder(apiUtilsFolder);


    const TIMEOUTS_CONTENT = `export const TIMEOUTS = {
  short: 2000,
  medium: 5000,
  long: 15000,
  pageLoad: 30000,
  default: 10000
};`;
    fs.writeFileSync(`${configFolder}/timeouts.ts`, TIMEOUTS_CONTENT);

    const TEST_FIXTURES_CONTENT = `import { test as base } from "@playwright/test";
import { loginViaApi } from '../utils/api/apiUtils';

export type TestFixtures = {
    getUserPassword: (username: string) => string;
    apiBaseUrl: string;
};

export const test = base.extend<{}, TestFixtures & { apiToken: string }>({
    getUserPassword: [async ({}, use: any) => {
        await use((_username: string) => "defaultPassword");
    }, { scope: "worker" }],

    apiBaseUrl: [async ({}, use: any, testInfo: any) => {
        const baseUrl = testInfo.project.use.baseURL || process.env.APP_BASE_URL || 'https://example.com';
        await use(baseUrl);
    }, { scope: "worker" }],

    apiToken: [async ({ apiBaseUrl }, use: any) => {
        let token = 'demo-token';
        await use(token);
    }, { scope: "worker" }],
});
export { expect } from "@playwright/test";`;
    fs.writeFileSync(`${fixturesFolder}/test-fixtures.ts`, TEST_FIXTURES_CONTENT);

    const API_UTILS_CONTENT = `export async function loginViaApi(apiBaseUrl: string, email: string, password: string): Promise<string> {
    return 'mock-token';
}`;
    fs.writeFileSync(`${apiUtilsFolder}/apiUtils.ts`, API_UTILS_CONTENT);

    const PLAYWRIGHT_CONFIG_CONTENT = `import { defineConfig, devices } from '@playwright/test';
export default defineConfig({
  testDir: './tests',
  timeout: 300_000,
  fullyParallel: true,
  reporter: [['html', { outputFolder: 'playwright-report' }]],
  use: {
    baseURL: process.env.APP_BASE_URL || 'https://example.com',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
});`;
    fs.writeFileSync(`${srcRegression}/playwright.config.ts`, PLAYWRIGHT_CONFIG_CONTENT);


    const document = req.file.buffer

    const extractResult = await extractWithFormatConversion(document, req.body.fileName);
    const matches = extractResult.matches;
    const text = extractResult.text;
    const searchKeyword = extractResult.searchKeyword;
    if (extractResult.conversionResult?.wasConverted) {
      console.log('Document was converted to standard format before Playwright processing')
    }

    if (matches && Array.isArray(matches)) {
      const CONCURRENCY_LIMIT = 5;
      console.log(`Processing ${matches.length} Playwright test cases with concurrency limit: ${CONCURRENCY_LIMIT}`);
      const activePromises = new Set();
      let completedCount = 0;
      const startTime = Date.now();

      const allTestData = [];
      const testBlocks = [];
      const importSet = new Set();
      const results = new Array(matches.length);

      for (let i = 0; i < matches.length; i++) {
        if (activePromises.size >= CONCURRENCY_LIMIT) {
          await Promise.race(activePromises);
        }

        const task = (async (index) => {
          const match = matches[index];
          try {
            const filterResult = filteringContent(newName, match, text, prompt.playwrightTestDataPrompt);
            const artifactDoc = filterResult.artifactDoc;
            const promptMsg = filterResult.promptMsg;

            const testDataResponseContent = await gpt4(newClient, promptMsg)
            const regexToRemoveTestDataContent = /```.*/g;
            const cleanedTestDataContent = removeExtraContent(testDataResponseContent, regexToRemoveTestDataContent);

            const pagePrompt = `${prompt.playwrightPagePrompt}\nTest Case:\n${match}\n`
            const pageResponseContent = await gpt4(newClient, pagePrompt)
            const regexToRemovePageContent = /```.*|(?<!:)\/\/.*|###.*|-.*|^\d+\.\s.*$|This.*/gm;
            const cleanedPageContent = removeExtraContent(pageResponseContent, regexToRemovePageContent);

            const pageFiles = [];
            const fullClassRegex = /((?:import[\s\S]*?)\n)?(export\s+(?:default\s+)?class\s+(\w+)[\s\S]*?)(?=(?:\nimport|\nexport|$))/g;
            let classMatch;
            while ((classMatch = fullClassRegex.exec(cleanedPageContent)) !== null) {
              const importBlock = classMatch[1] ? classMatch[1].trim() : "import { Locator, Page } from '@playwright/test';";
              const classBlock = classMatch[2].trim();
              const className = classMatch[3];
              pageFiles.push({ importBlock, classBlock, className });
            }

            const stepPrompt = `Test Data:-\n${cleanedTestDataContent}\nPage File:-\n${cleanedPageContent}\nTest Case:\n${match}\n${prompt.playwrightStepPrompt}`
            const stepResponseContent = await gpt4(newClient, stepPrompt)
            const regexToRemoveStepContent = /```.*|Here|Please|Ensure|This code.*|note.*|Sure.*|This.*|is the.*|(?<!:)\/\/.*/g;
            const cleanedStepContent = removeExtraContent(stepResponseContent, regexToRemoveStepContent);

            results[index] = { cleanedTestDataContent, pageFiles, cleanedStepContent, artifactDoc };
            console.log(`Playwright ${index + 1}/${matches.length} generated`);
          } catch (err) {
            console.error(`Error processing Playwright case ${index}:`, err);
            results[index] = null;
          } finally {
            completedCount++;
            if (completedCount % 5 === 0 || completedCount === matches.length) {
              const elapsed = ((Date.now() - startTime) / 1000).toFixed(1);
              console.log(`Playwright Progress: ${completedCount}/${matches.length} (${elapsed}s)`);
            }
          }
        })(i);

        const promise = task.then(() => activePromises.delete(promise));
        activePromises.add(promise);
      }

      await Promise.all(activePromises);
      console.log(`Playwright completed in ${((Date.now() - startTime) / 1000).toFixed(1)}s`);

      for (const result of results) {
        if (!result) continue;
        allTestData.push(result.cleanedTestDataContent);
        for (const pf of result.pageFiles) {
          const fileContent = `${pf.importBlock}\n\n${pf.classBlock}`;
          const fileName = `${pf.className}.ts`;
          const playwrightPageFilePath = `${pageFolder}/${fileName}`;
          fs.writeFileSync(playwrightPageFilePath, fileContent);
          console.log(`Saved ${fileName}`);
        }
        const importRegex = /^import\s+.*$/gm;
        const imports = result.cleanedStepContent.match(importRegex) || [];
        imports.forEach(imp => importSet.add(imp.trim()));
        const contentWithoutImports = result.cleanedStepContent.replace(importRegex, '').trim();
        if (contentWithoutImports) {
          testBlocks.push(contentWithoutImports);
        }
      }

      const playwrightTestDataFilePath = `${srcRegression}/testData.json`;
      try {
        let mergedTestData = {};
        for (const testDataStr of allTestData) {
          try {
            const parsed = JSON.parse(testDataStr.trim());
            mergedTestData = { ...mergedTestData, ...parsed };
          } catch (parseErr) {
            console.error('Error parsing test data JSON, appending as-is:', parseErr);
          }
        }
        fs.writeFileSync(playwrightTestDataFilePath, JSON.stringify(mergedTestData, null, 2));
      } catch (err) {
        console.error('Error writing TestData file:', err);
      }

      const playwrightStepFilePath = `${testsFolder}/Test.spec.ts`;
      try {
        const uniqueImports = Array.from(importSet).join('\n');
        const allTests = testBlocks.join('\n\n');
        const finalSpecContent = `${uniqueImports}\n\n${allTests}`;
        fs.writeFileSync(playwrightStepFilePath, finalSpecContent);
        console.log('Step file generated successfully with all test cases!');
      } catch (err) {
        console.error('Error writing Step file:', err);
      }

      const zipFileName = 'project.zip'
      zipAndSendFolder(res, destinationFolder, zipFileName)
    } else if (searchKeyword && Array.isArray(searchKeyword)) {
      for (const userContent of searchKeyword) {
        console.log(`User Story ${userContent} not found.`)
      }
      res.status(400).json({ error: 'No matching content found in document.' })
    }
  } catch (error) {
    console.error(error)
    res.status(500).json({ error: 'Internal server error.' })
  }
});



app.post('/seleniumToPlaywright', upload.single('document'), async (req, res) => {
  try {
    const emailToCheck = req.body.email
    console.log('process api called...');
    const folderResult = generateScriptFolder(emailToCheck, req.body.fileName, config.playwrightPath);
    const destinationFolder = folderResult.destinationFolder;
    const newName = folderResult.newName;

    createFolder(destinationFolder)
    const pageFolder = `${destinationFolder}/pages`
    createFolder(pageFolder)
    const document = req.file.buffer

    const extractResult = await extractWithFormatConversion(document, req.body.fileName);
    const matches = extractResult.matches;
    const text = extractResult.text;
    const searchKeyword = extractResult.searchKeyword;
    if (extractResult.conversionResult?.wasConverted) {
      console.log('Document was converted to standard format before Selenium to Playwright migration')
    }

    if (matches && Array.isArray(matches)) {
      const allTestData = [];
      const importSet = new Set();
      const testBlocks = [];

      for (const match of matches) {
        const filterResult = filteringContent(newName, match, text, prompt.playwrightTestDataPrompt);
        const userStoryCount = filterResult.userStoryCount;
        const artifactDoc = filterResult.artifactDoc;
        const promptMsg = filterResult.promptMsg;

        const testDataResponseContent = await gpt4(newClient, promptMsg)

        const regexToRemoveTestDataContent = /```.*/g;
        const cleanedTestDataContent = removeExtraContent(testDataResponseContent, regexToRemoveTestDataContent);

        allTestData.push(cleanedTestDataContent);

        const pagePrompt = `${prompt.playwrightPagePrompt}\nTest Case:\n${match}\n`
        const pageResponseContent = await gpt4(newClient, pagePrompt)

        const regexToRemovePageContent = /```.*|(?<!:)\/\/.*|###.*|-.*|^\d+\.\s.*$|This.*/gm;
        const cleanedPageContent = removeExtraContent(pageResponseContent, regexToRemovePageContent);

        const fullClassRegex = /((?:import[\s\S]*?)\n)(export default class (\w+)[\s\S]*?)(?=(?:\nimport|\n*$))/g;

        let classMatch;
        while ((classMatch = fullClassRegex.exec(cleanedPageContent)) !== null) {
          const importBlock = classMatch[1].trim();
          const classBlock = classMatch[2].trim();
          const className = classMatch[3];

          const fileContent = `${importBlock}\n\n${classBlock}`;

          const fileName = `${className}.ts`;
          const playwrightPageFilePath = `${destinationFolder}/pages/${fileName}`;

          fs.writeFileSync(playwrightPageFilePath, fileContent);
          console.log(`Saved ${fileName}`);
        }

        const stepPrompt = `Test Data:-\n${cleanedTestDataContent}\nPage File:-\n${cleanedPageContent}\nTest Case:\n${match}\n${prompt.playwrightStepPrompt}`

        const stepResponseContent = await gpt4(newClient, stepPrompt)

        const regexToRemoveStepContent = /```.*|Here|Please|Ensure|This code.*|note.*|Sure.*|This.*|is the.*|(?<!:)\/\/.*/g;
        const cleanedStepContent = removeExtraContent(stepResponseContent, regexToRemoveStepContent);

        const importRegex = /^import\s+.*$/gm;
        const imports = cleanedStepContent.match(importRegex) || [];
        imports.forEach(imp => importSet.add(imp.trim()));

        const contentWithoutImports = cleanedStepContent.replace(importRegex, '').trim();
        if (contentWithoutImports) {
          testBlocks.push(contentWithoutImports);
        }

        console.log(`Processed test case: ${artifactDoc}`);
      }

      const playwrightTestDataFilePath = `${destinationFolder}/testData.json`;
      try {
        let mergedTestData = {};
        for (const testDataStr of allTestData) {
          try {
            const parsed = JSON.parse(testDataStr.trim());
            mergedTestData = { ...mergedTestData, ...parsed };
          } catch (parseErr) {
            console.error('Error parsing test data JSON, appending as-is:', parseErr);
          }
        }
        fs.writeFileSync(playwrightTestDataFilePath, JSON.stringify(mergedTestData, null, 2));
        console.log('TestData file generated successfully with all test cases!');
      } catch (err) {
        console.error('Error writing TestData file:', err);
      }

      const playwrightStepFilePath = `${destinationFolder}/Test.spec.ts`;
      try {
        const uniqueImports = Array.from(importSet).join('\n');
        const allTests = testBlocks.join('\n\n');
        const finalSpecContent = `${uniqueImports}\n\n${allTests}`;
        fs.writeFileSync(playwrightStepFilePath, finalSpecContent);
        console.log('Step file generated successfully with all test cases!');
      } catch (err) {
        console.error('Error writing Step file:', err);
      }

      const zipFileName = 'project.zip'
      zipAndSendFolder(res, destinationFolder, zipFileName)
    } else if (searchKeyword && Array.isArray(searchKeyword)) {
      for (const userContent of searchKeyword) {
        console.log(`User Story ${userContent} not found.`)
      }
      res.status(400).json({ error: 'No matching content found in document.' })
    }
  } catch (error) {
    console.error(error)
    res.status(500).json({ error: 'Internal server error.' })
  }
});

process.on('uncaughtException', (err) => {
  console.error('Uncaught Exception:', err);
});

process.on('unhandledRejection', (reason, promise) => {
  console.error('Unhandled Rejection at:', promise, 'reason:', reason);
});

app.listen(5005, () =>
  console.log('AI server started on http://localhost:5005')
)
