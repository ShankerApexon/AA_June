
import { API_BASE_URL } from '../config';

class FrontendLogger {
  constructor() {
    this.enabled = true;
    this.queue = [];
    this.flushInterval = 2000;
    this.maxQueueSize = 100;


    setInterval(() => this.flushQueue(), this.flushInterval);


    window.addEventListener('beforeunload', () => {
      this.flushQueue(true);
    });
  }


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


  getCallerInfo() {
    try {
      const stack = new Error().stack;
      if (!stack) return { filename: 'unknown', lineno: 0 };

      const lines = stack.split('\n');


      if (lines.length > 2) {
        const callerLine = lines[2];

        const match = callerLine.match(/\(?([^:]+):(\d+):(\d+)\)?/);
        if (match) {
          const fullPath = match[1];
          const filename = fullPath.split(/[/\\]/).pop();
          const lineno = parseInt(match[2], 10);
          return { filename, lineno };
        }
      }
    } catch (e) {
      console.warn('Could not get caller info:', e);
    }

    return { filename: 'unknown', lineno: 0 };
  }


  async sendLog(level, message, filename, lineno, extraData = null) {
    if (!this.enabled) return;

    // Sanitize sensitive data
    const sanitizedExtraData = this.sanitizeData(extraData);
    const sanitizedMessage = typeof message === 'string' ? message : String(message);

    // Create log entry with source, datetime, filename, line number
    const logEntry = {
      level: level.toUpperCase(),
      message: sanitizedMessage,
      filename: filename || 'unknown',
      lineno: lineno || 0,
      extra_data: sanitizedExtraData,
      timestamp: new Date().toISOString(),
      source: 'frontend'  // Explicitly mark as frontend
    };

    // Add to queue
    this.queue.push(logEntry);

    // Flush if queue is full
    if (this.queue.length >= this.maxQueueSize) {
      await this.flushQueue();
    }

    // Also log to console for development
    const consoleMethod = level.toLowerCase() === 'error' ? 'error' :
      level.toLowerCase() === 'warn' ? 'warn' :
        level.toLowerCase() === 'debug' ? 'debug' : 'info';
    console[consoleMethod](`[FRONTEND] [${filename}:${lineno}] ${level.toUpperCase()}: ${sanitizedMessage}`, extraData || '');
  }


  async flushQueue(synchronous = false) {
    if (this.queue.length === 0) return;

    const logsToSend = [...this.queue];
    this.queue = [];

    const sendLogs = async () => {
      try {

        for (const logEntry of logsToSend) {
          try {
            await fetch(`${API_BASE_URL}/api/log`, {
              method: 'POST',
              headers: {
                'Content-Type': 'application/json',
              },
              body: JSON.stringify(logEntry),
            });
          } catch (err) {

            console.warn('Failed to send log to backend:', err);
          }
        }
      } catch (err) {
        console.warn('Error flushing log queue:', err);
      }
    };

    if (synchronous) {

      sendLogs();
    } else {
      sendLogs();
    }
  }


  debug(message, extraData = null) {
    const { filename, lineno } = this.getCallerInfo();
    this.sendLog('DEBUG', message, filename, lineno, extraData);
  }

  info(message, extraData = null) {
    const { filename, lineno } = this.getCallerInfo();
    this.sendLog('INFO', message, filename, lineno, extraData);
  }

  warn(message, extraData = null) {
    const { filename, lineno } = this.getCallerInfo();
    this.sendLog('WARNING', message, filename, lineno, extraData);
  }

  error(message, extraData = null) {
    const { filename, lineno } = this.getCallerInfo();
    this.sendLog('ERROR', message, filename, lineno, extraData);
  }


  logApiCall(method, url, data = null, response = null, error = null) {
    const { filename, lineno } = this.getCallerInfo();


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


  disable() {
    this.enabled = false;
  }


  enable() {
    this.enabled = true;
  }
}


const logger = new FrontendLogger();

export default logger;

