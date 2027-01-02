const PILL = {
  gray: "bg-slate-100 text-slate-700",
  green: "bg-emerald-100 text-emerald-800",
  blue: "bg-sky-100 text-sky-800",
  amber: "bg-amber-100 text-amber-800",
  red: "bg-red-100 text-red-800",
  purple: "bg-violet-100 text-violet-800",
  indigo: "bg-indigo-100 text-indigo-800",
};

export function Pill({ color = "gray", children, title }) {
  return (
    <span title={title} className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium ${PILL[color]}`}>
      {children}
    </span>
  );
}

const STATUS = {
  answered: ["green", "Answered"],
  needs_info: ["blue", "Needs info"],
  escalated: ["amber", "Passed to a human"],
  error: ["red", "Error"],
};

export function StatusBadge({ status }) {
  const [color, label] = STATUS[status] || ["gray", status];
  return <Pill color={color}>{label}</Pill>;
}

export function CitationChip({ label }) {
  return (
    <span title={`Policy section ${label}`} className="rounded border border-indigo-200 bg-indigo-50 px-1.5 py-0.5 text-xs font-medium text-indigo-700">
      § {label}
    </span>
  );
}

export function Card({ className = "", children }) {
  return <div className={`rounded-lg border border-slate-200 bg-white p-4 shadow-sm ${className}`}>{children}</div>;
}

export function ErrorBanner({ message }) {
  if (!message) return null;
  return (
    <div role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
      {message}
    </div>
  );
}
