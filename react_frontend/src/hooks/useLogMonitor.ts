/**
 * useLogMonitor - React Hook for AI Log Monitor MCP Server
 * 
 * Provides real-time log monitoring events via WebSocket
 * and API methods for log operations.
 */

import { useState, useEffect, useCallback, useRef } from 'react';
import logger from '../utils/logger';

// Types
interface LogEvent {
    type: 'log.valid' | 'log.deleted' | 'log.critical' | 'log.corrupted';
    data: {
        file_path: string;
        classification: string;
        message: string;
        timestamp: string;
        metadata?: Record<string, any>;
    };
}

interface LogFile {
    file: string;
    name: string;
    size_bytes: number;
    modified: number;
    classification?: string;
    sample?: string;
}

interface LogSummary {
    file_path: string;
    total_lines: number;
    error_count: number;
    warning_count: number;
    info_count: number;
    critical_count: number;
    summary_text: string;
    key_events: string[];
    time_range?: { start: string; end: string };
}

interface ClassificationResult {
    success: boolean;
    file: string;
    classification: string;
    confidence: number;
    reason: string;
    file_size_bytes?: number;
    sample_content?: string;
}

interface EventStats {
    total_events: number;
    event_counts: Record<string, number>;
    subscriber_count: number;
    websocket_client_count: number;
}

interface UseLogMonitorOptions {
    baseUrl?: string;
    wsUrl?: string;
    autoConnect?: boolean;
    reconnectInterval?: number;
    onEvent?: (event: LogEvent) => void;
    onError?: (error: Error) => void;
}

interface UseLogMonitorReturn {
    // Connection state
    isConnected: boolean;
    connecting: boolean;
    error: Error | null;

    // Events
    events: LogEvent[];
    eventStats: EventStats | null;

    // Actions
    connect: () => void;
    disconnect: () => void;
    clearEvents: () => void;

    // API methods
    getRecentLogs: (count?: number, includeContent?: boolean) => Promise<{ logs: LogFile[] }>;
    classifyLog: (file: string, detailed?: boolean) => Promise<ClassificationResult>;
    summarizeLog: (file: string, maxLines?: number) => Promise<LogSummary>;
    deleteInvalidLogs: (dryRun?: boolean, includeNoisy?: boolean) => Promise<any>;
    getEventStats: () => Promise<EventStats>;
}

import { API_BASE_URL } from '../config';

const DEFAULT_BASE_URL = `${API_BASE_URL}/log-monitor`;
const DEFAULT_WS_URL = `${API_BASE_URL.replace(/^http/, 'ws')}/log-monitor/ws/events`;
const MAX_EVENTS = 100;

export function useLogMonitor(options: UseLogMonitorOptions = {}): UseLogMonitorReturn {
    const {
        baseUrl = DEFAULT_BASE_URL,
        wsUrl = DEFAULT_WS_URL,
        autoConnect = true,
        reconnectInterval = 5000,
        onEvent,
        onError,
    } = options;

    const [isConnected, setIsConnected] = useState(false);
    const [connecting, setConnecting] = useState(false);
    const [error, setError] = useState<Error | null>(null);
    const [events, setEvents] = useState<LogEvent[]>([]);
    const [eventStats, setEventStats] = useState<EventStats | null>(null);

    const wsRef = useRef<WebSocket | null>(null);
    const reconnectTimeoutRef = useRef<number | null>(null);
    const pingIntervalRef = useRef<number | null>(null);

    // Connect to WebSocket
    const connect = useCallback(() => {
        if (wsRef.current?.readyState === WebSocket.OPEN) {
            return;
        }

        setConnecting(true);
        setError(null);

        try {
            const ws = new WebSocket(wsUrl);
            wsRef.current = ws;

            ws.onopen = () => {
                setIsConnected(true);
                setConnecting(false);
                logger.info('LogMonitor WebSocket connected', null, { component: 'useLogMonitor.ts', action: 'connect' });

                // Start ping interval
                pingIntervalRef.current = setInterval(() => {
                    if (ws.readyState === WebSocket.OPEN) {
                        ws.send('ping');
                    }
                }, 25000);
            };

            ws.onmessage = (event) => {
                try {
                    const data = JSON.parse(event.data);

                    if (data.type === 'heartbeat' || data.type === 'pong') {
                        return;
                    }

                    if (data.type === 'connection.established') {
                        setEventStats(data.data.stats);
                        return;
                    }

                    if (data.type === 'stats') {
                        setEventStats(data.data);
                        return;
                    }

                    // Handle log events
                    if (data.type?.startsWith('log.')) {
                        const logEvent: LogEvent = data;

                        setEvents((prev) => {
                            const updated = [logEvent, ...prev];
                            return updated.slice(0, MAX_EVENTS);
                        });

                        onEvent?.(logEvent);
                    }
                } catch (err) {
                    logger.error('LogMonitor WebSocket message parse error', { error: String(err) }, { component: 'useLogMonitor.ts', action: 'onmessage' });
                }
            };

            ws.onerror = (event) => {
                const err = new Error('WebSocket error');
                setError(err);
                onError?.(err);
                logger.error('LogMonitor WebSocket error', { event: String(event) }, { component: 'useLogMonitor.ts', action: 'onerror' });
            };

            ws.onclose = () => {
                setIsConnected(false);
                setConnecting(false);
                logger.info('LogMonitor WebSocket closed', null, { component: 'useLogMonitor.ts', action: 'onclose' });

                // Clear ping interval
                if (pingIntervalRef.current) {
                    clearInterval(pingIntervalRef.current);
                }

                // Attempt reconnection
                if (reconnectInterval > 0) {
                    reconnectTimeoutRef.current = setTimeout(() => {
                        logger.info('LogMonitor attempting WebSocket reconnection', null, { component: 'useLogMonitor.ts', action: 'reconnect' });
                        connect();
                    }, reconnectInterval);
                }
            };
        } catch (err) {
            setConnecting(false);
            setError(err as Error);
            onError?.(err as Error);
        }
    }, [wsUrl, reconnectInterval, onEvent, onError]);

    // Disconnect
    const disconnect = useCallback(() => {
        if (reconnectTimeoutRef.current) {
            clearTimeout(reconnectTimeoutRef.current);
        }
        if (pingIntervalRef.current) {
            clearInterval(pingIntervalRef.current);
        }
        if (wsRef.current) {
            wsRef.current.close();
            wsRef.current = null;
        }
        setIsConnected(false);
    }, []);

    // Clear events
    const clearEvents = useCallback(() => {
        setEvents([]);
    }, []);

    // API helper
    const apiCall = async (endpoint: string, options?: RequestInit) => {
        const response = await fetch(`${baseUrl}${endpoint}`, {
            headers: { 'Content-Type': 'application/json' },
            ...options,
        });
        if (!response.ok) {
            throw new Error(`API error: ${response.status}`);
        }
        return response.json();
    };

    // API Methods
    const getRecentLogs = useCallback(
        (count = 10, includeContent = false) =>
            apiCall(`/logs/recent?count=${count}&include_content=${includeContent}`),
        [baseUrl]
    );

    const classifyLog = useCallback(
        (file: string, detailed = false) =>
            apiCall('/logs/classify', {
                method: 'POST',
                body: JSON.stringify({ file, detailed }),
            }),
        [baseUrl]
    );

    const summarizeLog = useCallback(
        (file: string, maxLines = 1000) =>
            apiCall('/logs/summarize', {
                method: 'POST',
                body: JSON.stringify({ file, max_lines: maxLines }),
            }),
        [baseUrl]
    );

    const deleteInvalidLogs = useCallback(
        (dryRun = true, includeNoisy = false) =>
            apiCall('/logs/delete-invalid', {
                method: 'POST',
                body: JSON.stringify({ dry_run: dryRun, include_noisy: includeNoisy }),
            }),
        [baseUrl]
    );

    const getEventStats = useCallback(
        () => apiCall('/events/stats'),
        [baseUrl]
    );

    // Auto-connect on mount
    useEffect(() => {
        if (autoConnect) {
            connect();
        }
        return () => {
            disconnect();
        };
    }, [autoConnect, connect, disconnect]);

    return {
        isConnected,
        connecting,
        error,
        events,
        eventStats,
        connect,
        disconnect,
        clearEvents,
        getRecentLogs,
        classifyLog,
        summarizeLog,
        deleteInvalidLogs,
        getEventStats,
    };
}

export default useLogMonitor;
