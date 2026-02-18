import { Edit3, FileCode, LayoutDashboard, LogOut, Settings, TestTube, Upload, Zap } from 'lucide-react'

function Sidebar({ activeSection, setActiveSection, selectedOption, setSelectedOption, onLogout, userRole = 'user' }) {
  const updateOption = (section, option) => {
    setSelectedOption(prev => ({ ...prev, [section]: option }))
    setActiveSection(section === 'generate' ? 'Generate Test Cases' :
      section === 'amplifier' ? 'Test Amplifier' :
        section === 'script' ? 'Script Authoring' :
          section === 'export' ? 'Export & Import' :
            section === 'synthetic' ? 'Synthetic Test Data' :
              'System Settings')
  }

  const isAdmin = userRole === 'admin'

  return (
    <div className="w-80 h-full bg-white shadow-lg border-r border-gray-200 flex flex-col overflow-hidden">
      <div className="pt-8 px-4 pb-4 space-y-6 overflow-y-auto flex-1">
        <div className="pt-9">
          <button
            onClick={() => setActiveSection('Dashboard')}
            className={`w-full flex items-center px-3 py-2.5 rounded-lg transition-colors border ${activeSection === 'Dashboard' || !activeSection
              ? 'bg-purple-50 text-purple-600 border-purple-300'
              : 'bg-white text-gray-700 border-transparent hover:bg-purple-50 hover:text-purple-600 hover:border-purple-300'
              }`}
          >
            <LayoutDashboard className="w-5 h-5 mr-2 shrink-0" />
            <span className="font-semibold">Dashboard</span>
          </button>
        </div>

        <hr className="border-gray-200" />

        <div>
          <div className="flex items-center mb-3">
            <Edit3 className="w-5 h-5 mr-2 text-primary" />
            <h3 className="font-semibold text-gray-800">Generate Test Cases</h3>
          </div>
          <select
            className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary text-sm text-gray-800 font-medium bg-white"
            value={selectedOption.generate}
            onChange={(e) => updateOption('generate', e.target.value)}
          >
            <option className="text-gray-800">Select</option>
            <option className="text-gray-800">Paste Requirements</option>
            <option className="text-gray-800">Upload Requirements</option>
            <option className="text-gray-800">Import from Jira</option>
          </select>
        </div>

        <hr className="border-gray-200" />

        {/* Test Amplifier */}
        <div>
          <div className="flex items-center mb-3">
            <Zap className="w-5 h-5 mr-2 text-primary" />
            <h3 className="font-semibold text-gray-800">Test Amplifier</h3>
          </div>
          <select
            className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary text-sm text-gray-800 font-medium bg-white"
            value={selectedOption.amplifier}
            onChange={(e) => updateOption('amplifier', e.target.value)}
          >
            <option className="text-gray-800">Select</option>
            <option className="text-gray-800">Sync Jira Data</option>
            <option className="text-gray-800">More Test Cases</option>
            <option className="text-gray-800">Coverage Analysis</option>
            <option className="text-gray-800">Duplication Analysis</option>
          </select>
        </div>

        <hr className="border-gray-200" />

        {/* Script Authoring */}
        <div>
          <div className="flex items-center mb-3">
            <FileCode className="w-5 h-5 mr-2 text-primary" />
            <h3 className="font-semibold text-gray-800">Script Authoring</h3>
          </div>
          <select
            className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary text-sm text-gray-800 font-medium bg-white"
            value={selectedOption.script}
            onChange={(e) => updateOption('script', e.target.value)}
          >
            <option className="text-gray-800">Select</option>
            <option className="text-gray-800">Author Scripts</option>
            <option className="text-gray-800">Test Script from existing artifacts</option>
            <option className="text-gray-800">Migration to Playwright</option>
          </select>
        </div>

        <hr className="border-gray-200" />

        {/* Export & Import */}
        <div>
          <div className="flex items-center mb-3">
            <Upload className="w-5 h-5 mr-2 text-primary" />
            <h3 className="font-semibold text-gray-800">Export & Import</h3>
          </div>
          <select
            className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary text-sm text-gray-800 font-medium bg-white"
            value={selectedOption.export}
            onChange={(e) => updateOption('export', e.target.value)}
          >
            <option className="text-gray-800">Select</option>
            <option className="text-gray-800">Export Test Cases</option>
            <option className="text-gray-800">Import Test Cases</option>
          </select>
        </div>

        <hr className="border-gray-200" />

        {/* Synthetic Test Data */}
        <div>
          <div className="flex items-center mb-3">
            <TestTube className="w-5 h-5 mr-2 text-primary" />
            <h3 className="font-semibold text-gray-800">Synthetic Test Data</h3>
          </div>
          <select
            className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary text-sm text-gray-800 font-medium bg-white"
            value={selectedOption.synthetic}
            onChange={(e) => updateOption('synthetic', e.target.value)}
          >
            <option className="text-gray-800">Select</option>
            <option className="text-gray-800">Test Data Generator</option>
          </select>
        </div>

        <hr className="border-gray-200" />
        <div>
          <div className="flex items-center mb-3">
            <Settings className="w-5 h-5 mr-2 text-primary" />
            <h3 className="font-semibold text-gray-800">System Settings</h3>
          </div>
          <select
            className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary text-sm text-gray-800 font-medium bg-white"
            value={selectedOption.settings}
            onChange={(e) => updateOption('settings', e.target.value)}
          >
            <option className="text-gray-800">Select</option>
            <option className="text-gray-800">Model Configuration</option>
            <option className="text-gray-800">General Settings</option>
            <option className="text-gray-800">Jira Configuration</option>
            {isAdmin && <option className="text-gray-800">Admin Management</option>}
            <option className="text-gray-800">Domain Management</option>
            <option className="text-gray-800">Knowledge base Management</option>
          </select>
        </div>

        <hr className="border-gray-200" />

        {/* Logout Button */}
        <button
          onClick={onLogout}
          className="w-full flex items-center justify-center px-4 py-3 bg-blue-200 hover:bg-blue-300 text-blue-800 rounded-lg font-medium transition-colors"
        >
          <LogOut className="w-5 h-5 mr-2" />
          Logout
        </button>
      </div>
    </div>
  )
}

export default Sidebar

