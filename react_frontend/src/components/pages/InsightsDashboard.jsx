import { useState, useEffect, useCallback } from 'react'
import {
    BarChart3,
    TrendingUp,
    FileText,
    Code,
    Calendar,
    RefreshCw,
    Filter,
    Activity,
    Zap,
    Clock,
    ArrowUpRight,
    Layers,
    Target,
    GitBranch
} from 'lucide-react'

const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:9000'

function InsightsDashboard() {
    const [loading, setLoading] = useState(true)
    const [error, setError] = useState(null)
    const [dashboardData, setDashboardData] = useState(null)
    const [periodDays, setPeriodDays] = useState(30)
    const [refreshing, setRefreshing] = useState(false)

    const fetchDashboardData = useCallback(async () => {
        try {
            setRefreshing(true)
            const response = await fetch(`${API_BASE}/api/insights/dashboard?days=${periodDays}`, {
                credentials: 'include'
            })

            if (!response.ok) {
                throw new Error('Failed to fetch insights data')
            }

            const data = await response.json()
            if (data.success) {
                setDashboardData(data.data)
                setError(null)
            } else {
                throw new Error(data.message || 'Failed to load insights')
            }
        } catch (err) {
            setError(err.message)
        } finally {
            setLoading(false)
            setRefreshing(false)
        }
    }, [periodDays])

    useEffect(() => {
        fetchDashboardData()
    }, [fetchDashboardData])

    const formatNumber = (num) => {
        if (num >= 1000000) return (num / 1000000).toFixed(1) + 'M'
        if (num >= 1000) return (num / 1000).toFixed(1) + 'K'
        return num?.toString() || '0'
    }

    const formatDate = (dateStr) => {
        if (!dateStr) return 'N/A'
        const date = new Date(dateStr)
        return date.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })
    }

    if (loading) {
        return (
            <div className="min-h-screen bg-gray-50 flex items-center justify-center">
                <div className="text-center">
                    <div className="animate-spin rounded-full h-12 w-12 border-4 border-red-300 border-t-red-500 mx-auto mb-4"></div>
                    <p className="text-gray-600">Loading Dashboard...</p>
                </div>
            </div>
        )
    }

    if (error) {
        return (
            <div className="min-h-screen bg-gray-50 flex items-center justify-center">
                <div className="text-center bg-white p-8 rounded-xl shadow-md max-w-md border border-gray-100">
                    <div className="w-14 h-14 bg-red-100 rounded-full flex items-center justify-center mx-auto mb-4">
                        <BarChart3 className="w-7 h-7 text-red-500" />
                    </div>
                    <h2 className="text-lg font-semibold text-gray-800 mb-2">Unable to Load Dashboard</h2>
                    <p className="text-gray-500 text-sm mb-4">{error}</p>
                    <button
                        onClick={fetchDashboardData}
                        className="px-5 py-2 bg-red-400 hover:bg-red-500 text-white rounded-lg transition-colors text-sm font-medium"
                    >
                        Try Again
                    </button>
                </div>
            </div>
        )
    }

    const { summary = {}, all_time = {}, trends = [], domains = [], recent_activities = [] } = dashboardData || {}
    const sourceData = summary?.by_source || {}
    const scriptsData = all_time?.scripts_by_framework || summary?.scripts || {}
    const totalScripts = Object.values(scriptsData).reduce((a, b) => a + b, 0)

    const sourceColors = {
        paste: { bg: 'bg-blue-50', text: 'text-blue-600', bar: 'bg-blue-500', icon: 'bg-blue-500' },
        upload: { bg: 'bg-emerald-50', text: 'text-emerald-600', bar: 'bg-emerald-500', icon: 'bg-emerald-500' },
        jira: { bg: 'bg-purple-50', text: 'text-purple-600', bar: 'bg-purple-500', icon: 'bg-purple-500' },
        amplified: { bg: 'bg-amber-50', text: 'text-amber-600', bar: 'bg-amber-500', icon: 'bg-amber-500' }
    }

    const frameworkColors = {
        selenium: 'bg-green-500',
        playwright: 'bg-teal-500',
        cypress: 'bg-gray-700',
        appium: 'bg-purple-600',
        qaf: 'bg-red-400',
        manual: 'bg-slate-500'
    }

    return (
        <div className="min-h-screen bg-gray-50 overflow-auto">
            <div className="p-6 max-w-7xl mx-auto">
                <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between mb-6">
                    <div>
                        <h1 className="text-2xl font-bold text-gray-800">Dashboard</h1>
                        <p className="text-gray-500 text-sm mt-0.5">Track your test case generation and automation metrics</p>
                    </div>

                    <div className="flex items-center gap-2 mt-4 sm:mt-0">
                        <div className="flex items-center gap-2 bg-white rounded-lg px-3 py-1.5 shadow-sm border border-gray-200">
                            <Filter className="w-4 h-4 text-gray-400" />
                            <select
                                value={periodDays}
                                onChange={(e) => setPeriodDays(Number(e.target.value))}
                                className="text-sm text-gray-600 bg-transparent border-none focus:outline-none cursor-pointer"
                            >
                                <option value={7}>Last 7 days</option>
                                <option value={30}>Last 30 days</option>
                                <option value={90}>Last 90 days</option>
                                <option value={365}>Last year</option>
                            </select>
                        </div>

                        <button
                            onClick={fetchDashboardData}
                            disabled={refreshing}
                            className="flex items-center gap-1.5 px-3 py-1.5 bg-white rounded-lg shadow-sm border border-gray-200 hover:bg-gray-50 transition-colors disabled:opacity-50"
                        >
                            <RefreshCw className={`w-4 h-4 text-gray-500 ${refreshing ? 'animate-spin' : ''}`} />
                            <span className="text-sm text-gray-600">Refresh</span>
                        </button>
                    </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
                    <div className="bg-white rounded-xl p-5 shadow-sm border border-gray-100 hover:shadow-md transition-shadow">
                        <div className="flex items-start justify-between">
                            <div>
                                <p className="text-gray-500 text-xs font-medium uppercase tracking-wide">Test Cases</p>
                                <p className="text-3xl font-bold text-gray-800 mt-1">{formatNumber(summary?.total_test_cases || 0)}</p>
                                <p className="text-xs text-gray-400 mt-1">All time: {formatNumber(all_time?.total_test_cases || 0)}</p>
                            </div>
                            <div className="w-10 h-10 bg-red-100 rounded-lg flex items-center justify-center">
                                <FileText className="w-5 h-5 text-red-500" />
                            </div>
                        </div>
                    </div>

                    <div className="bg-white rounded-xl p-5 shadow-sm border border-gray-100 hover:shadow-md transition-shadow">
                        <div className="flex items-start justify-between">
                            <div>
                                <p className="text-gray-500 text-xs font-medium uppercase tracking-wide">Automation Scripts</p>
                                <p className="text-3xl font-bold text-gray-800 mt-1">{formatNumber(totalScripts)}</p>
                                <p className="text-xs text-gray-400 mt-1">All time: {formatNumber(all_time?.total_scripts || 0)}</p>
                            </div>
                            <div className="w-10 h-10 bg-emerald-100 rounded-lg flex items-center justify-center">
                                <Code className="w-5 h-5 text-emerald-500" />
                            </div>
                        </div>
                    </div>

                    <div className="bg-white rounded-xl p-5 shadow-sm border border-gray-100 hover:shadow-md transition-shadow">
                        <div className="flex items-start justify-between">
                            <div>
                                <p className="text-gray-500 text-xs font-medium uppercase tracking-wide">Active Days</p>
                                <p className="text-3xl font-bold text-gray-800 mt-1">{all_time?.active_days || 0}</p>
                                <p className="text-xs text-gray-400 mt-1">Since: {formatDate(all_time?.first_activity_date)}</p>
                            </div>
                            <div className="w-10 h-10 bg-purple-100 rounded-lg flex items-center justify-center">
                                <Calendar className="w-5 h-5 text-purple-500" />
                            </div>
                        </div>
                    </div>

                    <div className="bg-white rounded-xl p-5 shadow-sm border border-gray-100 hover:shadow-md transition-shadow">
                        <div className="flex items-start justify-between">
                            <div>
                                <p className="text-gray-500 text-xs font-medium uppercase tracking-wide">Daily Average</p>
                                <p className="text-3xl font-bold text-gray-800 mt-1">
                                    {all_time?.active_days > 0
                                        ? Math.round((all_time?.total_test_cases || 0) / all_time.active_days)
                                        : 0}
                                </p>
                                <p className="text-xs text-gray-400 mt-1">test cases per day</p>
                            </div>
                            <div className="w-10 h-10 bg-amber-100 rounded-lg flex items-center justify-center">
                                <TrendingUp className="w-5 h-5 text-amber-500" />
                            </div>
                        </div>
                    </div>
                </div>

                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 mb-6">
                    <div className="bg-white rounded-xl p-5 shadow-sm border border-gray-100">
                        <div className="flex items-center justify-between mb-4">
                            <div className="flex items-center gap-2">
                                <Target className="w-4 h-4 text-gray-400" />
                                <h2 className="text-sm font-semibold text-gray-700">Generation by Source</h2>
                            </div>
                        </div>

                        <div className="space-y-3">
                            {['paste', 'upload', 'jira', 'amplified'].map((source) => {
                                const count = sourceData[source] || 0
                                const total = Object.values(sourceData).reduce((a, b) => a + b, 0)
                                const percentage = total > 0 ? Math.round((count / total) * 100) : 0
                                const colors = sourceColors[source]

                                return (
                                    <div key={source} className="flex items-center gap-3">
                                        <div className={`w-2 h-2 rounded-full ${colors.icon}`}></div>
                                        <span className="text-sm text-gray-600 capitalize w-20">{source}</span>
                                        <div className="flex-1 h-2 bg-gray-100 rounded-full overflow-hidden">
                                            <div
                                                className={`h-full ${colors.bar} transition-all duration-500 rounded-full`}
                                                style={{ width: `${percentage}%` }}
                                            ></div>
                                        </div>
                                        <span className="text-sm font-medium text-gray-700 w-12 text-right">{formatNumber(count)}</span>
                                        <span className="text-xs text-gray-400 w-10">({percentage}%)</span>
                                    </div>
                                )
                            })}
                        </div>
                    </div>

                    <div className="bg-white rounded-xl p-5 shadow-sm border border-gray-100">
                        <div className="flex items-center justify-between mb-4">
                            <div className="flex items-center gap-2">
                                <GitBranch className="w-4 h-4 text-gray-400" />
                                <h2 className="text-sm font-semibold text-gray-700">Scripts by Framework</h2>
                            </div>
                        </div>

                        <div className="grid grid-cols-3 gap-3">
                            {['selenium', 'playwright', 'cypress', 'appium', 'qaf', 'manual'].map((framework) => {
                                const count = scriptsData[framework] || 0
                                return (
                                    <div
                                        key={framework}
                                        className="bg-gray-50 rounded-lg p-3 text-center hover:bg-gray-100 transition-colors"
                                    >
                                        <div className={`w-2 h-2 rounded-full ${frameworkColors[framework]} mx-auto mb-2`}></div>
                                        <p className="text-lg font-bold text-gray-800">{formatNumber(count)}</p>
                                        <p className="text-xs text-gray-500 capitalize">{framework}</p>
                                    </div>
                                )
                            })}
                        </div>
                    </div>
                </div>

                <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 mb-6">
                    <div className="lg:col-span-2 bg-white rounded-xl p-5 shadow-sm border border-gray-100">
                        <div className="flex items-center justify-between mb-4">
                            <div className="flex items-center gap-2">
                                <BarChart3 className="w-4 h-4 text-gray-400" />
                                <h2 className="text-sm font-semibold text-gray-700">Daily Trends</h2>
                            </div>
                        </div>

                        {trends.length > 0 ? (
                            <div className="h-48 flex items-end gap-1 pt-4">
                                {trends.slice(-14).map((day) => {
                                    const maxCount = Math.max(...trends.map(t => t.test_cases), 1)
                                    const height = (day.test_cases / maxCount) * 100

                                    return (
                                        <div
                                            key={day.date}
                                            className="flex-1 flex flex-col items-center group"
                                        >
                                            <div className="relative w-full mb-2" style={{ height: '140px' }}>
                                                <div
                                                    className="absolute bottom-0 w-full bg-red-400 hover:bg-red-500 rounded-t transition-all duration-300"
                                                    style={{ height: `${Math.max(height, 3)}%`, minHeight: '3px' }}
                                                ></div>
                                                <div className="absolute -top-6 left-1/2 transform -translate-x-1/2 bg-gray-800 text-white text-xs px-2 py-1 rounded opacity-0 group-hover:opacity-100 transition-opacity whitespace-nowrap z-10">
                                                    {day.test_cases} tests
                                                </div>
                                            </div>
                                            <span className="text-[10px] text-gray-400 mt-1">
                                                {new Date(day.date).toLocaleDateString('en-US', { day: 'numeric' })}
                                            </span>
                                        </div>
                                    )
                                })}
                            </div>
                        ) : (
                            <div className="h-48 flex items-center justify-center text-gray-400">
                                <div className="text-center">
                                    <BarChart3 className="w-10 h-10 mx-auto mb-2 text-gray-300" />
                                    <p className="text-sm">No trend data available</p>
                                </div>
                            </div>
                        )}
                    </div>

                    <div className="bg-white rounded-xl p-5 shadow-sm border border-gray-100">
                        <div className="flex items-center justify-between mb-4">
                            <div className="flex items-center gap-2">
                                <Activity className="w-4 h-4 text-gray-400" />
                                <h2 className="text-sm font-semibold text-gray-700">Recent Activity</h2>
                            </div>
                        </div>

                        <div className="space-y-3 max-h-48 overflow-y-auto">
                            {recent_activities.length > 0 ? (
                                recent_activities.slice(0, 6).map((activity, index) => (
                                    <div
                                        key={index}
                                        className="flex items-center gap-3 p-2 rounded-lg hover:bg-gray-50 transition-colors"
                                    >
                                        <div className={`w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0 ${activity.type === 'test_case_generation'
                                            ? 'bg-red-100'
                                            : 'bg-emerald-100'
                                            }`}>
                                            {activity.type === 'test_case_generation'
                                                ? <FileText className="w-4 h-4 text-red-500" />
                                                : <Code className="w-4 h-4 text-emerald-500" />
                                            }
                                        </div>
                                        <div className="flex-1 min-w-0">
                                            <p className="text-sm font-medium text-gray-700 truncate">
                                                {activity.count} {activity.type === 'test_case_generation' ? 'test cases' : 'scripts'}
                                            </p>
                                            <p className="text-xs text-gray-400 capitalize truncate">
                                                via {activity.detail}
                                            </p>
                                        </div>
                                        <div className="flex items-center text-xs text-gray-400">
                                            <Clock className="w-3 h-3 mr-1" />
                                            {new Date(activity.timestamp).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}
                                        </div>
                                    </div>
                                ))
                            ) : (
                                <div className="h-full flex items-center justify-center text-gray-400 py-8">
                                    <div className="text-center">
                                        <Activity className="w-10 h-10 mx-auto mb-2 text-gray-300" />
                                        <p className="text-sm">No recent activity</p>
                                    </div>
                                </div>
                            )}
                        </div>
                    </div>
                </div>

                {domains.length > 0 && (
                    <div className="bg-white rounded-xl p-5 shadow-sm border border-gray-100 mb-6">
                        <div className="flex items-center justify-between mb-4">
                            <div className="flex items-center gap-2">
                                <Layers className="w-4 h-4 text-gray-400" />
                                <h2 className="text-sm font-semibold text-gray-700">Top Domains</h2>
                            </div>
                        </div>

                        <div className="flex flex-wrap gap-2">
                            {domains.slice(0, 8).map((item, index) => (
                                <div
                                    key={item.domain}
                                    className="flex items-center gap-2 px-3 py-1.5 bg-gray-50 rounded-full hover:bg-gray-100 transition-colors"
                                >
                                    <span className="text-sm text-gray-600">{item.domain}</span>
                                    <span className="text-xs font-medium text-red-500 bg-red-50 px-1.5 py-0.5 rounded-full">
                                        {formatNumber(item.count)}
                                    </span>
                                </div>
                            ))}
                        </div>
                    </div>
                )}

                <div className="text-center text-xs text-gray-400 py-2">
                    Last updated: {new Date().toLocaleTimeString()}
                </div>
            </div>
        </div>
    )
}

export default InsightsDashboard
