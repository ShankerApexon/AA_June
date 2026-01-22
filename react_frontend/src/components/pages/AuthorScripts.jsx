import { FileCode } from 'lucide-react'
import React, { useState, useMemo } from 'react'

const getParivatakClientUrl = () => {
  const hostname = window.location.hostname;

  if (hostname.includes('azurewebsites.net')) {
    return "/parivartak/home";
  }

  if (hostname === 'localhost' || hostname === '127.0.0.1') {
    return "http://localhost:3005/home";
  }

  return `http://${hostname}:3005/home`;
};

function AuthorScripts() {
  const [showTool, setShowTool] = useState(false)
  const parivatakUrl = useMemo(() => getParivatakClientUrl(), [])

  const handleOpenScriptAuthor = () => {
    setShowTool(true)
  }

  const handleCloseTool = () => {
    setShowTool(false)
  }

  if (showTool) {
    return (
      <div className="max-w-full mx-auto h-screen flex flex-col">
        <div className="bg-white border-b border-gray-200 px-6 py-4 flex items-center justify-between">
          <h2 className="text-2xl font-bold text-gray-800">Author Scripts</h2>
          <button
            onClick={handleCloseTool}
            className="bg-gray-500 hover:bg-gray-600 text-white px-4 py-2 rounded-lg font-medium transition-colors flex items-center gap-2"
          >
            <span>←</span>
            Back to Overview
          </button>
        </div>
        <div className="flex-1 bg-gray-100">
          <iframe
            src={parivatakUrl}
            className="w-full h-full border-0"
            title="Script Authoring Tool"
            allow="fullscreen"
          />
        </div>
      </div>
    )
  }

  return (
    <div className="max-w-6xl mx-auto">
      <h2 className="text-3xl font-bold text-gray-800 mb-2">Author Scripts</h2>
      <p className="text-gray-600 mb-6">Create and manage test automation scripts:</p>

      <div className="bg-white rounded-lg shadow-md mb-6">
        <div className="p-8">
          <div className="text-center mb-8">
            <div className="mb-6">
              <FileCode className="w-20 h-20 mx-auto text-primary" />
            </div>
            <h3 className="text-2xl font-bold text-gray-800 mb-4">Script Authoring Tool</h3>
            <p className="text-gray-600 mb-8 max-w-2xl mx-auto">
              Launch the script authoring tool to create, edit, and manage your test automation scripts.
              This powerful tool provides an intuitive interface for writing and maintaining your test scripts
              with support for multiple automation frameworks.
            </p>
            <button
              onClick={handleOpenScriptAuthor}
              className="bg-gradient-to-r from-primary to-primary-dark text-white px-8 py-4 rounded-lg font-medium hover:opacity-90 transition-all inline-flex items-center gap-2"
            >
              <FileCode className="h-5 w-5" />
              Open Script Author
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-6 mt-12">
            <div className="bg-blue-50 border border-blue-200 rounded-lg p-6 text-center">
              <div className="text-3xl font-bold text-blue-700 mb-2">100+</div>
              <div className="text-sm text-blue-600 font-medium">Pre-built Templates</div>
            </div>
            <div className="bg-green-50 border border-green-200 rounded-lg p-6 text-center">
              <div className="text-3xl font-bold text-green-700 mb-2">5+</div>
              <div className="text-sm text-green-600 font-medium">Supported Frameworks</div>
            </div>
            <div className="bg-purple-50 border border-purple-200 rounded-lg p-6 text-center">
              <div className="text-3xl font-bold text-purple-700 mb-2">10x</div>
              <div className="text-sm text-purple-600 font-medium">Faster Script Creation</div>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

export default AuthorScripts
