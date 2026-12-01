import React, { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, RotateCcw, Search } from 'lucide-react';
import Sheet from '../cash/Sheet';
import { Badge, Button, EmptyState, ErrorState, LoadingState, confirmDialog, notify } from '../ui';
import {
  BoardData, EnquiryRow, OUTCOME_TEXT, STATUS_LABEL, VISIT_PURPOSE_LABEL, VISIT_STATUS_LABEL, VisitRow, counsellingApi,
  enquiryApi, errorText, minutesText,
} from './enquiryApi';

const TONE: Record<VisitRow['status'], 'warning' | 'brand' | 'success' | 'neutral' | 'danger'> = {
  WAITING: 'warning', ASSIGNED: 'brand', IN_PROGRESS: 'brand', DONE: 'success', LEFT: 'neutral',
};
const clock = (iso: string | null) => iso ? new Date(iso).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' }) : '';

/** "Parent came again": find the earlier enquiry by mobile / name, then send the parent to a counsellor. */
const CameAgainSheet: React.FC<{ branchId: number; onClose: () => void; onDone: () => void }> = ({ branchId, onClose, onDone }) => {
  const [q, setQ] = useState('');
  const [rows, setRows] = useState<EnquiryRow[] | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  useEffect(() => {
    const text = q.trim();
    if (text.length < 3) { setRows(null); return; }
    let live = true;
    const t = window.setTimeout(() => {
      enquiryApi.list({ branch_id: branchId, q: text, page: 1 }).then(r => live && setRows(r.enquiries)).catch(() => live && setRows([]));
    }, 300);
    return () => { live = false; window.clearTimeout(t); };
  }, [q, branchId]);
  const send = async (e: EnquiryRow) => {
    setBusy(e.id);
    try { notify.success((await counsellingApi.cameAgain(e.id)).message); onDone(); }
    catch (err) { notify.error(errorText(err)); } finally { setBusy(null); }
  };
  return (
    <Sheet title="Parent came again" subtitle="No new enquiry: the earlier one is used." onClose={onClose}>
      <label className="relative block">
        <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
        <input autoFocus className="input pl-9" value={q} onChange={e => setQ(e.target.value)} placeholder="Mobile number, child's name or enquiry no." />
      </label>
      <ul className="mt-3 space-y-2">
        {rows?.length === 0 && <li className="text-sm text-slate-500">Not found. If it is a new child, add a new enquiry.</li>}
        {rows?.map(e => (
          <li key={e.id} className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 p-3">
            <div className="min-w-0 text-sm">
              <p className="font-semibold text-slate-900">{e.student_name} · Class {e.class_name}</p>
              <p className="text-slate-600">{e.enquiry_no} · {e.guardian_name} · {e.contact} · {STATUS_LABEL[e.status as keyof typeof STATUS_LABEL] || e.status}</p>
            </div>
            <Button size="sm" loading={busy === e.id} disabled={e.status === 'CANCELLED' || e.status === 'ADMITTED'} onClick={() => send(e)}>Send to counsellor</Button>
          </li>
        ))}
      </ul>
    </Sheet>
  );
};

/** Who is at the school now, who is waiting too long, and which counsellors are free. */
const VisitorsBoard: React.FC<{ branchId: number; onOpen: (enquiryId: number) => void }> = ({ branchId, onOpen }) => {
  const [data, setData] = useState<BoardData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<'now' | 'all'>('now');
  const [cameAgain, setCameAgain] = useState(false);
  const [moving, setMoving] = useState<VisitRow | null>(null);

  const load = useCallback(() => {
    counsellingApi.board(branchId).then(d => { setData(d); setError(null); }).catch(err => setError(errorText(err)));
  }, [branchId]);
  useEffect(() => {
    load();
    const t = window.setInterval(() => { if (!document.hidden) load(); }, 20000);
    return () => window.clearInterval(t);
  }, [load]);

  const left = async (v: VisitRow) => {
    if (!(await confirmDialog(`Did ${v.guardian_name} leave without counselling?`, { confirmText: 'Yes, left', tone: 'default' }))) return;
    try { notify.success((await counsellingApi.left(v.id)).message); load(); } catch (err) { notify.error(errorText(err)); }
  };
  const giveTo = async (userId: number) => {
    if (!moving) return;
    try { notify.success((await counsellingApi.assign(moving.id, userId)).message); setMoving(null); load(); }
    catch (err) { notify.error(errorText(err)); }
  };

  if (error && !data) return <ErrorState message={error} onRetry={load} />;
  if (!data) return <LoadingState label="Loading visitors…" />;
  const open = data.visits.filter(v => v.status === 'WAITING' || v.status === 'ASSIGNED' || v.status === 'IN_PROGRESS');
  const late = open.filter(v => v.too_long);
  const shown = filter === 'now' ? open : data.visits;

  return (
    <div className="space-y-4">
      {late.length > 0 && (
        <div role="alert" className="flex items-start gap-3 rounded-xl border border-red-300 bg-red-50 p-3 text-sm text-red-800">
          <AlertTriangle className="mt-0.5 h-5 w-5 flex-shrink-0" />
          <div>
            <p className="font-semibold">{late.length} parent{late.length > 1 ? 's' : ''} waiting more than {data.wait_alert_minutes} minutes</p>
            <p>{late.map(v => `${v.guardian_name} (${minutesText(v.waiting_minutes)}${v.counsellor ? `, with ${v.counsellor}` : ', no counsellor free'})`).join(' · ')}</p>
          </div>
        </div>
      )}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {(['WAITING', 'ASSIGNED', 'IN_PROGRESS', 'DONE'] as const).map(k => (
          <div key={k} className="card p-3">
            <p className="text-sm text-slate-600">{VISIT_STATUS_LABEL[k]}</p>
            <p className={`text-2xl font-bold tabular-nums ${k === 'WAITING' && data.counts.WAITING ? 'text-amber-700' : 'text-slate-900'}`}>{data.counts[k] || 0}</p>
          </div>
        ))}
      </div>

      <section className="card p-4" aria-label="Counsellors">
        <h2 className="font-semibold text-slate-900">Counsellors</h2>
        {data.counsellors.length === 0 ? (
          <p className="mt-1 text-sm text-slate-500">No counsellors yet. Give the "Counsellor" permission to staff in Roles &amp; permissions.</p>
        ) : (
          <ul className="mt-2 flex flex-wrap gap-2">
            {data.counsellors.map(c => (
              <li key={c.user_id} className={`rounded-full border px-3 py-1.5 text-sm ${c.state === 'AVAILABLE' ? 'border-emerald-300 bg-emerald-50 text-emerald-800' : 'border-slate-200 bg-slate-50 text-slate-500'}`}>
                <b>{c.name}</b>{c.desk ? ` · ${c.desk}` : ''} · {c.state === 'AVAILABLE' ? (c.with_parents ? `with ${c.with_parents} parent${c.with_parents > 1 ? 's' : ''}` : 'free') : 'away'}
              </li>
            ))}
          </ul>
        )}
      </section>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex gap-2 overflow-x-auto -mx-4 px-4 pb-1 sm:mx-0 sm:px-0 sm:flex-wrap sm:overflow-visible" role="tablist" aria-label="Show">
          {([['now', `At school now (${open.length})`], ['all', 'All today']] as const).map(([id, label]) => (
            <button key={id} type="button" role="tab" aria-selected={filter === id} onClick={() => setFilter(id)}
              className={`min-h-[44px] shrink-0 whitespace-nowrap rounded-full border px-4 text-sm font-medium ${filter === id ? 'border-brand-300 bg-brand-50 text-brand-800' : 'border-slate-200 bg-white text-slate-700'}`}>
              {label}
            </button>
          ))}
        </div>
        {data.can_manage && <Button className="w-full sm:w-auto" variant="secondary" icon={<RotateCcw className="w-4 h-4" />} onClick={() => setCameAgain(true)}>Parent came again</Button>}
      </div>

      {shown.length === 0 ? (
        <div className="card"><EmptyState title="No parents" description="Parents who scan the QR or are entered at reception appear here." /></div>
      ) : (
        <ul className="space-y-2">
          {shown.map(v => (
            <li key={v.id} className={`card p-3 sm:p-4 ${v.too_long ? 'border-red-300' : ''}`}>
              <div className="flex flex-wrap items-start justify-between gap-2">
                <button type="button" className="min-w-0 text-left" onClick={() => onOpen(v.enquiry_id)}>
                  <p className="font-semibold text-slate-900">{v.student_name} <span className="font-normal text-slate-500">· Class {v.class_name} · {v.guardian_name}</span></p>
                  <p className="text-sm text-slate-600">
                    {v.enquiry_no} · {VISIT_PURPOSE_LABEL[v.purpose]}{v.source === 'QR' ? ' · QR' : ''} · came {clock(v.arrived_at)}
                    {v.counsellor ? ` · ${v.counsellor}${v.desk ? ` (${v.desk})` : ''}` : ''}
                    {v.outcome ? ` · ${OUTCOME_TEXT[v.outcome]}` : ''}
                  </p>
                </button>
                <div className="flex items-center gap-2">
                  {(v.status === 'WAITING' || v.status === 'ASSIGNED') && (
                    <span className={`text-sm font-semibold ${v.too_long ? 'text-red-600' : 'text-slate-600'}`}>{minutesText(v.waiting_minutes)}</span>
                  )}
                  <Badge className="shrink-0 whitespace-nowrap" tone={v.too_long ? 'danger' : TONE[v.status]}>{VISIT_STATUS_LABEL[v.status]}</Badge>
                </div>
              </div>
              {data.can_manage && (v.status === 'WAITING' || v.status === 'ASSIGNED') && (
                <div className="mt-2 flex flex-wrap gap-2">
                  <Button size="sm" variant="secondary" onClick={() => setMoving(v)}>Give to counsellor</Button>
                  <Button size="sm" variant="ghost" onClick={() => left(v)}>Parent left</Button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}

      {cameAgain && <CameAgainSheet branchId={branchId} onClose={() => setCameAgain(false)} onDone={() => { setCameAgain(false); load(); }} />}
      {moving && (
        <Sheet title="Give to counsellor" subtitle={`${moving.guardian_name} · ${moving.student_name}`} onClose={() => setMoving(null)}>
          <ul className="space-y-2">
            {data.counsellors.map(c => (
              <li key={c.user_id}>
                <button type="button" onClick={() => giveTo(c.user_id)}
                  className="flex w-full min-h-[48px] items-center justify-between rounded-lg border border-slate-200 px-3 text-left hover:border-brand-300">
                  <span className="font-medium text-slate-900">{c.name}{c.desk ? ` · ${c.desk}` : ''}</span>
                  <span className="text-sm text-slate-500">{c.state === 'AVAILABLE' ? (c.with_parents ? `with ${c.with_parents}` : 'free') : 'away'}</span>
                </button>
              </li>
            ))}
          </ul>
        </Sheet>
      )}
    </div>
  );
};

export default VisitorsBoard;
