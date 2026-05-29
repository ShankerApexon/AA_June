import { Eye, EyeOff } from 'lucide-react'
import React, { useState } from 'react'
import Header from './Header'
import logger from '../utils/logger'

function Login({ onLogin }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [ssoLoading, setSsoLoading] = useState(false)
  const [showPassword, setShowPassword] = useState(false)
  const [validationErrors, setValidationErrors] = useState({})

  const validateForm = () => {
    const errors = {}

    if (!username.trim()) {
      errors.username = 'Username is required'
    }

    if (!password.trim()) {
      errors.password = 'Password is required'
    }

    setValidationErrors(errors)
    return Object.keys(errors).length === 0
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    setValidationErrors({})

    if (!validateForm()) {
      return
    }

    setLoading(true)

    logger.info('Login attempt', { username }, { component: 'Login.jsx', action: 'handleSubmit' })
    const result = await onLogin(username, password)

    if (!result.success) {
      logger.warn('Login failed', { username, reason: result.message }, { component: 'Login.jsx', action: 'handleSubmit' })
      logger.warn('[UI] ERROR', { message: String(result.message || 'Invalid credentials') }, { component: 'Login.jsx' })
      setError(result.message || 'Invalid credentials')
    } else {
      logger.info('Login successful', { username }, { component: 'Login.jsx', action: 'handleSubmit' })
    }

    setLoading(false)
  }

  const handleSSOLogin = async () => {
    setError('')
    setSsoLoading(true)

    try {
      // SSO login uses the same AuthSystem - requires username and password
      // In a production SSO implementation, this would redirect to the SSO provider
      // For now, it uses the same login endpoint with credentials from AuthSystem storage
      if (!username.trim() || !password.trim()) {
        logger.warn('[UI] ERROR', { message: String('Please enter your username and password for SSO authentication.') }, { component: 'Login.jsx' })
        setError('Please enter your username and password for SSO authentication.')
        setSsoLoading(false)
        return
      }

      const result = await onLogin(username, password)

      if (!result.success) {
        logger.warn('[UI] ERROR', { message: String(result.message || 'SSO authentication failed. Please check your credentials.') }, { component: 'Login.jsx' })
        setError(result.message || 'SSO authentication failed. Please check your credentials.')
      }
    } catch (error) {
      logger.error('SSO authentication error', { error: String(error) }, { component: 'Login.jsx', action: 'handleSSOLogin' })
      logger.warn('[UI] ERROR', { message: String('SSO authentication error. Please use Basic Auth login.') }, { component: 'Login.jsx' })
      setError('SSO authentication error. Please use Basic Auth login.')
    }

    setSsoLoading(false)
  }

  const togglePasswordVisibility = () => {
    setShowPassword(!showPassword)
  }

  const handleResetPassword = () => {
    // For now, just show an alert
    // In a real implementation, this would open a reset password modal or redirect
    alert('Reset password functionality would be implemented here. Please contact your administrator.')
  }

  return (
    <div className="min-h-screen bg-white">
      {/* Reuse the same header as home page */}
      <Header />
      <div className="flex items-center justify-center px-4 sm:px-6 lg:px-8 py-8">
        <div className="max-w-md w-full space-y-8 p-4 sm:p-8">
          {/* SSO Section */}
          <div className="text-center">
            <h2 className="text-xl sm:text-2xl font-semibold text-gray-900 mb-6 sm:mb-8">Sign in with</h2>
            <button
              onClick={handleSSOLogin}
              disabled={loading || ssoLoading}
              className="w-full bg-blue-200 hover:bg-blue-300 text-blue-800 font-medium py-3 px-4 rounded-lg transition-colors duration-200 disabled:opacity-50 disabled:cursor-not-allowed text-sm sm:text-base"
            >
              {ssoLoading ? 'Signing in...' : 'Sign in with SSO'}
            </button>
          </div>

          {/* Divider */}
          <div className="relative">
            <div className="absolute inset-0 flex items-center">
              <div className="w-full border-t border-gray-300" />
            </div>
            <div className="relative flex justify-center text-sm">
              <span className="px-2 bg-white text-gray-500">Or use Basic Auth</span>
            </div>
          </div>

          {/* Basic Auth Form */}
          <div className="bg-gray-50 rounded-lg p-4 sm:p-6 space-y-4 sm:space-y-6">
            <form onSubmit={handleSubmit} className="space-y-4">
              <div>
                <label htmlFor="username" className="block text-sm font-medium text-gray-700 mb-1">
                  Username
                </label>
                <div className="relative">
                  <input
                    id="username"
                    name="username"
                    type="text"
                    required
                    className={`w-full px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent ${validationErrors.username ? 'border-blue-500' : 'border-gray-300'
                      }`}
                    placeholder="Enter your username"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                  />
                </div>
                {validationErrors.username && (
                  <p className="mt-1 text-sm text-blue-600">{validationErrors.username}</p>
                )}
              </div>

              <div>
                <label htmlFor="password" className="block text-sm font-medium text-gray-700 mb-1">
                  Password
                </label>
                <div className="relative">
                  <input
                    id="password"
                    name="password"
                    type={showPassword ? 'text' : 'password'}
                    required
                    className={`w-full px-3 py-2 pr-10 border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent ${validationErrors.password ? 'border-blue-500' : 'border-gray-300'
                      }`}
                    placeholder="Enter your password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                  <button
                    type="button"
                    className="absolute inset-y-0 right-0 pr-3 flex items-center"
                    onClick={togglePasswordVisibility}
                  >
                    {showPassword ? (
                      <EyeOff className="h-4 w-4 text-gray-400 hover:text-gray-600" />
                    ) : (
                      <Eye className="h-4 w-4 text-gray-400 hover:text-gray-600" />
                    )}
                  </button>
                </div>
                {validationErrors.password && (
                  <p className="mt-1 text-sm text-blue-600">{validationErrors.password}</p>
                )}
              </div>

              {error && (
                <div className="rounded-md bg-blue-50 p-3">
                  <div className="text-sm text-blue-800">{error}</div>
                </div>
              )}

              <div className="flex flex-col sm:flex-row space-y-2 sm:space-y-0 sm:space-x-3">
                <button
                  type="submit"
                  disabled={loading || ssoLoading}
                  className="flex-1 bg-gray-800 hover:bg-gray-900 text-white font-medium py-2 px-4 rounded-lg transition-colors duration-200 disabled:opacity-50 disabled:cursor-not-allowed text-sm sm:text-base"
                >
                  {loading ? 'Signing in...' : 'Sign In'}
                </button>
                <button
                  type="button"
                  onClick={handleResetPassword}
                  className="flex-1 bg-gray-200 hover:bg-gray-300 text-gray-800 font-medium py-2 px-4 rounded-lg transition-colors duration-200 text-sm sm:text-base"
                >
                  Reset Password
                </button>
              </div>
            </form>
          </div>
        </div>
      </div>
    </div>
  )
}

export default Login

