import React, { createContext, useContext, useEffect, useState, useCallback } from 'react';
import { api, setAccessToken } from '../services/api';
import { UserMe, UserRole } from '../types';

interface AuthContextValue {
  user: UserMe | null;
  loading: boolean;
  login: (role: UserRole, identifier: string, password: string) => Promise<UserMe>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);
const SESSION_HINT_KEY = 'schoolride_has_session';
let inFlightRefresh: Promise<{ access_token: string; user: UserMe } | null> | null = null;

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<UserMe | null>(null);
  const [loading, setLoading] = useState(true);

  const refreshUser = useCallback(async () => {
    if (localStorage.getItem(SESSION_HINT_KEY) !== '1') {
      setAccessToken(null);
      setUser(null);
      setLoading(false);
      return;
    }

    try {
      if (!inFlightRefresh) {
        inFlightRefresh = api
          .post('/auth/refresh')
          .then((res) => res.data)
          .catch(() => null)
          .finally(() => {
            inFlightRefresh = null;
          });
      }
      const data = await inFlightRefresh;
      if (data) {
        setAccessToken(data.access_token);
        setUser(data.user);
      } else {
        localStorage.removeItem(SESSION_HINT_KEY);
        setAccessToken(null);
        setUser(null);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshUser();
  }, [refreshUser]);

  const login = async (role: UserRole, identifier: string, password: string): Promise<UserMe> => {
    const res = await api.post('/auth/login', { role, identifier, password });
    localStorage.setItem(SESSION_HINT_KEY, '1');
    setAccessToken(res.data.access_token);
    setUser(res.data.user);
    return res.data.user;
  };

  const logout = async () => {
    try {
      await api.post('/auth/logout');
    } catch {
      // Ignore network errors on logout
    } finally {
      localStorage.removeItem(SESSION_HINT_KEY);
      setAccessToken(null);
      setUser(null);
    }
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, logout, refreshUser }}>
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
};
