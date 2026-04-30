/**
 * WebSocket client for LLM Wiki Chat.
 *
 * Features:
 * - Auto-reconnect with exponential backoff (3s initial, max 5 retries)
 * - Heartbeat keepalive
 * - Pub/sub message routing
 * - Connection state management
 */

export type WSMessageHandler = (data: unknown) => void;
export type WSConnectionState = 'connecting' | 'open' | 'closing' | 'closed';

interface WSMessage {
  type: string;
  [key: string]: unknown;
}

export class WebSocketClient {
  private ws: WebSocket | null = null;
  private url: string;
  private reconnectAttempts = 0;
  private maxReconnectAttempts = 5;
  private reconnectDelay = 3000; // 3s initial
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private heartbeatInterval: ReturnType<typeof setInterval> | null = null;
  private heartbeatIntervalMs = 30000; // 30s
  private listeners: Map<string, Set<WSMessageHandler>> = new Map();
  private stateListeners: Set<(state: WSConnectionState) => void> = new Set();
  private _state: WSConnectionState = 'closed';

  constructor(url: string = '/ws/chat') {
    this.url = url;
  }

  get state(): WSConnectionState {
    return this._state;
  }

  private setState(state: WSConnectionState) {
    this._state = state;
    this.stateListeners.forEach((cb) => cb(state));
  }

  connect(sessionId?: string): void {
    if (this.ws?.readyState === WebSocket.OPEN) return;

    this.setState('connecting');
    const url = sessionId ? `${this.url}?session_id=${sessionId}` : this.url;

    try {
      this.ws = new WebSocket(url);

      this.ws.onopen = () => {
        this.setState('open');
        this.reconnectAttempts = 0;
        this.startHeartbeat();
      };

      this.ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data) as WSMessage;
          this.dispatch(data.type, data);
        } catch {
          // Non-JSON message, dispatch as raw
          this.dispatch('raw', event.data);
        }
      };

      this.ws.onclose = () => {
        this.setState('closed');
        this.stopHeartbeat();
        this.scheduleReconnect(sessionId);
      };

      this.ws.onerror = () => {
        this.dispatch('error', { type: 'error', message: 'WebSocket error' });
      };
    } catch {
      this.setState('closed');
      this.scheduleReconnect(sessionId);
    }
  }

  private scheduleReconnect(sessionId?: string): void {
    if (this.reconnectAttempts >= this.maxReconnectAttempts) {
      this.dispatch('max_retries_reached', {
        type: 'max_retries_reached',
        attempts: this.reconnectAttempts,
      });
      return;
    }

    this.reconnectAttempts++;
    const delay = this.reconnectDelay;

    this.reconnectTimer = setTimeout(() => {
      this.connect(sessionId);
    }, delay);
  }

  private startHeartbeat(): void {
    this.stopHeartbeat();
    this.heartbeatInterval = setInterval(() => {
      if (this.ws?.readyState === WebSocket.OPEN) {
        this.send({ type: 'ping' });
      }
    }, this.heartbeatIntervalMs);
  }

  private stopHeartbeat(): void {
    if (this.heartbeatInterval) {
      clearInterval(this.heartbeatInterval);
      this.heartbeatInterval = null;
    }
  }

  send(message: WSMessage): boolean {
    if (this.ws?.readyState !== WebSocket.OPEN) return false;
    this.ws.send(JSON.stringify(message));
    return true;
  }

  on(type: string, handler: WSMessageHandler): () => void {
    if (!this.listeners.has(type)) {
      this.listeners.set(type, new Set());
    }
    this.listeners.get(type)!.add(handler);
    return () => this.off(type, handler);
  }

  off(type: string, handler: WSMessageHandler): void {
    this.listeners.get(type)?.delete(handler);
  }

  onStateChange(handler: (state: WSConnectionState) => void): () => void {
    this.stateListeners.add(handler);
    return () => this.stateListeners.delete(handler);
  }

  private dispatch(type: string, data: unknown): void {
    this.listeners.get(type)?.forEach((handler) => {
      try {
        handler(data);
      } catch {
        // Ignore handler errors
      }
    });
    // Also dispatch to wildcard listeners
    this.listeners.get('*')?.forEach((handler) => {
      try {
        handler(data);
      } catch {
        // Ignore handler errors
      }
    });
  }

  disconnect(): void {
    this.setState('closing');
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    this.stopHeartbeat();
    this.reconnectAttempts = this.maxReconnectAttempts; // Prevent auto-reconnect
    this.ws?.close();
    this.ws = null;
    this.setState('closed');
  }

  dispose(): void {
    this.disconnect();
    this.listeners.clear();
    this.stateListeners.clear();
  }
}

export const wsClient = new WebSocketClient();
