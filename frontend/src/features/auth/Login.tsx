import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuthStore } from '@/store/auth.store';
import { authService } from '@/services/authService';
import { AlertCircle, Eye, EyeOff, ArrowLeft, CalendarCheck, FilePlus, Receipt, Bell, BarChart3 } from 'lucide-react';
import MalasakitColoredLogo from '@/assets/malasakit/PrimaryLogo-Colored.svg';
import careHandsPhoto from '@/assets/auth/login-hands-care.jpg';
import type { LoginCredentials, AuthError } from '@/types/auth';
import toast from 'react-hot-toast';
import { SystemBranding } from '@/config/branding';

/** The product highlights shown on the brand cover, in the same order. */
const highlights = [
  { icon: CalendarCheck, label: 'Appointments' },
  { icon: FilePlus, label: 'Records' },
  { icon: Receipt, label: 'Billing' },
  { icon: Bell, label: 'Reminders' },
  { icon: BarChart3, label: 'Analytics' },
];

/** Moves the "flashlight" across the feature tiles: each tile gets the cursor position relative to itself,
    so the rim of a neighbouring tile catches the light too. Styles: `.liquid-glass` in index.css. */
const moveFlashlight = (e: React.PointerEvent<HTMLUListElement>) => {
  e.currentTarget.querySelectorAll<HTMLElement>('li').forEach((tile) => {
    const rect = tile.getBoundingClientRect();
    tile.style.setProperty('--mx', `${e.clientX - rect.left}px`);
    tile.style.setProperty('--my', `${e.clientY - rect.top}px`);
  });
};

const fieldClass =
  'block w-full h-12 px-4 rounded-xl bg-clinical-cloud border border-transparent text-sm text-gray-900 placeholder-gray-400 transition focus:outline-none focus:bg-white focus:border-care-blue focus:ring-4 focus:ring-care-blue/15 disabled:opacity-60';

export const Login: React.FC = () => {
  const navigate = useNavigate();
  const { setAuth } = useAuthStore();
  
  const [credentials, setCredentials] = useState<LoginCredentials>({
    email: '',
    password: ''
  });
  
  const [showPassword, setShowPassword] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string>('');

  const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const { name, value } = e.target;
    setCredentials(prev => ({ ...prev, [name]: value }));
    setError('');
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');

    if (!credentials.email || !credentials.password) {
      setError('Please enter both email and password');
      return;
    }

    setIsLoading(true);

    try {
      // Normalize email to lowercase before sending to prevent case-sensitive login failures.
      const normalizedCredentials = {
        ...credentials,
        email: credentials.email.trim().toLowerCase(),
      };
      const response = await authService.login(normalizedCredentials);
      
      setAuth(response.user, response.tokens);
      
      toast.success(`Welcome back, ${response.user.first_name}!`);

      // 1. Mandatory first-login password change takes highest priority
      if (response.user.must_change_password) {
        navigate('/change-password', { replace: true });
      // 2. Owner must complete clinic setup before anything else
      } else if (
        (response.user.roles ?? [response.user.role]).includes('OWNER') &&
        !response.user.clinic_setup_complete
      ) {
        navigate('/clinic-setup', { replace: true });
      } else {
        navigate('/dashboard', { replace: true });
      }
      
    } catch (error: any) {
      console.error('Login error:', error);
      
      const authError = error as AuthError;
      const errorMessage = 
        authError.detail || 
        'Login failed. Please check your credentials and try again.';
      
      setError(errorMessage);
      toast.error(errorMessage);
      
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="relative min-h-screen overflow-hidden flex flex-col items-center justify-center gap-3 p-4 sm:p-6 bg-[linear-gradient(135deg,#144A86_0%,#0575E6_72%,#5CDB95_140%)]">
      {/* Brand icon as a large ghost shape behind the card (official Icon SVG path from the Media Pack) */}
      <svg
        viewBox="0 0 168 126"
        className="absolute right-0 bottom-0 w-[55vw] max-w-[820px] translate-x-[16%] translate-y-[14%] pointer-events-none"
        fill="none"
        aria-hidden="true"
      >
        <path d="M25.124 0C52.8747 0.000164749 75.3709 22.4964 75.3711 50.2471V115.569C75.371 121.119 70.8714 125.618 65.3213 125.618H10.0498C4.4997 125.618 0.000123569 121.119 0 115.569V10.0498C0 4.49963 4.49963 0 10.0498 0H25.124ZM92.1211 25.124C115.247 25.1241 133.994 43.8706 133.994 66.9961V115.569C133.994 121.119 129.494 125.618 123.944 125.618H93.7959C88.2458 125.618 83.7463 121.119 83.7461 115.569V33.498C83.7462 28.873 87.496 25.124 92.1211 25.124ZM147.393 50.2471C158.493 50.2471 167.491 59.2463 167.491 70.3467V115.569C167.491 121.119 162.992 125.618 157.442 125.618H152.417C146.867 125.618 142.368 121.119 142.368 115.569V55.2725C142.368 52.4974 144.618 50.2471 147.393 50.2471Z" fill="#FFFFFF" fillOpacity="0.08" stroke="#FFFFFF" strokeOpacity="0.3" strokeWidth="1" vectorEffect="non-scaling-stroke" />
      </svg>

      <main className="relative z-10 w-full max-w-md lg:max-w-6xl lg:min-h-[min(46rem,calc(100vh-5.5rem))] grid lg:grid-cols-2 rounded-[2rem] bg-white p-2.5 shadow-2xl shadow-black/25">
        {/* Photo panel (desktop) */}
        <section className="hidden lg:flex relative flex-col justify-between overflow-hidden rounded-[1.5rem] bg-[#0A284A] p-10 xl:p-12">
          <img src={careHandsPhoto} alt="" className="absolute inset-x-0 top-0 w-full h-[72%] object-cover object-[62%_center]" />
          {/* Brand blue over the photo: keeps the text readable and ties the image to the palette */}
          <div className="absolute inset-0 bg-[linear-gradient(to_bottom,rgba(20,74,134,0.55)_0%,rgba(20,74,134,0.05)_20%,rgba(20,74,134,0.3)_42%,rgba(10,40,74,0.85)_58%,rgb(10,40,74)_72%)]" aria-hidden="true" />

          {/* Soft brand-colored light behind the glass tiles, so the blur has something to bend */}
          <div className="absolute -bottom-12 left-4 w-60 h-44 rounded-full bg-care-blue/70 blur-3xl pointer-events-none" aria-hidden="true" />
          <div className="absolute -bottom-6 right-2 w-48 h-36 rounded-full bg-healing-mint/35 blur-3xl pointer-events-none" aria-hidden="true" />

          <div className="relative flex items-center gap-4">
            <span className="text-xs font-semibold uppercase tracking-[0.2em] text-white">Clinic Management System</span>
            <span className="h-px w-16 bg-white/60" aria-hidden="true" />
          </div>

          <div className="relative">
            <h1 className="text-5xl xl:text-6xl text-white leading-[1.08] tracking-tight">
              Designed with<br />
              <span className="font-heading text-healing-mint">Empathy</span>
            </h1>
            <p className="mt-5 max-w-sm text-base leading-relaxed text-white/90">
              Built to simplify clinic operations, reduce administrative workload, and support better patient care.
            </p>

            {/* Feature tiles: liquid glass with a cursor flashlight (decorative, not clickable) */}
            <ul onPointerMove={moveFlashlight} className="liquid-glass-row mt-8 -mx-5 xl:-mx-4 grid grid-cols-5 gap-1.5 xl:gap-2">
              {highlights.map(({ icon: Icon, label }) => (
                <li key={label} className="liquid-glass group flex flex-col items-center gap-2.5 rounded-2xl pt-4 pb-3 text-center">
                  <Icon
                    className="w-6 h-6 text-healing-mint transition-transform duration-300 group-hover:scale-110 motion-reduce:transform-none"
                    strokeWidth={1.5}
                    aria-hidden="true"
                  />
                  <span className="text-[10px] xl:text-[11.5px] font-medium text-white whitespace-nowrap">{label}</span>
                </li>
              ))}
            </ul>
          </div>
        </section>

        {/* Sign-in form */}
        <section className="flex flex-col px-5 py-6 sm:px-10 lg:px-14">
          <div>
            <Link
              to="/"
              className="inline-flex items-center text-sm text-steady-slate hover:text-care-blue transition-colors"
            >
              <ArrowLeft className="w-4 h-4 mr-1" aria-hidden="true" />
              Go back
            </Link>
          </div>

          <div className="flex justify-center mt-2 [@media(min-height:800px)]:mt-4">
            <img src={MalasakitColoredLogo} alt="Malasakit Logo" className="h-10 w-auto" />
          </div>

          <div className="flex-1 flex flex-col justify-center w-full max-w-sm mx-auto py-6 [@media(min-height:800px)]:py-10">
            <div className="text-center mb-6 [@media(min-height:800px)]:mb-8">
              <h2 className="text-4xl tracking-tight text-trust-harbor">Welcome back</h2>
              <p className="mt-3 text-sm text-steady-slate">Sign in to your account to continue</p>
            </div>

            <form className="space-y-5" onSubmit={handleSubmit}>
              {/* Error Display */}
              {error && (
                <div role="alert" className="flex items-start gap-3 rounded-xl bg-red-50 border border-red-200 p-4">
                  <AlertCircle className="w-5 h-5 text-red-600 shrink-0" aria-hidden="true" />
                  <p className="text-sm text-red-800">{error}</p>
                </div>
              )}

              {/* Email Field */}
              <div>
                <label htmlFor="email" className="block text-sm font-medium text-gray-700 mb-2">
                  Email Address
                </label>
                <input
                  id="email"
                  name="email"
                  type="email"
                  autoComplete="email"
                  required
                  value={credentials.email}
                  onChange={handleChange}
                  className={fieldClass}
                  placeholder="you@example.com"
                  disabled={isLoading}
                />
              </div>

              {/* Password Field */}
              <div>
                <label htmlFor="password" className="block text-sm font-medium text-gray-700 mb-2">
                  Password
                </label>
                <div className="relative">
                  <input
                    id="password"
                    name="password"
                    type={showPassword ? 'text' : 'password'}
                    autoComplete="current-password"
                    required
                    value={credentials.password}
                    onChange={handleChange}
                    className={`${fieldClass} pr-12`}
                    placeholder="Enter your password"
                    disabled={isLoading}
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword(!showPassword)}
                    className="absolute inset-y-0 right-0 px-4 flex items-center rounded-r-xl text-gray-400 hover:text-gray-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-care-blue"
                    disabled={isLoading}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                  >
                    {showPassword ? <EyeOff className="h-5 w-5" aria-hidden="true" /> : <Eye className="h-5 w-5" aria-hidden="true" />}
                  </button>
                </div>
                <div className="mt-3 text-right">
                  <Link to="/forgot-password" className="text-sm font-medium text-care-blue hover:text-trust-harbor">
                    Forgot password?
                  </Link>
                </div>
              </div>

              {/* Submit Button */}
              <button
                type="submit"
                disabled={isLoading}
                className="w-full h-12 flex items-center justify-center rounded-xl text-sm font-semibold text-white bg-[image:var(--gradient-primary)] shadow-lg shadow-care-blue/25 hover:opacity-95 focus:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:ring-care-blue disabled:opacity-50 disabled:cursor-not-allowed transition-all"
              >
                {isLoading ? (
                  <span className="flex items-center">
                    <svg className="animate-spin -ml-1 mr-2 h-4 w-4 text-white" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" aria-hidden="true">
                      <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"></circle>
                      <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
                    </svg>
                    Signing in...
                  </span>
                ) : (
                  'Sign in'
                )}
              </button>
            </form>
          </div>

          {/* Register Link */}
          <p className="text-center text-sm text-steady-slate">
            Don't have an account?{' '}
            <Link to="/register" className="font-semibold text-care-blue hover:text-trust-harbor">
              Create one now
            </Link>
          </p>
        </section>
      </main>

      <p className="relative z-10 text-xs text-white/80">{SystemBranding.copyright}</p>
    </div>
  );
};
