import React, { useState } from "react"
import api from "../../services/api"

const KnowledgebaseManagement = () => {
  const [activeTab, setActiveTab] = useState("list")
  const [addStep, setAddStep] = useState(1)
  const [selectedDataSource, setSelectedDataSource] = useState(null)
  const [testingConnection, setTestingConnection] = useState(false)
  const [connectionSuccess, setConnectionSuccess] = useState(false)
  const [availableProjects, setAvailableProjects] = useState([])

  const [dataSources, setDataSources] = useState([
    {
      id: 1,
      tool: "Jira",
      baseUrl: "https://example.atlassian.net",
      projects: ["ABC", "XYZ"],
      frequency: "Daily",
      status: "Active",
      lastSync: "2026-02-11 10:30",
    },
  ])

  const [newSource, setNewSource] = useState({
    tool: "",
    baseUrl: "",
    authType: "API Token",
    credentials: "",
    projects: [],
    frequency: "Daily",
    pullFromDate: "",
    mappingFile: null,
    active: true,
    email: "",
    fieldConfig: null,
  })

  const [connectionStatus, setConnectionStatus] = useState(null)

  const handleUpdateDataSource = () => {
    setDataSources((prev) =>
      prev.map((item) =>
        item.id === selectedDataSource.id ? selectedDataSource : item
      )
    )
    alert("Data Source updated successfully!")
    setActiveTab("list")
    setSelectedDataSource(null)
  }

  return (
    <div className="p-6">
      <h2 className="text-xl font-semibold mb-4">Knowledgebase Management</h2>

      {/* Tabs */}
      <div className="border-b mb-6 flex space-x-6">
        <button
          onClick={() => setActiveTab("list")}
          className={`px-6 py-3 font-medium text-sm ${
            activeTab === "list"
              ? "border-b-2 border-primary text-primary"
              : "text-gray-600 hover:text-gray-900"
          }`}
        >
          STLC Data Sources
        </button>
        <button
          onClick={() => {
            setActiveTab("add")
            setAddStep(1)
          }}
          className={`px-6 py-3 font-medium text-sm ${
            activeTab === "add"
              ? "border-b-2 border-primary text-primary"
              : "text-gray-600 hover:text-gray-900"
          }`}
        >
          Add Data Source
        </button>
        <button
          onClick={() => setActiveTab("edit")}
          className={`px-6 py-3 font-medium text-sm ${
            activeTab === "edit"
              ? "border-b-2 border-primary text-primary"
              : "text-gray-600 hover:text-gray-900"
          }`}
        >
          Edit Data Source
        </button>
        <button
          onClick={() => setActiveTab("health")}
          className={`px-6 py-3 font-medium text-sm ${
            activeTab === "health"
              ? "border-b-2 border-primary text-primary"
              : "text-gray-600 hover:text-gray-900"
          }`}
        >
          Health Check
        </button>
        <button
          onClick={() => setActiveTab("graph")}
          className={`px-6 py-3 font-medium text-sm ${
            activeTab === "graph"
              ? "border-b-2 border-primary text-primary"
              : "text-gray-600 hover:text-gray-900"
          }`}
        >
          Graph and Vector Health
        </button>
      </div>

      {/* 1. STLC Data Sources */}
      {activeTab === "list" && (
        <div>
          <h3 className="text-lg font-semibold mb-4">STLC Data Sources</h3>

          {dataSources.length === 0 ? (
            <p className="text-gray-600">No data sources added yet.</p>
          ) : (
            <table className="w-full border text-sm">
              <thead className="bg-gray-100">
                <tr>
                  <th className="border px-3 py-2 text-left">Tool</th>
                  <th className="border px-3 py-2 text-left">Base URL</th>
                  <th className="border px-3 py-2 text-left">Projects</th>
                  <th className="border px-3 py-2 text-left">Frequency</th>
                  <th className="border px-3 py-2 text-left">Status</th>
                  <th className="border px-3 py-2 text-left">Last Sync</th>
                  <th className="border px-3 py-2 text-left">Actions</th>
                </tr>
              </thead>
              <tbody>
                {dataSources.map((ds) => (
                  <tr key={ds.id}>
                    <td className="border px-3 py-2">{ds.tool}</td>
                    <td className="border px-3 py-2">{ds.baseUrl}</td>
                    <td className="border px-3 py-2">{ds.projects.join(", ")}</td>
                    <td className="border px-3 py-2">{ds.frequency}</td>
                    <td className="border px-3 py-2">
                      <span
                        className={`px-2 py-1 rounded text-xs font-medium ${
                          ds.status === "Active"
                            ? "bg-green-100 text-green-700"
                            : "bg-gray-200 text-gray-700"
                        }`}
                      >
                        {ds.status}
                      </span>
                    </td>
                    <td className="border px-3 py-2">
                      {ds.lastSync || "—"}
                    </td>
                    <td className="border px-3 py-2 space-x-2">
                      <button
                        className="text-primary hover:underline text-sm"
                        onClick={() => {
                          setSelectedDataSource(ds)
                          setActiveTab("edit")
                        }}
                      >
                        Edit
                      </button>
                      <button
                        className="text-sm text-gray-600 hover:underline"
                        onClick={() => {
                          setDataSources((prev) =>
                            prev.map((item) =>
                              item.id === ds.id
                                ? {
                                    ...item,
                                    status:
                                      item.status === "Active"
                                        ? "Inactive"
                                        : "Active",
                                  }
                                : item
                            )
                          )
                        }}
                      >
                        {ds.status === "Active" ? "Deactivate" : "Activate"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {/* 2. Add Data Source */}
      {activeTab === "add" && (
        <div className="max-w-3xl">
          <h3 className="text-lg font-semibold mb-4">Add Data Source</h3>

          {/* Step Indicator */}
          <div className="flex items-center mb-6 space-x-4 text-sm">
            {["Tool", "Connection", "Projects & Scope", "Mapping & Review"].map(
              (label, index) => (
                <div key={index} className="flex items-center">
                  <div
                    className={`w-8 h-8 rounded-full flex items-center justify-center font-medium ${
                      addStep === index + 1
                        ? "bg-primary text-white"
                        : "bg-gray-200 text-gray-700"
                    }`}
                  >
                    {index + 1}
                  </div>
                  <span className="ml-2">{label}</span>
                  {index < 3 && (
                    <div className="w-8 h-px bg-gray-300 mx-2" />
                  )}
                </div>
              )
            )}
          </div>

          {/* STEP 1: Select Tool */}
          {addStep === 1 && (
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium mb-1">
                  Select Tool
                </label>
                <select
                  value={newSource.tool}
                  onChange={(e) =>
                    setNewSource({ ...newSource, tool: e.target.value })
                  }
                  className="w-full border rounded px-3 py-2"
                >
                  <option value="">-- Select Tool --</option>
                  <option value="Jira">Jira</option>
                  <option value="QMetry">QMetry</option>
                  <option value="TestRail">TestRail</option>
                </select>
              </div>

              <div className="flex justify-end">
                <button
                  disabled={!newSource.tool}
                  onClick={() => setAddStep(2)}
                  className="px-4 py-2 bg-primary text-white rounded disabled:opacity-50"
                >
                  Continue
                </button>
              </div>
            </div>
          )}

          {/* STEP 2: Connection Setup */}
          {addStep === 2 && (
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium mb-1">
                  Base URL
                </label>
                <input
                  type="text"
                  value={newSource.baseUrl}
                  onChange={(e) =>
                    setNewSource({ ...newSource, baseUrl: e.target.value })
                  }
                  className="w-full border rounded px-3 py-2"
                  placeholder="https://your-domain.atlassian.net"
                />
              </div>

              <div>
                <label className="block text-sm font-medium mb-1">
                  Authentication Type
                </label>
                <select
                  value={newSource.authType}
                  onChange={(e) =>
                    setNewSource({ ...newSource, authType: e.target.value })
                  }
                  className="w-full border rounded px-3 py-2"
                >
                  <option>API Token</option>
                  <option>OAuth</option>
                  <option>Basic Auth</option>
                </select>
              </div>

              <div>
                <label className="block text-sm font-medium mb-1">
                  Jira Email
                </label>
                <input
                  type="text"
                  value={newSource.email}
                  onChange={(e) =>
                    setNewSource({ ...newSource, email: e.target.value })
                  }
                  className="w-full border rounded px-3 py-2 mb-3"
                  placeholder="Enter Jira email"
                />
              </div>

              <div>
                <label className="block text-sm font-medium mb-1">
                  Credentials
                </label>
                <input
                  type="password"
                  value={newSource.credentials}
                  onChange={(e) =>
                    setNewSource({ ...newSource, credentials: e.target.value })
                  }
                  className="w-full border rounded px-3 py-2"
                  placeholder="Enter API token"
                />
              </div>

              <button
                type="button"
                disabled={
                  !newSource.baseUrl ||
                  !newSource.email ||
                  !newSource.credentials ||
                  testingConnection
                }
                onClick={async () => {
                  try {
                    setTestingConnection(true)
                    setConnectionSuccess(false)

                    const response = await api.post(
                      "/system-settings/jira/test-connection",
                      {
                        base_url: newSource.baseUrl,
                        email: newSource.email,
                        api_token: newSource.credentials
                      }
                    )

                    if (response.data.status === "success") {
                      setConnectionSuccess(true)
                      setAvailableProjects(response.data.projects)
                      alert(response.data.message)
                    } else {
                      setConnectionSuccess(false)
                      alert("Connection failed: " + response.data.message)
                    }

                  } catch (error) {
                    console.error(error)
                    setConnectionSuccess(false)
                    alert("Connection failed. Please check credentials.")
                  } finally {
                    setTestingConnection(false)
                  }
                }}
                className="px-4 py-2 bg-gray-800 text-white rounded disabled:opacity-50"
              >
                {testingConnection
                  ? "Testing Connection..."
                  : "Test Connection"}
              </button>
              

              {connectionSuccess && (
                <p className="text-green-600 text-sm mt-2">
                  ✅ Connection successful.
                </p>
              )}
              
              <div className="flex justify-between mt-6">
                <button
                  onClick={() => setAddStep(1)}
                  className="px-4 py-2 border rounded"
                >
                  Back
                </button>
                <button
                  disabled={!connectionSuccess}
                  onClick={() => setAddStep(3)}
                  className="px-4 py-2 bg-primary text-white rounded disabled:opacity-50"
                >
                  Continue
                </button>
              </div>
            </div>
          )}

          {/* STEP 3: Projects & Scope */}
          {addStep === 3 && (
          <div className="space-y-4">

            <div>
              <label className="block text-sm font-medium mb-1">
                Select Projects
              </label>

              <select
                multiple
                value={newSource.projects}
                onChange={(e) =>
                  setNewSource({
                    ...newSource,
                    projects: Array.from(
                      e.target.selectedOptions,
                      (option) => option.value
                    ),
                  })
                }
                className="w-full border rounded px-3 py-2 h-40"
              >
                {availableProjects.map((proj) => (
                  <option key={proj.key} value={proj.key}>
                    {proj.name} ({proj.key})
                  </option>
                ))}
              </select>

              <p className="text-xs text-gray-500 mt-1">
                Hold Ctrl (Windows) or Cmd (Mac) to select multiple projects.
              </p>
            </div>


            <div>
              <div className="flex gap-4">
                <div className="flex-1">
                  <label className="block text-sm font-medium mb-1">
                    Pull Frequency
                  </label>
                  <select
                    value={newSource.frequency}
                    onChange={(e) =>
                      setNewSource({
                        ...newSource,
                        frequency: e.target.value,
                      })
                    }
                    className="w-full border rounded px-3 py-2"
                  >
                    <option>Daily</option>
                    <option>Weekly</option>
                    <option>Fortnightly</option>
                  </select>
                </div>
                <div className="flex-1">
                  <label className="block text-sm font-medium mb-1">
                    Pull From Date
                  </label>
                  <input
                    type="date"
                    value={newSource.pullFromDate}
                    onChange={(e) =>
                      setNewSource({
                        ...newSource,
                        pullFromDate: e.target.value,
                      })
                    }
                    className="w-full border rounded px-3 py-2"
                  />
                </div>
              </div>

              <div className="flex justify-between mt-6">
                <button
                  onClick={() => setAddStep(2)}
                  className="px-4 py-2 border rounded"
                >
                  Back
                </button>
                <button
                  disabled={newSource.projects.length === 0}
                  onClick={() => setAddStep(4)}
                  className="px-4 py-2 bg-primary text-white rounded disabled:opacity-50"
                >
                  Continue
                </button>
              </div>
            </div>
          </div>
          )}

          {/* STEP 4: Mapping & Review */}
          {addStep === 4 && (
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium mb-1">
                  Upload Field Mapping JSON
                </label>
                <input
                  type="file"
                  accept=".json"
                  onChange={(e) => {
                    const file = e.target.files[0]
                    if (!file) return

                    const reader = new FileReader()

                    reader.onload = (event) => {
                      try {
                        const jsonData = JSON.parse(event.target.result)

                        setNewSource({
                          ...newSource,
                          mappingFile: file,
                          fieldConfig: jsonData   // ⭐ store parsed JSON
                        })

                      } catch (err) {
                        alert("Invalid JSON file")
                      }
                    }

                    reader.readAsText(file)
                  }}
                />

              </div>

              {/* Status Selector */}
              <div className="flex items-center gap-3">
                <label className="text-sm font-medium">Status:</label>
                <select
                  value={newSource.active ? "Active" : "Inactive"}
                  onChange={(e) =>
                    setNewSource({
                      ...newSource,
                      active: e.target.value === "Active",
                    })
                  }
                  className="border rounded px-3 py-2"
                >
                  <option value="Active">Active</option>
                  <option value="Inactive">Inactive</option>
                </select>
              </div>

              {/* Review Summary */}
              <div className="border rounded p-4 bg-gray-50">
                <h4 className="font-medium mb-2">Review</h4>
                <p>
                  <strong>Tool:</strong> {newSource.tool}
                </p>
                <p>
                  <strong>Base URL:</strong> {newSource.baseUrl}
                </p>
                <p>
                  <strong>Projects:</strong>{" "}
                  {newSource.projects.join(", ")}
                </p>
                <p>
                  <strong>Frequency:</strong> {newSource.frequency}
                </p>
                <p>
                  <strong>Pull From Date:</strong>{" "}
                  {newSource.pullFromDate || "Not specified"}
                </p>
                <p>
                  <strong>Mapping File:</strong>{" "}
                  {newSource.mappingFile?.name || "Not uploaded"}
                </p>
              </div>

              <div className="flex justify-between mt-6">
                <button
                  onClick={() => setAddStep(3)}
                  className="px-4 py-2 border rounded"
                >
                  Back
                </button>
                <button
                  type="button"
                  className="px-4 py-2 bg-primary text-white rounded"
                  onClick={async () => {
                  try {
                    const response = await api.post("/system-settings/jira/fetch", {
                      base_url: newSource.baseUrl,
                      email: newSource.email,
                      api_token: newSource.credentials,
                      projects: newSource.projects,
                      field_config: newSource.fieldConfig,
                      pull_from_date: newSource.pullFromDate
                    })

                    console.log("KG Ingestion Result:", response.data)


                    // ✅ Add to UI state AFTER successful fetch
                    setDataSources((prev) => [
                      ...prev,
                      {
                        id: Date.now(),
                        tool: newSource.tool,
                        baseUrl: newSource.baseUrl,
                        projects: newSource.projects,
                        frequency: newSource.frequency,
                        status: newSource.active ? "Active" : "Inactive",
                        lastSync: new Date().toLocaleString(),
                      },
                    ])

                    alert(`Successfully ingested ${response.data.total_nodes_chroma} nodes in chroma DB and  ${response.data.total_nodes_kg} nodes in neo4J`)


                    setActiveTab("list")
                    setAddStep(1)

                    // ✅ Reset form
                    setNewSource({
                      tool: "",
                      baseUrl: "",
                      authType: "API Token",
                      credentials: "",
                      email: "",
                      projects: [],
                      frequency: "Daily",
                      pullFromDate: "",
                      mappingFile: null,
                      active: true,
                    })

                    setConnectionSuccess(false)

                  } catch (error) {
                    console.error(error)
                    alert("Error fetching Jira data")
                  }
                }}

                >
                  Add Data Source
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* 3. Edit Data Source */}
      {activeTab === "edit" && (
        <div>
          <h3 className="text-lg font-semibold mb-4">Edit Data Source</h3>
          {!selectedDataSource ? (
            <p className="text-gray-600">
              Please select a data source from the list to edit.
            </p>
          ) : (
            <div className="space-y-4 max-w-xl">
              <div>
                <label className="block text-sm font-medium mb-1">
                  Tool Name
                </label>
                <input
                  type="text"
                  value={selectedDataSource.tool}
                  disabled
                  className="w-full border rounded px-3 py-2 bg-gray-100"
                />
              </div>

              <div>
                <label className="block text-sm font-medium mb-1">
                  Base URL
                </label>
                <input
                  type="text"
                  value={selectedDataSource.baseUrl}
                  onChange={(e) =>
                    setSelectedDataSource({
                      ...selectedDataSource,
                      baseUrl: e.target.value,
                    })
                  }
                  className="w-full border rounded px-3 py-2"
                />
              </div>

              <div>
                <label className="block text-sm font-medium mb-1">
                  Credentials
                </label>
                <input
                  type="password"
                  className="w-full border rounded px-3 py-2"
                  placeholder="Update credentials"
                />
              </div>

              <div>
                <label className="block text-sm font-medium mb-1">
                  Projects
                </label>
                <input
                  type="text"
                  value={selectedDataSource.projects.join(", ")}
                  onChange={(e) =>
                    setSelectedDataSource({
                      ...selectedDataSource,
                      projects: e.target.value.split(",").map((p) => p.trim()),
                    })
                  }
                  className="w-full border rounded px-3 py-2"
                  placeholder="Comma-separated project keys"
                />
              </div>

              <div className="flex gap-4">
                <div className="flex-1">
                  <label className="block text-sm font-medium mb-1">
                    Pull Frequency
                  </label>
                  <select
                    value={selectedDataSource.frequency}
                    onChange={(e) =>
                      setSelectedDataSource({
                        ...selectedDataSource,
                        frequency: e.target.value,
                      })
                    }
                    className="w-full border rounded px-3 py-2"
                  >
                    <option>Daily</option>
                    <option>Weekly</option>
                    <option>Fortnightly</option>
                  </select>
                </div>
                <div className="flex-1">
                  <label className="block text-sm font-medium mb-1">
                    Pull From Date
                  </label>
                  <input
                    type="date"
                    className="w-full border rounded px-3 py-2"
                  />
                </div>
              </div>

              <div>
                <label className="block text-sm font-medium mb-1">
                  Upload Field Mapping JSON
                </label>
                <input
                  type="file"
                  className="w-full border rounded px-3 py-2"
                />
              </div>

              <div className="flex gap-3">
                <button
                  type="button"
                  className="px-4 py-2 bg-primary text-white rounded"
                  onClick={handleUpdateDataSource}
                >
                  Update Data Source
                </button>
                <button
                  type="button"
                  onClick={() => setActiveTab("list")}
                  className="px-4 py-2 border rounded"
                >
                  Cancel
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* 4. Health Check */}
      {activeTab === "health" && (
        <div>
          <h3 className="text-lg font-semibold mb-4">Health Check</h3>
          <table className="w-full border text-sm">
            <thead className="bg-gray-100">
              <tr>
                <th className="border px-3 py-2 text-left">Tool</th>
                <th className="border px-3 py-2 text-left">Status</th>
                <th className="border px-3 py-2 text-left">Last Sync</th>
                <th className="border px-3 py-2 text-left">Last Error</th>
                <th className="border px-3 py-2 text-left">
                  Vector Sync Status
                </th>
                <th className="border px-3 py-2 text-left">
                  Graph Sync Status
                </th>
                <th className="border px-3 py-2 text-left">
                  MQ Channel Status
                </th>
              </tr>
            </thead>
            <tbody>
              {dataSources
                .filter((ds) => ds.status === "Active")
                .map((ds) => (
                  <tr key={ds.id}>
                    <td className="border px-3 py-2">{ds.tool}</td>
                    <td className="border px-3 py-2 text-green-600">Live</td>
                    <td className="border px-3 py-2">
                      {ds.lastSync || "—"}
                    </td>
                    <td className="border px-3 py-2">None</td>
                    <td className="border px-3 py-2">Healthy</td>
                    <td className="border px-3 py-2">Healthy</td>
                    <td className="border px-3 py-2">Connected</td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      )}

      {/* 5. Graph and Vector Health */}
      {activeTab === "graph" && (
        <div>
          <h3 className="text-lg font-semibold mb-4">
            Graph and Vector Health
          </h3>
          <table className="w-full border text-sm">
            <thead className="bg-gray-100">
              <tr>
                <th className="border px-3 py-2 text-left">Index / Schema</th>
                <th className="border px-3 py-2 text-left">Type</th>
                <th className="border px-3 py-2 text-left">Status</th>
                <th className="border px-3 py-2 text-left">Uptime</th>
                <th className="border px-3 py-2 text-left">Records</th>
                <th className="border px-3 py-2 text-left">Size on Disk</th>
                <th className="border px-3 py-2 text-left">Nodes</th>
                <th className="border px-3 py-2 text-left">Relationships</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td className="border px-3 py-2">jira_vector_index</td>
                <td className="border px-3 py-2">Vector</td>
                <td className="border px-3 py-2 text-green-600">Healthy</td>
                <td className="border px-3 py-2">12 days</td>
                <td className="border px-3 py-2">120,000</td>
                <td className="border px-3 py-2">2.3 GB</td>
                <td className="border px-3 py-2">—</td>
                <td className="border px-3 py-2">—</td>
              </tr>
              <tr>
                <td className="border px-3 py-2">jira_schema</td>
                <td className="border px-3 py-2">Graph</td>
                <td className="border px-3 py-2 text-green-600">Healthy</td>
                <td className="border px-3 py-2">12 days</td>
                <td className="border px-3 py-2">—</td>
                <td className="border px-3 py-2">1.8 GB</td>
                <td className="border px-3 py-2">45,000</td>
                <td className="border px-3 py-2">130,000</td>
              </tr>
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

export default KnowledgebaseManagement
