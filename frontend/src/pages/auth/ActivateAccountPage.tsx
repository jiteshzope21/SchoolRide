import React, { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { CheckCircle2, ShieldCheck, AlertTriangle, Bus } from 'lucide-react';
import { api, extractErrorMessage } from '../../services/api';

interface ActivationStatus {
  valid: boolean;
  full_name?: string;
  mobile_number?: string;
  school_name?: string;
  expires_at?: string;
  reason?: string;
}

export const ActivateAccountPage: React.FC = () => {
  const [params] = useSearchParams();
  const token = params.get('token') || '';
  const [status, setStatus] = useState<ActivationStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  useEffect(() => {
    if (!token) {
      setStatus({ valid: false, reason: 'Missing activation token in URL.' });
      setLoading(false);
      return;
    }
    api
      .get<ActivationStatus>('/auth/activation-status', { params: { token } })
      .then((res) => setStatus(res.data))
      .catch((err) => setStatus({ valid: false, reason: extractErrorMessage(err) }))
      .finally(() => setLoading(false));
  }, [token]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (password.length < 8) {
      setError('Password must be at least 8 characters long.');
      return;
    }
    if (password !== confirm) {
      setError('Passwords do not match.');
      return;
    }
    setSubmitting(true);
    try {
      await api.post('/auth/activate-parent', { token, new_password: password });
      setDone(true);
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-white rounded-2xl border border-slate-200 shadow-sm p-6 space-y-5">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-brand-600 text-white flex items-center justify-center">
            <Bus className="w-5 h-5" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-slate-900">Activate Parent Account</h1>
            <p className="text-xs text-slate-500">SchoolRide Parent Onboarding</p>
          </div>
        </div>

        {loading && <p className="text-sm text-slate-600">Validating activation link...</p>}

        {!loading && done && (
          <div className="space-y-4">
            <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200 flex items-start gap-3">
              <CheckCircle2 className="w-5 h-5 text-emerald-600 shrink-0 mt-0.5" />
              <div className="text-sm text-emerald-900">
                <p className="font-semibold">Account Activated</p>
                <p className="mt-1">Your password has been set. You can now sign in to the Parent Portal.</p>
              </div>
            </div>
            <Link
              to="/login/parent"
              className="block w-full text-center py-2.5 rounded-lg bg-brand-600 hover:bg-brand-700 text-white text-sm font-medium"
            >
              Go to Parent Login
            </Link>
          </div>
        )}

        {!loading && !done && status && !status.valid && (
          <div className="space-y-4">
            <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 flex items-start gap-3">
              <AlertTriangle className="w-5 h-5 text-rose-600 shrink-0 mt-0.5" />
              <div className="text-sm text-rose-900">
                <p className="font-semibold">Activation Link Unavailable</p>
                <p className="mt-1">{status.reason || 'Invalid or expired activation link.'}</p>
              </div>
            </div>
            <Link to="/" className="block text-center text-sm text-brand-700 hover:underline">
              Return to Home
            </Link>
          </div>
        )}

        {!loading && !done && status?.valid && (
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-700 space-y-1">
              <div className="flex items-center gap-1.5 font-semibold text-slate-900">
                <ShieldCheck className="w-4 h-4 text-brand-600" />
                {status.school_name || 'SchoolRide'}
              </div>
              <p>Parent: <span className="font-medium">{status.full_name}</span></p>
              <p>Mobile: <span className="font-medium">{status.mobile_number}</span></p>
            </div>

            {error && <div className="p-3 rounded-lg bg-rose-50 text-rose-700 text-xs">{error}</div>}

            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Create Password (min 8 chars)</label>
              <input
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm"
                placeholder="Enter a strong password"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Confirm Password</label>
              <input
                type="password"
                required
                minLength={8}
                value={confirm}
                onChange={(e) => setConfirm(e.target.value)}
                className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm"
                placeholder="Re-enter password"
              />
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full py-2.5 rounded-lg bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white text-sm font-medium"
            >
              {submitting ? 'Activating...' : 'Activate Account & Set Password'}
            </button>
          </form>
        )}
      </div>
    </div>
  );
};
