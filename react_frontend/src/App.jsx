import { useEffect, useState } from 'react'
import { BrowserRouter } from 'react-router-dom'
import Header from './components/Header'
import Login from './components/Login'
import MainContent from './components/MainContent'
import Sidebar from './components/Sidebar'
import ChatbotWidget from './components/ChatbotWidget'
import { apiService } from './services/api'

function App() {
  const [authenticated, setAuthenticated] = useState(false)
  const [loading, setLoading] = useState(true)
  const [userRole, setUserRole] = useState('user')
  const [activeSection, setActiveSection] = useState('Generate Test Cases')
  const [selectedOption, setSelectedOption] = useState({
    generate: 'Select',
    amplifier: 'Select',
    script: 'Select',
    export: 'Select',
    synthetic: 'Select',
    settings: 'Select'
  })
  const [sessionState, setSessionState] = useState({
    generated_results: null,
    has_unsaved_changes: false,
    generation_timestamp: null,
    generated_page: null,
    uploaded_context: '',
    jira_story_key: null,
  })

  useEffect(() => {
    checkAuth()
  }, [])

  useEffect(() => {
    const onUnauthorized = () => {
      setAuthenticated(false)
      localStorage.removeItem('username')
      localStorage.removeItem('userRole')
      localStorage.removeItem('assurealpha_token')
    }
    window.addEventListener('auth:unauthorized', onUnauthorized)
    return () => window.removeEventListener('auth:unauthorized', onUnauthorized)
  }, [])

  const checkAuth = async () => {
    const timeout = new Promise((_, reject) =>
      setTimeout(() => reject(new Error('Auth check timeout')), 30000)
    )
    try {
      const response = await Promise.race([
        apiService.checkAuth(),
        timeout,
      ])
      if (response && response.authenticated === true) {
        setAuthenticated(true)
        if (response.access_token) {
          localStorage.setItem('assurealpha_token', response.access_token)
        }
        if (response.username) {
          localStorage.setItem('username', response.username)
        }
        if (response.role) {
          setUserRole(response.role)
          localStorage.setItem('userRole', response.role)
        }
      } else {
        setAuthenticated(false)
        localStorage.removeItem('username')
        localStorage.removeItem('userRole')
        localStorage.removeItem('assurealpha_token')
      }
    } catch (error) {
      console.error('Auth check failed:', error)
      setAuthenticated(false)
      localStorage.removeItem('username')
      localStorage.removeItem('userRole')
      localStorage.removeItem('assurealpha_token')
    } finally {
      setLoading(false)
    }
  }

  const handleLogin = async (username, password) => {
    try {
      const response = await apiService.login(username, password)
      if (response.success) {
        setAuthenticated(true)
        if (response.access_token) {
          localStorage.setItem('assurealpha_token', response.access_token)
        }
        localStorage.setItem('username', response.username)
        if (response.role) {
          setUserRole(response.role)
          localStorage.setItem('userRole', response.role)
        }
        return { success: true }
      }
      return { success: false, message: response.message }
    } catch (error) {
      return { success: false, message: 'Login failed' }
    }
  }

  const handleLogout = async () => {
    try {
      await apiService.logout()
      setAuthenticated(false)
      setActiveSection('Generate Test Cases')
      setUserRole('user')
      localStorage.removeItem('username')
      localStorage.removeItem('userRole')
      localStorage.removeItem('assurealpha_token')
    } catch (error) {
      console.error('Logout failed:', error)
      localStorage.removeItem('assurealpha_token')
    }
  }

  const updateSessionState = (updates) => {
    setSessionState(prev => ({ ...prev, ...updates }))
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-screen bg-gray-100">
        <div className="text-center">
          <div className="animate-spin rounded-full h-16 w-16 border-b-2 border-primary mx-auto mb-4"></div>
          <p className="text-gray-600">Loading...</p>
        </div>
      </div>
    )
  }

  if (!authenticated) {
    return <Login onLogin={handleLogin} />
  }

  return (
    <BrowserRouter
      future={{
        v7_startTransition: true,
        v7_relativeSplatPath: true,
      }}
    >
      <div className="flex h-screen bg-gray-50">
        <div className="fixed left-0 top-0 h-full z-10">
          <Sidebar
            activeSection={activeSection}
            setActiveSection={setActiveSection}
            selectedOption={selectedOption}
            setSelectedOption={setSelectedOption}
            onLogout={handleLogout}
            userRole={userRole}
          />
        </div>
        <div className="flex flex-col flex-1 ml-80 overflow-y-auto">
          <Header />
          <MainContent
            activeSection={activeSection}
            selectedOption={selectedOption}
            sessionState={sessionState}
            updateSessionState={updateSessionState}
          />
        </div>
        {/* Chatbot Widget - floating chat assistant */}
        <ChatbotWidget />
      </div>
    </BrowserRouter>
  )
}

export default App

