import appConfig from './app_config.json'

const isProduction = import.meta.env.PROD || import.meta.env.MODE === 'production'

const BACKEND_PORT = import.meta.env.VITE_BACKEND_PORT || appConfig.BACKEND_PORT
const FRONTEND_PORT = import.meta.env.VITE_FRONTEND_PORT || appConfig.FRONTEND_PORT
const BACKEND_HOST = import.meta.env.VITE_BACKEND_HOST || appConfig.BACKEND_HOST
const FRONTEND_HOST = import.meta.env.VITE_FRONTEND_HOST || appConfig.FRONTEND_HOST

const BACKEND_URL = import.meta.env.VITE_BACKEND_URL || appConfig.BACKEND_URL
const FRONTEND_URL_BASE = import.meta.env.VITE_FRONTEND_URL || appConfig.FRONTEND_URL

export const API_BASE_URL = isProduction ? '' : BACKEND_URL

export const FRONTEND_URL = isProduction ? '' : FRONTEND_URL_BASE

export const config = {
  API_BASE_URL,
  FRONTEND_URL,
  BACKEND_PORT,
  FRONTEND_PORT,
  BACKEND_HOST,
  FRONTEND_HOST,
}

export default config

