import { AlertCircle, CheckCircle, ChevronDown, ChevronUp, Edit2, Layers, Loader, Plus, Search, Trash2 } from 'lucide-react'
import React, { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { apiService } from '../../services/api'
import logger from '../../utils/logger'

function normalizeDomains(response) {
  let domainsData = response.domains || []
  if (domainsData && typeof domainsData === 'object' && !Array.isArray(domainsData)) {
    domainsData = Object.entries(domainsData).map(([name, data]) => {
      let subdomainsList = []
      if (data.sub_domains) {
        if (Array.isArray(data.sub_domains)) {
          subdomainsList = data.sub_domains
        } else if (typeof data.sub_domains === 'object') {
          subdomainsList = Object.values(data.sub_domains).filter(s => s && s.trim())
        }
      } else if (data.subdomains) {
        if (Array.isArray(data.subdomains)) {
          subdomainsList = data.subdomains
        } else if (typeof data.subdomains === 'object') {
          subdomainsList = Object.values(data.subdomains).filter(s => s && s.trim())
        }
      }
      return {
        name: name,
        description: data.description || '',
        subdomains: subdomainsList
      }
    })
  }
  return Array.isArray(domainsData) ? domainsData : []
}

function DomainManagement() {
  const queryClient = useQueryClient()
  const [loading, setLoading] = useState(false)
  const [message, setMessage] = useState({ type: '', text: '' })
  const [showAddForm, setShowAddForm] = useState(false)
  const [editingDomain, setEditingDomain] = useState(null)
  const [editingDomainIndex, setEditingDomainIndex] = useState(null)
  const [searchTerm, setSearchTerm] = useState('')
  const [expandedSubdomains, setExpandedSubdomains] = useState({})

  const [formData, setFormData] = useState({
    name: '',
    description: '',
    subdomains: []
  })

  const [newSubdomain, setNewSubdomain] = useState('')

  const { data: domains = [] } = useQuery({
    queryKey: ['domains'],
    queryFn: () => apiService.getDomains(),
    select: normalizeDomains,
  })

  const saveMutation = useMutation({
    mutationFn: ({ editingDomain, requestData }) => {
      logger.info(editingDomain ? 'Updating domain' : 'Adding domain', { domainName: requestData.domain_name }, { component: 'DomainManagement.jsx', action: 'saveDomain' })
      return editingDomain
        ? apiService.updateDomain(editingDomain.name, requestData)
        : apiService.saveDomain(requestData)
    },
    onSuccess: (response, { editingDomain, requestData }) => {
      logger.info(editingDomain ? 'Domain updated successfully' : 'Domain added successfully', { domainName: requestData.domain_name }, { component: 'DomainManagement.jsx', action: 'saveDomain' })
      queryClient.invalidateQueries({ queryKey: ['domains'] })
      setMessage({
        type: 'success',
        text: response?.message || (editingDomain ? 'Domain updated successfully!' : 'Domain added successfully!')
      })
      resetForm()
    },
    onError: (err) => {
      const errorMessage = err.response?.data?.detail || err.response?.data?.error || err.message || 'Failed to save domain'
      logger.error('Failed to save domain', { error: errorMessage }, { component: 'DomainManagement.jsx', action: 'saveDomain' })
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'DomainManagement.jsx' })
      setMessage({ type: 'error', text: errorMessage })
    },
    onSettled: () => setLoading(false),
  })

  const handleSubmit = (e) => {
    e.preventDefault()
    if (!formData.name || !formData.name.trim()) {
      logger.error('[UI] ERROR', { message: String('Domain name is required') }, { component: 'DomainManagement.jsx' })
      setMessage({ type: 'error', text: 'Domain name is required' })
      return
    }
    setLoading(true)
    setMessage({ type: '', text: '' })
    const requestData = {
      domain_name: formData.name.trim(),
      domain_description: formData.description.trim() || '',
      sub_domains: formData.subdomains.reduce((acc, subdomain, idx) => {
        acc[`subdomain_${idx + 1}`] = subdomain
        return acc
      }, {})
    }
    saveMutation.mutate({ editingDomain, requestData })
  }

  const deleteMutation = useMutation({
    mutationFn: (domainName) => {
      logger.info('Deleting domain', { domainName }, { component: 'DomainManagement.jsx', action: 'deleteDomain' })
      return apiService.deleteDomain(domainName)
    },
    onSuccess: (response, domainName) => {
      logger.info('Domain deleted successfully', { domainName }, { component: 'DomainManagement.jsx', action: 'deleteDomain' })
      queryClient.invalidateQueries({ queryKey: ['domains'] })
      logger.info('[UI] SUCCESS', { message: String(response?.message || 'Domain deleted successfully!') }, { component: 'DomainManagement.jsx' })
      setMessage({ type: 'success', text: response?.message || 'Domain deleted successfully!' })
    },
    onError: (err) => {
      const errorMessage = err.response?.data?.detail || err.response?.data?.error || err.message || 'Failed to delete domain'
      logger.error('Failed to delete domain', { error: errorMessage }, { component: 'DomainManagement.jsx', action: 'deleteDomain' })
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'DomainManagement.jsx' })
      setMessage({ type: 'error', text: errorMessage })
    },
  })

  const handleDelete = (domainName) => {
    if (!confirm(`Are you sure you want to delete domain "${domainName}"?`)) return
    setMessage({ type: '', text: '' })
    deleteMutation.mutate(domainName)
  }

  const handleEdit = (domain) => {
    setEditingDomain(domain)
    setFormData({
      name: domain.name,
      description: domain.description || '',
      subdomains: [...(domain.subdomains || [])]
    })
    setNewSubdomain('')
    setShowAddForm(false)

    const domainIndex = filteredDomains.findIndex(d => d.name === domain.name)
    setEditingDomainIndex(domainIndex)
  }

  const resetForm = () => {
    setFormData({ name: '', description: '', subdomains: [] })
    setNewSubdomain('')
    setShowAddForm(false)
    setEditingDomain(null)
    setEditingDomainIndex(null)
  }

  const toggleSubdomainsDropdown = (domainName) => {
    setExpandedSubdomains(prev => ({
      ...prev,
      [domainName]: !prev[domainName]
    }))
  }

  const addSubdomain = () => {
    if (newSubdomain.trim()) {
      setFormData(prev => ({
        ...prev,
        subdomains: [...prev.subdomains, newSubdomain.trim()]
      }))
      setNewSubdomain('')
    }
  }

  const removeSubdomain = (index) => {
    setFormData(prev => ({
      ...prev,
      subdomains: prev.subdomains.filter((_, i) => i !== index)
    }))
  }

  const filteredDomains = domains.filter(domain =>
    domain.name?.toLowerCase().includes(searchTerm.toLowerCase()) ||
    domain.description?.toLowerCase().includes(searchTerm.toLowerCase())
  )

  return (
    <div className="max-w-6xl mx-auto">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h2 className="text-3xl font-bold text-gray-800 mb-2">Domain Management</h2>
          <p className="text-gray-600">Manage application domains and subdomains</p>
        </div>
        <button
          onClick={() => {
            resetForm()
            setShowAddForm(true)
          }}
          className="bg-gradient-to-r from-blue-200 to-blue-300 hover:from-blue-300 hover:to-blue-400 text-blue-800 px-6 py-3 rounded-lg font-medium transition-all flex items-center gap-2"
        >
          <Plus className="h-5 w-5" />
          Add Domain
        </button>
      </div>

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

      {/* Add Form - Only shown when adding new domain */}
      {showAddForm && !editingDomain && (
        <div className="bg-white rounded-lg shadow-md p-6 mb-6">
          <h3 className="text-xl font-bold text-gray-800 mb-4">Add New Domain</h3>

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-2">
                Domain Name *
              </label>
              <input
                type="text"
                value={formData.name}
                onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white placeholder-gray-400"
                placeholder="e.g., E-commerce, Healthcare, Finance"
                required
              />
            </div>

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-2">
                Description
              </label>
              <textarea
                value={formData.description}
                onChange={(e) => setFormData({ ...formData, description: e.target.value })}
                rows={3}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white placeholder-gray-400"
                placeholder="Brief description of this domain..."
              />
            </div>

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-2">
                Subdomains
              </label>
              <div className="flex gap-2 mb-3">
                <input
                  type="text"
                  value={newSubdomain}
                  onChange={(e) => setNewSubdomain(e.target.value)}
                  onKeyPress={(e) => e.key === 'Enter' && (e.preventDefault(), addSubdomain())}
                  className="flex-1 px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white placeholder-gray-400"
                  placeholder="Enter subdomain name and press Enter"
                />
                <button
                  type="button"
                  onClick={addSubdomain}
                  className="bg-primary text-white px-4 py-2 rounded-lg hover:bg-primary-dark transition-colors"
                >
                  <Plus className="h-5 w-5" />
                </button>
              </div>

              {formData.subdomains.length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {formData.subdomains.map((subdomain, index) => (
                    <div
                      key={index}
                      className="bg-blue-50 border border-blue-200 px-3 py-1 rounded-full flex items-center gap-2"
                    >
                      <span className="text-sm text-blue-800">{subdomain}</span>
                      <button
                        type="button"
                        onClick={() => removeSubdomain(index)}
                        className="text-blue-600 hover:text-blue-600 transition-colors"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="flex gap-3 pt-4">
              <button
                type="submit"
                disabled={loading}
                className="flex-1 bg-gradient-to-r from-blue-200 to-blue-300 hover:from-blue-300 hover:to-blue-400 text-blue-800 px-6 py-3 rounded-lg font-medium disabled:opacity-50 disabled:cursor-not-allowed transition-all"
              >
                {loading ? (
                  <Loader className="animate-spin h-5 w-5 mx-auto" />
                ) : (
                  'Add Domain'
                )}
              </button>
              <button
                type="button"
                onClick={resetForm}
                className="px-6 py-3 border-2 border-gray-300 text-gray-700 rounded-lg font-medium hover:bg-gray-50 transition-colors"
              >
                Cancel
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Search */}
      <div className="bg-white rounded-lg shadow-md p-4 mb-6">
        <div className="relative">
          <Search className="absolute left-3 top-1/2 transform -translate-y-1/2 h-5 w-5 text-gray-400" />
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            className="w-full pl-10 pr-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white placeholder-gray-400"
            placeholder="Search domains..."
          />
        </div>
      </div>

      {/* Domains List */}
      <div className="space-y-4">
        {filteredDomains.length === 0 ? (
          <div className="bg-white rounded-lg shadow-md p-12 text-center">
            <Layers className="h-16 w-16 text-gray-300 mx-auto mb-4" />
            <h3 className="text-xl font-bold text-gray-800 mb-2">
              {searchTerm ? 'No domains found' : 'No domains configured'}
            </h3>
            <p className="text-gray-600">
              {searchTerm
                ? 'Try adjusting your search terms'
                : 'Add your first domain to get started'}
            </p>
          </div>
        ) : (
          filteredDomains.map((domain, index) => {
            const isEditing = editingDomain && editingDomain.name === domain.name
            return (
              <React.Fragment key={domain.id || domain.name}>
                <div className="bg-white rounded-lg shadow-md p-6 hover:shadow-lg transition-shadow">
                  <div className="flex items-start justify-between mb-4">
                    <div className="flex-1">
                      <div className="flex items-center gap-3 mb-2">
                        <Layers className="h-6 w-6 text-primary" />
                        <h3 className="text-xl font-bold text-gray-800">{domain.name}</h3>
                      </div>
                      {domain.description && (
                        <p className="text-gray-600 ml-9">{domain.description}</p>
                      )}
                    </div>
                    <div className="flex gap-2">
                      <button
                        onClick={() => handleEdit(domain)}
                        className="p-2 bg-blue-200 hover:bg-blue-300 text-blue-800 rounded-lg transition-colors"
                        title="Edit domain"
                      >
                        <Edit2 className="h-4 w-4" />
                      </button>
                      <button
                        onClick={() => handleDelete(domain.name)}
                        className="p-2 bg-blue-200 hover:bg-blue-300 text-blue-800 rounded-lg transition-colors"
                        title="Delete domain"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </div>

                  {/* Subdomains */}
                  {domain.subdomains && domain.subdomains.length > 0 && (
                    <div className="ml-9">
                      <div className="flex items-center gap-2 mb-2">
                        <div className="text-sm font-medium text-gray-600">
                          Subdomains ({domain.subdomains.length}):
                        </div>
                        <button
                          type="button"
                          onClick={() => toggleSubdomainsDropdown(domain.name)}
                          className="p-1 hover:bg-gray-100 rounded transition-colors"
                          title={expandedSubdomains[domain.name] ? "Hide subdomains" : "Show subdomains"}
                        >
                          {expandedSubdomains[domain.name] ? (
                            <ChevronUp className="h-4 w-4 text-gray-500" />
                          ) : (
                            <ChevronDown className="h-4 w-4 text-gray-500" />
                          )}
                        </button>
                      </div>
                      {expandedSubdomains[domain.name] && (
                        <div className="flex flex-wrap gap-2">
                          {domain.subdomains.map((subdomain, idx) => (
                            <span
                              key={idx}
                              className="bg-blue-50 border border-blue-200 text-blue-700 px-3 py-1 rounded-full text-sm"
                            >
                              {subdomain}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </div>

                {/* Edit Form - Rendered inline after the domain being edited */}
                {isEditing && (
                  <div className="bg-white rounded-lg shadow-md p-6 mb-6 border-2 border-blue-300">
                    <h3 className="text-xl font-bold text-gray-800 mb-4">Edit Domain</h3>

                    <form onSubmit={handleSubmit} className="space-y-4">
                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-2">
                          Domain Name *
                        </label>
                        <input
                          type="text"
                          value={formData.name}
                          onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                          className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white placeholder-gray-400"
                          placeholder="e.g., E-commerce, Healthcare, Finance"
                          required
                        />
                      </div>

                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-2">
                          Description
                        </label>
                        <textarea
                          value={formData.description}
                          onChange={(e) => setFormData({ ...formData, description: e.target.value })}
                          rows={3}
                          className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white placeholder-gray-400"
                          placeholder="Brief description of this domain..."
                        />
                      </div>

                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-2">
                          Subdomains
                        </label>
                        <div className="flex gap-2 mb-3">
                          <input
                            type="text"
                            value={newSubdomain}
                            onChange={(e) => setNewSubdomain(e.target.value)}
                            onKeyPress={(e) => e.key === 'Enter' && (e.preventDefault(), addSubdomain())}
                            className="flex-1 px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white placeholder-gray-400"
                            placeholder="Enter subdomain name and press Enter"
                          />
                          <button
                            type="button"
                            onClick={addSubdomain}
                            className="bg-primary text-white px-4 py-2 rounded-lg hover:bg-primary-dark transition-colors"
                          >
                            <Plus className="h-5 w-5" />
                          </button>
                        </div>

                        {formData.subdomains.length > 0 && (
                          <div className="flex flex-wrap gap-2">
                            {formData.subdomains.map((subdomain, idx) => (
                              <div
                                key={idx}
                                className="bg-blue-50 border border-blue-200 px-3 py-1 rounded-full flex items-center gap-2"
                              >
                                <span className="text-sm text-blue-800">{subdomain}</span>
                                <button
                                  type="button"
                                  onClick={() => removeSubdomain(idx)}
                                  className="text-blue-600 hover:text-blue-600 transition-colors"
                                >
                                  <Trash2 className="h-3 w-3" />
                                </button>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>

                      <div className="flex gap-3 pt-4">
                        <button
                          type="submit"
                          disabled={loading}
                          className="flex-1 bg-gradient-to-r from-blue-200 to-blue-300 hover:from-blue-300 hover:to-blue-400 text-blue-800 px-6 py-3 rounded-lg font-medium disabled:opacity-50 disabled:cursor-not-allowed transition-all"
                        >
                          {loading ? (
                            <Loader className="animate-spin h-5 w-5 mx-auto" />
                          ) : (
                            'Update Domain'
                          )}
                        </button>
                        <button
                          type="button"
                          onClick={resetForm}
                          className="px-6 py-3 border-2 border-gray-300 text-gray-700 rounded-lg font-medium hover:bg-gray-50 transition-colors"
                        >
                          Cancel
                        </button>
                      </div>
                    </form>
                  </div>
                )}
              </React.Fragment>
            )
          })
        )}
      </div>

      {/* Stats */}
      {domains.length > 0 && (
        <div className="mt-6 bg-gradient-to-r from-blue-50 to-purple-50 border border-blue-200 rounded-lg p-6">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-center">
            <div>
              <div className="text-3xl font-bold text-blue-700">{domains.length}</div>
              <div className="text-sm text-blue-600 font-medium">Total Domains</div>
            </div>
            <div>
              <div className="text-3xl font-bold text-purple-700">
                {domains.reduce((sum, d) => sum + (d.subdomains?.length || 0), 0)}
              </div>
              <div className="text-sm text-purple-600 font-medium">Total Subdomains</div>
            </div>
            <div>
              <div className="text-3xl font-bold text-green-700">
                {Math.round(domains.reduce((sum, d) => sum + (d.subdomains?.length || 0), 0) / domains.length) || 0}
              </div>
              <div className="text-sm text-green-600 font-medium">Avg. Subdomains/Domain</div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

export default DomainManagement
