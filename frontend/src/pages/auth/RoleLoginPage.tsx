import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { ArrowLeft, Bus, ShieldCheck, Users, Navigation, AlertCircle } from 'lucide-react';
import { useAuth } from '../../contexts/AuthContext';
import { extractErrorMessage } from '../../services/api';
import { UserRole } from '../../types';

const loginSchema = z.object({
  identifier: z.string().min(3, 'Enter a valid email or mobile number'),
  password: z.string().min(1, 'Password is required'),
});

type LoginFormValues = z.infer<typeof loginSchema>;

const ROLE_META: Record<
  UserRole,
  { title: string; subtitle: string; identifierLabel: string; identifierPlaceholder: string; icon: React.ElementType }
> = {
  SCHOOL_ADMIN: {
    title: 'School Administration Login',
    subtitle: 'Sign in with your administrator email and password.',
    identifierLabel: 'Administrator Email',
    identifierPlaceholder: 'admin@school.edu',
    icon: ShieldCheck,
  },
  PARENT: {
    title: 'Parent / Guardian Login',
    subtitle: 'Sign in with your registered mobile number or email.',
    identifierLabel: 'Mobile Number or Email',
    identifierPlaceholder: '+919800000001 or parent@example.com',
    icon: Users,
  },
  DRIVER: {
    title: 'Bus Driver Login',
    subtitle: 'Sign in with your registered mobile number.',
    identifierLabel: 'Registered Mobile Number',
    identifierPlaceholder: '+919900000001',
    icon: Navigation,
  },
};

export const RoleLoginPage: React.FC<{ role: UserRole }> = ({ role }) => {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const meta = ROLE_META[role];
  const Icon = meta.icon;

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
  });

  const onSubmit = async (values: LoginFormValues) => {
    setErrorMsg(null);
    try {
      const user = await login(role, values.identifier, values.password);
      if (user.must_change_password) {
        navigate('/change-password', { replace: true });
        return;
      }
      if (user.role === 'SCHOOL_ADMIN') navigate('/admin', { replace: true });
      else if (user.role === 'DRIVER') navigate('/driver', { replace: true });
      else navigate('/parent', { replace: true });
    } catch (err) {
      setErrorMsg(extractErrorMessage(err));
    }
  };

  return (
    <div className="min-h-screen flex flex-col justify-center bg-slate-50 px-4 py-10">
      <div className="mx-auto w-full max-w-md">
        <Link
          to="/"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900 mb-6"
        >
          <ArrowLeft className="h-4 w-4" /> Back to Role Selection
        </Link>

        <div className="rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
          <div className="flex items-center gap-3 mb-6">
            <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-navy-900 text-white">
              <Icon className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-1.5 text-xs font-semibold text-blue-600 uppercase tracking-wider">
                <Bus className="h-3.5 w-3.5" /> SchoolRide
              </div>
              <h1 className="text-xl font-bold text-slate-900">{meta.title}</h1>
            </div>
          </div>

          <p className="text-sm text-slate-600 mb-6">{meta.subtitle}</p>

          {errorMsg && (
            <div className="mb-5 flex items-start gap-2.5 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">
              <AlertCircle className="h-4 w-4 text-red-600 shrink-0 mt-0.5" />
              <span>{errorMsg}</span>
            </div>
          )}

          <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
            <div>
              <label className="block text-sm font-medium text-slate-700 mb-1">{meta.identifierLabel}</label>
              <input
                type="text"
                placeholder={meta.identifierPlaceholder}
                {...register('identifier')}
                className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm focus:border-blue-600 focus:outline-none focus:ring-2 focus:ring-blue-600/20"
              />
              {errors.identifier && <p className="mt-1 text-xs text-red-600">{errors.identifier.message}</p>}
            </div>

            <div>
              <label className="block text-sm font-medium text-slate-700 mb-1">Password</label>
              <input
                type="password"
                placeholder="Enter your password"
                {...register('password')}
                className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm focus:border-blue-600 focus:outline-none focus:ring-2 focus:ring-blue-600/20"
              />
              {errors.password && <p className="mt-1 text-xs text-red-600">{errors.password.message}</p>}
            </div>

            <button
              type="submit"
              disabled={isSubmitting}
              className="w-full rounded-xl bg-navy-900 py-2.5 text-sm font-semibold text-white hover:bg-navy-800 disabled:opacity-60 transition-colors"
            >
              {isSubmitting ? 'Signing in...' : 'Sign In'}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
};
