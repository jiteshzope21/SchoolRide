import { useEffect, useRef, useState } from 'react';
import { api, getAccessToken, setAccessToken } from '../services/api';

export type WSStatus = 'connected' | 'reconnecting' | 'disconnected';

export function useTrackingSocket(
  enabled: boolean,
  onMessage: (data: Record<string, unknown>) => void
) {
  const [status, setStatus] = useState<WSStatus>('disconnected');
  const onMessageRef = useRef(onMessage);
  onMessageRef.current = onMessage;

  useEffect(() => {
    if (!enabled) {
      setStatus('disconnected');
      return;
    }

    let ws: WebSocket | null = null;
    let reconnectTimer: number | undefined;
    let pingTimer: number | undefined;
    let stopped = false;
    let attempt = 0;

    const connect = async () => {
      if (stopped) return;
      let token = getAccessToken();
      if (!token) {
        try {
          const res = await api.post('/auth/refresh');
          token = res.data.access_token;
          setAccessToken(token);
        } catch {
          setStatus('disconnected');
          return;
        }
      }

      if (stopped || !token) return;

      const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      const wsBase = import.meta.env.VITE_WS_BASE_URL || `${protocol}//${window.location.host}/api/v1/ws/tracking`;
      const socket = new WebSocket(wsBase);
      ws = socket;

      socket.onopen = () => {
        if (stopped) {
          socket.close();
          return;
        }
        // First-message JWT authentication (token never placed in URL query string)
        socket.send(JSON.stringify({ type: 'auth', token }));
      };

      socket.onmessage = (event) => {
        try {
          const parsed = JSON.parse(event.data);
          if (parsed.type === 'auth_ok') {
            attempt = 0;
            setStatus('connected');
            if (pingTimer) clearInterval(pingTimer);
            pingTimer = window.setInterval(() => {
              if (socket.readyState === WebSocket.OPEN) {
                socket.send('ping');
              }
            }, 25000);
            return;
          }
          if (parsed.type !== 'pong') {
            onMessageRef.current(parsed);
          }
        } catch {
          // ignore malformed frame
        }
      };

      socket.onclose = async (event) => {
        if (pingTimer) clearInterval(pingTimer);
        if (stopped) {
          setStatus('disconnected');
          return;
        }

        // 4003 = Forbidden (role/account); do not loop reconnect
        if (event.code === 4003) {
          setStatus('disconnected');
          return;
        }

        // 4001 = Expired or invalid access token; refresh once before reconnecting
        if (event.code === 4001) {
          try {
            const res = await api.post('/auth/refresh');
            setAccessToken(res.data.access_token);
          } catch {
            setAccessToken(null);
            setStatus('disconnected');
            return;
          }
        }

        setStatus('reconnecting');
        const delay = Math.min(15000, 1000 * Math.pow(2, attempt));
        attempt += 1;
        reconnectTimer = window.setTimeout(connect, delay);
      };

      socket.onerror = () => {
        if (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING) {
          socket.close();
        }
      };
    };

    connect();

    return () => {
      stopped = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (pingTimer) clearInterval(pingTimer);
      if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
        ws.close();
      }
    };
  }, [enabled]);

  return status;
}
