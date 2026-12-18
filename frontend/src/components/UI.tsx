import React from 'react';
import { AlertCircle, ChevronLeft, ChevronRight, Inbox, X } from 'lucide-react';

export const StatusBadge: React.FC<{ status: string }> = ({ status }) => {
  const normalized = (status || '').toUpperCase();
  let cls = 'bg-slate-100 text-slate-700 border-slate-200';
  if (['ACTIVE', 'AVAILABLE', 'REQUIRED', 'VERIFIED'].includes(normalized)) {
    cls = 'bg-emerald-50 text-emerald-700 border-emerald-200';
  } else if (['ASSIGNED', 'HARDWARE', 'DRIVER_MOBILE', 'MORNING_PICKUP', 'AFTERNOON_DROP'].includes(normalized)) {
    cls = 'bg-blue-50 text-blue-700 border-blue-200';
  } else if (['MAINTENANCE', 'ON_LEAVE', 'UNALLOCATED', 'PENDING'].includes(normalized)) {
    cls = 'bg-amber-50 text-amber-700 border-amber-200';
  } else if (['INACTIVE', 'SUSPENDED', 'NOT_REQUIRED'].includes(normalized)) {
    cls = 'bg-red-50 text-red-700 border-red-200';
  }
  return (
    <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${cls}`}>
      {status}
    </span>
  );
};

export const Modal: React.FC<{
  open: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
  maxWidth?: string;
}> = ({ open, onClose, title, children, maxWidth = 'max-w-2xl' }) => {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-slate-900/50 p-4 overflow-y-auto">
      <div className={`w-full ${maxWidth} rounded-xl bg-white shadow-xl border border-slate-200 my-8`}>
        <div className="flex items-center justify-between border-b border-slate-200 px-6 py-4">
          <h3 className="text-lg font-semibold text-slate-900">{title}</h3>
          <button onClick={onClose} className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-600">
            <X className="h-5 w-5" />
          </button>
        </div>
        <div className="p-6 max-h-[80vh] overflow-y-auto">{children}</div>
      </div>
    </div>
  );
};

export const EmptyState: React.FC<{
  title: string;
  description: string;
  action?: React.ReactNode;
}> = ({ title, description, action }) => (
  <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-300 bg-white py-12 px-6 text-center">
    <div className="rounded-full bg-slate-100 p-3 text-slate-500 mb-3">
      <Inbox className="h-6 w-6" />
    </div>
    <h4 className="text-base font-semibold text-slate-900">{title}</h4>
    <p className="mt-1 text-sm text-slate-500 max-w-md">{description}</p>
    {action && <div className="mt-4">{action}</div>}
  </div>
);

export const ErrorState: React.FC<{ message: string; onRetry?: () => void }> = ({ message, onRetry }) => (
  <div className="flex flex-col items-center justify-center rounded-xl border border-red-200 bg-red-50/50 py-10 px-6 text-center">
    <AlertCircle className="h-8 w-8 text-red-600 mb-2" />
    <p className="text-sm font-medium text-red-900">{message}</p>
    {onRetry && (
      <button
        onClick={onRetry}
        className="mt-3 rounded-lg bg-red-600 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-red-700"
      >
        Retry
      </button>
    )}
  </div>
);

export const LoadingSkeleton: React.FC<{ rows?: number }> = ({ rows = 5 }) => (
  <div className="space-y-3 animate-pulse">
    {Array.from({ length: rows }).map((_, i) => (
      <div key={i} className="h-12 rounded-lg bg-slate-200/70" />
    ))}
  </div>
);

export const Pagination: React.FC<{
  page: number;
  totalPages: number;
  total: number;
  onPageChange: (p: number) => void;
}> = ({ page, totalPages, total, onPageChange }) => {
  if (total <= 0) return null;
  return (
    <div className="flex items-center justify-between border-t border-slate-200 bg-white px-4 py-3 text-sm text-slate-600">
      <span>
        Page <strong>{page}</strong> of <strong>{totalPages}</strong> ({total} total)
      </span>
      <div className="flex items-center gap-2">
        <button
          disabled={page <= 1}
          onClick={() => onPageChange(page - 1)}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-2.5 py-1 text-xs font-medium disabled:opacity-40 hover:bg-slate-50"
        >
          <ChevronLeft className="h-4 w-4" /> Prev
        </button>
        <button
          disabled={page >= totalPages}
          onClick={() => onPageChange(page + 1)}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-2.5 py-1 text-xs font-medium disabled:opacity-40 hover:bg-slate-50"
        >
          Next <ChevronRight className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
};
