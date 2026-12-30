// frontend/src/components/plan/PlanV1Parts.tsx
// Pieces of the one-sentence plan screens (KAN-2325): notes, dish cards, list.
import { formatAmount, formatDealDate } from '@/lib/discover';
import { dishPeople, plural, type PlanLine, type PlanMeal } from '@/lib/planV1';

/** Allergy lines, the people limit and "nothing safe left" sit above the plan. */
export function Notes({ notes }: { notes: string[] }) {
  if (!notes.length) return null;
  return (
    <ul className="grid list-none gap-1.5 rounded-2xl border border-paprika bg-paprika-soft p-3.5 pl-3.5 text-ink">
      {notes.map((n) => <li key={n} className="m-0">{n}</li>)}
    </ul>
  );
}

const SLOT_TITLE: Record<string, string> = {
  breakfast: 'Snídaně', lunch: 'Oběd', dinner: 'Večeře', small_meal: 'Svačina', snack: 'Svačinka',
};

export function DishCards({ meals }: { meals: PlanMeal[] }) {
  const numbered = meals.length > 1;
  return (
    <div className="grid gap-3">
      {meals.map((meal) => {
        if (!meal.dishes.length) return null;
        const cards = meal.dishes.filter((d) => d.card);
        const plain = meal.dishes.filter((d) => !d.card);
        return (
          <section key={`${meal.slot}-${meal.index}`} className="grid gap-2" aria-label={meal.label ?? `${SLOT_TITLE[meal.slot]} ${meal.index + 1}`}>
            {numbered && <h2 className="font-display text-lg font-bold">{SLOT_TITLE[meal.slot] ?? 'Jídlo'} {meal.index + 1}</h2>}
            {cards.map((d) => {
              const c = d.card!;
              return (
                <article key={`${d.role}-${d.recipe_id}`} className="grid grid-cols-[92px_minmax(0,1fr)] gap-3 rounded-[18px] border border-line bg-white p-2.5">
                  <img src={c.image_url} alt="" loading="lazy" className="aspect-square w-full rounded-[14px] bg-kraft object-cover"
                    onError={(e) => { e.currentTarget.style.visibility = 'hidden'; }} />
                  <div className="grid content-start gap-1">
                    <h3 className="font-display text-lg font-bold leading-tight">{d.name}</h3>
                    <span className="text-sm text-muted">
                      {[dishPeople(d), c.minutes ? `${c.minutes} min` : ''].filter(Boolean).join(' · ')}
                    </span>
                    {/* EN: the closest we have */}
                    {d.nearest && <span className="text-sm text-muted">Nejbližší, co máme</span>}
                    {c.deals.matched > 0 && (
                      <span className="justify-self-start rounded-md bg-[#FCD94B] px-1.5 text-sm font-semibold">
                        {c.deals.matched} z {c.deals.total} surovin ve slevě
                      </span>
                    )}
                  </div>
                </article>
              );
            })}
            {plain.map((d) => (
              <p key={`${d.role}-${d.side_key ?? d.name}`} className="text-muted">+ {d.name} {dishPeople(d)}</p>
            ))}
          </section>
        );
      })}
    </div>
  );
}

export function ListRows({ title, lines, done, onTick }: { title: string; lines: PlanLine[]; done: string[]; onTick: (key: string) => void }) {
  if (!lines.length) return null;
  return (
    <div>
      <h3 className="font-display text-lg font-bold">{title}</h3>
      {lines.map((l) => {
        const key = `${l.canonical}|${l.unit}`;
        const on = done.includes(key);
        return (
          <button key={key} type="button" aria-pressed={on} aria-label={`${l.name}: mám`} onClick={() => onTick(key)}
            className="flex w-full items-center gap-3 border-b border-line py-2 text-left">
            <span aria-hidden className={`h-6 w-6 flex-none rounded-[7px] border-2 border-green text-center leading-5 text-white ${on ? 'bg-green' : ''}`}>✓</span>
            <span className={`flex-1 ${on ? 'text-muted line-through' : ''}`}>
              {l.name}
              {l.deal && <><br /><small className="text-muted">V akci: {l.deal.shop}, do {formatDealDate(l.deal.valid_until)}</small></>}
              {l.needed_by > 1 && <><br /><small className="text-muted">do {plural(l.needed_by, 'jídla', 'jídel', 'jídel')}</small></>}
            </span>
            <b className="whitespace-nowrap">{formatAmount(l.amount, l.unit)}</b>
          </button>
        );
      })}
    </div>
  );
}
