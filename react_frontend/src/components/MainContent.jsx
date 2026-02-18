import AdminManagement from './pages/AdminManagement'
import AuthorScripts from './pages/AuthorScripts'
import CoverageAnalysis from './pages/CoverageAnalysis'
import DomainManagement from './pages/DomainManagement'
import DuplicationAnalysis from './pages/DuplicationAnalysis'
import ExportTestCases from './pages/ExportTestCases'
import GeneralSettings from './pages/GeneralSettings'
import ImportFromJira from './pages/ImportFromJira'
import ImportTestCases from './pages/ImportTestCases'
import InsightsDashboard from './pages/InsightsDashboard'
import JiraConfiguration from './pages/JiraConfiguration'
import MigrationToPlaywright from './pages/MigrationToPlaywright'
import ModelConfiguration from './pages/ModelConfiguration'
import KnowledgebaseManagement from './pages/KnowledgebaseManagement'
import MoreTestCases from './pages/MoreTestCases'
import PasteRequirements from './pages/PasteRequirements'
import SyncJiraData from './pages/SyncJiraData'
import TestDataGenerator from './pages/TestDataGenerator'
import TestScriptFromArtifacts from './pages/TestScriptFromArtifacts'
import UploadRequirements from './pages/UploadRequirements'

function MainContent({ activeSection, selectedOption, sessionState, updateSessionState }) {
  const renderContent = () => {
    // Generate Test Cases Section
    if (activeSection === 'Generate Test Cases') {
      if (selectedOption.generate === 'Paste Requirements') {
        return <PasteRequirements sessionState={sessionState} updateSessionState={updateSessionState} />
      }
      if (selectedOption.generate === 'Upload Requirements') {
        return <UploadRequirements sessionState={sessionState} updateSessionState={updateSessionState} />
      }
      if (selectedOption.generate === 'Import from Jira') {
        return <ImportFromJira sessionState={sessionState} updateSessionState={updateSessionState} />
      }
    }

    // Test Amplifier Section
    if (activeSection === 'Test Amplifier') {
      if (selectedOption.amplifier === 'Sync Jira Data') {
        return <SyncJiraData />
      }
      if (selectedOption.amplifier === 'More Test Cases') {
        return <MoreTestCases sessionState={sessionState} updateSessionState={updateSessionState} />
      }
      if (selectedOption.amplifier === 'Coverage Analysis') {
        return <CoverageAnalysis />
      }
      if (selectedOption.amplifier === 'Duplication Analysis') {
        return <DuplicationAnalysis />
      }
    }

    // Script Authoring Section
    if (activeSection === 'Script Authoring') {
      if (selectedOption.script === 'Author Scripts') {
        return <AuthorScripts />
      }
      if (selectedOption.script === 'Test Script from existing artifacts') {
        return <TestScriptFromArtifacts />
      }
      if (selectedOption.script === 'Migration to Playwright') {
        return <MigrationToPlaywright />
      }
    }

    // Export & Import Section
    if (activeSection === 'Export & Import') {
      if (selectedOption.export === 'Export Test Cases') {
        return <ExportTestCases />
      }
      if (selectedOption.export === 'Import Test Cases') {
        return <ImportTestCases />
      }
    }

    // Synthetic Test Data Section
    if (activeSection === 'Synthetic Test Data') {
      if (selectedOption.synthetic === 'Test Data Generator') {
        return <TestDataGenerator />
      }
    }

    // System Settings Section
    if (activeSection === 'System Settings') {
      if (selectedOption.settings === 'Model Configuration') {
        return <ModelConfiguration />
      }
      if (selectedOption.settings === 'General Settings') {
        return <GeneralSettings />
      }
      if (selectedOption.settings === 'Jira Configuration') {
        return <JiraConfiguration />
      }
      if (selectedOption.settings === 'Admin Management') {
        return <AdminManagement />
      }
      if (selectedOption.settings === 'Domain Management') {
        return <DomainManagement />
      }
      if (selectedOption.settings === 'Knowledge base Management') {
        return <KnowledgebaseManagement />
      }
    }

    if (activeSection === 'Dashboard' || activeSection === 'Insights' || !activeSection) {
      return <InsightsDashboard />
    }

    return <InsightsDashboard />
  }

  return (
    <div className="flex-1 bg-gray-50 p-6 pb-0">
      {renderContent()}
    </div>
  )
}

export default MainContent

