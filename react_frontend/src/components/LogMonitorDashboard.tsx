/**
 * LogMonitorDashboard - React Component for AI Log Monitor
 * 
 * Displays real-time log events and provides log management tools.
 */

import React, { useState, useMemo } from 'react';
import { useLogMonitor } from '../hooks/useLogMonitor';
import './LogMonitorDashboard.css';
import logger from '../utils/logger'

interface LogMonitorDashboardProps {
    baseUrl?: string;
    wsUrl?: string;
    autoFetch?: boolean; // Added this prop based on the instruction's `autoConnect: autoFetch`
}

const LogMonitorDashboard: React.FC<LogMonitorDashboardProps> = ({
    baseUrl,
    wsUrl,
    autoFetch = true, // Default to true if not provided
}) => {
    const resolvedBaseUrl = baseUrl
        ? baseUrl
        : (import.meta.env.REACT_APP_BACKEND_URL || `http://localhost:${import.meta.env.BACKEND_PORT || 8002}`) + '/log-monitor';

    const resolvedWsUrl = wsUrl
        ? wsUrl
        : resolvedBaseUrl.replace(/^http/, 'ws') + '/ws/events';

    const {
        isConnected,
        connecting, // Keep connecting as it's used in the JSX
        events,
        eventStats,
        connect, // Keep connect as it's used in the JSX
        disconnect, // Keep disconnect as it's used in the JSX
        clearEvents,
        getRecentLogs,
        classifyLog,
        summarizeLog,
        deleteInvalidLogs,
    } = useLogMonitor({
        baseUrl: resolvedBaseUrl,
        wsUrl: resolvedWsUrl,
        autoConnect: autoFetch,
    });

    const [selectedFile, setSelectedFile] = useState<string>('');
    const [classificationResult, setClassificationResult] = useState<any>(null);
    const [summaryResult, setSummaryResult] = useState<any>(null);
    const [deleteResult, setDeleteResult] = useState<any>(null);
    const [recentLogs, setRecentLogs] = useState<any[]>([]);
    const [loading, setLoading] = useState<string | null>(null);

    // Event type colors
    const eventColors: Record<string, string> = {
        'log.valid': '#22c55e',
        'log.deleted': '#ef4444',
        'log.critical': '#f97316',
        'log.corrupted': '#a855f7',
    };

    // Stats by event type
    const eventBreakdown = useMemo(() => {
        const counts: Record<string, number> = {};
        events.forEach((e) => {
            counts[e.type] = (counts[e.type] || 0) + 1;
        });
        return counts;
    }, [events]);

    // Handlers
    const handleLoadRecentLogs = async () => {
        setLoading('logs');
        try {
            const result = await getRecentLogs(20, true);
            setRecentLogs(result.logs || []);
        } catch (err) {
            logger.error('Failed to load logs:', { error: String(err) }, { component: 'LogMonitorDashboard.tsx' });
        }
        setLoading(null);
    };

    const handleClassify = async () => {
        if (!selectedFile) return;
        setLoading('classify');
        try {
            const result = await classifyLog(selectedFile, true);
            setClassificationResult(result);
        } catch (err) {
            logger.error('Classification failed:', { error: String(err) }, { component: 'LogMonitorDashboard.tsx' });
        }
        setLoading(null);
    };

    const handleSummarize = async () => {
        if (!selectedFile) return;
        setLoading('summarize');
        try {
            const result = await summarizeLog(selectedFile);
            setSummaryResult(result);
        } catch (err) {
            logger.error('Summarization failed:', { error: String(err) }, { component: 'LogMonitorDashboard.tsx' });
        }
        setLoading(null);
    };

    const handleDeleteInvalid = async (dryRun: boolean) => {
        setLoading('delete');
        try {
            const result = await deleteInvalidLogs(dryRun, false);
            setDeleteResult(result);
        } catch (err) {
            logger.error('Delete failed:', { error: String(err) }, { component: 'LogMonitorDashboard.tsx' });
        }
        setLoading(null);
    };

    return (
        <div className="log-monitor-dashboard">
            {/* Header */}
            <header className="dashboard-header">
                <h1>🔍 AI Log Monitor</h1>
                <div className="connection-status">
                    <span
                        className={`status-indicator ${isConnected ? 'connected' : 'disconnected'}`}
                    />
                    <span>{connecting ? 'Connecting...' : isConnected ? 'Connected' : 'Disconnected'}</span>
                    <button onClick={isConnected ? disconnect : connect}>
                        {isConnected ? 'Disconnect' : 'Connect'}
                    </button>
                </div>
            </header>

            <div className="dashboard-grid">
                {/* Stats Panel */}
                <section className="panel stats-panel">
                    <h2>📊 Event Statistics</h2>
                    <div className="stats-grid">
                        <div className="stat-card">
                            <span className="stat-value">{events.length}</span>
                            <span className="stat-label">Events Received</span>
                        </div>
                        {Object.entries(eventBreakdown).map(([type, count]) => (
                            <div
                                key={type}
                                className="stat-card"
                                style={{ borderColor: eventColors[type] }}
                            >
                                <span className="stat-value" style={{ color: eventColors[type] }}>
                                    {count}
                                </span>
                                <span className="stat-label">{type.replace('log.', '')}</span>
                            </div>
                        ))}
                    </div>
                </section>

                {/* Live Events */}
                <section className="panel events-panel">
                    <div className="panel-header">
                        <h2>⚡ Live Events</h2>
                        <button onClick={clearEvents} className="btn-secondary">
                            Clear
                        </button>
                    </div>
                    <div className="events-list">
                        {events.length === 0 ? (
                            <div className="empty-state">No events yet. Waiting for log activity...</div>
                        ) : (
                            events.map((event, idx) => (
                                <div
                                    key={`${event.data.timestamp}-${idx}`}
                                    className="event-item"
                                    style={{ borderLeftColor: eventColors[event.type] }}
                                >
                                    <div className="event-header">
                                        <span
                                            className="event-type"
                                            style={{ backgroundColor: eventColors[event.type] }}
                                        >
                                            {event.type.replace('log.', '')}
                                        </span>
                                        <span className="event-time">
                                            {new Date(event.data.timestamp).toLocaleTimeString()}
                                        </span>
                                    </div>
                                    <div className="event-file">{event.data.file_path.split(/[/\\]/).pop()}</div>
                                    <div className="event-message">{event.data.message}</div>
                                </div>
                            ))
                        )}
                    </div>
                </section>

                {/* Tools Panel */}
                <section className="panel tools-panel">
                    <h2>🛠️ Log Tools</h2>

                    <div className="tool-section">
                        <button
                            onClick={handleLoadRecentLogs}
                            disabled={loading === 'logs'}
                            className="btn-primary"
                        >
                            {loading === 'logs' ? 'Loading...' : 'Load Recent Logs'}
                        </button>

                        {recentLogs.length > 0 && (
                            <select
                                value={selectedFile}
                                onChange={(e) => setSelectedFile(e.target.value)}
                                className="file-select"
                            >
                                <option value="">Select a log file...</option>
                                {recentLogs.map((log) => (
                                    <option key={log.file} value={log.file}>
                                        {log.name} ({(log.size_bytes / 1024).toFixed(1)} KB)
                                    </option>
                                ))}
                            </select>
                        )}
                    </div>

                    <div className="tool-actions">
                        <button
                            onClick={handleClassify}
                            disabled={!selectedFile || loading === 'classify'}
                            className="btn-primary"
                        >
                            {loading === 'classify' ? 'Classifying...' : 'Classify Log'}
                        </button>
                        <button
                            onClick={handleSummarize}
                            disabled={!selectedFile || loading === 'summarize'}
                            className="btn-primary"
                        >
                            {loading === 'summarize' ? 'Summarizing...' : 'Summarize Log'}
                        </button>
                    </div>

                    <div className="tool-section danger-zone">
                        <h3>⚠️ Maintenance</h3>
                        <button
                            onClick={() => handleDeleteInvalid(true)}
                            disabled={loading === 'delete'}
                            className="btn-warning"
                        >
                            Preview Invalid Logs
                        </button>
                        <button
                            onClick={() => handleDeleteInvalid(false)}
                            disabled={loading === 'delete'}
                            className="btn-danger"
                        >
                            Delete Invalid Logs
                        </button>
                    </div>
                </section>

                {/* Results Panel */}
                <section className="panel results-panel">
                    <h2>📋 Results</h2>

                    {classificationResult && (
                        <div className="result-card">
                            <h3>Classification Result</h3>
                            <div className="result-content">
                                <p><strong>Classification:</strong> {classificationResult.classification}</p>
                                <p><strong>Confidence:</strong> {(classificationResult.confidence * 100).toFixed(1)}%</p>
                                <p><strong>Reason:</strong> {classificationResult.reason}</p>
                            </div>
                        </div>
                    )}

                    {summaryResult && (
                        <div className="result-card">
                            <h3>Log Summary</h3>
                            <div className="result-content">
                                <p><strong>Lines:</strong> {summaryResult.total_lines}</p>
                                <p><strong>Errors:</strong> {summaryResult.error_count}</p>
                                <p><strong>Warnings:</strong> {summaryResult.warning_count}</p>
                                <p><strong>Critical:</strong> {summaryResult.critical_count}</p>
                                <p className="summary-text">{summaryResult.summary_text}</p>
                            </div>
                        </div>
                    )}

                    {deleteResult && (
                        <div className="result-card">
                            <h3>Delete Result {deleteResult.dry_run && '(Preview)'}</h3>
                            <div className="result-content">
                                <p><strong>Count:</strong> {deleteResult.count}</p>
                                {deleteResult.would_delete?.map((item: any, idx: number) => (
                                    <div key={idx} className="delete-item">
                                        {item.file.split(/[/\\]/).pop()} - {item.classification}
                                    </div>
                                ))}
                            </div>
                        </div>
                    )}
                </section>
            </div>
        </div>
    );
};

export default LogMonitorDashboard;
