
import { API_BASE_URL } from '../config';

// Level ordering used only for filtering (no config exposure — purely internal).
const LOG_LEVEL_ORDER = { DEBUG: 0, INFO: 1, WARNING: 2, ERROR: 3 };

// Generates a UUID v4 using the browser's built-in crypto API (Chrome 92+, Firefox 95+,
// Safari 15.4+). Falls back to a Math.random-based implementation for older environments.
function generateCorrelationId() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16);
  });
}

class FrontendLogger {
  // ── constants ────────────────────────────────────────────────────────────
  PENDING_LOGS_KEY = 'assurealpha_pending_logs';
  MAX_PENDING_LOGS = 50;
  MAX_RETRY_COUNT = 3;

  constructor() {
    // Boot-time enable flag from env var (baked in at build time by Vite).
    this._enabled = (import.meta.env.LOGGING_ENABLED ?? 'true').toLowerCase() !== 'false';
    this.queue = [];
    this.flushInterval = 2000;
    this.maxQueueSize = 100;
    this._retryInProgress = false;

    // Session-level correlation ID — persists across page reloads within the same browser tab.
    // Cleared automatically when the tab is closed (sessionStorage lifecycle).
    const SESSION_CID_KEY = 'assurealpha_session_cid';
    this._sessionCorrelationId = sessionStorage.getItem(SESSION_CID_KEY) || generateCorrelationId();
    sessionStorage.setItem(SESSION_CID_KEY, this._sessionCorrelationId);
    // Per-request correlation ID — set by api.js interceptor before each call, cleared after.
    // null means "use session CID".
    this._currentCorrelationId = null;

    // Auto-flush every 2 seconds.
    setInterval(() => this.flushQueue(), this.flushInterval);

    // On page unload: save queue to localStorage for retry on next load.
    // (The old flushQueue(synchronous) approach was dead code — both branches
    //  called sendLogs() without await, so nothing actually flushed.)
    window.addEventListener('beforeunload', () => {
      if (this.queue.length > 0) {
        this._savePendingLogs(this.queue);
        this.queue = [];
      }
    });

    // Retry any logs that failed in a previous session (after 3s to allow login to complete).
    setTimeout(() => this._retryPendingLogs(), 3000);

    // Sync enabled state with backend (after 5s, once the auth token is in localStorage).
    setTimeout(() => this.syncWithBackend(), 5000);
  }


  // ── sensitive data redaction ──────────────────────────────────────────────

  sanitizeData(data) {
    if (!data) return data;

    if (typeof data === 'string') {
      try {
        const parsed = JSON.parse(data);
        return JSON.stringify(this.sanitizeData(parsed));
      } catch (e) {
        if (data.toLowerCase().includes('password') ||
          data.toLowerCase().includes('token') ||
          data.toLowerCase().includes('secret') ||
          data.toLowerCase().includes('api_key')) {
          return '[REDACTED]';
        }
        return data;
      }
    }

    if (typeof data === 'object' && data !== null) {
      if (Array.isArray(data)) {
        return data.map(item => this.sanitizeData(item));
      }

      const sanitized = { ...data };
      const sensitiveKeys = [
        'password', 'pwd', 'pass', 'passwd',
        'token', 'access_token', 'refresh_token', 'auth_token',
        'api_key', 'apikey', 'apiKey', 'api_key_id',
        'secret', 'secret_key', 'private_key',
        'credential', 'credentials',
        'authorization', 'authorization_token'
      ];

      for (const key in sanitized) {
        const lowerKey = key.toLowerCase();
        if (sensitiveKeys.some(sk => lowerKey.includes(sk))) {
          sanitized[key] = '[REDACTED]';
        } else if (typeof sanitized[key] === 'object') {
          sanitized[key] = this.sanitizeData(sanitized[key]);
        }
      }

      return sanitized;
    }

    return data;
  }


  // ── caller info ───────────────────────────────────────────────────────────

  // Returns { filename, lineno } for the log entry.
  // Priority:
  //   1. Explicit context passed by caller — always reliable, works in prod.
  //   2. Stack trace parsing — dev builds only (minified stacks are useless).
  //   3. Fallback "frontend" label for prod builds with no context.
  getCallerInfo(context = null) {
    if (context && context.component) {
      return { filename: context.component, lineno: 0 };
    }

    if (import.meta.env.DEV) {
      try {
        const stack = new Error().stack;
        if (stack) {
          const lines = stack.split('\n');
          // Stack depth: Error → getCallerInfo → debug/info/warn/error → actual caller
          if (lines.length > 3) {
            const callerLine = lines[3];
            // Only match lines that look like source files (.js/.jsx/.ts/.tsx)
            const match = callerLine.match(/\(?([^?#\s]+\.(?:jsx?|tsx?)):(\d+):\d+\)?/);
            if (match) {
              const filename = match[1].split(/[/\\]/).pop();
              return { filename, lineno: parseInt(match[2], 10) };
            }
          }
        }
      } catch (e) {
        // ignore stack parse errors
      }
    }

    return { filename: 'frontend', lineno: 0 };
  }


  // ── core send logic ───────────────────────────────────────────────────────

  async sendLog(level, message, filename, lineno, extraData = null) {
    if (!this._enabled) return;

    const sanitizedExtraData = this.sanitizeData(extraData);
    const sanitizedMessage = typeof message === 'string' ? message : String(message);

    const logEntry = {
      level: level.toUpperCase(),
      message: sanitizedMessage,
      filename: filename || 'frontend',
      lineno: lineno || 0,
      extra_data: sanitizedExtraData,
      timestamp: new Date().toISOString(),
      source: 'frontend',
      correlation_id: this.getCorrelationId(),
      session_id: this._sessionCorrelationId,
    };

    this.queue.push(logEntry);

    if (this.queue.length >= this.maxQueueSize) {
      await this.flushQueue();
    }

    const consoleMethod = level.toLowerCase() === 'error' ? 'error' :
      level.toLowerCase() === 'warn' ? 'warn' :
        level.toLowerCase() === 'debug' ? 'debug' : 'info';
    console[consoleMethod](`[FRONTEND] [${filename}:${lineno}] ${level.toUpperCase()}: ${sanitizedMessage}`, extraData || '');
  }


  // ── network helpers ───────────────────────────────────────────────────────

  // Sends a single log entry to the backend. Returns true on success.
  async _sendSingle(logEntry) {
    try {
      const resp = await fetch(`${API_BASE_URL}/api/log`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${localStorage.getItem('assurealpha_token')}`,
          'X-Correlation-ID': logEntry.correlation_id || this.getCorrelationId(),
          'X-Session-ID': this._sessionCorrelationId,
        },
        body: JSON.stringify(logEntry),
      });
      return resp.ok;
    } catch {
      return false;
    }
  }

  async flushQueue() {
    if (this.queue.length === 0) return;

    const logsToSend = [...this.queue];
    this.queue = [];

    const failed = [];
    for (const entry of logsToSend) {
      const ok = await this._sendSingle(entry);
      if (!ok) failed.push(entry);
    }

    if (failed.length > 0) {
      this._savePendingLogs(failed);
    }
  }


  // ── pending-log persistence (survives page reload / network outage) ────────

  _savePendingLogs(entries) {
    try {
      const existing = JSON.parse(localStorage.getItem(this.PENDING_LOGS_KEY) || '[]');
      const withRetryCount = entries.map(e => ({ ...e, _retryCount: e._retryCount ?? 0 }));
      const combined = [...existing, ...withRetryCount].slice(-this.MAX_PENDING_LOGS);
      localStorage.setItem(this.PENDING_LOGS_KEY, JSON.stringify(combined));
    } catch (e) {
      console.warn('[Logger] Could not persist pending logs:', e);
    }
  }

  async _retryPendingLogs() {
    if (this._retryInProgress) return;

    const raw = localStorage.getItem(this.PENDING_LOGS_KEY);
    if (!raw) return;

    let pending;
    try {
      pending = JSON.parse(raw);
    } catch {
      localStorage.removeItem(this.PENDING_LOGS_KEY);
      return;
    }

    if (!pending || pending.length === 0) return;

    this._retryInProgress = true;
    localStorage.removeItem(this.PENDING_LOGS_KEY); // optimistic clear before loop

    const stillFailing = [];
    for (const entry of pending) {
      const retryCount = (entry._retryCount || 0) + 1;
      if (retryCount > this.MAX_RETRY_COUNT) {
        console.warn('[Logger] Dropping log after max retries:', entry.message);
        continue;
      }
      const ok = await this._sendSingle({ ...entry, _retryCount: retryCount });
      if (!ok) {
        stillFailing.push({ ...entry, _retryCount: retryCount });
      }
    }

    if (stillFailing.length > 0) {
      this._savePendingLogs(stillFailing);
    }

    this._retryInProgress = false;
  }


  // ── public log methods ────────────────────────────────────────────────────
  //
  // All methods accept an optional third `context` parameter for reliable
  // caller identification in production builds (where stack traces are minified).
  //
  // Usage:
  //   logger.info('User loaded', null, { component: 'MyComponent.jsx' })
  //   logger.error('API failed', errorData, { component: 'MyComponent.jsx', action: 'fetchData' })
  //
  // Without context the stack trace is used in dev; "frontend" fallback in prod.

  debug(message, extraData = null, context = null) {
    const { filename, lineno } = this.getCallerInfo(context);
    this.sendLog('DEBUG', message, filename, lineno, extraData);
  }

  info(message, extraData = null, context = null) {
    const { filename, lineno } = this.getCallerInfo(context);
    this.sendLog('INFO', message, filename, lineno, extraData);
  }

  warn(message, extraData = null, context = null) {
    const { filename, lineno } = this.getCallerInfo(context);
    this.sendLog('WARNING', message, filename, lineno, extraData);
  }

  error(message, extraData = null, context = null) {
    const { filename, lineno } = this.getCallerInfo(context);
    this.sendLog('ERROR', message, filename, lineno, extraData);
  }

  logApiCall(method, url, data = null, response = null, error = null, context = null) {
    const { filename, lineno } = this.getCallerInfo(context);

    const sanitizedRequestData = this.sanitizeData(data);
    const sanitizedResponseData = this.sanitizeData(response);

    const extraData = {
      api_method: method,
      api_url: url,
      request_data: sanitizedRequestData,
      response_data: sanitizedResponseData,
      error: error ? String(error) : null,
    };

    if (error) {
      this.sendLog('ERROR', `API Error: ${method} ${url}`, filename, lineno, extraData);
    } else {
      this.sendLog('INFO', `API Call: ${method} ${url}`, filename, lineno, extraData);
    }
  }


  // ── correlation ID — per-request E2E tracing ─────────────────────────────

  // Returns the active correlation ID: per-request CID if set, else session CID.
  getCorrelationId()        { return this._currentCorrelationId || this._sessionCorrelationId; }
  getSessionCorrelationId() { return this._sessionCorrelationId; }
  // Called by api.js request interceptor before each API call.
  setCorrelationId(cid)     { this._currentCorrelationId = cid || null; }
  // Called by api.js response interceptor after each API call completes.
  clearCorrelationId()      { this._currentCorrelationId = null; }


  // ── enable/disable (single toggle synced to backend) ─────────────────────

  // Sets enabled state locally AND syncs to backend so both tiers toggle together.
  setEnabled(enabled) {
    this._enabled = Boolean(enabled);
    this._syncToBackend(this._enabled);
  }

  isEnabled() {
    return this._enabled;
  }

  // Legacy convenience methods (no backend sync — use setEnabled for that).
  disable() { this._enabled = false; }
  enable()  { this._enabled = true;  }

  // Fire-and-forget POST to /api/log/config.
  async _syncToBackend(enabled) {
    try {
      await fetch(`${API_BASE_URL}/api/log/config`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${localStorage.getItem('assurealpha_token')}`,
          'X-Correlation-ID': this.getCorrelationId(),
          'X-Session-ID': this._sessionCorrelationId,
        },
        body: JSON.stringify({ enabled }),
      });
    } catch (e) {
      console.warn('[Logger] Could not sync config to backend:', e);
    }
  }

  // Reads /api/log/config from backend and applies the enabled state locally.
  // Called on init (after 5s) and can be called explicitly after login.
  async syncWithBackend() {
    try {
      const resp = await fetch(`${API_BASE_URL}/api/log/config`, {
        headers: {
          'Authorization': `Bearer ${localStorage.getItem('assurealpha_token')}`,
          'X-Correlation-ID': this.getCorrelationId(),
          'X-Session-ID': this._sessionCorrelationId,
        },
      });
      if (!resp.ok) return;
      const config = await resp.json();
      if (typeof config.enabled === 'boolean') {
        this._enabled = config.enabled;
      }
    } catch (e) {
      // Silently ignore — backend may not be available during early init.
    }
  }
}


const logger = new FrontendLogger();

export default logger;
export { generateCorrelationId };
