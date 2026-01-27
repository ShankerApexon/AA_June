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

const MAX_RETRIES = 3;
const BASE_DELAY_MS = 2000;

async function sleep(ms) {
  return new Promise(resolve => setTimeout(resolve, ms));
}

async function callWithRetry(client, azurePrompt, temperature, maxTokens) {
  let lastError;
  for (let attempt = 1; attempt <= MAX_RETRIES; attempt++) {
    try {
      const response = await client.getChatCompletions(deployment, azurePrompt, { temperature, maxTokens });
      return response.choices[0].message.content;
    } catch (error) {
      lastError = error;
      const isRateLimit = error.code === 'RateLimitReached' || 
                          error.message?.includes('rate limit') || 
                          error.message?.includes('exceeded');
      if (isRateLimit && attempt < MAX_RETRIES) {
        const delay = BASE_DELAY_MS * Math.pow(2, attempt - 1);
        console.log(`Rate limit hit, retrying in ${delay}ms (attempt ${attempt}/${MAX_RETRIES})`);
        await sleep(delay);
      } else if (!isRateLimit) {
        throw error;
      }
    }
  }
  console.error('Max retries exceeded:', lastError?.message);
  throw lastError;
}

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
    return await callWithRetry(client, azurePrompt, temperature, maxTokens)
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
    return await callWithRetry(client, azurePrompt, temperature, maxTokens)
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
    return await callWithRetry(client, azurePrompt, temperature, maxTokens)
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
