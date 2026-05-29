import { AlertCircle, CheckCircle, Edit, Loader, Trash2, UserPlus } from 'lucide-react'
import React, { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { apiService } from '../../services/api'
import logger from '../../utils/logger'

function AdminManagement() {
  const queryClient = useQueryClient()
  const [showAddForm, setShowAddForm] = useState(false)
  const [editingUser, setEditingUser] = useState(null)
  const [newAdmin, setNewAdmin] = useState({
    username: '',
    password: '',
    email: '',
    role: 'user'
  })
  const [message, setMessage] = useState({ type: '', text: '' })

  const { data, isLoading: loading, error } = useQuery({
    queryKey: ['admins'],
    queryFn: () => apiService.getAdmins(),
    select: (response) => response.users || [],
    retry: false,
  })
  const admins = data ?? []

  const currentUserRole = localStorage.getItem('userRole') || 'user'
  const isAdmin = currentUserRole === 'admin'

  const addMutation = useMutation({
    mutationFn: (payload) => {
      logger.info('Adding admin user', { username: payload.username, role: payload.role }, { component: 'AdminManagement.jsx', action: 'addAdmin' })
      return apiService.addAdmin(payload)
    },
    onSuccess: (_, payload) => {
      logger.info('Admin user added successfully', { username: payload.username }, { component: 'AdminManagement.jsx', action: 'addAdmin' })
      queryClient.invalidateQueries({ queryKey: ['admins'] })
      logger.info('[UI] SUCCESS', { message: String('User added successfully!') }, { component: 'AdminManagement.jsx' })
      setMessage({ type: 'success', text: 'User added successfully!' })
      setNewAdmin({ username: '', password: '', email: '', role: 'user' })
      setShowAddForm(false)
    },
    onError: (error) => {
      const errorMessage = error.response?.data?.detail || 'Failed to add user'
      logger.error('Failed to add admin user', { error: errorMessage }, { component: 'AdminManagement.jsx', action: 'addAdmin' })
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'AdminManagement.jsx' })
      setMessage({ type: 'error', text: errorMessage })
    },
  })

  const updateMutation = useMutation({
    mutationFn: ({ username, data }) => {
      logger.info('Updating admin user', { username }, { component: 'AdminManagement.jsx', action: 'updateAdmin' })
      return apiService.updateAdmin(username, data)
    },
    onSuccess: (_, { username }) => {
      logger.info('Admin user updated successfully', { username }, { component: 'AdminManagement.jsx', action: 'updateAdmin' })
      queryClient.invalidateQueries({ queryKey: ['admins'] })
      logger.info('[UI] SUCCESS', { message: String('User updated successfully!') }, { component: 'AdminManagement.jsx' })
      setMessage({ type: 'success', text: 'User updated successfully!' })
      setEditingUser(null)
    },
    onError: (error) => {
      const errorMessage = error.response?.data?.detail || 'Failed to update user'
      logger.error('Failed to update admin user', { error: errorMessage }, { component: 'AdminManagement.jsx', action: 'updateAdmin' })
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'AdminManagement.jsx' })
      setMessage({ type: 'error', text: errorMessage })
    },
  })

  const deleteMutation = useMutation({
    mutationFn: (username) => {
      logger.info('Deleting admin user', { username }, { component: 'AdminManagement.jsx', action: 'deleteAdmin' })
      return apiService.deleteAdmin(username)
    },
    onSuccess: (_, username) => {
      logger.info('Admin user deleted successfully', { username }, { component: 'AdminManagement.jsx', action: 'deleteAdmin' })
      queryClient.invalidateQueries({ queryKey: ['admins'] })
      logger.info('[UI] SUCCESS', { message: String('User deleted successfully!') }, { component: 'AdminManagement.jsx' })
      setMessage({ type: 'success', text: 'User deleted successfully!' })
    },
    onError: (error) => {
      const errorMessage = error.response?.data?.detail || 'Failed to delete user'
      logger.error('Failed to delete admin user', { error: errorMessage }, { component: 'AdminManagement.jsx', action: 'deleteAdmin' })
      logger.error('[UI] ERROR', { message: String(errorMessage) }, { component: 'AdminManagement.jsx' })
      setMessage({ type: 'error', text: errorMessage })
    },
  })

  const handleAddAdmin = (e) => {
    e.preventDefault()
    setMessage({ type: '', text: '' })
    addMutation.mutate(newAdmin)
  }

  const handleUpdateAdmin = (e) => {
    e.preventDefault()
    setMessage({ type: '', text: '' })
    const updateData = {
      email: editingUser.email,
      role: editingUser.role
    }
    if (editingUser.password) {
      updateData.password = editingUser.password
    }
    updateMutation.mutate({ username: editingUser.username, data: updateData })
  }

  const handleDelete = (username) => {
    if (!confirm(`Are you sure you want to delete user: ${username}?`)) return
    setMessage({ type: '', text: '' })
    deleteMutation.mutate(username)
  }

  const startEdit = (admin) => {
    setEditingUser({ ...admin, password: '' })
    setShowAddForm(false)
  }

  if (error) {
    const is403 = error?.response?.status === 403
    return (
      <div className="max-w-6xl mx-auto">
        <h2 className="text-3xl font-bold text-gray-800 mb-2">User Management</h2>
        <p className="text-gray-600 mb-6">Manage authentication users</p>
        <div className="bg-red-50 border-l-4 border-red-400 p-6 rounded-lg">
          <div className="flex items-start">
            <AlertCircle className="h-6 w-6 text-red-400 mt-0.5" />
            <div className="ml-3">
              <h3 className="text-lg font-semibold text-red-800">
                {is403 ? 'Access Denied' : 'Error Loading Users'}
              </h3>
              <p className="mt-2 text-sm text-red-700">
                {is403
                  ? 'You do not have permission to access this page. Only administrators can manage users.'
                  : error?.response?.data?.detail || 'Failed to load user data. Please try again later.'}
              </p>
            </div>
          </div>
        </div>
      </div>
    )
  }

  if (loading) {
    return (
      <div className="max-w-6xl mx-auto">
        <div className="flex items-center justify-center py-20">
          <Loader className="animate-spin h-8 w-8 text-primary" />
        </div>
      </div>
    )
  }

  return (
    <div className="max-w-6xl mx-auto">
      <h2 className="text-3xl font-bold text-gray-800 mb-2">User Management</h2>
      <p className="text-gray-600 mb-6">Manage authentication users</p>

      {message.text && (
        <div className={`mb-6 border-l-4 p-4 ${message.type === 'success' ? 'bg-green-50 border-green-400' : 'bg-red-50 border-red-400'}`}>
          <div className="flex">
            {message.type === 'success' ? (
              <CheckCircle className="h-5 w-5 text-green-400" />
            ) : (
              <AlertCircle className="h-5 w-5 text-red-400" />
            )}
            <p className={`ml-3 text-sm ${message.type === 'success' ? 'text-green-700' : 'text-red-700'}`}>
              {message.text}
            </p>
          </div>
        </div>
      )}

      <div className="bg-white rounded-lg shadow-md p-6">
        <div className="flex justify-between items-center mb-6">
          <h3 className="text-lg font-semibold text-gray-800">Users</h3>
          {isAdmin && (
            <button
              onClick={() => {
                setShowAddForm(!showAddForm)
                setEditingUser(null)
              }}
              className="bg-gradient-to-r from-blue-200 to-blue-300 hover:from-blue-300 hover:to-blue-400 text-blue-800 px-4 py-2 rounded-lg font-medium transition-colors flex items-center"
            >
              <UserPlus className="w-4 h-4 mr-2" />
              Add User
            </button>
          )}
        </div>

        {showAddForm && (
          <form onSubmit={handleAddAdmin} className="mb-6 p-4 bg-gray-50 rounded-lg">
            <div className="grid grid-cols-2 gap-4">
              <input
                type="text"
                placeholder="Username"
                className="px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white placeholder-gray-400"
                value={newAdmin.username}
                onChange={(e) => setNewAdmin({ ...newAdmin, username: e.target.value })}
                required
              />
              <input
                type="password"
                placeholder="Password"
                className="px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white placeholder-gray-400"
                value={newAdmin.password}
                onChange={(e) => setNewAdmin({ ...newAdmin, password: e.target.value })}
                required
              />
              <input
                type="email"
                placeholder="Email"
                className="px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white placeholder-gray-400"
                value={newAdmin.email}
                onChange={(e) => setNewAdmin({ ...newAdmin, email: e.target.value })}
              />
              <select
                className="px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white"
                value={newAdmin.role}
                onChange={(e) => setNewAdmin({ ...newAdmin, role: e.target.value })}
              >
                <option value="user">User</option>
                <option value="admin">Admin</option>
              </select>
            </div>
            <div className="mt-4 flex gap-4">
              <button
                type="submit"
                className="flex-1 bg-green-500 hover:bg-green-600 text-white px-4 py-2 rounded-lg font-medium transition-colors"
              >
                Add User
              </button>
              <button
                type="button"
                onClick={() => setShowAddForm(false)}
                className="flex-1 bg-gray-500 hover:bg-gray-600 text-white px-4 py-2 rounded-lg font-medium transition-colors"
              >
                Cancel
              </button>
            </div>
          </form>
        )}

        {editingUser && (
          <form onSubmit={handleUpdateAdmin} className="mb-6 p-4 bg-blue-50 rounded-lg">
            <h4 className="text-md font-semibold text-gray-700 mb-3">Edit User: {editingUser.username}</h4>
            <div className="grid grid-cols-2 gap-4">
              <input
                type="password"
                placeholder="New Password (leave blank to keep current)"
                className="px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white placeholder-gray-400"
                value={editingUser.password}
                onChange={(e) => setEditingUser({ ...editingUser, password: e.target.value })}
              />
              <input
                type="email"
                placeholder="Email"
                className="px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white placeholder-gray-400"
                value={editingUser.email}
                onChange={(e) => setEditingUser({ ...editingUser, email: e.target.value })}
              />
              <select
                className="px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary focus:border-transparent text-gray-900 bg-white"
                value={editingUser.role}
                onChange={(e) => setEditingUser({ ...editingUser, role: e.target.value })}
              >
                <option value="user">User</option>
                <option value="admin">Admin</option>
              </select>
            </div>
            <div className="mt-4 flex gap-4">
              <button
                type="submit"
                className="flex-1 bg-blue-500 hover:bg-blue-600 text-white px-4 py-2 rounded-lg font-medium transition-colors"
              >
                Update User
              </button>
              <button
                type="button"
                onClick={() => setEditingUser(null)}
                className="flex-1 bg-gray-500 hover:bg-gray-600 text-white px-4 py-2 rounded-lg font-medium transition-colors"
              >
                Cancel
              </button>
            </div>
          </form>
        )}

        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-gray-200">
            <thead className="bg-gray-50">
              <tr>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Username
                </th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Email
                </th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Role
                </th>
                <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase tracking-wider">
                  Actions
                </th>
              </tr>
            </thead>
            <tbody className="bg-white divide-y divide-gray-200">
              {admins.length === 0 ? (
                <tr>
                  <td colSpan="4" className="px-6 py-8 text-center text-gray-500">
                    No users found
                  </td>
                </tr>
              ) : (
                admins.map((admin) => (
                  <tr key={admin.username}>
                    <td className="px-6 py-4 whitespace-nowrap text-sm font-medium text-gray-900">
                      {admin.username}
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                      {admin.email || 'N/A'}
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                      <span className={`px-2 py-1 rounded-full text-xs ${admin.role === 'admin' ? 'bg-purple-100 text-purple-800' : 'bg-gray-100 text-gray-800'}`}>
                        {admin.role}
                      </span>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap text-right text-sm font-medium">
                      {isAdmin && (
                        <>
                          <button
                            onClick={() => startEdit(admin)}
                            className="text-blue-600 hover:text-blue-900 transition-colors mr-3"
                          >
                            <Edit className="w-4 h-4 inline" />
                          </button>
                          <button
                            onClick={() => handleDelete(admin.username)}
                            className="text-red-600 hover:text-red-900 transition-colors"
                          >
                            <Trash2 className="w-4 h-4 inline" />
                          </button>
                        </>
                      )}
                      {!isAdmin && <span className="text-gray-400 text-xs">View only</span>}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}

export default AdminManagement

