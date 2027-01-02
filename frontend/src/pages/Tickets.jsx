import { Fragment, useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import CleaningReport from "../components/CleaningReport.jsx";
import { Card, ErrorBanner, Pill } from "../components/ui.jsx";

const CATEGORIES = ["delivery_delay", "lost_parcel", "damaged_item", "refund_status", "address_change",
                    "cancellation", "cod_payment", "other", "not_a_complaint"];
const FLAG_COLOR = { duplicate: "gray", spam: "red", empty: "gray", acknowledgement: "gray", hinglish: "purple",
                     malformed_order_id: "red", no_order_id: "amber", id_reformatted: "blue",
                     classification_fallback: "red" };

export default function Tickets() {
  const [report, setReport] = useState(null);
  const [data, setData] = useState({ total: 0, items: [] });
  const [filters, setFilters] = useState({ category: "", flag: "", include_duplicates: true });
  const [open, setOpen] = useState(null);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setError("");
    try {
      const [r, t] = await Promise.all([api.report(), api.tickets({ ...filters, limit: 100 })]);
      setReport(r);
      setData(t);
    } catch (err) {
      setError(err.message);
    }
  }, [filters]);

  useEffect(() => { load(); }, [load]);

  async function onUpload(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true); setNote("");
    try {
      const r = await api.upload(file);
      setNote(`Uploaded: ${r.new_tickets_stored} new tickets stored.`);
      await load();
    } catch (err) { setError(err.message); } finally { setBusy(false); e.target.value = ""; }
  }

  async function onClassify() {
    if (!window.confirm("This sends every unclassified ticket to the AI model and uses your daily quota. Continue?")) return;
    setBusy(true); setNote("");
    try {
      const r = await api.classify();
      setNote(`Classified ${r.classified} tickets (${r.fallbacks} fallbacks, ${r.api_errors} API errors left pending).`);
      await load();
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  }

  const flagOptions = Object.keys(report?.flag_counts || {}).sort();

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-lg font-semibold">Tickets</h1>
        <div className="flex items-center gap-2 text-sm">
          <label className="cursor-pointer rounded border border-slate-300 bg-white px-3 py-1.5 hover:bg-slate-100">
            Upload CSV
            <input type="file" accept=".csv" className="hidden" onChange={onUpload} disabled={busy} aria-label="Upload CSV" />
          </label>
          <button onClick={onClassify} disabled={busy} className="rounded bg-indigo-600 px-3 py-1.5 font-medium text-white disabled:opacity-50">
            Classify pending
          </button>
        </div>
      </div>
      <ErrorBanner message={error} />
      {note && <p className="text-sm text-emerald-700">{note}</p>}
      <CleaningReport report={report} />

      <Card>
        <div className="mb-3 flex flex-wrap items-end gap-3 text-sm">
          <label className="flex flex-col gap-1">Category
            <select value={filters.category} onChange={(e) => setFilters({ ...filters, category: e.target.value })}
                    className="rounded border border-slate-300 px-2 py-1">
              <option value="">All</option>
              {CATEGORIES.map((c) => <option key={c} value={c}>{c.replace(/_/g, " ")}</option>)}
            </select>
          </label>
          <label className="flex flex-col gap-1">Flag
            <select value={filters.flag} onChange={(e) => setFilters({ ...filters, flag: e.target.value })}
                    className="rounded border border-slate-300 px-2 py-1">
              <option value="">All</option>
              {flagOptions.map((f) => <option key={f} value={f}>{f.replace(/_/g, " ")}</option>)}
            </select>
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={filters.include_duplicates}
                   onChange={(e) => setFilters({ ...filters, include_duplicates: e.target.checked })} />
            Include duplicates
          </label>
          <span className="ml-auto text-slate-500">Showing {data.items.length} of {data.total}</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase text-slate-500">
              <tr><th className="p-2">Ticket</th><th className="p-2">Order</th><th className="p-2">Category</th>
                  <th className="p-2">Flags</th><th className="p-2">Message</th></tr>
            </thead>
            <tbody>
              {data.items.map((t) => (
                <Fragment key={t.ticket_id}>
                  <tr className="cursor-pointer border-t border-slate-100 hover:bg-slate-50"
                      onClick={() => setOpen(open === t.ticket_id ? null : t.ticket_id)}>
                    <td className="p-2 font-mono text-xs">{t.ticket_id}</td>
                    <td className="p-2 font-mono text-xs">{t.order_id || "–"}</td>
                    <td className="p-2">{t.category ? t.category.replace(/_/g, " ") : <span className="text-slate-400">not yet classified</span>}</td>
                    <td className="space-x-1 p-2">{(t.flags || []).map((f) => <Pill key={f} color={FLAG_COLOR[f] || "gray"}>{f.replace(/_/g, " ")}</Pill>)}</td>
                    <td className="max-w-xs truncate p-2 text-slate-600">{t.clean_text}</td>
                  </tr>
                  {open === t.ticket_id && (
                    <tr className="bg-slate-50">
                      <td colSpan={5} className="p-3">
                        <div className="grid gap-3 md:grid-cols-2">
                          <div><div className="mb-1 text-xs font-semibold text-slate-500">RAW (as received, {t.channel})</div>
                            <pre className="whitespace-pre-wrap rounded bg-white p-2 text-xs">{t.raw_message}</pre></div>
                          <div><div className="mb-1 text-xs font-semibold text-slate-500">CLEANED</div>
                            <pre className="whitespace-pre-wrap rounded bg-white p-2 text-xs">{t.clean_text}</pre>
                            {t.duplicate_of && <p className="mt-1 text-xs text-slate-500">Duplicate of {t.duplicate_of}</p>}</div>
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
              {data.items.length === 0 && (
                <tr><td colSpan={5} className="p-4 text-center text-slate-500">No tickets match. Upload a CSV or change the filters.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
