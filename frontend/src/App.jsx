import { useState } from "react";
import Chat from "./pages/Chat.jsx";
import Escalations from "./pages/Escalations.jsx";
import Tickets from "./pages/Tickets.jsx";

const TABS = [["chat", "Chat", Chat], ["tickets", "Tickets", Tickets], ["escalations", "Escalations", Escalations]];

export default function App() {
  const [tab, setTab] = useState(window.location.hash.slice(1) || "chat");
  const go = (id) => { window.location.hash = id; setTab(id); };
  const Page = (TABS.find(([id]) => id === tab) || TABS[0])[2];
  return (
    <div className="min-h-screen">
      <header className="border-b border-slate-200 bg-white">
        <nav className="mx-auto flex max-w-6xl items-center gap-6 px-4 py-3">
          <span className="font-bold text-indigo-700">SwiftKart Support Agent</span>
          {TABS.map(([id, label]) => (
            <button key={id} onClick={() => go(id)}
                    className={`text-sm ${tab === id ? "font-semibold text-indigo-700" : "text-slate-600 hover:text-slate-900"}`}>
              {label}
            </button>
          ))}
          <span className="ml-auto text-xs text-slate-400">demo with synthetic data</span>
        </nav>
      </header>
      <main className="mx-auto max-w-6xl p-4"><Page /></main>
    </div>
  );
}
