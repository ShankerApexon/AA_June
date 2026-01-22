const fs = require('fs');
const path = require('path');

const configPath = path.resolve(__dirname, '../../../config/app.setting.json');
let appConfig;
try {
  appConfig = JSON.parse(fs.readFileSync(configPath, 'utf8'));
} catch (error) {
  console.error('Error reading config file:', error);
}

const deployment = appConfig ? appConfig.Openai.Engine : 'gpt-4-32k';

async function gpt35Turbo(client, prompt) {
  try {
    const azurePrompt = [{
      role: 'system',
      content: 'behave as code generator and provide consistent code in proper format'
    }, {
      role: 'user',
      content: prompt
    }]
    const temperature = 0
    const maxTokens = 4096
    const response = await client.getChatCompletions(deployment, azurePrompt, { temperature, maxTokens })
    const responseContent = response.choices[0].message.content
    return responseContent
  } catch (error) {
    console.error('Error generating completion:', error.message)
    throw error
  }
}

async function gpt4(client, prompt) {
  try {
    const azurePrompt = [{
      role: 'system',
      content: 'behave as code generator and provide consistent code in proper format'
    }, {
      role: 'user',
      content: prompt
    }]
    const temperature = 0
    const maxTokens = 4096
    const response = await client.getChatCompletions(deployment, azurePrompt, { temperature, maxTokens })
    const responseContent = response.choices[0].message.content
    return responseContent
  } catch (error) {
    console.error('Error generating completion:', error.message)
    throw error
  }
}

async function gpt4_32k(client, prompt) {
  try {
    const azurePrompt = [{
      role: 'system',
      content: 'behave as code generator and provide consistent code in proper format'
    }, {
      role: 'user',
      content: prompt
    }]
    const temperature = 0
    const maxTokens = 4096
    const response = await client.getChatCompletions(deployment, azurePrompt, { temperature, maxTokens })
    const responseContent = response.choices[0].message.content
    return responseContent
  } catch (error) {
    console.error('Error generating completion:', error.message)
    throw error
  }
}

module.exports = {
  gpt35Turbo,
  gpt4,
  gpt4_32k,
}
