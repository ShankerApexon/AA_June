import { useCallback, useEffect, useRef, useState } from 'react'
import { BrowserRouter } from 'react-router-dom'
import Header from './components/Header'
import Login from './components/Login'
import MainContent from './components/MainContent'
import Sidebar from './components/Sidebar'
import ChatbotWidget from './components/ChatbotWidget'
import { apiService } from './services/api'
import logger from './utils/logger'
import { ChevronRight, ChevronLeft } from 'lucide-react'

function App() {
  const [authenticated, setAuthenticated] = useState(false)
  const [loading, setLoading] = useState(true)
  const [userRole, setUserRole] = useState('user')
  const [activeSection, setActiveSection] = useState('Generate Test Cases')
  const [selectedOption, setSelectedOption] = useState({
    generate: 'Select',
    smartGenerate: 'Smart Import from Jira',
    amplifier: 'Select',
    script: 'Select',
    synthetic: 'Select',
    settings: 'Select'
  })
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [optionClicked, setOptionClicked] = useState(false)
  const collapseTimerRef = useRef(null)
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

  const checkAuth = async () => {
    try {
      const response = await apiService.checkAuth()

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
      logger.error('Auth check failed', { error: String(error) }, { component: 'App.jsx', action: 'checkAuth' })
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
        logger.syncWithBackend()
        return { success: true }
      }
      return { success: false, message: response.message }
    } catch (error) {
      logger.error('Login request failed', { error: String(error) }, { component: 'App.jsx', action: 'handleLogin' })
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
      logger.error('Logout failed', { error: String(error) }, { component: 'App.jsx', action: 'handleLogout' })
      localStorage.removeItem('assurealpha_token')
    }
  }

  const updateSessionState = (updates) => {
    setSessionState(prev => ({ ...prev, ...updates }))
  }

  // Called by Sidebar when user selects a dropdown option
  const handleOptionClicked = useCallback(() => {
    setOptionClicked(true)
  }, [])

  // When mouse leaves the sidebar area, collapse if an option was just clicked
  const handleSidebarMouseLeave = useCallback(() => {
    if (optionClicked) {
      collapseTimerRef.current = setTimeout(() => {
        setSidebarCollapsed(true)
        setOptionClicked(false)
      }, 150)
    }
  }, [optionClicked])

  // When mouse enters sidebar area, cancel any pending collapse
  const handleSidebarMouseEnter = useCallback(() => {
    if (collapseTimerRef.current) {
      clearTimeout(collapseTimerRef.current)
      collapseTimerRef.current = null
    }
  }, [])

  // Toggle sidebar manually via the arrow button
  const toggleSidebar = useCallback(() => {
    setSidebarCollapsed(prev => !prev)
    setOptionClicked(false)
  }, [])

  // Hover zone on extreme left reopens sidebar
  const handleHoverZoneEnter = useCallback(() => {
    setSidebarCollapsed(false)
    setOptionClicked(false)
  }, [])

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
        {/* Hover zone on extreme left to reopen collapsed sidebar */}
        {sidebarCollapsed && (
          <div
            className="fixed left-0 top-0 w-2 h-full z-30"
            onMouseEnter={handleHoverZoneEnter}
            style={{ cursor: 'pointer' }}
          />
        )}

        {/* Toggle arrow button - always visible at top-left corner */}
        <button
          onClick={toggleSidebar}
          className="fixed top-3 z-50 flex items-center justify-center w-7 h-7 bg-white border border-gray-300 rounded-full shadow-md hover:bg-purple-50 hover:border-purple-400 transition-all duration-300"
          style={{
            left: sidebarCollapsed ? '8px' : '308px',
            transition: 'left 0.3s cubic-bezier(0.4, 0, 0.2, 1)',
          }}
          title={sidebarCollapsed ? 'Open sidebar' : 'Close sidebar'}
        >
          {sidebarCollapsed
            ? <ChevronRight className="w-4 h-4 text-purple-600" />
            : <ChevronLeft className="w-4 h-4 text-purple-600" />
          }
        </button>

        {/* Sidebar container with slide transition */}
        <div
          className="fixed left-0 top-0 h-full z-20"
          style={{
            transform: sidebarCollapsed ? 'translateX(-100%)' : 'translateX(0)',
            transition: 'transform 0.3s cubic-bezier(0.4, 0, 0.2, 1)',
          }}
          onMouseLeave={handleSidebarMouseLeave}
          onMouseEnter={handleSidebarMouseEnter}
        >
          <Sidebar
            activeSection={activeSection}
            setActiveSection={setActiveSection}
            selectedOption={selectedOption}
            setSelectedOption={setSelectedOption}
            onLogout={handleLogout}
            userRole={userRole}
            onOptionClicked={handleOptionClicked}
          />
        </div>

        {/* Main content area - adjusts margin based on sidebar state */}
        <div
          className="flex flex-col flex-1 overflow-y-auto"
          style={{
            marginLeft: sidebarCollapsed ? '0' : '20rem',
            transition: 'margin-left 0.3s cubic-bezier(0.4, 0, 0.2, 1)',
          }}
        >
          <Header />
          <MainContent
            activeSection={activeSection}
            selectedOption={selectedOption}
            setSelectedOption={setSelectedOption}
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

