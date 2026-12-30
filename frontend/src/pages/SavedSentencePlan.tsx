// frontend/src/pages/SavedSentencePlan.tsx
// /novy-plan/:id: a saved one-sentence plan — its shopping list first (deals
// first, tick what you have), the dishes one tap away. A guest opens it only
// in the browser that made it (httpOnly cookie).
import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { PublicHeader } from '@/components/layout/PublicHeader';
import { DishCards, ListRows, Notes } from '@/components/plan/PlanV1Parts';
import { countMeals, getPlan, planTitle, plural, splitList } from '@/lib/planV1';

const tickKey = (id: number) => `uvarto:plan-ticks:${id}`;
/** "29. 1." — the Czech short date already ends the sentence with its dot. */
export const expiryDate = (iso: string) => { const d = new Date(iso); return `${d.getDate()}. ${d.getMonth() + 1}.`; };

export function SavedSentencePlan() {
  const id = Number(useParams().id);
  const [view, setView] = useState<'list' | 'plan'>('list');
  const [done, setDone] = useState<string[]>(() => {
    try { return JSON.parse(localStorage.getItem(tickKey(id)) ?? '[]'); } catch { return []; }
  });
  useEffect(() => { localStorage.setItem(tickKey(id), JSON.stringify(done)); }, [id, done]);
  const { data: plan, isLoading, isError } = useQuery({ queryKey: ['plan-v1', id], queryFn: () => getPlan(id), enabled: id > 0, retry: false });

  const tick = (key: string) => setDone((d) => (d.includes(key) ? d.filter((k) => k !== key) : [...d, key]));

  return (
    <div className="min-h-screen bg-paper text-ink font-body">
      <PublicHeader />
      <main className="mx-auto grid max-w-md gap-3.5 px-4 pb-16 pt-4">
        {isLoading && <p className="text-muted">Načítám plán…</p>}
        {(isError || (!isLoading && !plan)) && (
          <div className="grid gap-3">
            {/* EN: We couldn't find this plan. A plan without an account opens only in the browser that made it. */}
            <h1 className="font-display text-3xl font-bold">Tenhle plán jsme nenašli</h1>
            <p>Plán bez účtu jde otevřít jen v prohlížeči, ve kterém vznikl, a po 30 dnech ho mažeme.</p>
            <Link to="/novy-plan" className="font-bold text-green underline">Sestavit nový plán</Link>
          </div>
        )}
        {plan && (
          <>
            <div className="flex min-h-[44px] items-center justify-end">
              <button type="button" className="font-bold text-green underline underline-offset-4"
                onClick={() => setView(view === 'list' ? 'plan' : 'list')}>
                {view === 'list' ? 'Zobrazit plán' : 'Zpět na nákup'}
              </button>
            </div>
            {view === 'list' ? (
              <>
                <h1 className="font-display text-3xl font-bold">Nákup na {plural(countMeals(plan), 'jídlo', 'jídla', 'jídel')}</h1>
                <p className="text-sm text-muted">{planTitle(plan.reading)}</p>
                <Notes notes={plan.notes} />
                <ListRows title="Tento týden v akci" lines={splitList(plan.shopping_list).deals} done={done} onTick={tick} />
                <ListRows title="Ostatní" lines={splitList(plan.shopping_list).rest} done={done} onTick={tick} />
              </>
            ) : (
              <>
                <h1 className="font-display text-3xl font-bold">{planTitle(plan.reading)}</h1>
                <Notes notes={plan.notes} />
                <DishCards meals={plan.meals} />
              </>
            )}
            {plan.guest && plan.expires_at && (
              // EN: You'll find this plan in this browser until 29. 1.
              <p className="text-sm text-muted">
                Plán najdeš v tomhle prohlížeči do {expiryDate(plan.expires_at)}
              </p>
            )}
          </>
        )}
      </main>
    </div>
  );
}
