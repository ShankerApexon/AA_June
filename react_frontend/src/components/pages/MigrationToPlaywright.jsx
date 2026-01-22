import { ArrowRight, CheckCircle, Code, Globe, RefreshCw, Shield, Zap } from 'lucide-react'
import React, { useState } from 'react'

function MigrationToPlaywright() {
  const [activeTab, setActiveTab] = useState('overview')
  const [showTool, setShowTool] = useState(false)

  const handleOpenMigrationTool = () => {
    setShowTool(true)
  }

  const handleCloseTool = () => {
    setShowTool(false)
  }

  const supportedFrameworks = [
    { name: 'Selenium WebDriver', level: 'Full Support', color: 'green' },
    { name: 'Protractor', level: 'Full Support', color: 'green' },
    { name: 'Puppeteer', level: 'Full Support', color: 'green' },
    { name: 'Cypress', level: 'Partial Support', color: 'yellow' },
    { name: 'TestCafe', level: 'Partial Support', color: 'yellow' },
    { name: 'WebDriverIO', level: 'Full Support', color: 'green' }
  ]

  const benefits = [
    {
      icon: Zap,
      title: 'Faster Execution',
      description: 'Playwright tests run faster than traditional Selenium tests',
      color: 'yellow'
    },
    {
      icon: Shield,
      title: 'More Reliable',
      description: 'Built-in auto-wait and retry mechanisms reduce flakiness',
      color: 'blue'
    },
    {
      icon: Globe,
      title: 'Cross-browser',
      description: 'Single API works across Chromium, Firefox, and WebKit',
      color: 'purple'
    },
    {
      icon: Code,
      title: 'Modern API',
      description: 'Clean, intuitive API with TypeScript support',
      color: 'green'
    }
  ]

  const migrationSteps = [
    {
      step: 1,
      title: 'Upload Your Scripts',
      description: 'Upload existing test scripts from Selenium, Cypress, or other frameworks'
    },
    {
      step: 2,
      title: 'Automatic Analysis',
      description: 'The tool analyzes your scripts and identifies conversion patterns'
    },
    {
      step: 3,
      title: 'Review Conversions',
      description: 'Review the converted Playwright code with side-by-side comparison'
    },
    {
      step: 4,
      title: 'Download & Test',
      description: 'Download converted scripts and run them with Playwright'
    }
  ]

  if (showTool) {
    return (
      <div className="max-w-full mx-auto h-screen flex flex-col">
        <div className="bg-white border-b border-gray-200 px-6 py-4 flex items-center justify-between">
          <h2 className="text-2xl font-bold text-gray-800">Migration to Playwright</h2>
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
            src="https://qaftopw.azurewebsites.net/"
            className="w-full h-full border-0"
            title="Playwright Migration Tool"
            allow="fullscreen"
          />
        </div>
      </div>
    )
  }

  return (
    <div className="max-w-6xl mx-auto">
      <h2 className="text-3xl font-bold text-gray-800 mb-2">Migration to Playwright</h2>
      <p className="text-gray-600 mb-6">Migrate your existing test scripts to Playwright:</p>

      {/* Tabs */}
      <div className="bg-white rounded-lg shadow-md mb-6">
        <div className="border-b border-gray-200">
          <div className="flex">
            <button
              onClick={() => setActiveTab('overview')}
              className={`px-6 py-3 font-medium transition-colors ${activeTab === 'overview'
                ? 'border-b-2 border-primary text-primary'
                : 'text-gray-600 hover:text-gray-800'
                }`}
            >
              Overview
            </button>
            <button
              onClick={() => setActiveTab('supported')}
              className={`px-6 py-3 font-medium transition-colors ${activeTab === 'supported'
                ? 'border-b-2 border-primary text-primary'
                : 'text-gray-600 hover:text-gray-800'
                }`}
            >
              Supported Frameworks
            </button>
            <button
              onClick={() => setActiveTab('benefits')}
              className={`px-6 py-3 font-medium transition-colors ${activeTab === 'benefits'
                ? 'border-b-2 border-primary text-primary'
                : 'text-gray-600 hover:text-gray-800'
                }`}
            >
              Benefits
            </button>
            <button
              onClick={() => setActiveTab('guide')}
              className={`px-6 py-3 font-medium transition-colors ${activeTab === 'guide'
                ? 'border-b-2 border-primary text-primary'
                : 'text-gray-600 hover:text-gray-800'
                }`}
            >
              Migration Guide
            </button>
          </div>
        </div>

        {/* Overview Tab */}
        {activeTab === 'overview' && (
          <div className="p-8">
            <div className="text-center mb-8">
              <div className="mb-6">
                <RefreshCw className="w-20 h-20 mx-auto text-primary" />
              </div>
              <h3 className="text-2xl font-bold text-gray-800 mb-4">Playwright Migration Tool</h3>
              <p className="text-gray-600 mb-8 max-w-2xl mx-auto">
                Convert your existing test automation scripts to Playwright format.
                This tool helps you modernize your test suite by automatically converting scripts
                from various frameworks to Playwright with intelligent pattern recognition and API mapping.
              </p>
              <button
                onClick={handleOpenMigrationTool}
                className="bg-gradient-to-r from-primary to-primary-dark text-white px-8 py-4 rounded-lg font-medium hover:opacity-90 transition-all inline-flex items-center gap-2"
              >
                <RefreshCw className="h-5 w-5" />
                Open Migration Tool
              </button>
            </div>

            {/* Stats */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-6 mt-12">
              <div className="bg-blue-50 border border-blue-200 rounded-lg p-6 text-center">
                <div className="text-3xl font-bold text-blue-700 mb-2">90%+</div>
                <div className="text-sm text-blue-600 font-medium">Conversion Accuracy</div>
              </div>
              <div className="bg-green-50 border border-green-200 rounded-lg p-6 text-center">
                <div className="text-3xl font-bold text-green-700 mb-2">10x</div>
                <div className="text-sm text-green-600 font-medium">Faster Than Manual</div>
              </div>
              <div className="bg-purple-50 border border-purple-200 rounded-lg p-6 text-center">
                <div className="text-3xl font-bold text-purple-700 mb-2">6+</div>
                <div className="text-sm text-purple-600 font-medium">Frameworks Supported</div>
              </div>
            </div>
          </div>
        )}

        {/* Supported Frameworks Tab */}
        {activeTab === 'supported' && (
          <div className="p-8">
            <h3 className="text-xl font-bold text-gray-800 mb-6">Supported Frameworks</h3>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {supportedFrameworks.map((framework, index) => (
                <div
                  key={index}
                  className="bg-gray-50 border border-gray-200 rounded-lg p-4 flex items-center justify-between"
                >
                  <div>
                    <div className="font-semibold text-gray-800">{framework.name}</div>
                    <div className="text-sm text-gray-600 mt-1">{framework.level}</div>
                  </div>
                  <div>
                    <span className={`px-3 py-1 rounded-full text-xs font-medium ${framework.color === 'green'
                      ? 'bg-green-100 text-green-700'
                      : 'bg-yellow-100 text-yellow-700'
                      }`}>
                      {framework.color === 'green' ? (
                        <CheckCircle className="inline h-3 w-3 mr-1" />
                      ) : null}
                      {framework.level}
                    </span>
                  </div>
                </div>
              ))}
            </div>

            <div className="mt-8 bg-blue-50 border border-blue-200 rounded-lg p-6">
              <h4 className="font-semibold text-blue-900 mb-3">What Gets Converted?</h4>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div className="flex items-center gap-2">
                  <CheckCircle className="h-4 w-4 text-blue-600 flex-shrink-0" />
                  <span className="text-sm text-blue-800">Locator strategies</span>
                </div>
                <div className="flex items-center gap-2">
                  <CheckCircle className="h-4 w-4 text-blue-600 flex-shrink-0" />
                  <span className="text-sm text-blue-800">Wait conditions</span>
                </div>
                <div className="flex items-center gap-2">
                  <CheckCircle className="h-4 w-4 text-blue-600 flex-shrink-0" />
                  <span className="text-sm text-blue-800">Assertions and expectations</span>
                </div>
                <div className="flex items-center gap-2">
                  <CheckCircle className="h-4 w-4 text-blue-600 flex-shrink-0" />
                  <span className="text-sm text-blue-800">Navigation commands</span>
                </div>
                <div className="flex items-center gap-2">
                  <CheckCircle className="h-4 w-4 text-blue-600 flex-shrink-0" />
                  <span className="text-sm text-blue-800">Element interactions</span>
                </div>
                <div className="flex items-center gap-2">
                  <CheckCircle className="h-4 w-4 text-blue-600 flex-shrink-0" />
                  <span className="text-sm text-blue-800">Test structure and hooks</span>
                </div>
              </div>
            </div>

            <div className="mt-8 text-center">
              <button
                onClick={handleOpenMigrationTool}
                className="bg-gradient-to-r from-primary to-primary-dark text-white px-6 py-3 rounded-lg font-medium hover:opacity-90 transition-all inline-flex items-center gap-2"
              >
                <RefreshCw className="h-5 w-5" />
                Start Migration
              </button>
            </div>
          </div>
        )}

        {/* Benefits Tab */}
        {activeTab === 'benefits' && (
          <div className="p-8">
            <h3 className="text-xl font-bold text-gray-800 mb-6">Why Migrate to Playwright?</h3>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6 mb-8">
              {benefits.map((benefit, index) => {
                const Icon = benefit.icon
                return (
                  <div key={index} className="bg-gray-50 border border-gray-200 rounded-lg p-6">
                    <div className="flex items-start gap-4">
                      <div className={`bg-${benefit.color}-100 rounded-lg p-3`}>
                        <Icon className={`h-6 w-6 text-${benefit.color}-600`} />
                      </div>
                      <div>
                        <h4 className="font-semibold text-gray-800 mb-2">{benefit.title}</h4>
                        <p className="text-sm text-gray-600">{benefit.description}</p>
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>

            {/* Comparison */}
            <div className="bg-gradient-to-br from-purple-50 to-blue-50 border border-purple-200 rounded-lg p-6">
              <h4 className="font-semibold text-gray-800 mb-4">Playwright vs Traditional Frameworks</h4>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-gray-300">
                      <th className="text-left py-2 px-3 font-medium text-gray-700">Feature</th>
                      <th className="text-center py-2 px-3 font-medium text-gray-700">Playwright</th>
                      <th className="text-center py-2 px-3 font-medium text-gray-700">Selenium</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-200">
                    <tr>
                      <td className="py-2 px-3 text-gray-800">Execution Speed</td>
                      <td className="text-center py-2 px-3">
                        <span className="text-green-600 font-medium">Fast</span>
                      </td>
                      <td className="text-center py-2 px-3">
                        <span className="text-gray-600">Moderate</span>
                      </td>
                    </tr>
                    <tr>
                      <td className="py-2 px-3 text-gray-800">Auto-wait</td>
                      <td className="text-center py-2 px-3">
                        <CheckCircle className="h-5 w-5 text-green-600 mx-auto" />
                      </td>
                      <td className="text-center py-2 px-3">
                        <span className="text-gray-400">Manual</span>
                      </td>
                    </tr>
                    <tr>
                      <td className="py-2 px-3 text-gray-800">Browser Support</td>
                      <td className="text-center py-2 px-3">
                        <span className="text-green-600 font-medium">All Major</span>
                      </td>
                      <td className="text-center py-2 px-3">
                        <span className="text-green-600 font-medium">All Major</span>
                      </td>
                    </tr>
                    <tr>
                      <td className="py-2 px-3 text-gray-800">API Simplicity</td>
                      <td className="text-center py-2 px-3">
                        <span className="text-green-600 font-medium">Excellent</span>
                      </td>
                      <td className="text-center py-2 px-3">
                        <span className="text-gray-600">Good</span>
                      </td>
                    </tr>
                    <tr>
                      <td className="py-2 px-3 text-gray-800">Test Reliability</td>
                      <td className="text-center py-2 px-3">
                        <span className="text-green-600 font-medium">High</span>
                      </td>
                      <td className="text-center py-2 px-3">
                        <span className="text-yellow-600">Medium</span>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            <div className="mt-8 text-center">
              <button
                onClick={handleOpenMigrationTool}
                className="bg-gradient-to-r from-primary to-primary-dark text-white px-6 py-3 rounded-lg font-medium hover:opacity-90 transition-all inline-flex items-center gap-2"
              >
                <RefreshCw className="h-5 w-5" />
                Migrate Now
              </button>
            </div>
          </div>
        )}

        {/* Migration Guide Tab */}
        {activeTab === 'guide' && (
          <div className="p-8">
            <h3 className="text-xl font-bold text-gray-800 mb-6">Migration Process</h3>

            <div className="space-y-6 mb-8">
              {migrationSteps.map((item, index) => (
                <div key={index} className="flex gap-4">
                  <div className="flex-shrink-0">
                    <div className="bg-primary text-white rounded-full w-10 h-10 flex items-center justify-center font-bold">
                      {item.step}
                    </div>
                  </div>
                  <div className="flex-1">
                    <h4 className="font-semibold text-gray-800 mb-1">{item.title}</h4>
                    <p className="text-sm text-gray-600">{item.description}</p>
                  </div>
                  {index < migrationSteps.length - 1 && (
                    <ArrowRight className="h-6 w-6 text-gray-400 self-center" />
                  )}
                </div>
              ))}
            </div>

            {/* Best Practices */}
            <div className="bg-green-50 border border-green-200 rounded-lg p-6 mb-8">
              <h4 className="font-semibold text-green-900 mb-4 flex items-center">
                <CheckCircle className="h-5 w-5 mr-2" />
                Best Practices
              </h4>
              <ul className="space-y-2 text-sm text-green-800">
                <li className="flex items-start gap-2">
                  <span className="text-green-600">•</span>
                  <span>Start with a small subset of tests to validate the conversion</span>
                </li>
                <li className="flex items-start gap-2">
                  <span className="text-green-600">•</span>
                  <span>Review converted code manually for complex scenarios</span>
                </li>
                <li className="flex items-start gap-2">
                  <span className="text-green-600">•</span>
                  <span>Update Page Object Models to use Playwright's locator API</span>
                </li>
                <li className="flex items-start gap-2">
                  <span className="text-green-600">•</span>
                  <span>Take advantage of Playwright's auto-waiting features</span>
                </li>
                <li className="flex items-start gap-2">
                  <span className="text-green-600">•</span>
                  <span>Run both old and new tests in parallel during transition</span>
                </li>
              </ul>
            </div>

            {/* Call to Action */}
            <div className="bg-gradient-to-r from-primary to-primary-dark text-white rounded-lg p-8 text-center">
              <h4 className="text-2xl font-bold mb-3">Ready to Modernize Your Tests?</h4>
              <p className="mb-6 opacity-90">
                Start your migration journey today and experience the power of Playwright
              </p>
              <button
                onClick={handleOpenMigrationTool}
                className="bg-white text-primary px-8 py-3 rounded-lg font-medium hover:bg-gray-100 transition-all inline-flex items-center gap-2"
              >
                <RefreshCw className="h-5 w-5" />
                Launch Migration Tool
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

export default MigrationToPlaywright
