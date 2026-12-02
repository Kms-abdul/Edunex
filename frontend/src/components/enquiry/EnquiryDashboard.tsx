import React, { useEffect, useState } from 'react';
import { AlertTriangle } from 'lucide-react';
import { ErrorState, LoadingState } from '../ui';
import { DashboardData, FeeRow, VisitRow, counsellingApi, errorText, followupApi, minutesText, niceDate, rupees } from './enquiryApi';

const PERIODS = [
  { id: 'today', label: 'Today' }, { id: 'week', label: 'This week' },
  { id: 'month', label: 'This month' }, { id: 'year', label: 'This year' }, { id: 'custom', label: 'Pick dates' },
];
// Local date as YYYY-MM-DD (for the date boxes)
const isoDay = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

const Tile: React.FC<{ label: string; value: React.ReactNode; hint?: string; tone?: string; onClick?: () => void }> = ({ label, value, hint, tone = 'text-slate-900', onClick }) => {
  const body = (
    <>
      <p className="text-[13px] sm:text-sm text-slate-600 leading-tight">{label}</p>
      <p className={`mt-1 text-2xl sm:text-3xl font-bold tabular-nums ${tone}`}>{value}</p>
      {hint && <p className="mt-0.5 text-xs text-slate-500">{hint}</p>}
    </>
  );
  return onClick ? (
    <button type="button" onClick={onClick} className="card p-3 sm:p-4 text-left hover:border-brand-300">{body}</button>
  ) : (
    <div className="card p-3 sm:p-4">{body}</div>
  );
};

/** Enquiry numbers for the principal / admin. "To call" tiles always show the work waiting right now. */
const EnquiryDashboard: React.FC<{ branchId: number; onGoToCalls?: () => void; onGoToVisitors?: () => void }> = ({ branchId, onGoToCalls, onGoToVisitors }) => {
  const [period, setPeriod] = useState('month');
  const today = isoDay(new Date());
  const [range, setRange] = useState({ from: isoDay(new Date(new Date().getFullYear(), new Date().getMonth(), 1)), to: today });
  const rangeOk = !!range.from && !!range.to && range.from <= range.to;
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  // Parents waiting too long right now, and application fees still with counsellors
  const [late, setLate] = useState<{ visits: VisitRow[]; minutes: number } | null>(null);
  const [fees, setFees] = useState<{ collections: FeeRow[]; by_counsellor: { name: string; count: number; amount: number }[]; total: number } | null>(null);

  useEffect(() => {
    let live = true;
    const load = () => counsellingApi.board(branchId)
      .then(b => live && setLate({ visits: b.visits.filter(v => v.too_long), minutes: b.wait_alert_minutes }))
      .catch(() => live && setLate(null));
    load();
    counsellingApi.fees(branchId, 'HELD').then(f => live && setFees(f)).catch(() => live && setFees(null));
    const t = window.setInterval(() => { if (!document.hidden) load(); }, 30000);
    return () => { live = false; window.clearInterval(t); };
  }, [branchId, reload]);

  useEffect(() => {
    let live = true;
    setData(null); setError(null);
    if (period === 'custom' && !rangeOk) return () => { live = false; };
    followupApi.dashboard(branchId, period, period === 'custom' ? range : undefined)
      .then(d => live && setData(d)).catch(err => live && setError(errorText(err)));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [branchId, period, reload, period === 'custom' ? `${range.from}|${range.to}` : '']);

  const maxReason = Math.max(1, ...(data?.reasons.map(r => r.count) || [1]));

  return (
    <div className="space-y-5">
      <div className="flex gap-2 overflow-x-auto -mx-4 px-4 pb-1 sm:mx-0 sm:px-0 sm:flex-wrap sm:overflow-visible" role="tablist" aria-label="Period">
        {PERIODS.map(p => (
          <button key={p.id} type="button" role="tab" aria-selected={period === p.id} onClick={() => setPeriod(p.id)}
            className={`min-h-[44px] shrink-0 whitespace-nowrap rounded-full border px-4 text-sm font-medium
              ${period === p.id ? 'border-brand-300 bg-brand-50 text-brand-800' : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'}`}>
            {p.label}
          </button>
        ))}
      </div>
      {period === 'custom' && (
        <div className="grid grid-cols-2 gap-3 sm:flex sm:items-end" aria-label="Date range">
          <label className="block text-sm text-slate-700">From
            <input type="date" className="input mt-1 sm:w-44" value={range.from} max={range.to || today}
              onChange={e => setRange(r => ({ ...r, from: e.target.value }))} />
          </label>
          <label className="block text-sm text-slate-700">To
            <input type="date" className="input mt-1 sm:w-44" value={range.to} min={range.from} max={today}
              onChange={e => setRange(r => ({ ...r, to: e.target.value }))} />
          </label>
          {!rangeOk && <p className="col-span-2 text-sm text-red-600 sm:pb-2">Choose a From date on or before the To date.</p>}
        </div>
      )}

      {late && late.visits.length > 0 && (
        <button type="button" onClick={onGoToVisitors} role="alert"
          className="flex w-full items-start gap-3 rounded-xl border border-red-300 bg-red-50 p-3 text-left text-sm text-red-800">
          <AlertTriangle className="mt-0.5 h-5 w-5 flex-shrink-0" />
          <span>
            <b>{late.visits.length} parent{late.visits.length > 1 ? 's are' : ' is'} waiting more than {late.minutes} minutes.</b>{' '}
            {late.visits.slice(0, 4).map(v => `${v.guardian_name} (${minutesText(v.waiting_minutes)}${v.counsellor ? `, ${v.counsellor}` : ''})`).join(' · ')}
            <span className="block underline underline-offset-2">Open Visitors today</span>
          </span>
        </button>
      )}

      {error ? <ErrorState message={error} onRetry={() => setReload(n => n + 1)} />
        : period === 'custom' && !rangeOk ? null : !data ? <LoadingState /> : (
        <>
          <section aria-label="Work waiting now">
            <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-500">Waiting now</h2>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <Tile label="To call today" value={data.tiles.to_call_today} tone="text-brand-700" onClick={onGoToCalls} />
              <Tile label="Late calls" value={data.tiles.overdue} tone={data.tiles.overdue ? 'text-red-600' : 'text-slate-900'}
                hint="Should have been called before today" onClick={onGoToCalls} />
            </div>
          </section>

          <section aria-label="Enquiries in this period">
            <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-500">
              Enquiries {niceDate(data.from)}{data.from !== data.to ? ` – ${niceDate(data.to)}` : ''}
            </h2>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <Tile label="Enquiries" value={data.tiles.enquiries} hint="Parents who came" />
              <Tile label="Called" value={data.tiles.called} hint={`${data.tiles.not_called} not called yet`} />
              <Tile label="In follow-up" value={data.tiles.in_follow_up} hint={`${data.tiles.visits_planned} planning a visit`} />
              <Tile label="Calls made" value={data.tiles.calls_made} />
              <Tile label="Forms given" value={data.tiles.forms_taken ?? 0} hint={`${data.tiles.form_pending ?? 0} not brought back yet`} />
              <Tile label="Admitted" value={data.tiles.admitted ?? 0} tone="text-emerald-700" hint={`${data.tiles.admitted_percent ?? 0}% of enquiries`} />
              <Tile label="Joined" value={data.tiles.joined} tone="text-emerald-700" hint={`Confirmed or admitted · ${data.tiles.joined_percent}%`} />
              <Tile label="Not interested" value={data.tiles.not_interested} tone="text-red-600" />
            </div>
          </section>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <section className="card p-4" aria-label="Why parents said no">
              <h2 className="font-semibold text-slate-900">Why parents said no</h2>
              {data.reasons.length === 0 ? <p className="mt-2 text-sm text-slate-500">No one said no in this period.</p> : (
                <ul className="mt-3 space-y-2.5">
                  {data.reasons.map(r => (
                    <li key={r.reason}>
                      <div className="flex justify-between text-sm"><span className="text-slate-700">{r.reason}</span><span className="font-semibold tabular-nums">{r.count}</span></div>
                      <div className="mt-1 h-2 rounded-full bg-slate-100">
                        <div className="h-2 rounded-full bg-red-400" style={{ width: `${(r.count / maxReason) * 100}%` }} />
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="card p-4" aria-label="Counsellors">
              <h2 className="font-semibold text-slate-900">Counsellors</h2>
              {!data.counsellors || data.counsellors.length === 0 ? <p className="mt-2 text-sm text-slate-500">No counselling in this period.</p> : (
                <div className="-mx-4 overflow-x-auto px-4 sm:mx-0 sm:px-0"><table className="mt-2 w-full min-w-[320px] text-sm">
                  <thead><tr className="text-left text-slate-500">
                    <th className="py-1.5 font-medium">Name</th><th className="py-1.5 text-right font-medium">Parents</th>
                    <th className="py-1.5 text-right font-medium">Forms</th><th className="py-1.5 text-right font-medium">Admitted</th>
                    <th className="py-1.5 text-right font-medium">Fee with them</th></tr></thead>
                  <tbody>
                    {data.counsellors.map(c => (
                      <tr key={c.name} className="border-t border-slate-100">
                        <td className="py-2">{c.name}</td>
                        <td className="py-2 text-right tabular-nums">{c.parents}</td>
                        <td className="py-2 text-right tabular-nums">{c.forms}</td>
                        <td className="py-2 text-right tabular-nums text-emerald-700 font-semibold">{c.admitted}</td>
                        <td className={`py-2 text-right tabular-nums ${c.fee_held ? 'text-amber-700 font-semibold' : ''}`}>{rupees(c.fee_held)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table></div>
              )}
            </section>

            {fees && fees.collections.length > 0 && (
              <section className="card p-4" aria-label="Application fees not receipted yet">
                <h2 className="font-semibold text-slate-900">Application fees not receipted yet · {rupees(fees.total)}</h2>
                <p className="text-sm text-slate-500">Money collected with the form. The receipt is made when the student is admitted.</p>
                <ul className="mt-2 divide-y divide-slate-100 text-sm">
                  {fees.collections.slice(0, 20).map(f => (
                    <li key={f.id} className="flex justify-between gap-2 py-2">
                      <span className="min-w-0">{f.student_name} · {f.enquiry_no}{f.form_no ? ` · Form ${f.form_no}` : ''}<span className="block text-xs text-slate-500">with {f.collected_by} · {f.payment_mode}</span></span>
                      <span className="tabular-nums font-semibold">{rupees(f.amount)}</span>
                    </li>
                  ))}
                </ul>
              </section>
            )}

            <section className="card p-4" aria-label="Calls by team member">
              <h2 className="font-semibold text-slate-900">Calls by team member</h2>
              {data.callers.length === 0 ? <p className="mt-2 text-sm text-slate-500">No calls in this period.</p> : (
                <div className="-mx-4 overflow-x-auto px-4 sm:mx-0 sm:px-0"><table className="mt-2 w-full min-w-[320px] text-sm">
                  <thead><tr className="text-left text-slate-500"><th className="py-1.5 font-medium">Name</th><th className="py-1.5 text-right font-medium">Calls</th><th className="py-1.5 text-right font-medium">Joined</th></tr></thead>
                  <tbody>
                    {data.callers.map(c => (
                      <tr key={c.name} className="border-t border-slate-100">
                        <td className="py-2">{c.name}</td>
                        <td className="py-2 text-right tabular-nums">{c.calls}</td>
                        <td className="py-2 text-right tabular-nums text-emerald-700 font-semibold">{c.joined}</td>
                      </tr>
                    ))}
                  </tbody>
                </table></div>
              )}
            </section>
          </div>
        </>
      )}
    </div>
  );
};

export default EnquiryDashboard;
