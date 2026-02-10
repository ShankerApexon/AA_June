import { useState, useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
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
    ArrowDownRight,
    Layers,
    Target,
    GitBranch,
    Users,
    Cpu,
    ThumbsUp,
    Copy,
    Sparkles,
    PieChart
} from 'lucide-react'
import { API_BASE_URL } from '../../config'

const API_BASE = API_BASE_URL

function DonutChart({ data, size = 160, strokeWidth = 28, colors }) {
    const total = Object.values(data).reduce((a, b) => a + b, 0)
    if (total === 0) {
        return (
            <div className="flex items-center justify-center" style={{ width: size, height: size }}>
                <div className="text-gray-300 text-sm">No data</div>
            </div>
        )
    }

    const radius = (size - strokeWidth) / 2
    const circumference = 2 * Math.PI * radius
    const cx = size / 2
    const cy = size / 2
    let cumulativeOffset = 0
    const entries = Object.entries(data)

    return (
        <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`}>
            {entries.map(([key, value], index) => {
                const percentage = value / total
                const dashLength = circumference * percentage
                const dashGap = circumference - dashLength
                const offset = -cumulativeOffset * circumference
                cumulativeOffset += percentage

                return (
                    <circle
                        key={key}
                        cx={cx}
                        cy={cy}
                        r={radius}
                        fill="none"
                        stroke={colors[index % colors.length]}
                        strokeWidth={strokeWidth}
                        strokeDasharray={`${dashLength} ${dashGap}`}
                        strokeDashoffset={offset}
                        transform={`rotate(-90 ${cx} ${cy})`}
                        style={{ transition: 'stroke-dasharray 0.6s ease, stroke-dashoffset 0.6s ease' }}
                    />
                )
            })}
            <text x={cx} y={cy - 6} textAnchor="middle" className="fill-gray-700 text-lg font-bold">{total}</text>
            <text x={cx} y={cy + 12} textAnchor="middle" className="fill-gray-400 text-[10px]">Total</text>
        </svg>
    )
}

function MiniBarChart({ data, maxHeight = 100 }) {
    if (!data || data.length === 0) {
        return (
            <div className="flex items-center justify-center h-32 text-gray-300 text-sm">
                No data available
            </div>
        )
    }

    const maxVal = Math.max(...data.map(d => Math.max(d.generated || 0, d.fit_for_purpose || 0)), 1)

    return (
        <div className="flex items-end gap-1 pt-4" style={{ height: `${maxHeight + 30}px` }}>
            {data.slice(-10).map((item, index) => {
                const genH = ((item.generated || 0) / maxVal) * maxHeight
                const fitH = ((item.fit_for_purpose || 0) / maxVal) * maxHeight

                return (
                    <div key={item.date || index} className="flex-1 flex flex-col items-center group">
                        <div className="flex gap-0.5 items-end" style={{ height: `${maxHeight}px` }}>
                            <div
                                className="flex-1 bg-indigo-400 rounded-t transition-all duration-500 min-w-[6px] group-hover:bg-indigo-500"
                                style={{ height: `${Math.max(genH, 2)}px` }}
                            ></div>
                            <div
                                className="flex-1 bg-emerald-400 rounded-t transition-all duration-500 min-w-[6px] group-hover:bg-emerald-500"
                                style={{ height: `${Math.max(fitH, 2)}px` }}
                            ></div>
                        </div>
                        <span className="text-[9px] text-gray-400 mt-1">
                            {item.date ? new Date(item.date).toLocaleDateString('en-US', { day: 'numeric' }) : ''}
                        </span>
                        <div className="absolute -top-8 left-1/2 transform -translate-x-1/2 bg-gray-800 text-white text-[10px] px-2 py-1 rounded opacity-0 group-hover:opacity-100 transition-opacity whitespace-nowrap z-20 pointer-events-none">
                            Gen: {item.generated || 0} | Fit: {item.fit_for_purpose || 0}
                        </div>
                    </div>
                )
            })}
        </div>
    )
}

function HistoricalTrendLine({ data, height = 120 }) {
    if (!data || data.length < 2) {
        return (
            <div className="flex items-center justify-center text-gray-300 text-sm" style={{ height }}>
                Not enough data
            </div>
        )
    }

    const sliced = data.slice(-14)
    const maxVal = Math.max(...sliced.map(d => d.test_cases || 0), 1)
    const w = 280
    const h = height
    const padding = 10

    const points = sliced.map((d, i) => {
        const x = padding + (i / (sliced.length - 1)) * (w - padding * 2)
        const y = h - padding - ((d.test_cases || 0) / maxVal) * (h - padding * 2)
        return `${x},${y}`
    })

    const areaPoints = [
        `${padding},${h - padding}`,
        ...points,
        `${padding + ((sliced.length - 1) / (sliced.length - 1)) * (w - padding * 2)},${h - padding}`
    ]

    return (
        <svg viewBox={`0 0 ${w} ${h}`} className="w-full" style={{ height }}>
            <defs>
                <linearGradient id="trendGradient" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#ef4444" stopOpacity="0.3" />
                    <stop offset="100%" stopColor="#ef4444" stopOpacity="0.02" />
                </linearGradient>
            </defs>
            <polygon
                points={areaPoints.join(' ')}
                fill="url(#trendGradient)"
            />
            <polyline
                points={points.join(' ')}
                fill="none"
                stroke="#ef4444"
                strokeWidth="2.5"
                strokeLinecap="round"
                strokeLinejoin="round"
                style={{ filter: 'drop-shadow(0 1px 2px rgba(239, 68, 68, 0.3))' }}
            />
            {sliced.map((d, i) => {
                const x = padding + (i / (sliced.length - 1)) * (w - padding * 2)
                const y = h - padding - ((d.test_cases || 0) / maxVal) * (h - padding * 2)
                return (
                    <circle key={i} cx={x} cy={y} r="3" fill="#ef4444" stroke="white" strokeWidth="1.5" />
                )
            })}
            <text x={padding} y={h - 1} className="fill-gray-400 text-[8px]">
                {sliced[0]?.date ? new Date(sliced[0].date).toLocaleDateString('en-US', { month: 'short', day: 'numeric' }) : ''}
            </text>
            <text x={w - padding} y={h - 1} textAnchor="end" className="fill-gray-400 text-[8px]">
                {sliced[sliced.length - 1]?.date ? new Date(sliced[sliced.length - 1].date).toLocaleDateString('en-US', { month: 'short', day: 'numeric' }) : ''}
            </text>
        </svg>
    )
}

function DeltaBadge({ current, previous }) {
    if (!previous || previous === 0) return null
    const delta = current - previous
    const isPositive = delta >= 0

    return (
        <span className={`inline-flex items-center gap-0.5 text-xs font-medium px-1.5 py-0.5 rounded-full ${isPositive ? 'bg-emerald-50 text-emerald-600' : 'bg-red-50 text-red-500'}`}>
            {isPositive ? <ArrowUpRight className="w-3 h-3" /> : <ArrowDownRight className="w-3 h-3" />}
            {Math.abs(delta)}
        </span>
    )
}

function InsightsDashboard() {
    const [periodDays, setPeriodDays] = useState(30)

    const { data: dashboardData, isLoading: loading, error, refetch, isFetching: refreshing } = useQuery({
        queryKey: ['insights-dashboard', periodDays],
        queryFn: async () => {
            const response = await fetch(`${API_BASE}/api/insights/dashboard?days=${periodDays}`, {
                credentials: 'include'
            })
            if (!response.ok) throw new Error('Failed to fetch insights data')
            const data = await response.json()
            if (!data.success) throw new Error(data.message || 'Failed to load insights')
            return data.data
        },
    })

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

    const testingTypeColors = useMemo(() => ['#6366f1', '#f59e0b', '#10b981'], [])
    const platformColors = useMemo(() => ['#10b981', '#06b6d4', '#64748b', '#8b5cf6'], [])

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
                    <div className="text-gray-500 text-sm mb-4">{error?.message ?? error}</div>
                    <button
                        onClick={() => refetch()}
                        className="px-5 py-2 bg-red-400 hover:bg-red-500 text-white rounded-lg transition-colors text-sm font-medium"
                    >
                        Try Again
                    </button>
                </div>
            </div>
        )
    }

    const {
        summary = {},
        all_time = {},
        trends = [],
        domains = [],
        recent_activities = [],
        adoption_trends = {},
        tc_gen_vs_fit = [],
        scripts_by_testing_type = {},
        scripts_by_platform = {},
        optimization_stats = {},
        user_stats = {},
        llm_stats = {},
        satisfaction_stats = {}
    } = dashboardData || {}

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
        manual: 'bg-slate-500',
        existing_artifacts: 'bg-pink-500'
    }

    const weekDays = ['M', 'T', 'W', 'T', 'F', 'S', 'S']
    const today = new Date().getDay()
    const adjustedToday = today === 0 ? 6 : today - 1

    return (
        <div className="min-h-screen bg-gray-50 overflow-auto">
            <div className="p-6 max-w-7xl mx-auto">
                <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between mb-6">
                    <div>
                        <h1 className="text-3xl font-bold text-gray-800">AssureAlpha Usage Dashboard</h1>
                        <div className="text-gray-500 text-sm mt-0.5">Track your test case generation and automation metrics</div>
                    </div>

                    <div className="flex items-center gap-3 mt-4 sm:mt-0">
                        <div className="flex gap-1 bg-white rounded-lg px-2 py-1.5 shadow-sm border border-gray-200">
                            {weekDays.map((day, i) => (
                                <span
                                    key={i}
                                    className={`w-6 h-6 flex items-center justify-center rounded text-[10px] font-medium transition-colors ${i === adjustedToday
                                            ? 'bg-red-500 text-white'
                                            : 'text-gray-400'
                                        }`}
                                >
                                    {day}
                                </span>
                            ))}
                        </div>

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
                            onClick={() => refetch()}
                            disabled={refreshing}
                            className="flex items-center gap-1.5 px-3 py-1.5 bg-white rounded-lg shadow-sm border border-gray-200 hover:bg-gray-50 transition-colors disabled:opacity-50"
                        >
                            <RefreshCw className={`w-4 h-4 text-gray-500 ${refreshing ? 'animate-spin' : ''}`} />
                            <span className="text-sm text-gray-600">Refresh</span>
                        </button>
                    </div>
                </div>

                <div className="bg-white rounded-xl p-5 shadow-sm border border-gray-100 mb-6">
                    <div className="flex items-center gap-2 mb-4">
                        <TrendingUp className="w-5 h-5 text-indigo-500" />
                        <h2 className="text-base font-semibold text-gray-800">Agentic AI Adoption Trends</h2>
                    </div>

                    <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
                        <div className="flex gap-4">
                            <div className="flex-1 bg-gradient-to-br from-red-50 to-orange-50 rounded-xl p-4 border border-red-100 hover:shadow-md transition-shadow">
                                <div className="flex items-start justify-between">
                                    <div>
                                        <div className="text-gray-500 text-xs font-medium uppercase tracking-wide">Testcases</div>
                                        <div className="text-3xl font-bold text-gray-800 mt-1">{formatNumber(adoption_trends?.total_test_cases || summary?.total_test_cases || 0)}</div>
                                        <div className="flex items-center gap-1.5 mt-1.5">
                                            <span className="text-xs text-gray-400">Last period:</span>
                                            <span className="text-xs font-medium text-gray-600">{formatNumber(adoption_trends?.prev_period_test_cases || 0)}</span>
                                            <DeltaBadge current={adoption_trends?.period_test_cases || 0} previous={adoption_trends?.prev_period_test_cases || 0} />
                                        </div>
                                    </div>
                                    <div className="w-10 h-10 bg-red-100 rounded-lg flex items-center justify-center">
                                        <FileText className="w-5 h-5 text-red-500" />
                                    </div>
                                </div>
                            </div>

                            <div className="flex-1 bg-gradient-to-br from-emerald-50 to-teal-50 rounded-xl p-4 border border-emerald-100 hover:shadow-md transition-shadow">
                                <div className="flex items-start justify-between">
                                    <div>
                                        <div className="text-gray-500 text-xs font-medium uppercase tracking-wide">Scripts</div>
                                        <div className="text-3xl font-bold text-gray-800 mt-1">{formatNumber(adoption_trends?.total_scripts || totalScripts)}</div>
                                        <div className="flex items-center gap-1.5 mt-1.5">
                                            <span className="text-xs text-gray-400">Last period:</span>
                                            <span className="text-xs font-medium text-gray-600">{formatNumber(adoption_trends?.prev_period_scripts || 0)}</span>
                                            <DeltaBadge current={adoption_trends?.period_scripts || 0} previous={adoption_trends?.prev_period_scripts || 0} />
                                        </div>
                                    </div>
                                    <div className="w-10 h-10 bg-emerald-100 rounded-lg flex items-center justify-center">
                                        <Code className="w-5 h-5 text-emerald-500" />
                                    </div>
                                </div>
                            </div>
                        </div>

                        <div className="lg:col-span-2 bg-gray-50 rounded-xl p-4 border border-gray-100">
                            <div className="flex items-center justify-between mb-2">
                                <span className="text-xs font-medium text-gray-500 uppercase tracking-wide">Historical Trend</span>
                                <div className="flex items-center gap-1">
                                    <div className="w-2 h-2 rounded-full bg-red-400"></div>
                                    <span className="text-[10px] text-gray-400">No of Scripts</span>
                                </div>
                            </div>
                            <HistoricalTrendLine data={trends} height={110} />
                        </div>
                    </div>
                </div>

                <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 mb-6">
                    <div className="lg:col-span-1 bg-white rounded-xl p-5 shadow-sm border border-gray-100">
                        <div className="flex items-center gap-2 mb-4">
                            <BarChart3 className="w-4 h-4 text-indigo-500" />
                            <h2 className="text-sm font-semibold text-gray-700">TC/Scripts Gen vs Fit for Purpose</h2>
                        </div>
                        <div className="flex items-center gap-3 mb-3">
                            <div className="flex items-center gap-1">
                                <div className="w-2.5 h-2.5 rounded-sm bg-indigo-400"></div>
                                <span className="text-[10px] text-gray-500">Generated</span>
                            </div>
                            <div className="flex items-center gap-1">
                                <div className="w-2.5 h-2.5 rounded-sm bg-emerald-400"></div>
                                <span className="text-[10px] text-gray-500">Fit for Purpose</span>
                            </div>
                        </div>
                        <MiniBarChart data={tc_gen_vs_fit} maxHeight={100} />
                    </div>

                    <div className="bg-white rounded-xl p-5 shadow-sm border border-gray-100">
                        <div className="flex items-center gap-2 mb-4">
                            <PieChart className="w-4 h-4 text-indigo-500" />
                            <h2 className="text-sm font-semibold text-gray-700">Scripts by Testing Type</h2>
                        </div>
                        <div className="flex items-center justify-center gap-4">
                            <DonutChart
                                data={scripts_by_testing_type}
                                size={140}
                                strokeWidth={24}
                                colors={testingTypeColors}
                            />
                            <div className="space-y-2">
                                {Object.entries(scripts_by_testing_type).map(([key, value], index) => (
                                    <div key={key} className="flex items-center gap-2">
                                        <div className="w-3 h-3 rounded-full" style={{ backgroundColor: testingTypeColors[index % testingTypeColors.length] }}></div>
                                        <span className="text-xs text-gray-600">{key}</span>
                                        <span className="text-xs font-semibold text-gray-800">{formatNumber(value)}</span>
                                    </div>
                                ))}
                            </div>
                        </div>
                    </div>

                    <div className="bg-white rounded-xl p-5 shadow-sm border border-gray-100">
                        <div className="flex items-center gap-2 mb-4">
                            <PieChart className="w-4 h-4 text-teal-500" />
                            <h2 className="text-sm font-semibold text-gray-700">Script by Platform</h2>
                        </div>
                        <div className="flex items-center justify-center gap-4">
                            <DonutChart
                                data={scripts_by_platform}
                                size={140}
                                strokeWidth={24}
                                colors={platformColors}
                            />
                            <div className="space-y-2">
                                {Object.entries(scripts_by_platform).map(([key, value], index) => (
                                    <div key={key} className="flex items-center gap-2">
                                        <div className="w-3 h-3 rounded-full" style={{ backgroundColor: platformColors[index % platformColors.length] }}></div>
                                        <span className="text-xs text-gray-600">{key}</span>
                                        <span className="text-xs font-semibold text-gray-800">{formatNumber(value)}</span>
                                    </div>
                                ))}
                            </div>
                        </div>
                    </div>
                </div>

                <div className="bg-white rounded-xl p-5 shadow-sm border border-gray-100 mb-6">
                    <div className="flex items-center gap-2 mb-4">
                        <Sparkles className="w-5 h-5 text-amber-500" />
                        <h2 className="text-base font-semibold text-gray-800">Testcase Optimization Stats</h2>
                    </div>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                        <div className="bg-gradient-to-br from-orange-50 to-yellow-50 rounded-xl p-5 border border-orange-100 hover:shadow-md transition-shadow">
                            <div className="flex items-start justify-between">
                                <div>
                                    <div className="text-gray-500 text-xs font-medium uppercase tracking-wide">Duplicates Detected</div>
                                    <div className="text-3xl font-bold text-gray-800 mt-1">{formatNumber(optimization_stats?.duplicates?.total || 0)}</div>
                                    <div className="flex items-center gap-1.5 mt-1.5">
                                        <span className="text-xs text-gray-400">Last period:</span>
                                        <span className="text-xs font-medium text-gray-600">{formatNumber(optimization_stats?.duplicates?.prev_period || 0)}</span>
                                    </div>
                                </div>
                                <div className="w-10 h-10 bg-orange-100 rounded-lg flex items-center justify-center">
                                    <Copy className="w-5 h-5 text-orange-500" />
                                </div>
                            </div>
                        </div>
                        <div className="bg-gradient-to-br from-violet-50 to-purple-50 rounded-xl p-5 border border-violet-100 hover:shadow-md transition-shadow">
                            <div className="flex items-start justify-between">
                                <div>
                                    <div className="text-gray-500 text-xs font-medium uppercase tracking-wide">Amplification</div>
                                    <div className="text-3xl font-bold text-gray-800 mt-1">{formatNumber(optimization_stats?.amplification?.total || 0)}</div>
                                    <div className="flex items-center gap-1.5 mt-1.5">
                                        <span className="text-xs text-gray-400">Last period:</span>
                                        <span className="text-xs font-medium text-gray-600">{formatNumber(optimization_stats?.amplification?.prev_period || 0)}</span>
                                    </div>
                                </div>
                                <div className="w-10 h-10 bg-violet-100 rounded-lg flex items-center justify-center">
                                    <Zap className="w-5 h-5 text-violet-500" />
                                </div>
                            </div>
                        </div>
                    </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-6">
                    <div className="bg-white rounded-xl p-5 shadow-sm border border-gray-100 hover:shadow-md transition-shadow">
                        <div className="flex items-center gap-2 mb-1">
                            <Users className="w-4 h-4 text-blue-500" />
                            <h2 className="text-sm font-semibold text-gray-700">User Stats</h2>
                        </div>
                        <div className="mt-3">
                            <div className="text-gray-500 text-xs font-medium uppercase tracking-wide">Active Users</div>
                            <div className="text-3xl font-bold text-gray-800 mt-1">{formatNumber(user_stats?.active_users || 0)}</div>
                            <div className="flex items-center gap-1.5 mt-1.5">
                                <span className="text-xs text-gray-400">Last week:</span>
                                <span className="text-xs font-medium text-gray-600">{formatNumber(user_stats?.last_week_users || 0)}</span>
                            </div>
                        </div>
                    </div>

                    <div className="bg-white rounded-xl p-5 shadow-sm border border-gray-100 hover:shadow-md transition-shadow">
                        <div className="flex items-center gap-2 mb-1">
                            <Cpu className="w-4 h-4 text-cyan-500" />
                            <h2 className="text-sm font-semibold text-gray-700">LLM Stats</h2>
                        </div>
                        <div className="mt-3">
                            <div className="text-gray-500 text-xs font-medium uppercase tracking-wide">Avg Token Usage</div>
                            <div className="text-3xl font-bold text-gray-800 mt-1">{formatNumber(llm_stats?.avg_token_usage || 0)}</div>
                            <div className="text-xs text-gray-400 mt-1.5">Tokens consumed</div>
                        </div>
                    </div>

                    <div className="bg-white rounded-xl p-5 shadow-sm border border-gray-100 hover:shadow-md transition-shadow">
                        <div className="flex items-center gap-2 mb-1">
                            <ThumbsUp className="w-4 h-4 text-pink-500" />
                            <h2 className="text-sm font-semibold text-gray-700">User Satisfaction</h2>
                        </div>
                        <div className="mt-3">
                            <div className="text-gray-500 text-xs font-medium uppercase tracking-wide">Total Interactions</div>
                            <div className="text-3xl font-bold text-gray-800 mt-1">{formatNumber(satisfaction_stats?.likes || 0)}</div>
                            <div className="text-xs text-gray-400 mt-1.5">Likes</div>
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
                            {['selenium', 'playwright', 'cypress', 'appium', 'qaf', 'manual', 'existing_artifacts'].map((framework) => {
                                const count = scriptsData[framework] || 0
                                return (
                                    <div
                                        key={framework}
                                        className="bg-gray-50 rounded-lg p-3 text-center hover:bg-gray-100 transition-colors"
                                    >
                                        <div className={`w-2 h-2 rounded-full ${frameworkColors[framework]} mx-auto mb-2`}></div>
                                        <div className="text-lg font-bold text-gray-800">{formatNumber(count)}</div>
                                        <div className="text-xs text-gray-500 capitalize">
                                            {framework === 'existing_artifacts' ? 'Existing Artifacts' : framework}
                                        </div>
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
                                    <div className="text-sm">No trend data available</div>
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
                                            <div className="text-sm font-medium text-gray-700 truncate">
                                                {activity.count} {activity.type === 'test_case_generation' ? 'test cases' : 'scripts'}
                                            </div>
                                            <div className="text-xs text-gray-400 capitalize truncate">
                                                via {activity.detail}
                                            </div>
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
                                        <div className="text-sm">No recent activity</div>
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
