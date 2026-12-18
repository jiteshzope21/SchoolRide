import React, { useEffect, useState } from 'react';
import { api, extractErrorMessage } from '../../services/api';
import { useToast } from '../../contexts/ToastContext';
import { GPSSourceType, SchoolSettings } from '../../types';
import { ErrorState, LoadingSkeleton } from '../../components/UI';
import { SchoolMap } from '../../components/maps/SchoolMap';

export const SchoolSettingsPage: React.FC = () => {
  const { showToast } = useToast();
  const [settings, setSettings] = useState<SchoolSettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const loadSettings = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.get<SchoolSettings>('/admin/school');
      setSettings(res.data);
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadSettings();
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!settings) return;
    setSaving(true);
    try {
      const res = await api.put<SchoolSettings>('/admin/school', {
        name: settings.name,
        address: settings.address,
        contact_number: settings.contact_number,
        transport_contact: settings.transport_contact,
        academic_year: settings.academic_year,
        location: settings.location,
        configuration: settings.configuration,
      });
      setSettings(res.data);
      showToast('School settings saved');
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <LoadingSkeleton />;
  if (error || !settings) return <ErrorState message={error || 'Failed to load settings'} onRetry={loadSettings} />;

  return (
    <div className="space-y-6 max-w-4xl">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">School Settings</h1>
        <p className="text-sm text-slate-500">Configure school campus coordinates, contacts, and transportation defaults.</p>
      </div>

      <form onSubmit={handleSave} className="space-y-6 rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">School Name</label>
            <input required value={settings.name} onChange={(e) => setSettings({ ...settings, name: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Academic Year</label>
            <input required value={settings.academic_year} onChange={(e) => setSettings({ ...settings, academic_year: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">School Contact</label>
            <input required value={settings.contact_number} onChange={(e) => setSettings({ ...settings, contact_number: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Transport Dept Contact</label>
            <input required value={settings.transport_contact} onChange={(e) => setSettings({ ...settings, transport_contact: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          </div>
          <div className="sm:col-span-2">
            <label className="block text-xs font-medium text-slate-700 mb-1">School Address</label>
            <input required value={settings.address} onChange={(e) => setSettings({ ...settings, address: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Default Geofence Radius (meters)</label>
            <input
              type="number"
              min={30}
              max={1000}
              value={settings.configuration.default_geofence_radius_meters}
              onChange={(e) =>
                setSettings({
                  ...settings,
                  configuration: { ...settings.configuration, default_geofence_radius_meters: Number(e.target.value) },
                })
              }
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Default GPS Source</label>
            <select
              value={settings.configuration.default_gps_source}
              onChange={(e) =>
                setSettings({
                  ...settings,
                  configuration: { ...settings.configuration, default_gps_source: e.target.value as GPSSourceType },
                })
              }
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="HARDWARE">HARDWARE</option>
              <option value="DRIVER_MOBILE">DRIVER_MOBILE</option>
            </select>
          </div>
        </div>

        <div>
          <label className="block text-xs font-medium text-slate-700 mb-1">
            School Campus Location ({settings.location.lat}, {settings.location.lng})
          </label>
          <SchoolMap
            center={[settings.location.lat, settings.location.lng]}
            heightClass="h-60"
            interactivePick
            onPickLocation={(lat, lng) => setSettings({ ...settings, location: { lat, lng } })}
            markers={[{ id: 'school', lat: settings.location.lat, lng: settings.location.lng, label: settings.name, type: 'school' }]}
          />
        </div>

        <div className="flex justify-end">
          <button type="submit" disabled={saving} className="rounded-xl bg-navy-900 px-5 py-2.5 text-sm font-semibold text-white hover:bg-navy-800">
            {saving ? 'Saving...' : 'Save Settings'}
          </button>
        </div>
      </form>
    </div>
  );
};
