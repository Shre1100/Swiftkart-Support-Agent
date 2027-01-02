import { Card } from "./ui.jsx";

function Stat({ label, value, hint }) {
  return (
    <div>
      <div className="text-2xl font-semibold text-slate-900">{value}</div>
      <div className="text-xs text-slate-600">{label}</div>
      {hint && <div className="text-xs text-slate-400">{hint}</div>}
    </div>
  );
}

export default function CleaningReport({ report }) {
  if (!report) return null;
  const ids = report.order_id_on_real_messages || {};
  const noise = report.noise || {};
  const other = report.other_fixes || {};
  const lang = report.language || {};
  return (
    <Card>
      <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-slate-500">Cleaning report</h2>
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4 lg:grid-cols-6">
        <Stat label="tickets received" value={report.total_tickets} />
        <Stat label="unique" value={report.unique_tickets} hint={`${report.duplicates} duplicates removed`} />
        <Stat label="spam / empty / thanks" value={(noise.spam || 0) + (noise.empty || 0) + (noise.acknowledgement || 0)}
              hint="handled by rules, no AI call" />
        <Stat label="order IDs found" value={ids.valid_found ?? 0} hint={`${ids.reformatted_to_standard ?? 0} reformatted`} />
        <Stat label="IDs unusable" value={ids.malformed_unrecoverable ?? 0} hint={`${ids.none_found ?? 0} had none`} />
        <Stat label="Hinglish messages" value={lang.hinglish ?? 0} />
        <Stat label="signatures removed" value={other.signatures_removed ?? 0} />
        <Stat label="ALL CAPS messages" value={other.all_caps_messages ?? 0} />
      </div>
    </Card>
  );
}
