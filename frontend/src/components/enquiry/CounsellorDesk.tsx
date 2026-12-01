import React, { useCallback, useEffect, useState } from 'react';
import { FileText, Phone, Play, UserCheck, UserX, Wallet } from 'lucide-react';
import { Badge, Button, EmptyState, ErrorState, LoadingState, confirmDialog, notify } from '../ui';
import { CounsellorMe, STATUS_LABEL, VISIT_PURPOSE_LABEL, VisitRow, counsellingApi, errorText, minutesText, rupees } from './enquiryApi';
import CounsellingFinishSheet from './CounsellingFinishSheet';
import { printEnquiryApplicationForm } from './printApplicationFormFor';

/**
 * Counsellor's screen: "I am available", the parents given to me, Start, and the result.
 * Refreshes every 20 seconds so a new parent shows up by itself.
 */
const CounsellorDesk: React.FC<{ branchId: number; onOpen: (enquiryId: number) => void }> = ({ branchId, onOpen }) => {
  const [me, setMe] = useState<CounsellorMe | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [desk, setDesk] = useState('');
  const [busy, setBusy] = useState(false);
  const [finishing, setFinishing] = useState<VisitRow | null>(null);

  const load = useCallback(() => {
    counsellingApi.me(branchId).then(d => { setMe(d); setError(null); setDesk(x => x || d.desk || ''); })
      .catch(err => setError(errorText(err)));
  }, [branchId]);
  useEffect(() => {
    load();
    const t = window.setInterval(() => { if (!document.hidden) load(); }, 20000);
    return () => window.clearInterval(t);
  }, [load]);

  const setState = async (state: 'AVAILABLE' | 'AWAY') => {
    setBusy(true);
    try { notify.success((await counsellingApi.setState(branchId, state, desk.trim())).message); load(); }
    catch (err) { notify.error(errorText(err)); } finally { setBusy(false); }
  };
  const start = async (v: VisitRow) => {
    try { await counsellingApi.start(v.id); load(); } catch (err) { notify.error(errorText(err)); }
  };
  const left = async (v: VisitRow) => {
    if (!(await confirmDialog(`Did ${v.guardian_name} leave without talking?`, { confirmText: 'Yes, left', tone: 'default' }))) return;
    try { notify.success((await counsellingApi.left(v.id)).message); load(); } catch (err) { notify.error(errorText(err)); }
  };

  if (error && !me) return <ErrorState message={error} onRetry={load} />;
  if (!me) return <LoadingState label="Loading your parents…" />;
  const available = me.state === 'AVAILABLE';
  // One parent at a time: while talking to one, the others wait for their turn
  const talking = me.queue.find(v => v.status === 'IN_PROGRESS') || null;

  return (
    // On phones the parents given to me come first; my status card follows (compact)
    <div className="flex flex-col gap-4">
      {/* My status */}
      <section className={`card p-4 sm:p-5 ${me.queue.length ? 'order-2 sm:order-none' : ''} ${available ? 'border-emerald-300 bg-emerald-50/40' : ''}`} aria-label="My status">
        <div className="flex flex-wrap items-end gap-3">
          <div className="min-w-0 flex-1">
            <p className="text-sm text-slate-600">My status</p>
            <p className={`text-base sm:text-xl font-bold ${available ? 'text-emerald-700' : 'text-slate-700'}`}>
              {available ? 'Available: new parents come to me' : 'Away: no new parents'}
            </p>
          </div>
          <label className="w-full sm:w-48">
            <span className="block text-xs text-slate-500 mb-1">My desk / cabin (shown to the parent)</span>
            <input className="input" maxLength={50} value={desk} onChange={e => setDesk(e.target.value)} placeholder="e.g. Desk 2" />
          </label>
          {available ? (
            <Button className="w-full sm:w-auto" variant="secondary" size="lg" icon={<UserX className="w-5 h-5" />} loading={busy} onClick={() => setState('AWAY')}>Go away</Button>
          ) : (
            <Button className="w-full sm:w-auto" size="lg" icon={<UserCheck className="w-5 h-5" />} loading={busy} disabled={!me.can_take} onClick={() => setState('AVAILABLE')}>I am available</Button>
          )}
        </div>
        <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-sm text-slate-600">
          <span>Seen today: <b className="text-slate-900">{me.done_today}</b></span>
          <span>Waiting at reception: <b className={me.waiting_in_branch ? 'text-amber-700' : 'text-slate-900'}>{me.waiting_in_branch}</b></span>
          <span className="inline-flex items-center gap-1"><Wallet className="w-4 h-4" /> Application fees with me:
            <b className="text-slate-900">{rupees(me.fees_held.amount)}</b> ({me.fees_held.count} form{me.fees_held.count === 1 ? '' : 's'})</span>
        </div>
      </section>

      {/* My parents */}
      {me.queue.length === 0 ? (
        <div className="card order-1 sm:order-none"><EmptyState title={available ? 'No parent for you right now' : 'You are away'}
          description={available ? 'A new parent will appear here by itself.' : 'Tap "I am available" to get parents.'} /></div>
      ) : (
        <ul className="order-1 sm:order-none grid grid-cols-1 gap-3 lg:grid-cols-2">
          {me.queue.map(v => { const waitTurn = !!talking && talking.id !== v.id; return (
            <li key={v.id} className={`card p-4 ${v.status === 'IN_PROGRESS' ? 'border-brand-300' : ''} ${waitTurn ? 'opacity-80' : ''}`}>
              <div className="flex items-start justify-between gap-2">
                <button type="button" className="min-w-0 text-left" onClick={() => onOpen(v.enquiry_id)}>
                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{v.enquiry_no} · {VISIT_PURPOSE_LABEL[v.purpose]}</p>
                  <p className="text-lg font-semibold text-slate-900">{v.student_name} <span className="font-normal text-slate-500">· Class {v.class_name}</span></p>
                  <p className="text-sm text-slate-600">{v.guardian_name}</p>
                </button>
                <Badge className="shrink-0 whitespace-nowrap" tone={v.status === 'IN_PROGRESS' ? 'brand' : waitTurn ? 'neutral' : 'warning'}>
                  {v.status === 'IN_PROGRESS' ? 'Talking' : waitTurn ? `Next · ${minutesText(v.waiting_minutes)}` : `Waiting ${minutesText(v.waiting_minutes)}`}
                </Badge>
              </div>
              <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm text-slate-600">
                {v.enquiry_status && v.purpose !== 'ENQUIRY' && <span>Status: <b>{STATUS_LABEL[v.enquiry_status]}</b></span>}
                {v.form_no && <span>Form no: <b>{v.form_no}</b></span>}
                {v.owner && v.owner_id !== v.counsellor_id && <span>First counsellor: <b>{v.owner}</b></span>}
                {v.fee && <span>Fee: <b>{rupees(v.fee.amount)}</b> ({v.fee.status === 'HELD' ? 'with counsellor' : v.fee.status.toLowerCase()})</span>}
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                {waitTurn && (
                  <p className="w-full text-sm text-slate-600">Finish <b>{talking!.student_name}</b> first. You can talk to one parent at a time.</p>
                )}
                {v.status === 'ASSIGNED' && <Button icon={<Play className="w-4 h-4" />} disabled={waitTurn} onClick={() => start(v)}>Start</Button>}
                <Button variant={v.status === 'ASSIGNED' ? 'secondary' : 'primary'} disabled={waitTurn} onClick={() => setFinishing(v)}>Finish</Button>
                <Button variant="secondary" icon={<FileText className="w-4 h-4" />} onClick={() => printEnquiryApplicationForm(v.enquiry_id, branchId)}>Print form</Button>
                <a href={`tel:${v.contact}`} className="btn-secondary min-h-[44px]"><Phone className="w-4 h-4" /> Call</a>
                <Button variant="ghost" onClick={() => left(v)}>Parent left</Button>
              </div>
            </li>
          ); })}
        </ul>
      )}

      {finishing && (
        <CounsellingFinishSheet visit={finishing} me={me} onClose={() => setFinishing(null)}
          onSaved={() => { setFinishing(null); load(); }} />
      )}
    </div>
  );
};

export default CounsellorDesk;
