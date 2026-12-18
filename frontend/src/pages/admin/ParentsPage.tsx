import React, { useEffect, useState, useCallback } from 'react';
import { Plus, Search, KeyRound, Link2, Edit2, Send, UserX, Copy } from 'lucide-react';
import { api, extractErrorMessage } from '../../services/api';
import { useToast } from '../../contexts/ToastContext';
import { PaginatedResponse, Parent, Student } from '../../types';
import { EmptyState, ErrorState, LoadingSkeleton, Modal, Pagination, StatusBadge } from '../../components/UI';

export const ParentsPage: React.FC = () => {
  const { showToast } = useToast();
  const [data, setData] = useState<PaginatedResponse<Parent> | null>(null);
  const [students, setStudents] = useState<Student[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');

  const [createOpen, setCreateOpen] = useState(false);
  const [editing, setEditing] = useState<Parent | null>(null);
  const [linkTarget, setLinkTarget] = useState<Parent | null>(null);
  const [selectedStudents, setSelectedStudents] = useState<string[]>([]);
  const [studentSearch, setStudentSearch] = useState('');
  const [inviteModal, setInviteModal] = useState<{ parentName: string; url: string } | null>(null);
  const [saving, setSaving] = useState(false);

  const [form, setForm] = useState({
    full_name: '',
    mobile_number: '',
    email: '',
    initial_password: '',
    verified: true,
    linked_student_ids: [] as string[],
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [pRes, sRes] = await Promise.all([
        api.get<PaginatedResponse<Parent>>('/parents', { params: { page, page_size: 15, search: search || undefined } }),
        api.get<PaginatedResponse<Student>>('/students', { params: { page: 1, page_size: 100 } }),
      ]);
      setData(pRes.data);
      setStudents(sRes.data.items);
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [page, search]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      if (editing) {
        await api.put(`/parents/${editing.id}`, {
          full_name: form.full_name,
          mobile_number: form.mobile_number,
          email: form.email || null,
          verified: form.verified,
        });
        showToast('Parent profile updated');
      } else {
        await api.post('/parents', {
          full_name: form.full_name,
          mobile_number: form.mobile_number,
          email: form.email || null,
          initial_password: form.initial_password,
          verified: form.verified,
          linked_student_ids: form.linked_student_ids,
        });
        showToast('Parent account created (password change required on first login)');
      }
      setCreateOpen(false);
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleLinkStudents = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!linkTarget) return;
    setSaving(true);
    try {
      await api.post(`/parents/${linkTarget.id}/students`, {
        student_ids: selectedStudents,
        mode: 'replace',
      });
      showToast('Linked students updated');
      setLinkTarget(null);
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleResetPassword = async (p: Parent) => {
    const pwd = prompt(`Enter temporary password (min 8 chars) for ${p.full_name}:`);
    if (!pwd || pwd.length < 8) {
      if (pwd !== null) showToast('Password must be at least 8 characters', 'warning');
      return;
    }
    try {
      await api.post(`/parents/${p.id}/reset-password`, { new_password: pwd });
      showToast('Password reset. Parent must change it on next login.');
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Parents &amp; Guardians</h1>
          <p className="text-sm text-slate-500">Onboard verified parent accounts and manage child associations.</p>
        </div>
        <button
          onClick={() => {
            setEditing(null);
            setForm({ full_name: '', mobile_number: '', email: '', initial_password: '', verified: true, linked_student_ids: [] });
            setCreateOpen(true);
          }}
          className="inline-flex items-center gap-2 rounded-xl bg-navy-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-navy-800"
        >
          <Plus className="h-4 w-4" /> Create Parent Account
        </button>
      </div>

      <div className="bg-white p-4 rounded-xl border border-slate-200">
        <div className="relative max-w-sm">
          <Search className="h-4 w-4 text-slate-400 absolute left-3 top-3" />
          <input
            type="text"
            placeholder="Search name, mobile, or email..."
            value={search}
            onChange={(e) => { setSearch(e.target.value); setPage(1); }}
            className="w-full rounded-lg border border-slate-300 pl-9 pr-3 py-2 text-sm"
          />
        </div>
      </div>

      {loading ? (
        <LoadingSkeleton />
      ) : error ? (
        <ErrorState message={error} onRetry={loadData} />
      ) : !data || data.items.length === 0 ? (
        <EmptyState title="No parent accounts" description="Create verified parent accounts to grant access to child transport details." />
      ) : (
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3">Parent</th>
                  <th className="px-4 py-3">Contact</th>
                  <th className="px-4 py-3">Linked Children</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.items.map((p) => (
                  <tr key={p.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3 font-medium text-slate-900">{p.full_name}</td>
                    <td className="px-4 py-3 text-xs text-slate-600">
                      <div>{p.mobile_number}</div>
                      <div className="text-slate-400">{p.email || 'No email'}</div>
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-700">
                      {p.linked_students_summary.length > 0
                        ? p.linked_students_summary.map((s) => `${s.full_name} (${s.class_name}-${s.division})`).join(', ')
                        : <span className="text-slate-400">None linked</span>}
                    </td>
                    <td className="px-4 py-3 space-x-1">
                      <StatusBadge status={p.account_status} />
                      {p.verified && <StatusBadge status="VERIFIED" />}
                    </td>
                    <td className="px-4 py-3 text-right space-x-1.5">
                      <button
                        onClick={() => {
                          setEditing(p);
                          setForm({ full_name: p.full_name, mobile_number: p.mobile_number, email: p.email || '', initial_password: '', verified: p.verified, linked_student_ids: p.linked_student_ids });
                          setCreateOpen(true);
                        }}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium hover:bg-slate-100"
                      >
                        <Edit2 className="h-3.5 w-3.5" /> Edit
                      </button>
                      <button
                        onClick={() => { setLinkTarget(p); setSelectedStudents(p.linked_student_ids); setStudentSearch(''); }}
                        className="inline-flex items-center gap-1 rounded-lg border border-blue-200 px-2.5 py-1 text-xs font-medium text-blue-700 hover:bg-blue-50"
                      >
                        <Link2 className="h-3.5 w-3.5" /> Children
                      </button>
                      <button
                        onClick={async () => {
                          try {
                            const res = await api.post(`/parents/${p.id}/invite`);
                            setInviteModal({ parentName: p.full_name, url: res.data.activation_url });
                            showToast('Activation link generated');
                          } catch (err) {
                            showToast(extractErrorMessage(err), 'error');
                          }
                        }}
                        className="inline-flex items-center gap-1 rounded-lg border border-emerald-200 px-2.5 py-1 text-xs font-medium text-emerald-700 hover:bg-emerald-50"
                      >
                        <Send className="h-3.5 w-3.5" /> Invite
                      </button>
                      <button
                        onClick={() => handleResetPassword(p)}
                        className="inline-flex items-center gap-1 rounded-lg border border-amber-200 px-2.5 py-1 text-xs font-medium text-amber-800 hover:bg-amber-50"
                      >
                        <KeyRound className="h-3.5 w-3.5" /> Reset
                      </button>
                      {p.account_status !== 'INACTIVE' && (
                        <button
                          onClick={async () => {
                            if (!confirm(`Deactivate guardian ${p.full_name}?`)) return;
                            try {
                              await api.delete(`/parents/${p.id}`);
                              showToast('Guardian deactivated');
                              loadData();
                            } catch (err) {
                              showToast(extractErrorMessage(err), 'error');
                            }
                          }}
                          className="inline-flex items-center gap-1 rounded-lg border border-rose-200 px-2.5 py-1 text-xs font-medium text-rose-700 hover:bg-rose-50"
                        >
                          <UserX className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination page={data.page} totalPages={data.total_pages} total={data.total} onPageChange={setPage} />
        </div>
      )}

      <Modal open={createOpen} onClose={() => setCreateOpen(false)} title={editing ? 'Edit Parent' : 'Create Parent Account'}>
        <form onSubmit={handleSave} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Full Name *</label>
              <input required value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Mobile Number *</label>
              <input required value={form.mobile_number} onChange={(e) => setForm({ ...form, mobile_number: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Email</label>
              <input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
            {!editing && (
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Initial Password (min 8 chars) *</label>
                <input required type="password" minLength={8} value={form.initial_password} onChange={(e) => setForm({ ...form, initial_password: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
              </div>
            )}
          </div>
          {!editing && (
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Link Students</label>
              <select
                multiple
                value={form.linked_student_ids}
                onChange={(e) => setForm({ ...form, linked_student_ids: Array.from(e.target.selectedOptions, (o) => o.value) })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm h-28"
              >
                {students.map((s) => (
                  <option key={s.id} value={s.id}>{s.full_name} ({s.admission_number})</option>
                ))}
              </select>
            </div>
          )}
          <div className="flex justify-end gap-3 pt-2 border-t border-slate-200">
            <button type="button" onClick={() => setCreateOpen(false)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
            <button type="submit" disabled={saving} className="rounded-lg bg-navy-900 px-4 py-2 text-sm font-semibold text-white">
              {saving ? 'Saving...' : editing ? 'Save Changes' : 'Create Parent'}
            </button>
          </div>
        </form>
      </Modal>

      <Modal open={Boolean(linkTarget)} onClose={() => setLinkTarget(null)} title={`Link Children — ${linkTarget?.full_name}`}>
        <form onSubmit={handleLinkStudents} className="space-y-4">
          <input
            type="text"
            placeholder="Filter students by name or admission #..."
            value={studentSearch}
            onChange={(e) => setStudentSearch(e.target.value)}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
          <div className="max-h-56 overflow-y-auto divide-y divide-slate-100 border border-slate-200 rounded-lg">
            {students
              .filter(
                (s) =>
                  !studentSearch.trim() ||
                  s.full_name.toLowerCase().includes(studentSearch.toLowerCase()) ||
                  s.admission_number.toLowerCase().includes(studentSearch.toLowerCase()),
              )
              .map((s) => {
                const checked = selectedStudents.includes(s.id);
                return (
                  <label key={s.id} className="flex items-center gap-3 px-3 py-2 text-xs hover:bg-slate-50 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() =>
                        setSelectedStudents((prev) =>
                          checked ? prev.filter((id) => id !== s.id) : [...prev, s.id],
                        )
                      }
                    />
                    <span className="font-medium text-slate-900">{s.full_name}</span>
                    <span className="text-slate-500">#{s.admission_number} · Class {s.class_name}-{s.division}</span>
                  </label>
                );
              })}
          </div>
          <div className="flex justify-end gap-3">
            <button type="button" onClick={() => setLinkTarget(null)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
            <button type="submit" disabled={saving} className="rounded-lg bg-navy-900 px-4 py-2 text-sm font-semibold text-white">Save Associations</button>
          </div>
        </form>
      </Modal>

      <Modal open={Boolean(inviteModal)} onClose={() => setInviteModal(null)} title={`Activation Link — ${inviteModal?.parentName}`}>
        <div className="space-y-3 text-sm">
          <p className="text-xs text-slate-600">
            Share this single-use link (valid 72 hours) with the parent so they can activate their account and set a password:
          </p>
          <code className="block p-3 rounded-lg bg-slate-100 text-xs break-all">{inviteModal?.url}</code>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => { if (inviteModal) { navigator.clipboard.writeText(inviteModal.url); showToast('Link copied'); } }}
              className="inline-flex items-center gap-1.5 rounded-lg bg-navy-900 px-4 py-2 text-xs font-semibold text-white"
            >
              <Copy className="h-3.5 w-3.5" /> Copy Link
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
};
