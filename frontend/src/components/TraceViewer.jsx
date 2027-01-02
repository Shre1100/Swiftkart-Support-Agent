import { Pill } from "./ui.jsx";

const KIND = {
  llm: ["gray", "model"],
  tool_call: ["indigo", "tool call"],
  tool_result: ["green", "tool result"],
  answer: ["amber", "answer"],
  llm_error: ["red", "model error"],
  final: ["purple", "final"],
};

function summary(step) {
  const p = step.payload || {};
  switch (step.kind) {
    case "llm":
      return p.tool_calls?.length ? `asked for: ${p.tool_calls.join(", ")}` : "finished gathering (no more tool calls)";
    case "tool_call":
      return `${p.name}${p.by === "rule" ? " (run by a code rule)" : ""}`;
    case "tool_result":
      return `${p.name}: ${p.ok ? "ok" : "rejected or failed"}`;
    case "answer":
      return `drafted the reply (attempt ${p.attempt})`;
    case "llm_error":
      return `${p.error}`;
    case "final":
      return p.rules ? `${p.status}: ${p.rules.join(", ")}` : `${p.status}${p.reason ? `: ${p.reason}` : ""}`;
    default:
      return "";
  }
}

export default function TraceViewer({ steps = [] }) {
  if (!steps.length) {
    return <p className="text-sm text-slate-500">No agent steps yet. Send a message to see what the agent does.</p>;
  }
  return (
    <ol className="space-y-2" aria-label="Agent trace">
      {steps.map((s) => {
        const [color, label] = KIND[s.kind] || ["gray", s.kind];
        const bad = s.kind === "tool_result" && s.payload?.ok === false;
        return (
          <li key={s.step} className="rounded border border-slate-200 bg-white p-2 text-sm">
            <div className="flex items-center gap-2">
              <span className="w-5 text-right text-xs text-slate-400">{s.step}</span>
              <Pill color={bad ? "red" : color}>{label}</Pill>
              <span className="text-slate-700">{summary(s)}</span>
            </div>
            <details className="mt-1 pl-7">
              <summary className="cursor-pointer text-xs text-slate-500">details</summary>
              <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap break-words rounded bg-slate-50 p-2 text-xs">
                {JSON.stringify(s.payload, null, 2)}
              </pre>
            </details>
          </li>
        );
      })}
    </ol>
  );
}
