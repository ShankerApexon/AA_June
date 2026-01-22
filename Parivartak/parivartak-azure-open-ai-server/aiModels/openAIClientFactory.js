const { OpenAIClient, AzureKeyCredential } = require('@azure/openai')
const fs = require('fs');
const path = require('path');

const configPath = path.resolve(__dirname, '../../../config/app.setting.json');
let appConfig;
try {
  appConfig = JSON.parse(fs.readFileSync(configPath, 'utf8'));
} catch (error) {
  console.error('Error reading config file:', error);
  // Fallback or exit if critical
  process.exit(1);
}

function getOpenAIClientNew() {
  const key = appConfig.Openai.API_Key;
  const endPoint = appConfig.Openai.API_Base;
  const client = new OpenAIClient(endPoint, new AzureKeyCredential(key))
  return client
}

function getOpenAIClientNewSub() {
  const key = appConfig.Openai.API_Key;
  const endPoint = appConfig.Openai.API_Base;
  const client = new OpenAIClient(endPoint, new AzureKeyCredential(key))
  return client
}

module.exports = {
  getOpenAIClientNew,
  getOpenAIClientNewSub
}
