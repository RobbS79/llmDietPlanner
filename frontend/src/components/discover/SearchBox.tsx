// "What do you want to cook?" box for pages outside the search page
// (public recipe pages, the catalogue): sends the query to /hledat.
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';

export const SearchBox = ({ placeholder = 'Třeba: něco rychlého z kuřecích prsou' }: { placeholder?: string }) => {
  const [text, setText] = useState('');
  const navigate = useNavigate();
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const q = text.trim();
    if (q) navigate(`/hledat?${new URLSearchParams({ q })}`);
  };
  return (
    <form role="search" onSubmit={submit} className="flex gap-2 rounded-2xl border-2 border-ink bg-white p-1.5">
      {/* EN: What do you want to cook */}
      <label htmlFor="search-box-q" className="sr-only">Co chceš uvařit</label>
      <input id="search-box-q" type="search" value={text} onChange={(e) => setText(e.target.value)} maxLength={300}
        autoComplete="off" placeholder={placeholder} className="min-w-0 flex-1 bg-transparent px-3 py-3 text-lg outline-none" />
      {/* EN: Find recipes */}
      <button type="submit" className="whitespace-nowrap rounded-xl bg-green px-5 font-bold text-white">Najít recepty</button>
    </form>
  );
};
