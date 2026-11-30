import { Component, useEffect, type ReactNode } from 'react';
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query';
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
import { ToastProvider } from '@/components/ui/Toast';
import { LoadingScreen } from '@/components/ui/LoadingScreen';
import { ConsentBanner } from '@/components/ConsentBanner';
import { api } from '@/lib/api';
import { isAccessTokenValid } from '@/lib/auth';
import { loadPixel } from '@/lib/analytics';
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
  // Signed-in users keep the Dashboard at /; a search link takes them to /hledat.
  if (new URLSearchParams(search).get('q')) return <Navigate to={`/hledat${search}`} replace />;
  return <AuthenticatedHome />;
}

// No forced /onboarding redirect any more (spec 2026-11-03); the route stays reachable.
function AuthenticatedHome() {
  const { isLoading } = useQuery({
    queryKey: ['profile'],
    queryFn: () => api.get('/auth/profile/').then(res => res.data.data),
  });

  if (isLoading) return <LoadingScreen message="Nacitani..." />;
  return <Dashboard />;
}

export default function App() {
  // Returning consented users: load the pixel on boot, on every route.
  useEffect(() => { loadPixel(); }, []);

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
          <Route path="/seznamy" element={<ProtectedRoute><SavedLists /></ProtectedRoute>} />
          <Route path="/hledat" element={<Landing />} />
          <Route path="/" element={<HomeRoute />} />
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
