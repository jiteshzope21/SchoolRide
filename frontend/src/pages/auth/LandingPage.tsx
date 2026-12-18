import React from 'react';
import { Link } from 'react-router-dom';
import { Bus, ShieldCheck, Users, Navigation, ArrowRight, Lock } from 'lucide-react';

export const LandingPage: React.FC = () => {
  const roles = [
    {
      title: 'School Administration',
      description: 'Manage students, parents, drivers, fleet capacity, routes, stops, and school transport policies.',
      path: '/login/admin',
      icon: ShieldCheck,
      accent: 'bg-navy-900 text-white hover:bg-navy-800',
      badge: 'Admin Portal',
    },
    {
      title: 'Parent / Guardian',
      description: 'View your linked children, assigned school bus, driver details, and designated pickup/drop stops.',
      path: '/login/parent',
      icon: Users,
      accent: 'bg-blue-600 text-white hover:bg-blue-700',
      badge: 'Parent Portal',
    },
    {
      title: 'Bus Driver',
      description: 'Access your assigned vehicle, route stops, and authorized student roster on mobile.',
      path: '/login/driver',
      icon: Navigation,
      accent: 'bg-emerald-600 text-white hover:bg-emerald-700',
      badge: 'Driver Portal',
    },
  ];

  return (
    <div className="min-h-screen flex flex-col bg-slate-50">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-navy-900 text-white shadow-sm">
              <Bus className="h-5 w-5" />
            </div>
            <div>
              <span className="text-lg font-bold tracking-tight text-slate-900">SchoolRide</span>
              <span className="ml-2 rounded-md bg-blue-50 px-2 py-0.5 text-xs font-medium text-blue-700">
                Phase 1
              </span>
            </div>
          </div>
          <div className="flex items-center gap-2 text-xs text-slate-500">
            <Lock className="h-3.5 w-3.5" />
            <span>Role-Based Access &amp; Student Privacy Protected</span>
          </div>
        </div>
      </header>

      <main className="flex-1 flex flex-col justify-center mx-auto max-w-6xl w-full px-6 py-12">
        <div className="max-w-2xl mb-10">
          <h1 className="text-3xl sm:text-4xl font-bold tracking-tight text-slate-900">
            Safe, Reliable School Transportation Management
          </h1>
          <p className="mt-3 text-base text-slate-600 leading-relaxed">
            SchoolRide connects school administrators, bus drivers, and parents on a single centralized platform—ensuring accurate student transport allocations, route clarity, and strict data privacy.
          </p>
        </div>

        <div className="grid gap-6 md:grid-cols-3">
          {roles.map((r) => {
            const Icon = r.icon;
            return (
              <div
                key={r.path}
                className="flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-6 shadow-sm hover:shadow-md transition-shadow"
              >
                <div>
                  <div className="flex items-center justify-between mb-4">
                    <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-slate-100 text-slate-800">
                      <Icon className="h-5 w-5" />
                    </div>
                    <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                      {r.badge}
                    </span>
                  </div>
                  <h2 className="text-xl font-semibold text-slate-900">{r.title}</h2>
                  <p className="mt-2 text-sm text-slate-600 leading-relaxed">{r.description}</p>
                </div>
                <Link
                  to={r.path}
                  className={`mt-6 inline-flex items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold transition-colors ${r.accent}`}
                >
                  Sign In <ArrowRight className="h-4 w-4" />
                </Link>
              </div>
            );
          })}
        </div>
      </main>

      <footer className="border-t border-slate-200 bg-white py-5 text-center text-xs text-slate-500">
        SchoolRide Transportation Platform &bull; Built for real-world school operations
      </footer>
    </div>
  );
};
