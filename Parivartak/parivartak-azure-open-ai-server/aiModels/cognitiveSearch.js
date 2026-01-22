const { OpenAIClient } = require("@azure/openai");
const { AzureKeyCredential } = require("@azure/ai-text-analytics");


const fs = require('fs');
const path = require('path');

const configPath = path.resolve(__dirname, '../../../config/app.setting.json');
let appConfig;
try {
  appConfig = JSON.parse(fs.readFileSync(configPath, 'utf8'));
} catch (error) {
  console.error('Error reading config file:', error);
}

// Set the Azure and AI Search values from environment variables
const endpoint = appConfig ? appConfig.Openai.API_Base : 'https://genaimodels.openai.azure.com/';
const azureApiKey = appConfig ? appConfig.Openai.API_Key : 'a344c309850f477a9df8da8a542dd2cb';
const searchEndpoint = 'https://marriottpocsearchservice.search.windows.net';
const searchKey = 'zpC00leHvxs5er9ZwEbnBG7smISHcrvymi4qbOW6kmAzSeBVq4VW';
const searchIndex = 'pafindex';
const deploymentId = appConfig ? appConfig.Openai.Engine : 'gpt-4-32k';

async function performOpenAICall(messages) {
  try {
    console.log("== Chat Using Your Own Data Sample ==");
    const message_text = [
      { role: 'user', content: `${messages}` },
    ];

    const client = new OpenAIClient(endpoint, new AzureKeyCredential(azureApiKey));

    // Get chat responses from Azure OpenAI deployment using your own data via Azure AI Search
    const response = await client.getChatCompletions(deploymentId, message_text, {
      azureExtensionOptions: {
        extensions: [
          {
            type: "AzureCognitiveSearch",
            parameters: {
              temperature: '0',
              maxTokens: '20000',
              key: searchKey,
              endpoint: searchEndpoint,
              index_name: searchIndex,
            },
          },
        ],
      },
    });
    return response.choices[0].message.content;
  } catch (error) {
    console.error("Error:", error);
    throw error;
  }
}


module.exports = { performOpenAICall };