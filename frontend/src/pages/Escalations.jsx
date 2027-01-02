import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import TraceViewer from "../components/TraceViewer.jsx";
import { Card, ErrorBanner, Pill } from "../components/ui.jsx";

const PRIORITY = { high: "red", medium: "amber", low: "gray" };
const TABS = [["open", "Open"], ["resolved", "Resolved"], ["", "All"]];

export default function Escalations() {
  const [status, setStatus] = useState("open");
  const [items, setItems] = useState([]);
  const [error, setError] = useState("");
  const [detail, setDetail] = useState(null);   // {id, messages, steps}

  const load = useCallback(async () => {
    setError("");
    try {
      setItems((await api.escalations(status)).items);
    } catch (err) {
      setError(err.message);
    }
  }, [status]);

  useEffect(() => { load(); }, [load]);

  async function resolve(id) {
    try {
      await api.resolve(id);
      setDetail(null);
      await load();
    } catch (err) { setError(err.message); }
  }

  async function view(e) {
    if (!e.conversation_id) return;
    try {
      const [conv, trace] = await Promise.all([api.conversation(e.conversation_id), api.trace(e.conversation_id)]);
      setDetail({ id: e.id, messages: conv.messages, steps: trace.steps });
    } catch (err) { setError(err.message); }
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-lg font-semibold">Escalation queue</h1>
        <div className="flex gap-1 text-sm">
          {TABS.map(([value, label]) => (
            <button key={label} onClick={() => setStatus(value)}
                    className={`rounded px-3 py-1 ${status === value ? "bg-indigo-600 text-white" : "bg-white border border-slate-300"}`}>
              {label}
            </button>
          ))}
        </div>
      </div>
      <ErrorBanner message={error} />
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="space-y-3">
          {items.length === 0 && <Card><p className="text-sm text-slate-500">Nothing here. Cases passed to a human will appear in this list.</p></Card>}
          {items.map((e) => (
            <Card key={e.id}>
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-semibold">#{e.id}</span>
                <Pill color={PRIORITY[e.priority] || "gray"}>{e.priority}</Pill>
                {e.reason.split(", ").map((r) => <Pill key={r} color="indigo">{r.replace(/_/g, " ")}</Pill>)}
                <span className="ml-auto text-xs text-slate-400">{e.status}</span>
              </div>
              <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap text-sm text-slate-700">{e.summary}</pre>
              <div className="mt-3 flex gap-2 text-sm">
                {e.conversation_id && (
                  <button onClick={() => view(e)} className="rounded border border-slate-300 px-3 py-1 hover:bg-slate-50">
                    View conversation and trace
                  </button>
                )}
                {e.status === "open" && (
                  <button onClick={() => resolve(e.id)} className="rounded bg-emerald-600 px-3 py-1 font-medium text-white">Resolve</button>
                )}
              </div>
            </Card>
          ))}
        </div>
        <Card className="max-h-[36rem] overflow-y-auto">
          {!detail ? (
            <p className="text-sm text-slate-500">Select “View conversation and trace” on a case to see what the customer said and what the agent did.</p>
          ) : (
            <div className="space-y-4">
              <div>
                <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-500">Conversation (case #{detail.id})</h2>
                <ul className="space-y-1 text-sm">
                  {detail.messages.map((m, i) => (
                    <li key={i}><span className="font-medium">{m.role === "user" ? "Customer" : "Agent"}:</span> {m.content}</li>
                  ))}
                </ul>
              </div>
              <div>
                <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-500">Agent trace</h2>
                <TraceViewer steps={detail.steps} />
              </div>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
