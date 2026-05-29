import { AlertCircle, CheckCircle, Loader, Minus, Plus, Save } from 'lucide-react'
import React, { useEffect, useState } from 'react'
import { apiService } from '../../services/api'
import Toast from '../Toast'
import logger from '../../utils/logger'

function GeneralSettings() {
  const [loading, setLoading] = useState(false)
  const [message, setMessage] = useState({ type: '', text: '' })
  const [toast, setToast] = useState({ message: '', type: '', show: false })

  const [settings, setSettings] = useState({
    default_priority: 'High',
    auto_save: true,
    email_notifications: true,
    jira_integration: false,
    slack_integration: false,
    api_timeout: 30,
  })

  useEffect(() => {
    logger.info('GeneralSettings page loaded', null, { component: 'GeneralSettings.jsx', action: 'mount' })
    loadSettings()
  }, [])

  const loadSettings = async () => {
    try {
      const response = await apiService.getGeneralSettings()
      if (response.settings) {
        setSettings(prev => ({ ...prev, ...response.settings }))
      }
    } catch (err) {
      logger.error('Failed to load settings:', { error: String(err) }, { component: 'GeneralSettings.jsx' })
    }
  }

  const handleSave = async () => {
    logger.info('Saving general settings', null, { component: 'GeneralSettings.jsx', action: 'handleSave' })
    setLoading(true)
    setMessage({ type: '', text: '' })

    try {
      await apiService.updateGeneralSettings(settings)
      const successMessage = 'Settings saved successfully!'
      logger.info('[UI] SUCCESS', { message: String(successMessage) }, { component: 'GeneralSettings.jsx' })
      setMessage({ type: 'success', text: successMessage })
      logger.info('[UI] SUCCESS', { message: String(successMessage) }, { component: 'GeneralSettings.jsx' })
      setToast({ message: successMessage, type: 'success', show: true })
    } catch (err) {
      const errorMessage = err.response?.data?.detail || 'Failed to save settings'
      setMessage({
        type: 'error',
        text: errorMessage
      })
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'GeneralSettings.jsx' })
      setToast({ message: errorMessage, type: 'error', show: true })
    } finally {
      setLoading(false)
    }
  }


  const updateSetting = (key, value) => {
    setSettings(prev => ({ ...prev, [key]: value }))
  }

  return (
    <div className="max-w-6xl mx-auto">
      <h2 className="text-3xl font-bold text-gray-800 mb-2">General Settings</h2>
      <p className="text-gray-600 mb-6">Configure your AssureAlpha settings:</p>

      {/* Message */}
      {message.text && (
        <div className={`mb-6 border-l-4 p-4 ${message.type === 'success'
          ? 'bg-green-50 border-green-400'
          : 'bg-red-50 border-red-400'
          }`}>
          <div className="flex">
            {message.type === 'success' ? (
              <CheckCircle className="h-5 w-5 text-green-400 flex-shrink-0" />
            ) : (
              <AlertCircle className="h-5 w-5 text-red-400 flex-shrink-0" />
            )}
            <p className={`ml-3 text-sm ${message.type === 'success' ? 'text-green-700' : 'text-red-700'
              }`}>
              {message.text}
            </p>
          </div>
        </div>
      )}

      <div className="grid grid-cols-2 gap-6">
        {/* General Settings */}
        <div className="bg-white rounded-lg shadow-md p-6">
          <h3 className="text-xl font-bold text-gray-800 mb-6">General Settings</h3>

          <div className="space-y-6">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-2">
                Default Priority
              </label>
              <select
                value={settings.default_priority}
                onChange={(e) => updateSetting('default_priority', e.target.value)}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white"
              >
                <option value="Low">Low</option>
                <option value="Medium">Medium</option>
                <option value="High">High</option>
                <option value="Critical">Critical</option>
              </select>
            </div>

            <div className="space-y-3">
              <label className="flex items-center cursor-pointer">
                <input
                  type="checkbox"
                  checked={settings.auto_save}
                  onChange={(e) => updateSetting('auto_save', e.target.checked)}
                  className="w-4 h-4 text-blue-600 rounded focus:ring-blue-500"
                />
                <span className="ml-2 text-sm text-gray-700">Auto Save</span>
              </label>

              <label className="flex items-center cursor-pointer">
                <input
                  type="checkbox"
                  checked={settings.email_notifications}
                  onChange={(e) => updateSetting('email_notifications', e.target.checked)}
                  className="w-4 h-4 text-blue-600 rounded focus:ring-blue-500"
                />
                <span className="ml-2 text-sm text-gray-700">Email Notifications</span>
              </label>
            </div>
          </div>
        </div>

        {/* Integration Settings */}
        <div className="bg-white rounded-lg shadow-md p-6">
          <h3 className="text-xl font-bold text-gray-800 mb-6">Integration Settings</h3>

          <div className="space-y-6">
            <div className="space-y-3">
              <label className="flex items-center cursor-pointer">
                <input
                  type="checkbox"
                  checked={settings.slack_integration}
                  onChange={(e) => updateSetting('slack_integration', e.target.checked)}
                  className="w-4 h-4 text-gray-600 rounded focus:ring-gray-500"
                />
                <span className="ml-2 text-sm text-gray-700">Slack Integration</span>
              </label>
            </div>

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-2">
                API Timeout (seconds)
              </label>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => updateSetting('api_timeout', Math.max(1, settings.api_timeout - 1))}
                  className="px-3 py-2 border border-gray-300 rounded-lg hover:bg-gray-50 focus:ring-2 focus:ring-primary"
                >
                  <Minus className="h-4 w-4" />
                </button>
                <input
                  type="number"
                  value={settings.api_timeout}
                  onChange={(e) => updateSetting('api_timeout', parseInt(e.target.value) || 1)}
                  min="1"
                  className="flex-1 px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white text-center"
                />
                <button
                  type="button"
                  onClick={() => updateSetting('api_timeout', settings.api_timeout + 1)}
                  className="px-3 py-2 border border-gray-300 rounded-lg hover:bg-gray-50 focus:ring-2 focus:ring-primary"
                >
                  <Plus className="h-4 w-4" />
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Action Button */}
      <div className="mt-6">
        <button
          onClick={handleSave}
          disabled={loading}
          className="bg-blue-200 hover:bg-blue-300 text-blue-800 px-6 py-3 rounded-lg font-medium disabled:opacity-50 disabled:cursor-not-allowed transition-all flex items-center justify-center"
        >
          {loading ? (
            <>
              <Loader className="animate-spin h-5 w-5 mr-2" />
              Saving...
            </>
          ) : (
            <>
              <Save className="h-5 w-5 mr-2" />
              Save Settings
            </>
          )}
        </button>
      </div>

      {toast.show && (
        <Toast
          message={toast.message}
          type={toast.type}
          onClose={() => setToast({ message: '', type: '', show: false })}
        />
      )}
    </div>
  )
}

export default GeneralSettings
