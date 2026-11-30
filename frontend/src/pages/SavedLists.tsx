// frontend/src/pages/SavedLists.tsx
// /seznamy: the signed-in user's saved shopping lists. Before this page they were
// saved but never shown again, though the paid tiers sell unlimited lists.
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { MainLayout } from '@/components/layout/MainLayout';
import { dishesWord } from '@/components/discover/BasketTray';
import { fetchSavedLists, savedOn, type SavedList } from '@/lib/savedLists';

const peopleWord = (n: number) => (n === 1 ? 'pro 1 člověka' : `pro ${n} lidi`);

function ListCard({ list }: { list: SavedList }) {
  const title = list.query.trim() || list.recipes.map((r) => r.name).join(', ');
  const n = list.recipes.length;
  return (
    <Link to={`/nakup?seznam=${list.id}`}
      className="flex items-center gap-4 rounded-2xl border border-kraft bg-white p-4 hover:border-ink">
      <div className="flex shrink-0 -space-x-3">
        {list.recipes.slice(0, 3).map((r) => (
          <img key={r.id} src={r.image_url} alt="" className="h-12 w-12 rounded-full border-2 border-white object-cover" />
        ))}
      </div>
      <div className="min-w-0">
        <p className="truncate font-semibold text-ink">{title}</p>
        {/* EN: N meals · for N people · 28. 11. */}
        <p className="text-sm text-muted">{n} {dishesWord(n)} · {peopleWord(list.people)} · {savedOn(list.created_at)}</p>
      </div>
    </Link>
  );
}

export function SavedLists() {
  const { data, isLoading } = useQuery({ queryKey: ['saved-lists'], queryFn: fetchSavedLists });
  const lists = data?.lists ?? [];
  const allowance = data?.allowance;

  return (
    <MainLayout>
      <div className="mx-auto w-full max-w-[760px] px-5 py-10">
        {/* EN: Shopping lists */}
        <h1 className="font-display text-4xl font-bold text-ink">Nákupní seznamy</h1>
        {allowance && allowance.limit !== null && (
          // EN: This month you've saved X of Y.
          <p className="mt-2 text-muted">Tento měsíc máš uložené {allowance.used} ze {allowance.limit}.</p>
        )}
        {isLoading ? null : lists.length === 0 ? (
          <p className="mt-6">
            {/* EN: You don't have any saved list yet. Pick recipes, then "Save it" on the shopping list. */}
            Zatím tu nemáš žádný uložený seznam. Vyber si recepty a na nákupním seznamu dej „Uložit si to“.{' '}
            {/* EN: Find recipes */}
            <Link to="/hledat" className="font-semibold text-green underline">Najdi si recepty</Link>
          </p>
        ) : (
          <div className="mt-6 grid gap-3">{lists.map((l) => <ListCard key={l.id} list={l} />)}</div>
        )}
      </div>
    </MainLayout>
  );
}

export default SavedLists;
