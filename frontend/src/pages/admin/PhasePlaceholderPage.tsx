import React from 'react';
import { Clock } from 'lucide-react';

export const PhasePlaceholderPage: React.FC<{
  title: string;
  phase: 'Phase 2' | 'Phase 3';
  description: string;
}> = ({ title, phase, description }) => (
  <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center max-w-2xl mx-auto mt-8">
    <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-blue-50 text-blue-600">
      <Clock className="h-6 w-6" />
    </div>
    <span className="inline-block rounded-full bg-blue-100 px-3 py-1 text-xs font-semibold text-blue-800 mb-3">
      Scheduled for {phase}
    </span>
    <h1 className="text-xl font-bold text-slate-900">{title}</h1>
    <p className="mt-2 text-sm text-slate-600">{description}</p>
  </div>
);
