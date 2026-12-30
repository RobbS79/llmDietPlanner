import { Component, useEffect, type ReactNode } from 'react';
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ProtectedRoute } from '@/components/auth/ProtectedRoute';
import { Dashboard } from '@/pages/Dashboard';
import { CreatePlan } from '@/pages/CreatePlan';
import { PlanView } from '@/pages/PlanView';
import { RecipePage } from '@/pages/RecipePage';
import { Login } from '@/pages/Login';
import { LoginSuccess } from '@/pages/LoginSuccess';
import { ForgotPassword } from '@/pages/ForgotPassword';
import { ResetPassword } from '@/pages/ResetPassword';
import { Landing } from '@/pages/Landing';
import { Privacy } from '@/pages/Privacy';
import { Terms } from '@/pages/Terms';
import { Pricing } from '@/pages/Pricing';
import { BillingSuccess } from '@/pages/BillingSuccess';
import { About } from '@/pages/About';
import { HowToPrompt } from '@/pages/HowToPrompt';
import { RecipeIndexPage } from '@/pages/RecipeIndexPage';
import { PublicRecipePage } from '@/pages/PublicRecipePage';
import { ShoppingList } from '@/pages/ShoppingList';
import { SavedLists } from '@/pages/SavedLists';
import { Onboarding } from '@/pages/Onboarding';
import { Settings } from '@/pages/Settings';
import { OneSentencePlan } from '@/pages/OneSentencePlan';
import { SavedSentencePlan } from '@/pages/SavedSentencePlan';
import { ToastProvider } from '@/components/ui/Toast';
import { ConsentBanner } from '@/components/ConsentBanner';
import { isAccessTokenValid } from '@/lib/auth';
import { loadPixel } from '@/lib/analytics';
import { loadUmami } from '@/lib/umami';
import { AlertCircle } from 'lucide-react';

class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  componentDidCatch(error: Error, info: any) { console.error('React crash:', error, info.componentStack); }
  render() {
    if (this.state.error) return (
      <div className="flex-1 flex flex-col items-center justify-center p-12 text-center bg-paper text-ink min-h-screen">
        <AlertCircle size={48} className="text-paprika-strong mb-6" />
        <h1 className="text-3xl font-display font-black tracking-tighter uppercase mb-4 italic">Něco se pokazilo<span className="text-paprika not-italic">.</span></h1>
        <p className="text-muted mb-2 text-sm max-w-md">{this.state.error.message}</p>
        <button onClick={() => { this.setState({ error: null }); window.location.href = '/'; }} className="mt-8 px-10 h-14 bg-green text-white font-black uppercase text-[10px] tracking-widest rounded-xl">Zpět na hlavní stránku</button>
      </div>
    );
    return this.props.children;
  }
}

const queryClient = new QueryClient();

export function HomeRoute() {
  const { search } = useLocation();
  if (!isAccessTokenValid() && !localStorage.getItem('refresh_token')) return <Landing />;
  // A search link takes signed-in users to /hledat, keeping the query.
  if (new URLSearchParams(search).get('q')) return <Navigate to={`/hledat${search}`} replace />;
  // Signed-in home = the search (the main job) plus "Tvoje"; plans live at /plany
  // (site journey audit 2026-11-30). No forced /onboarding redirect (spec 2026-11-03).
  return <Landing />;
}

export default function App() {
  // Returning consented users: load the pixel on boot, on every route.
  useEffect(() => { loadPixel(); loadUmami(); }, []);

  return (
    <ErrorBoundary>
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
      <BrowserRouter>
        <ConsentBanner />
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/login-success" element={<LoginSuccess />} />
          <Route path="/forgot-password" element={<ForgotPassword />} />
          <Route path="/reset-password" element={<ResetPassword />} />
          <Route path="/privacy" element={<Privacy />} />
          <Route path="/terms" element={<Terms />} />
          <Route path="/pricing" element={<Pricing />} />
          <Route path="/billing/success" element={<ProtectedRoute><BillingSuccess /></ProtectedRoute>} />
          <Route path="/o-nas" element={<About />} />
          <Route path="/jak-to-funguje" element={<HowToPrompt />} />
          <Route path="/recepty" element={<RecipeIndexPage />} />
          <Route path="/recepty/:id/:slug" element={<PublicRecipePage />} />
          <Route path="/nakup" element={<ShoppingList />} />
          {/* KAN-2325: not linked anywhere until PLAN_V1_ENABLED (the API answers 404 while off, except staff). */}
          <Route path="/novy-plan" element={<OneSentencePlan />} />
          <Route path="/novy-plan/:id" element={<SavedSentencePlan />} />
          <Route path="/seznamy" element={<ProtectedRoute><SavedLists /></ProtectedRoute>} />
          <Route path="/hledat" element={<Landing />} />
          <Route path="/" element={<HomeRoute />} />
          <Route path="/plany" element={<ProtectedRoute><Dashboard /></ProtectedRoute>} />
          <Route path="/onboarding" element={<ProtectedRoute><Onboarding /></ProtectedRoute>} />
          <Route path="/create" element={<ProtectedRoute><CreatePlan /></ProtectedRoute>} />
          <Route path="/nastaveni" element={<ProtectedRoute><Settings /></ProtectedRoute>} />
          <Route path="/plan/:id" element={<ProtectedRoute><PlanView /></ProtectedRoute>} />
          <Route path="/plan/:id/recipe/:mealId" element={<ProtectedRoute><RecipePage /></ProtectedRoute>} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
      </ToastProvider>
    </QueryClientProvider>
    </ErrorBoundary>
  );
}
