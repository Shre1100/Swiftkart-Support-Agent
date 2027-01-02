import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import TraceViewer from "../components/TraceViewer.jsx";
import { Card, CitationChip, ErrorBanner, Pill, StatusBadge } from "../components/ui.jsx";

const EXAMPLES = [
  "How long do refunds take for prepaid orders?",
  "mera parcel abhi tak nahi aaya, kab tak milega?",
  "I never ordered this, it is fraud",
];

const ruleNames = (flags = []) => flags.filter((f) => f.startsWith("rule:")).map((f) => f.slice(5).replace(/_/g, " "));

function Bubble({ m }) {
  const mine = m.role === "user";
  return (
    <div className={`flex ${mine ? "justify-end" : "justify-start"}`}>
      <div className={`max-w-[85%] rounded-lg px-3 py-2 text-sm ${mine ? "bg-indigo-600 text-white" : "border border-slate-200 bg-white"}`}>
        <p className="whitespace-pre-wrap">{m.content}</p>
        {!mine && (
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            {m.status && <StatusBadge status={m.status} />}
            {m.citations?.map((c) => <CitationChip key={c} label={c} />)}
            {ruleNames(m.flags).map((r) => <Pill key={r} color="amber" title="Escalated by a code rule">rule: {r}</Pill>)}
          </div>
        )}
      </div>
    </div>
  );
}

export default function Chat() {
  const [messages, setMessages] = useState([]);
  const [conversationId, setConversationId] = useState(null);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [steps, setSteps] = useState([]);
  const bottomRef = useRef(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView?.({ behavior: "smooth" });
  }, [messages, loading]);

  async function send(text) {
    const message = text.trim();
    if (!message || loading) return;
    setInput("");
    setError("");
    setMessages((m) => [...m, { role: "user", content: message }]);
    setLoading(true);
    try {
      const out = await api.chat(message, conversationId);
      setConversationId(out.conversation_id);
      setMessages((m) => [...m, { role: "assistant", content: out.reply, citations: out.citations,
                                  status: out.status, flags: out.flags }]);
      try {
        setSteps((await api.trace(out.conversation_id)).steps);
      } catch {
        /* the trace is a bonus: never fail the chat because of it */
      }
    } catch (err) {
      setError(err.status === 503
        ? "The assistant is busy right now (the AI service is rate limited). Please try again in a minute."
        : err.message);
    } finally {
      setLoading(false);
    }
  }

  function reset() {
    setMessages([]); setConversationId(null); setSteps([]); setError(""); setInput("");
  }

  return (
    <div className="grid gap-4 lg:grid-cols-5">
      <Card className="flex h-[32rem] flex-col lg:col-span-3">
        <div className="mb-2 flex items-center justify-between">
          <h1 className="text-lg font-semibold">Customer chat</h1>
          <button onClick={reset} className="text-xs text-slate-500 underline">New conversation</button>
        </div>
        <div className="flex-1 space-y-3 overflow-y-auto rounded bg-slate-50 p-3">
          {messages.length === 0 && (
            <div className="space-y-2 text-sm text-slate-500">
              <p>Ask a policy question, or mention an order ID like SK-100008. Try:</p>
              <div className="flex flex-wrap gap-2">
                {EXAMPLES.map((e) => (
                  <button key={e} onClick={() => send(e)} className="rounded-full border border-slate-300 bg-white px-3 py-1 text-xs hover:bg-slate-100">
                    {e}
                  </button>
                ))}
              </div>
            </div>
          )}
          {messages.map((m, i) => <Bubble key={i} m={m} />)}
          {loading && <p className="text-sm text-slate-500">The agent is working on it…</p>}
          <div ref={bottomRef} />
        </div>
        <div className="mt-2"><ErrorBanner message={error} /></div>
        <form className="mt-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); send(input); }}>
          <input value={input} onChange={(e) => setInput(e.target.value)} maxLength={1000} aria-label="Your message"
                 placeholder="Type your message…" className="flex-1 rounded border border-slate-300 px-3 py-2 text-sm" />
          <button type="submit" disabled={loading || !input.trim()}
                  className="rounded bg-indigo-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-50">Send</button>
        </form>
      </Card>
      <Card className="h-[32rem] overflow-y-auto lg:col-span-2">
        <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-500">Agent trace</h2>
        <TraceViewer steps={steps} />
      </Card>
    </div>
  );
}
