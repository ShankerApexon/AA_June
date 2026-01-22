import appConfig from './app_config.json'

const isProduction = import.meta.env.PROD || import.meta.env.MODE === 'production'

const BACKEND_PORT = appConfig.BACKEND_PORT
const FRONTEND_PORT = appConfig.FRONTEND_PORT
const BACKEND_HOST = appConfig.BACKEND_HOST
const FRONTEND_HOST = appConfig.FRONTEND_HOST

export const API_BASE_URL = isProduction ? '' : appConfig.BACKEND_URL

export const FRONTEND_URL = isProduction ? '' : appConfig.FRONTEND_URL

export const config = {
  API_BASE_URL,
  FRONTEND_URL,
}

export default config

