import React, { useCallback, useEffect, useState } from 'react';
import { ArrowLeft, Ban, DoorOpen, FileText, MessageCircle, MoreHorizontal, Pencil, PencilLine, Phone, Printer, RotateCcw } from 'lucide-react';
import { ActionBar, Badge, Button, ErrorState, LoadingState, confirmDialog, notify } from '../ui';
import {
  APPLICATION_STATUS_LABEL, HistoryItem, SLOT_LABEL, STATUS_LABEL, counsellingApi, dayName, errorText, followupApi, niceDate,
  rupees, statusTone, studentTypeLabel,
} from './enquiryApi';
import CallUpdateSheet from './CallUpdateSheet';
import Sheet from '../cash/Sheet';
import SendFormSheet from './SendFormSheet';
import EditEnquirySheet from './EditEnquirySheet';
import CancelEnquirySheet from './CancelEnquirySheet';
import { printEnquiryApplicationForm } from './printApplicationFormFor';

type HistoryData = Awaited<ReturnType<typeof followupApi.history>> & {
  details: {
    enquiry_no: string; enquiry_date: string; academic_year: string; student_name: string; guardian_name: string;
    class_name: string; contact: string; aadhaar_masked: string | null; student_type: 'NEW' | 'OLD';
    printed_at: string | null; taken_by: string | null; needs_reprint?: boolean;
  };
  can_edit?: boolean;
  can_cancel?: boolean;
  application: { status: 'SENT' | 'SUBMITTED' | 'ADMITTED' | 'CANCELLED'; expires_at: string; channel?: 'ONLINE' | 'PAPER' } | null;
  counselling?: {
    counsellor: string | null; source: 'RECEPTION' | 'QR' | 'PHONE'; relation: string | null;
    extra: { dob?: string; previous_school?: string; heard_from?: string; email?: string; address?: string; custom?: Record<string, string> };
    form_no: string | null; form_expected_date: string | null;
    fee: { amount: number; status: 'HELD' | 'RECEIPTED' | 'RETURNED'; receipt_no: string | null; collected_by: string | null } | null;
    open_visit: { id: number; status: string; counsellor: string | null } | null;
  };
  can_visit?: boolean;
  events: { kind: string; at: string | null; by: string | null; text: string }[];
};

type TimelineItem =
  | { type: 'call'; at: string; call: HistoryItem }
  | { type: 'event'; at: string; kind: string; text: string; by: string | null };

const when = (iso: string) => new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit' });
const DOT: Record<string, string> = {
  created: 'bg-slate-400', printed: 'bg-slate-400', form_sent: 'bg-emerald-500', form_opened: 'bg-emerald-300',
  form_received: 'bg-emerald-600', admitted: 'bg-emerald-700', visit: 'bg-indigo-500', fee: 'bg-amber-500',
  edited: 'bg-amber-500', cancelled: 'bg-red-500', restored: 'bg-brand-500',
};

const Info: React.FC<{ label: string; value: React.ReactNode }> = ({ label, value }) => (
  <div className="min-w-0">
    <dt className="text-xs text-slate-500">{label}</dt>
    <dd className="text-sm font-medium text-slate-900 break-words">{value || '—'}</dd>
  </div>
);

/**
 * One enquiry: its details, current status, and the complete history (enquiry taken, every call,
 * paper printed, admission form sent / opened / received, student added), newest first.
 */
const EnquiryHistory: React.FC<{ enquiryId: number; branchId: number; onPrint?: () => void; onBack?: () => void }> = ({
  enquiryId, branchId, onPrint, onBack,
}) => {
  const [data, setData] = useState<HistoryData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reasons, setReasons] = useState<string[]>([]);
  const [callResults, setCallResults] = useState<string[]>([]);
  const [updating, setUpdating] = useState(false);
  const [sendingForm, setSendingForm] = useState(false);
  const [editing, setEditing] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const today = new Date().toISOString().slice(0, 10);

  const load = useCallback(() => {
    setError(null);
    followupApi.history(enquiryId).then(d => setData(d as HistoryData)).catch(err => setError(errorText(err)));
  }, [enquiryId]);
  useEffect(load, [load]);
  useEffect(() => {
    followupApi.dropdowns(branchId)
      .then(d => { setReasons(d.reject_reasons.map(r => r.label)); setCallResults((d.call_results || []).map(r => r.label)); })
      .catch(() => setReasons([]));
  }, [branchId]);

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!data) return <LoadingState label="Loading the enquiry…" />;

  const e = data.enquiry;
  // Older backends send no "details" / "events": build what we can instead of failing
  const d: HistoryData['details'] = data.details ?? {
    enquiry_no: e.enquiry_no, enquiry_date: e.enquiry_date, academic_year: e.academic_year,
    student_name: e.student_name, guardian_name: e.guardian_name, class_name: e.class_name, contact: e.contact,
    aadhaar_masked: null, student_type: 'NEW', printed_at: null, taken_by: null,
  };
  const cancelled = e.status === 'CANCELLED';
  const reopen = async () => {
    const q = cancelled ? 'Restore this enquiry? It will be in today\'s calls again.' : 'Reopen this enquiry? It will be in today\'s calls.';
    if (!(await confirmDialog(q, { confirmText: cancelled ? 'Restore' : 'Reopen', tone: 'default' }))) return;
    try { notify.success((await followupApi.reopen(enquiryId)).message); load(); } catch (err) { notify.error(errorText(err)); }
  };

  const timeline: TimelineItem[] = [
    ...(data.history || []).map(c => ({ type: 'call' as const, at: c.called_at, call: c })),
    ...(data.events || []).filter(ev => ev.at).map(ev => ({ type: 'event' as const, at: ev.at as string, kind: ev.kind, text: ev.text, by: ev.by })),
  ].sort((a, b) => (a.at < b.at ? 1 : a.at > b.at ? -1 : 0));

  const canSendForm = (e.status === 'JOINED' || e.status === 'FORM_TAKEN') && data.application?.status !== 'ADMITTED'
    && data.application?.status !== 'SUBMITTED';
  const c = data.counselling;
  const cameAgain = async () => {
    try { notify.success((await counsellingApi.cameAgain(enquiryId)).message); load(); } catch (err) { notify.error(errorText(err)); }
  };
  const relationText = c?.relation ? c.relation[0] + c.relation.slice(1).toLowerCase() : null;
  type Act = { key: string; label: string; icon: React.ReactNode; onClick: () => void; main?: boolean; variant?: 'secondary' | 'ghost' };
  const actions: Act[] = [
    ...(onPrint && !cancelled ? [{ key: 'print', label: 'Print paper', icon: <Printer className="w-4 h-4" />, onClick: onPrint }] : []),
    ...(data.can_cancel ? [{ key: 'cancel', label: 'Cancel enquiry', icon: <Ban className="w-4 h-4" />, onClick: () => setCancelling(true), variant: 'ghost' as const }] : []),
    ...(data.can_edit ? [{ key: 'edit', label: 'Edit', icon: <Pencil className="w-4 h-4" />, onClick: () => setEditing(true) }] : []),
    ...(data.can_reopen ? [{ key: 'reopen', label: cancelled ? 'Restore' : 'Reopen', icon: <RotateCcw className="w-4 h-4" />, onClick: reopen }] : []),
    ...(!cancelled && e.status !== 'ADMITTED' ? [{ key: 'form', label: 'Print application form', icon: <FileText className="w-4 h-4" />,
      onClick: () => printEnquiryApplicationForm(enquiryId, branchId) }] : []),
    ...(data.can_visit && !c?.open_visit ? [{ key: 'visit', label: 'Parent came again', icon: <DoorOpen className="w-4 h-4" />, onClick: cameAgain }] : []),
    ...(canSendForm ? [{ key: 'send', label: 'Send admission form', icon: <MessageCircle className="w-4 h-4" />, onClick: () => setSendingForm(true), main: true }] : []),
    ...(data.can_call ? [{ key: 'call', label: 'Update call', icon: <PencilLine className="w-4 h-4" />, onClick: () => setUpdating(true), main: true }] : []),
  ];
  // On phones one big button: the call update if there is one, else the online form, else the first action
  const mainAction = actions.find(a => a.key === 'call') || actions.find(a => a.main) || actions[0];

  return (
    <div className="space-y-4">
      {/* Details */}
      <section className="card p-4 sm:p-6" aria-label="Enquiry details">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{d.enquiry_no} · {niceDate(d.enquiry_date)}</p>
            <h2 className="text-xl font-semibold text-slate-900">{d.student_name} <span className="font-normal text-slate-500">· Class {d.class_name}</span></h2>
            <div className="mt-1.5 flex flex-wrap items-center gap-2 text-sm">
              <Badge tone={statusTone(e.status)}>{STATUS_LABEL[e.status]}</Badge>
              {data.application && <Badge tone="brand">Form: {APPLICATION_STATUS_LABEL[data.application.status]}</Badge>}
              {e.next_call_date && (
                <span className="text-slate-600">Next call: <b>{dayName(e.next_call_date, today)}</b>{e.next_call_slot ? `, ${SLOT_LABEL[e.next_call_slot].toLowerCase()}` : ''}</span>
              )}
              {data.close_reason && <span className="text-slate-600">{cancelled ? 'Cancelled' : 'Reason'}: <b>{data.close_reason}</b></span>}
              {d.needs_reprint && <Badge tone="warning">Details changed: print again</Badge>}
            </div>
          </div>
          <a href={`tel:${d.contact}`} className="btn-secondary min-h-[44px]"><Phone className="w-4 h-4" /> Call {d.contact}</a>
        </div>
        <dl className="mt-4 grid grid-cols-2 md:grid-cols-4 gap-x-4 gap-y-3">
          <Info label="Guardian" value={d.guardian_name} />
          <Info label="Admission for" value={d.academic_year} />
          <Info label="Fees for" value={studentTypeLabel(d.student_type)} />
          <Info label="Aadhaar" value={d.aadhaar_masked} />
          <Info label="Taken by" value={d.taken_by} />
          <Info label="Calls made" value={e.call_count} />
          <Info label="Paper" value={d.printed_at ? `Printed ${niceDate(d.printed_at)}` : 'Not printed yet'} />
          {c && <Info label="Came by" value={c.source === 'QR' ? 'QR at reception' : c.source === 'PHONE' ? 'Phone' : 'Reception'} />}
          {c?.counsellor && <Info label="Counsellor (credit)" value={c.counsellor} />}
          {relationText && <Info label="Parent is" value={relationText} />}
          {c?.form_no && <Info label="Application form" value={`No. ${c.form_no}${c.form_expected_date && e.status === 'FORM_TAKEN' ? ` · back by ${niceDate(c.form_expected_date)}` : ''}`} />}
          {c?.fee && <Info label="Application fee" value={`${rupees(c.fee.amount)} · ${c.fee.status === 'RECEIPTED' ? `receipt ${c.fee.receipt_no}` : c.fee.status === 'RETURNED' ? 'returned' : `with ${c.fee.collected_by || 'counsellor'}, receipt at admission`}`} />}
          {c?.extra?.dob && <Info label="Date of birth" value={niceDate(c.extra.dob)} />}
          {c?.extra?.previous_school && <Info label="Previous school" value={c.extra.previous_school} />}
          {c?.extra?.heard_from && <Info label="Heard about us" value={c.extra.heard_from} />}
          {c?.extra?.address && <Info label="Area" value={c.extra.address} />}
          {c?.extra?.email && <Info label="Email" value={c.extra.email} />}
        </dl>
        {c?.open_visit && (
          <p className="mt-3 rounded-lg bg-indigo-50 px-3 py-2 text-sm text-indigo-800">
            At school now: {c.open_visit.status === 'WAITING' ? 'waiting for a counsellor' : `with ${c.open_visit.counsellor}`}.
          </p>
        )}
      </section>

      {/* History */}
      <section className="card p-4 sm:p-6" aria-label="History">
        <h2 className="font-semibold text-slate-900 mb-3">History</h2>
        <ol className="relative border-l-2 border-slate-200 ml-2 space-y-4">
          {timeline.map((t, i) => t.type === 'call' ? (
            <li key={`c-${t.call.id}`} className="ml-4">
              <span className="absolute -left-[7px] mt-1.5 h-3 w-3 rounded-full border-2 border-white bg-brand-500" aria-hidden="true" />
              <p className="text-sm">
                <span className="text-slate-500">Call: </span><b className="text-slate-900">{t.call.outcome_label}</b>
                {t.call.reason && t.call.reason !== t.call.outcome_label && <span className="text-slate-700"> · {t.call.reason}</span>}
                {t.call.next_call_date && (
                  <span className="text-slate-700"> → {t.call.outcome === 'WILL_VISIT' ? 'visit' : 'call'} {dayName(t.call.next_call_date, today)}{t.call.next_call_slot ? ` ${SLOT_LABEL[t.call.next_call_slot].toLowerCase()}` : ''}</span>
                )}
              </p>
              {t.call.note && <p className="text-sm text-slate-600 mt-0.5">“{t.call.note}”</p>}
              <p className="text-xs text-slate-500 mt-0.5">{when(t.call.called_at)}{t.call.called_by ? ` · by ${t.call.called_by}` : ''}</p>
            </li>
          ) : (
            <li key={`e-${t.kind}-${i}`} className="ml-4">
              <span className={`absolute -left-[7px] mt-1.5 h-3 w-3 rounded-full border-2 border-white ${DOT[t.kind] || 'bg-slate-400'}`} aria-hidden="true" />
              <p className="text-sm font-medium text-slate-900">{t.text}</p>
              <p className="text-xs text-slate-500 mt-0.5">{when(t.at)}{t.by ? ` · by ${t.by}` : ''}</p>
            </li>
          ))}
        </ol>
      </section>

      {/* Computers: every action in one row. Phones: the main action + "More" (a list with big buttons) */}
      <div className="hidden sm:block">
        <ActionBar>
          {onBack && <Button variant="secondary" icon={<ArrowLeft className="w-4 h-4" />} onClick={onBack}>Back</Button>}
          {actions.filter(a => !a.main).map(a => (
            <Button key={a.key} variant={a.variant || 'secondary'} icon={a.icon} onClick={a.onClick}>{a.label}</Button>
          ))}
          {actions.filter(a => a.main).map(a => <Button key={a.key} icon={a.icon} onClick={a.onClick}>{a.label}</Button>)}
        </ActionBar>
      </div>
      <div className="sm:hidden">
        <ActionBar>
          {onBack && <Button variant="secondary" icon={<ArrowLeft className="w-4 h-4" />} onClick={onBack} aria-label="Back" />}
          {actions.length > 1 && (
            <Button variant="secondary" icon={<MoreHorizontal className="w-4 h-4" />} onClick={() => setMoreOpen(true)}>More</Button>
          )}
          {mainAction && <Button className="flex-1" icon={mainAction.icon} onClick={mainAction.onClick}>{mainAction.label}</Button>}
        </ActionBar>
      </div>
      {moreOpen && (
        <Sheet title="Actions" subtitle={`${d.enquiry_no} · ${d.student_name}`} onClose={() => setMoreOpen(false)}>
          <ul className="space-y-2">
            {actions.map(a => (
              <li key={a.key}>
                <button type="button" onClick={() => { setMoreOpen(false); a.onClick(); }}
                  className={`flex w-full min-h-[52px] items-center gap-3 rounded-lg border px-4 text-left text-[15px] font-medium
                    ${a.key === 'cancel' ? 'border-red-200 text-red-700' : 'border-slate-200 text-slate-900'} active:bg-slate-50`}>
                  {a.icon}{a.label}
                </button>
              </li>
            ))}
          </ul>
        </Sheet>
      )}

      {updating && (
        <CallUpdateSheet call={e} today={today} reasons={reasons} callResults={callResults} onClose={() => setUpdating(false)}
          onSaved={row => { setUpdating(false); load(); if (row.status === 'JOINED') setSendingForm(true); }} />
      )}
      {editing && (
        <EditEnquirySheet branchId={branchId} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); load(); }}
          enquiry={{ id: enquiryId, student_name: d.student_name, guardian_name: d.guardian_name, class_name: d.class_name,
            contact: d.contact, student_type: d.student_type, aadhaar_masked: d.aadhaar_masked, printed: !!d.printed_at }} />
      )}
      {cancelling && (
        <CancelEnquirySheet enquiryId={enquiryId} title={`${d.enquiry_no} · ${d.student_name}`} onClose={() => setCancelling(false)}
          onDone={() => { setCancelling(false); load(); }} />
      )}
      {sendingForm && <SendFormSheet enquiryId={enquiryId} studentName={d.student_name} onClose={() => { setSendingForm(false); load(); }} />}
    </div>
  );
};

export default EnquiryHistory;
