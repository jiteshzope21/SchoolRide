import React, { useCallback, useEffect, useState } from 'react';
import { Bell, CheckCheck } from 'lucide-react';
import { api, extractErrorMessage } from '../../services/api';
import { useToast } from '../../contexts/ToastContext';
import { PaginatedResponse } from '../../types';
import { EmptyState, ErrorState, LoadingSkeleton, Pagination, StatusBadge } from '../../components/UI';

interface NotificationRow {
  id: string;
  notification_type: string;
  title: string;
  message: string;
  is_read: boolean;
  delivery_status: string;
  created_at: string;
}

export const NotificationsPage: React.FC = () => {
  const { showToast } = useToast();
  const [data, setData] = useState<PaginatedResponse<NotificationRow> | null>(null);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.get<PaginatedResponse<NotificationRow>>('/notifications', { params: { page, page_size: 20 } });
      setData(res.data);
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [page]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const markAll = async () => {
    try {
      await api.post('/notifications/read-all');
      showToast('All notifications marked read');
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-900 flex items-center gap-2">
            <Bell className="h-6 w-6 text-blue-600" /> Notifications
          </h1>
          <p className="text-sm text-slate-500">Operational alerts, route deviations, and emergency notifications.</p>
        </div>
        <button onClick={markAll} className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold hover:bg-slate-50">
          <CheckCheck className="h-4 w-4" /> Mark All Read
        </button>
      </div>

      {loading ? (
        <LoadingSkeleton />
      ) : error ? (
        <ErrorState message={error} onRetry={loadData} />
      ) : !data || data.items.length === 0 ? (
        <EmptyState title="No notifications" description="System alerts and incident notifications will appear here." />
      ) : (
        <div className="rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden">
          <div className="divide-y divide-slate-100">
            {data.items.map((n) => (
              <div key={n.id} className={`p-4 flex items-start justify-between gap-4 ${!n.is_read ? 'bg-blue-50/40' : ''}`}>
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-sm text-slate-900">{n.title}</span>
                    <StatusBadge status={n.notification_type} />
                  </div>
                  <p className="text-xs text-slate-600 mt-1">{n.message}</p>
                  <div className="text-[11px] text-slate-400 mt-1">{new Date(n.created_at).toLocaleString()}</div>
                </div>
                <StatusBadge status={n.is_read ? 'READ' : 'UNREAD'} />
              </div>
            ))}
          </div>
          <Pagination page={data.page} totalPages={data.total_pages} total={data.total} onPageChange={setPage} />
        </div>
      )}
    </div>
  );
};
