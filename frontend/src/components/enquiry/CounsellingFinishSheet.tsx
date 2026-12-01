import React, { useState } from 'react';
import { ArrowLeft } from 'lucide-react';
import Sheet from '../cash/Sheet';
import { Button, notify } from '../ui';
import { CallSlot, CounsellorMe, SLOT_LABEL, VisitOutcome, VisitRow, addDays, dayName, errorField, errorText, counsellingApi, rupees } from './enquiryApi';

const Chip: React.FC<{ active: boolean; onClick: () => void; children: React.ReactNode }> = ({ active, onClick, children }) => (
  <button type="button" onClick={onClick} aria-pressed={active}
    className={`min-h-[44px] rounded-full border px-4 text-sm font-medium transition-colors
      ${active ? 'border-brand-300 bg-brand-50 text-brand-800 ring-1 ring-inset ring-brand-300' : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'}`}>
    {children}
  </button>
);

const MODES = ['Cash', 'UPI', 'Card', 'Cheque'] as const;
const SLOTS: CallSlot[] = ['MORNING', 'AFTERNOON', 'EVENING'];

/** "How did the counselling go?" Tap the result, fill only what that result needs, Save. */
const CounsellingFinishSheet: React.FC<{
  visit: VisitRow; me: CounsellorMe; onClose: () => void; onSaved: () => void;
}> = ({ visit, me, onClose, onSaved }) => {
  const formAlreadyGiven = !!visit.form_no || visit.enquiry_status === 'FORM_TAKEN';
  const feePaid = visit.fee && visit.fee.status !== 'RETURNED';
  const today = me.today;

  const choices: { id: VisitOutcome; label: string; hint: string; dot: string }[] = [
    ...(formAlreadyGiven ? [{ id: 'FORM_SUBMITTED' as VisitOutcome, label: 'Filled form received', hint: 'Parent brought the form back', dot: 'bg-emerald-600' }] : []),
    { id: 'FORM_FILLED', label: formAlreadyGiven ? 'New form, filled now' : 'Form given, filled now', hint: 'Parent fills the form here', dot: 'bg-emerald-500' },
    { id: 'FORM_TAKEN', label: formAlreadyGiven ? 'Will bring later' : 'Form given, bring later', hint: 'Parent takes the form home', dot: 'bg-emerald-300' },
    { id: 'FOLLOW_UP', label: 'Will think / update later', hint: 'No form yet, we call them', dot: 'bg-brand-500' },
    { id: 'DECLINED', label: 'Not joining', hint: 'Choose the reason', dot: 'bg-red-500' },
  ];

  const [outcome, setOutcome] = useState<VisitOutcome | null>(null);
  const [formNo, setFormNo] = useState(visit.form_no || '');
  const [fee, setFee] = useState(me.settings.application_fee ? String(me.settings.application_fee) : '');
  const [mode, setMode] = useState<(typeof MODES)[number]>('Cash');
  const [ref, setRef] = useState('');
  const [expected, setExpected] = useState(addDays(today, me.settings.form_return_days || 7));
  const [nextDate, setNextDate] = useState(addDays(today, 1));
  const [slot, setSlot] = useState<CallSlot | null>(null);
  const [reason, setReason] = useState('');
  const [note, setNote] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const givesForm = outcome === 'FORM_TAKEN' || outcome === 'FORM_FILLED' || outcome === 'FORM_SUBMITTED';
  const askFee = givesForm && !feePaid && me.settings.application_fee > 0;

  const save = async () => {
    if (!outcome || saving) return;
    if (givesForm && me.settings.form_no_required && !formNo.trim()) { setError('Please type the application form number.'); return; }
    if (askFee && !(Number(fee) > 0)) { setError('Please type the application fee received.'); return; }
    if (askFee && mode !== 'Cash' && !ref.trim()) { setError('Please type the reference number.'); return; }
    if (outcome === 'DECLINED' && !reason) { setError('Please choose the reason.'); return; }
    if (reason === 'Other' && !note.trim()) { setError('Please write the reason.'); return; }
    setSaving(true); setError(null);
    try {
      const res = await counsellingApi.finish(visit.id, {
        outcome, form_no: formNo.trim() || undefined,
        fee_amount: askFee ? fee : undefined, payment_mode: askFee ? mode : undefined, transaction_ref: askFee ? ref.trim() || undefined : undefined,
        expected_date: outcome === 'FORM_TAKEN' ? expected : undefined,
        next_call_date: outcome === 'FOLLOW_UP' ? nextDate : undefined, next_call_slot: outcome === 'FOLLOW_UP' ? slot || undefined : undefined,
        reason: reason || undefined, note: note.trim() || undefined,
      });
      notify.success(res.message);
      onSaved();
    } catch (err) {
      setError(errorText(err));
      if (errorField(err) === 'form_no') setFormNo(f => f);
    } finally { setSaving(false); }
  };

  const chosen = choices.find(c => c.id === outcome);
  return (
    <Sheet title={chosen ? chosen.label : 'How did it go?'}
      subtitle={`${visit.student_name} · Class ${visit.class_name} · ${visit.guardian_name}`}
      onClose={onClose}
      footer={outcome ? (
        <>
          <Button variant="secondary" icon={<ArrowLeft className="w-4 h-4" />} onClick={() => setOutcome(null)} disabled={saving}>Change</Button>
          <Button loading={saving} onClick={save}>Save</Button>
        </>
      ) : undefined}>
      {!outcome ? (
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {choices.map(c => (
            <button key={c.id} type="button" onClick={() => { setOutcome(c.id); setError(null); setReason(''); }}
              className="flex min-h-[56px] items-start gap-2.5 rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-left hover:border-brand-300 active:bg-slate-50">
              <span className={`mt-1.5 h-2.5 w-2.5 flex-shrink-0 rounded-full ${c.dot}`} aria-hidden="true" />
              <span><span className="block text-sm font-semibold text-slate-900">{c.label}</span>
                <span className="block text-xs text-slate-500">{c.hint}</span></span>
            </button>
          ))}
        </div>
      ) : (
        <div className="space-y-4">
          {givesForm && (
            <section>
              <label htmlFor="fin-form" className="mb-1.5 block text-sm font-medium text-slate-800">
                Application form number {me.settings.form_no_required ? <span className="text-red-600">*</span> : <span className="font-normal text-slate-500">(optional)</span>}
              </label>
              <input id="fin-form" className="input" maxLength={30} value={formNo} onChange={e => setFormNo(e.target.value)}
                placeholder="Printed on the form" readOnly={outcome === 'FORM_SUBMITTED' && !!visit.form_no} />
            </section>
          )}
          {askFee && (
            <section className="rounded-lg border border-slate-200 p-3 space-y-3">
              <p className="text-sm font-medium text-slate-800">Application fee received <span className="text-red-600">*</span></p>
              <input className="input" inputMode="decimal" value={fee} onChange={e => setFee(e.target.value.replace(/[^\d.]/g, ''))} aria-label="Fee amount" />
              <div className="flex flex-wrap gap-2">{MODES.map(m => <Chip key={m} active={mode === m} onClick={() => setMode(m)}>{m}</Chip>)}</div>
              {mode !== 'Cash' && (
                <input className="input" maxLength={100} value={ref} onChange={e => setRef(e.target.value)}
                  placeholder={mode === 'Cheque' ? 'Cheque number' : 'Transaction / reference number'} aria-label="Reference number" />
              )}
              <p className="text-xs text-slate-500">The money stays with you. The receipt is made when the student is admitted.</p>
            </section>
          )}
          {givesForm && feePaid && (
            <p className="rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-800">
              Application fee {rupees(visit.fee!.amount)} already collected{visit.fee!.collected_by ? ` by ${visit.fee!.collected_by}` : ''}.
            </p>
          )}
          {outcome === 'FORM_TAKEN' && (
            <section>
              <label htmlFor="fin-exp" className="mb-1.5 block text-sm font-medium text-slate-800">Will bring the form back by</label>
              <input id="fin-exp" type="date" className="input" min={today} value={expected} onChange={e => setExpected(e.target.value)} />
              <p className="mt-1 text-xs text-slate-500">If it has not come back by then, it shows in Calls the next day.</p>
            </section>
          )}
          {(outcome === 'FORM_FILLED' || outcome === 'FORM_SUBMITTED') && (
            <p className="rounded-lg bg-slate-50 px-3 py-2 text-sm text-slate-700">
              The form goes to <b>Admission forms</b>. The office enters it as a new student; then the fee receipt is made.
            </p>
          )}
          {outcome === 'FOLLOW_UP' && (
            <section>
              <p className="mb-2 text-sm font-medium text-slate-800">What did the parent say? <span className="font-normal text-slate-500">(optional)</span></p>
              <div className="flex flex-wrap gap-2">
                {me.call_results.map(r => <Chip key={r} active={reason === r} onClick={() => setReason(reason === r ? '' : r)}>{r}</Chip>)}
              </div>
              <p className="mt-3 mb-2 text-sm font-medium text-slate-800">First follow-up call</p>
              <div className="flex flex-wrap gap-2">
                {[1, 2, 7].map(n => <Chip key={n} active={nextDate === addDays(today, n)} onClick={() => setNextDate(addDays(today, n))}>{n === 1 ? 'Tomorrow' : n === 2 ? 'In 2 days' : 'In 1 week'}</Chip>)}
                <input type="date" min={today} value={nextDate} onChange={e => setNextDate(e.target.value)} className="input w-auto" aria-label="Pick a date" />
              </div>
              <div className="mt-2 flex flex-wrap gap-2">
                {SLOTS.map(s => <Chip key={s} active={slot === s} onClick={() => setSlot(slot === s ? null : s)}>{SLOT_LABEL[s]}</Chip>)}
              </div>
              <p className="mt-2 text-sm text-slate-600">Call: <b>{dayName(nextDate, today)}</b>{slot ? `, ${SLOT_LABEL[slot].toLowerCase()}` : ''}</p>
            </section>
          )}
          {outcome === 'DECLINED' && (
            <section>
              <p className="mb-2 text-sm font-medium text-slate-800">Why? <span className="text-red-600">*</span></p>
              <div className="flex flex-wrap gap-2">
                {me.reject_reasons.map(r => <Chip key={r} active={reason === r} onClick={() => setReason(r)}>{r}</Chip>)}
              </div>
              <p className="mt-2 text-xs text-slate-500">If they come back for a form, the same enquiry is used again.</p>
            </section>
          )}
          <section>
            <label htmlFor="fin-note" className="mb-1.5 block text-sm font-medium text-slate-800">
              Note {reason === 'Other' ? <span className="text-red-600">*</span> : <span className="font-normal text-slate-500">(optional)</span>}
            </label>
            <textarea id="fin-note" className="input min-h-[64px]" maxLength={500} value={note} onChange={e => setNote(e.target.value)} />
          </section>
          {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
        </div>
      )}
    </Sheet>
  );
};

export default CounsellingFinishSheet;
