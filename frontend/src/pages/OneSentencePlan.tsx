// frontend/src/pages/OneSentencePlan.tsx
// /novy-plan: one sentence in, plan out (KAN-2325, look of the owner's demo).
// Sentence -> "Takhle jsme to pochopili" chips (dashed = our guess, tap to fix)
// -> the plan, rebuilt as a free preview on every chip edit -> "Nákupní seznam"
// saves it (the one free plan) and opens /novy-plan/:id.
import { useCallback, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { PublicHeader } from '@/components/layout/PublicHeader';
import { TurnstileGate } from '@/components/discover/TurnstileGate';
import {
  allergyLabel, dietLabel, isGuessed, mealsLabel, newSeed, peopleLabel, planTitle, previewPlan, readSentence,
  refusal, removeDiet, savePlan, setMealCount, setPeople, setTime, showWholeWeek, timeLabel, mainSlot,
  MAX_PEOPLE, MAX_PER_SLOT, TIME_CHOICES, WHOLE_WEEK, type Plan, type Reading,
} from '@/lib/planV1';
import { DishCards, Notes } from '@/components/plan/PlanV1Parts';

const EXAMPLES = [
  'Dneska griluju a přijde pět lidí, jeden je vegetarián.',
  'Jsem máma, vařím pro děti a manžela. Do 30 minut.',
  'Večeře pro 4, syn má alergii na ořechy.',
];

type Editor = '' | 'people' | 'meals' | 'time';
type Problem = { code: string; message: string; siteKey?: string } | null;

const chipShape = 'min-h-[44px] rounded-xl border-[1.5px] border-green px-3 py-1.5 font-bold';
const chipBase = `${chipShape} bg-white text-ink`;

function Chip({ label, guessed, open, onClick }: { label: string; guessed: boolean; open: boolean; onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} aria-expanded={open}
      className={`${chipShape} ${guessed ? 'border-dashed' : ''} ${open ? 'bg-green text-white' : 'bg-white text-ink'}`}>
      {label}{guessed && <i className="ml-1 font-normal not-italic text-sm">(odhad)</i>}
    </button>
  );
}

function Stepper({ value, min, max, onChange, label }: { value: number; min: number; max: number; onChange: (n: number) => void; label: string }) {
  const btn = 'h-11 w-11 rounded-xl border-[1.5px] border-green bg-white text-xl disabled:opacity-40';
  return (
    <div className="flex items-center gap-3" role="group" aria-label={label}>
      <button type="button" className={btn} aria-label="Méně" disabled={value <= min} onClick={() => onChange(value - 1)}>−</button>
      <b className="min-w-[2ch] text-center text-xl">{value}</b>
      <button type="button" className={btn} aria-label="Více" disabled={value >= max} onClick={() => onChange(value + 1)}>+</button>
      {/* EN: At most 20 people. */}
      {label === 'Počet lidí' && value >= max && <small className="text-muted">Nejvíc pro {MAX_PEOPLE} lidí.</small>}
    </div>
  );
}

export function Understood({ reading, onChange }: { reading: Reading; onChange: (r: Reading) => void }) {
  const [open, setOpen] = useState<Editor>('');
  const toggle = (e: Editor) => setOpen(open === e ? '' : e);
  const table = reading.kind === 'table';
  const slot = mainSlot(reading);
  return (
    <div className="grid gap-2.5 rounded-[18px] bg-green-soft p-3.5">
      <b>Takhle jsme to pochopili</b>
      <div className="flex flex-wrap gap-2">
        {table
          ? <span className={chipBase}>{`1 ${(reading.label ?? 'akce').toLowerCase()}`}</span>
          : <Chip label={mealsLabel(reading.meals)} guessed={isGuessed(reading, 'meals')} open={open === 'meals'} onClick={() => toggle('meals')} />}
        {showWholeWeek(reading) && (
          <button type="button" className={`${chipBase} border-dashed`} onClick={() => onChange(setMealCount(reading, WHOLE_WEEK))}>
            celý týden
          </button>
        )}
        <Chip label={peopleLabel(reading)} guessed={isGuessed(reading, 'people')} open={open === 'people'} onClick={() => toggle('people')} />
        {!table && <Chip label={timeLabel(reading.max_time_minutes)} guessed={isGuessed(reading, 'max_time_minutes')} open={open === 'time'} onClick={() => toggle('time')} />}
        {reading.diets.map((d) => (
          <button key={d.tag} type="button" className={chipBase} aria-label={`Zrušit: ${dietLabel(d)}`}
            onClick={() => onChange(removeDiet(reading, d.tag))}>{dietLabel(d)} ×</button>
        ))}
        {/* An allergy is never a tap away from being dropped: no × here. */}
        {reading.allergies.map((a) => <span key={a} className={`${chipBase} border-paprika`}>{allergyLabel(a)}</span>)}
      </div>
      {open === 'people' && <Stepper label="Počet lidí" value={reading.people} min={1} max={MAX_PEOPLE} onChange={(n) => onChange(setPeople(reading, n))} />}
      {open === 'meals' && <Stepper label="Počet jídel" value={reading.meals[slot] ?? 1} min={1} max={MAX_PER_SLOT} onChange={(n) => onChange(setMealCount(reading, n))} />}
      {open === 'time' && (
        <div className="flex flex-wrap gap-2">
          {TIME_CHOICES.map((t) => (
            <button key={String(t)} type="button" className={chipBase} onClick={() => { onChange(setTime(reading, t)); setOpen(''); }}>{timeLabel(t)}</button>
          ))}
        </div>
      )}
      {/* EN: Something wrong? Tap it. / We didn't quite understand the sentence, so we used the usual values. */}
      <small className="text-muted">
        {reading.understood ? 'Nesedí něco? Klepni na to.' : 'Větě jsme úplně nerozuměli, tak jsme vzali obvyklé hodnoty. Uprav je klepnutím.'}
      </small>
    </div>
  );
}

function SaveProblem({ problem, onToken }: { problem: Problem; onToken: (t: string) => void }) {
  if (!problem) return null;
  if (problem.code === 'CHALLENGE') return <TurnstileGate onToken={onToken} />;
  return (
    <div role="alert" className="grid gap-2 rounded-2xl border border-paprika bg-paprika-soft p-3.5 text-ink">
      <p>{problem.message || 'Plán se nepodařilo uložit. Zkus to prosím znovu.'}</p>
      {/* EN: Choose a plan / Sign in */}
      {problem.code === 'PAYMENT_REQUIRED' && <Link className="font-bold text-green underline" to="/pricing">Vybrat předplatné</Link>}
      {problem.code === 'DAILY_CAP' && <Link className="font-bold text-green underline" to="/login">Přihlásit se</Link>}
    </div>
  );
}

export function OneSentencePlan() {
  const navigate = useNavigate();
  const [text, setText] = useState('');
  const [step, setStep] = useState<'home' | 'plan'>('home');
  const [reading, setReading] = useState<Reading | null>(null);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [busy, setBusy] = useState<'' | 'read' | 'preview' | 'save'>('');
  const [error, setError] = useState('');
  const [problem, setProblem] = useState<Problem>(null);
  const seed = useRef(newSeed());
  const latest = useRef(0);

  const preview = useCallback(async (sentence: string, r: Reading) => {
    const ticket = ++latest.current;  // a slow answer to an older chip edit must not win
    setBusy('preview');
    try {
      const p = await previewPlan(sentence, r, seed.current);
      if (ticket === latest.current) { setPlan(p); setError(''); }
    } catch {
      // EN: We couldn't put the plan together. Please try again.
      if (ticket === latest.current) setError('Plán se nepodařilo sestavit. Zkus to prosím znovu.');
    } finally {
      if (ticket === latest.current) setBusy('');
    }
  }, []);

  const go = async (sentence: string) => {
    const clean = sentence.trim();
    if (!clean) { document.getElementById('veta')?.focus(); return; }
    setText(clean); setBusy('read'); setError(''); setProblem(null); setPlan(null);
    seed.current = newSeed();
    try {
      const r = await readSentence(clean);
      setReading(r); setStep('plan');
      await preview(clean, r);
    } catch (err) {
      const why = refusal(err);
      const status = (err as { response?: { status?: number } })?.response?.status;
      // EN: We're still launching planning from one sentence. / Too many attempts. Please try again in a while.
      // / We couldn't read the sentence. Please try again.
      setError(why?.message || (status === 404 ? 'Plánování z jedné věty ještě spouštíme.'
        : status === 429 ? 'Moc pokusů najednou. Zkus to prosím za chvíli.' : 'Větu se nepodařilo přečíst. Zkus to prosím znovu.'));
      setBusy('');
    }
  };

  const edit = (r: Reading) => { setReading(r); setProblem(null); void preview(text, r); };

  const save = async (turnstile?: string) => {
    if (!reading || busy) return;
    setBusy('save'); setProblem(null);
    try {
      const saved = await savePlan(text, reading, seed.current, turnstile);
      if (saved.id) navigate(`/novy-plan/${saved.id}`);
    } catch (err) {
      setProblem(refusal(err) ?? { code: 'ERROR', message: '' });
    } finally {
      setBusy('');
    }
  };

  return (
    <div className="min-h-screen bg-paper text-ink font-body">
      <PublicHeader />
      <main className="mx-auto grid max-w-md gap-3.5 px-4 pb-16 pt-4" aria-live="polite">
        {step === 'home' ? (
          <>
            <h1 className="font-display text-3xl font-bold">Co budeš vařit?</h1>
            <label htmlFor="veta" className="font-bold">Napiš, co potřebuješ</label>
            <textarea id="veta" value={text} onChange={(e) => setText(e.target.value)} maxLength={500}
              placeholder="Třeba: 3 rychlé večeře pro 2 lidi, bez masa"
              className="min-h-[96px] w-full resize-y rounded-2xl border-2 border-green bg-white px-3.5 py-3" />
            <button type="button" onClick={() => go(text)} disabled={busy === 'read'}
              className="w-full rounded-[14px] bg-green py-3 text-[17px] font-bold text-white disabled:opacity-60">
              {busy === 'read' ? 'Čtu, co potřebuješ…' : 'Sestavit plán'}
            </button>
            {error && <p role="alert" className="text-paprika-strong">{error}</p>}
            {/* EN: Any allergy you write is used only to pick recipes. A plan without an account is deleted after 30 days. */}
            <small className="text-muted">
              Alergie, které napíšeš, použijeme jen k výběru receptů. Plán bez účtu po 30 dnech smažeme.{' '}
              <Link to="/privacy" className="underline">Ochrana údajů</Link>
            </small>
            <div className="grid gap-2">
              <small className="text-muted">Nebo zkus příklad</small>
              {EXAMPLES.map((e) => (
                <button key={e} type="button" onClick={() => go(e)}
                  className="w-full rounded-[14px] border border-line bg-white px-3.5 py-2.5 text-left">{e}</button>
              ))}
            </div>
          </>
        ) : reading && (
          <>
            <div className="flex min-h-[44px] items-center justify-end">
              <button type="button" className="font-bold text-green underline underline-offset-4" onClick={() => setStep('home')}>Upravit zadání</button>
            </div>
            <h1 className="font-display text-3xl font-bold">{planTitle(reading)}</h1>
            {!plan?.not_yet && <Understood reading={reading} onChange={edit} />}
            {plan && <Notes notes={plan.notes} />}
            {error && <p role="alert" className="text-paprika-strong">{error}</p>}
            {busy === 'preview' && !plan && <p className="text-muted">Skládám plán…</p>}
            {plan && !plan.not_yet && (
              <div className={busy === 'preview' ? 'opacity-60 transition-opacity' : ''}>
                <DishCards meals={plan.meals} />
              </div>
            )}
            {plan && !plan.not_yet && plan.meals.some((m) => m.dishes.length) && (
              <>
                <SaveProblem problem={problem} onToken={(t) => save(t)} />
                <button type="button" onClick={() => save()} disabled={!!busy}
                  className="w-full rounded-[14px] bg-green py-3 text-[17px] font-bold text-white disabled:opacity-60">
                  {busy === 'save' ? 'Ukládám…' : 'Nákupní seznam'}
                </button>
              </>
            )}
          </>
        )}
      </main>
    </div>
  );
}
