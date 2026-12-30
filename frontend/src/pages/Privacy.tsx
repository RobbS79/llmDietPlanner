import { Link } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import { PublicHeader } from '@/components/layout/PublicHeader';

export const Privacy = () => (
  <div className="min-h-screen bg-paper text-ink font-body">
    <PublicHeader />

    <main className="max-w-4xl mx-auto px-6 sm:px-12 py-12">
      <Link to="/" className="text-xs font-bold text-muted hover:text-green transition-colors inline-flex items-center gap-2 mb-8">
        <ArrowLeft size={14} /> Zpět na hlavní stránku
      </Link>

      <h1 className="font-display text-4xl font-black tracking-tight mb-12 text-ink">
        Zásady ochrany <span className="text-paprika">soukromí.</span>
      </h1>

      <div className="prose max-w-none space-y-8 text-sm text-ink leading-relaxed">
        <section>
          <h2 className="font-display text-lg font-black text-ink uppercase tracking-tight mb-4">1. Správce údajů</h2>
          <p className="text-muted">Správcem vašich osobních údajů je Uvařto. V případě dotazů nás kontaktujte na <a href="mailto:admin@kentakin.eu" className="text-green hover:text-green-mid">admin@kentakin.eu</a>.</p>
        </section>

        <section>
          <h2 className="font-display text-lg font-black text-ink uppercase tracking-tight mb-4">2. Jaké údaje shromažďujeme</h2>
          <ul className="list-disc pl-5 space-y-2 text-muted">
            <li>Registrační údaje (e-mail, uživatelské jméno)</li>
            <li>Stravovací preference a cíle</li>
            <li>Vygenerované jídelníčky a nákupní seznamy</li>
            <li>Technické údaje (IP adresa, typ prohlížeče)</li>
            <li>Alergie a diety, které napíšete do věty pro plán (u alergií jde o údaje o zdraví)</li>
          </ul>
          <p className="text-muted mt-3"><strong className="text-ink">Plán bez účtu.</strong> Když si plán vytvoříte bez registrace, uložíme vaši větu, to, jak jsme ji pochopili (počet jídel a osob, diety a alergie), a hotový plán s nákupním seznamem. Alergie ukládáme šifrovaně a používáme je jen k tomu, abychom do plánu nedali recept, který obsahuje to, co jíst nesmíte. Plán otevřete jen v prohlížeči, ve kterém jste ho vytvořili. Po 30 dnech ho automaticky smažeme. IP adresu k plánu neukládáme v čitelné podobě, jen jako otisk pro denní limit plánů zdarma.</p>
        </section>

        <section>
          <h2 className="font-display text-lg font-black text-ink uppercase tracking-tight mb-4">3. Jak údaje používáme</h2>
          <p className="text-muted">Vaše údaje používáme výhradně k poskytování služby — generování personalizovaných jídelníků, nákupních seznamů a nutričních informací. Vaše data neprodáváme třetím stranám.</p>
        </section>

        <section>
          <h2 className="font-display text-lg font-black text-ink uppercase tracking-tight mb-4">4. Cookies</h2>
          <p className="text-muted">Technické cookies nezbytné pro fungování aplikace (autentizace, session) používáme vždy — bez nich by aplikace nefungovala. Patří sem i cookie, podle které poznáme váš plán bez účtu; platí 30 dní.</p>
          <p className="text-muted mt-3">S vaším souhlasem používáme také marketingové cookies (Meta Pixel od společnosti Meta Platforms Ireland Ltd.), abychom měřili, jak lidé přicházejí z našich reklam, a mohli reklamy zlepšovat. Tyto cookies se načtou pouze poté, co udělíte souhlas v cookies liště; bez souhlasu se nenačtou. Souhlas můžete kdykoli odmítnout a služba zůstane plně funkční. Meta při tom může zpracovávat vaše údaje i mimo EU — více v <a href="https://www.facebook.com/policy.php" target="_blank" rel="noopener noreferrer" className="text-green hover:text-green-mid">zásadách společnosti Meta</a>.</p>
          <p className="text-muted mt-3">Se stejným souhlasem měříme návštěvnost webu nástrojem Umami. Umami nepoužívá cookies, neukládá vaši IP adresu a nic neposílá reklamním sítím. Zaznamenává jen souhrnné údaje: které stránky se zobrazily, odkud návštěvník přišel, typ zařízení a prohlížeče a zemi. Běží na našem serveru statistik (stats.becomelocal.cz), který sdílíme s webem becomelocal.cz. Tato data nikomu dalšímu nepředáváme.</p>
        </section>

        <section>
          <h2 className="font-display text-lg font-black text-ink uppercase tracking-tight mb-4">5. Vaše práva</h2>
          <p className="text-muted">Máte právo na přístup ke svým údajům, jejich opravu, vymazání a přenositelnost. Pro uplatnění těchto práv nás kontaktujte na výše uvedeném e-mailu.</p>
        </section>

        <section>
          <h2 className="font-display text-lg font-black text-ink uppercase tracking-tight mb-4">6. Zabezpečení</h2>
          <p className="text-muted">Vaše data chráníme šifrováním při přenosu (HTTPS/TLS) a bezpečným uložením v databázi. Přístup k datům mají pouze oprávněné osoby.</p>
        </section>

        <p className="text-muted text-xs pt-8 border-t border-line">Poslední aktualizace: červenec 2026</p>
      </div>
    </main>
  </div>
);
