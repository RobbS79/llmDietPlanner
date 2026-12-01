// Signed-in home, under the search box: pick up where you left off
// (site journey audit 2026-11-30). A brand-new account gets nothing here,
// so the search above stays the one first step.
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { ArrowRight, LayoutDashboard, ShoppingBasket } from 'lucide-react';
import { api } from '@/lib/api';
import { fetchSavedLists, savedOn } from '@/lib/savedLists';

type GoalSummary = { id: number; prompt: string; status: string; created_at: string };

// Two cards side by side on every width; compact on a phone so the search and the dishes stay near the top.
const cardClass = 'flex min-w-0 flex-1 items-center gap-2.5 rounded-2xl border border-kraft bg-white px-3 py-2.5 sm:gap-3 sm:px-4 sm:py-3 hover:border-ink';

export const YourStuff = () => {
  const { data: lists } = useQuery({ queryKey: ['saved-lists'], queryFn: fetchSavedLists });
  const { data: goals } = useQuery<GoalSummary[]>({
    queryKey: ['goals'],
    queryFn: () => api.get('/goals/list/').then((res) => res.data.data),
  });

  const lastList = lists?.lists?.[0];
  const lastPlan = goals?.[0];
  if (!lastList && !lastPlan) return null;

  const listTitle = lastList ? (lastList.query || lastList.recipes.map((r) => r.name).slice(0, 2).join(', ')) : '';

  return (
    <section aria-labelledby="your-stuff" className="mt-8">
      {/* EN: Yours */}
      <h2 id="your-stuff" className="mb-3 text-sm font-bold uppercase tracking-widest text-muted">Tvoje</h2>
      <div className="flex flex-row gap-2.5 sm:gap-3">
        {lastList && (
          <Link to={`/nakup?seznam=${lastList.id}`} className={cardClass}>
            <ShoppingBasket size={20} className="shrink-0 text-green" />
            <span className="min-w-0">
              {/* EN: Last shopping list · <date> */}
              <span className="block truncate text-xs text-muted">Poslední nákupní seznam · {savedOn(lastList.created_at)}</span>
              <span className="block truncate text-sm font-semibold sm:text-base">{listTitle}</span>
            </span>
          </Link>
        )}
        {lastPlan && (
          <Link to={`/plan/${lastPlan.id}`} className={cardClass}>
            <LayoutDashboard size={20} className="shrink-0 text-green" />
            <span className="min-w-0">
              {/* EN: Latest plan; the date is the title, the prompt is the subtitle */}
              <span className="block truncate text-xs text-muted">Poslední plán</span>
              <span className="block truncate text-sm font-semibold sm:text-base">Plán z {savedOn(lastPlan.created_at)}</span>
              <span className="block truncate text-xs text-muted" title={lastPlan.prompt}>{lastPlan.prompt}</span>
            </span>
          </Link>
        )}
      </div>
      {/* EN: All plans */}
      <Link to="/plany" className="mt-3 inline-flex items-center gap-1 text-[15px] font-semibold text-green underline underline-offset-2">
        Všechny plány <ArrowRight size={14} />
      </Link>
    </section>
  );
};
