import React, { useEffect, useState } from 'react';
import { ArrowLeft } from 'lucide-react';
import Sheet from '../cash/Sheet';
import { Button, notify } from '../ui';
import api from '../../api';
import { CallRow, CallSlot, Outcome, SLOT_LABEL, addDays, dayName, errorText, followupApi, rupees } from './enquiryApi';

// Built-in results. The admin can add more "call again" results in Settings (they work like "Call me later").
const OUTCOMES: { id: Outcome; label: string; dot: string }[] = [
  { id: 'CALL_LATER', label: 'Call me later', dot: 'bg-brand-500' },
  { id: 'NO_ANSWER', label: 'Not answered', dot: 'bg-slate-400' },
  { id: 'WILL_VISIT', label: 'Will visit school', dot: 'bg-amber-500' },
  { id: 'FORM_TAKEN', label: 'Application form taken', dot: 'bg-emerald-400' },
  { id: 'FORM_SUBMITTED', label: 'Application form submitted', dot: 'bg-emerald-600' },
  { id: 'NOT_INTERESTED', label: 'Not interested', dot: 'bg-red-500' },
  { id: 'WRONG_NUMBER', label: 'Wrong number', dot: 'bg-slate-400' },
];
const SLOTS: CallSlot[] = ['MORNING', 'AFTERNOON', 'EVENING'];

const Chip: React.FC<{ active: boolean; onClick: () => void; children: React.ReactNode }> = ({ active, onClick, children }) => (
  <button type="button" onClick={onClick} aria-pressed={active}
    className={`min-h-[44px] rounded-full border px-4 text-sm font-medium transition-colors
      ${active ? 'border-brand-300 bg-brand-50 text-brand-800 ring-1 ring-inset ring-brand-300' : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'}`}>
    {children}
  </button>
);

/** "How did the call go?": tap the result, tap when / why, Save. No typing needed. */
const CallUpdateSheet: React.FC<{
  call: Pick<CallRow, 'id' | 'student_name' | 'guardian_name' | 'class_name' | 'contact'>;
  today: string;
  reasons: string[];
  /** Admin's extra "call again" results from Settings */
  callResults?: string[];
  onClose: () => void;
  onSaved: (row: CallRow) => void;
}> = ({ call, today, reasons, callResults = [], onClose, onSaved }) => {
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [custom, setCustom] = useState<string | null>(null);
  const [date, setDate] = useState<string>('');
  const [slot, setSlot] = useState<CallSlot | null>(null);
  const [reason, setReason] = useState('');
  const [note, setNote] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Form taken / submitted: the fee (if still due) and the form number come from the server
  const [form, setForm] = useState<{ form_no: string | null; fee_due: boolean; application_fee: number; form_return_days: number;
    fee: { amount: number; collected_by: string | null } | null } | null>(null);
  const [fee, setFee] = useState('');
  const [mode, setMode] = useState<'Cash' | 'UPI' | 'Card' | 'Cheque'>('Cash');
  const [ref, setRef] = useState('');
  const isForm = outcome === 'FORM_TAKEN' || outcome === 'FORM_SUBMITTED';
  useEffect(() => {
    if (!isForm || form) return;
    api.get(`/enquiry/${call.id}/form-status`).then(r => {
      setForm(r.data);
      setFee(r.data.application_fee ? String(r.data.application_fee) : '');
    }).catch(err => setError(errorText(err)));
  }, [isForm, form, call.id]);

  const choose = (o: Outcome, customLabel: string | null = null) => {
    setOutcome(o); setCustom(customLabel); setError(null); setReason('');
    setDate(o === 'NO_ANSWER' ? addDays(today, 1) : o === 'FORM_TAKEN' ? addDays(today, form?.form_return_days || 7) : '');
    setSlot(null);
  };

  const needsDate = outcome === 'CALL_LATER' || outcome === 'WILL_VISIT';
  const dateChoices = outcome === 'NO_ANSWER'
    ? [{ label: 'Later today', d: today }, { label: 'Tomorrow', d: addDays(today, 1) }, { label: 'In 2 days', d: addDays(today, 2) }]
    : [{ label: 'Today', d: today }, { label: 'Tomorrow', d: addDays(today, 1) }, { label: 'In 2 days', d: addDays(today, 2) },
       { label: 'In 1 week', d: addDays(today, 7) }];
  const pickedOther = !!date && !dateChoices.some(c => c.d === date);

  const save = async () => {
    if (!outcome || saving) return;
    if (needsDate && !date) { setError(outcome === 'WILL_VISIT' ? 'Please choose the visit day.' : 'Please choose when to call again.'); return; }
    if (outcome === 'NOT_INTERESTED' && !reason) { setError('Please choose the reason.'); return; }
    if (reason === 'Other' && !note.trim()) { setError('Please write the reason in the note.'); return; }
    if (isForm && form?.fee_due && !(Number(fee) > 0)) { setError('Please type the application fee received.'); return; }
    if (isForm && form?.fee_due && mode !== 'Cash' && !ref.trim()) { setError('Please type the reference number.'); return; }
    setSaving(true); setError(null);
    try {
      const res = await followupApi.record(call.id, {
        outcome, next_call_date: date || undefined, next_call_slot: slot || undefined,
        reason: (custom || reason) || undefined, note: note.trim() || undefined,
        ...(isForm ? { expected_date: outcome === 'FORM_TAKEN' ? date || undefined : undefined,
          fee_amount: form?.fee_due ? fee : undefined, payment_mode: form?.fee_due ? mode : undefined,
          transaction_ref: form?.fee_due ? ref.trim() || undefined : undefined } : {}),
      });
      notify.success(res.message);
      onSaved(res.call);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSaving(false);
    }
  };

  const chosen = OUTCOMES.find(o => o.id === outcome);

  return (
    <Sheet
      title={outcome ? (custom || chosen?.label) : 'How did the call go?'}
      subtitle={`${call.student_name} · Class ${call.class_name} · ${call.guardian_name}`}
      onClose={onClose}
      footer={outcome ? (
        <>
          <Button variant="secondary" icon={<ArrowLeft className="w-4 h-4" />} onClick={() => setOutcome(null)} disabled={saving}>Change</Button>
          <Button loading={saving} onClick={save}>Save</Button>
        </>
      ) : undefined}
    >
      {!outcome ? (
        <div className="grid grid-cols-2 gap-2">
          {[
            ...OUTCOMES.map(o => ({ key: o.id, label: o.label, dot: o.dot, pick: () => choose(o.id) })),
            ...callResults.map(label => ({ key: `c-${label}`, label, dot: 'bg-brand-300', pick: () => choose('CALL_LATER', label) })),
          ].map(b => (
            <button key={b.key} type="button" onClick={b.pick}
              className="flex min-h-[48px] items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 text-left text-sm font-semibold text-slate-900 hover:border-brand-300 active:bg-slate-50">
              <span className={`h-2.5 w-2.5 flex-shrink-0 rounded-full ${b.dot}`} aria-hidden="true" />
              <span className="leading-tight">{b.label}</span>
            </button>
          ))}
        </div>
      ) : (
        <div className="space-y-4">
          {(needsDate || outcome === 'NO_ANSWER') && (
            <section>
              <p className="mb-2 text-sm font-medium text-slate-800">
                {outcome === 'WILL_VISIT' ? 'Which day will they visit?' : outcome === 'NO_ANSWER' ? 'Try again' : 'When should we call?'}
              </p>
              <div className="flex flex-wrap gap-2">
                {dateChoices.map(c => <Chip key={c.label} active={date === c.d} onClick={() => setDate(c.d)}>{c.label}</Chip>)}
                <label className={`inline-flex min-h-[44px] items-center gap-2 rounded-full border px-3 text-sm font-medium
                  ${pickedOther ? 'border-brand-300 bg-brand-50 text-brand-800' : 'border-slate-200 bg-white text-slate-700'}`}>
                  Pick date
                  <input type="date" min={today} value={pickedOther ? date : ''} onChange={e => setDate(e.target.value)}
                    className="bg-transparent text-sm outline-none" aria-label="Pick a date" />
                </label>
              </div>
              <p className="mt-3 mb-2 text-sm font-medium text-slate-800">Time of day <span className="font-normal text-slate-500">(optional)</span></p>
              <div className="flex flex-wrap gap-2">
                {SLOTS.map(s => <Chip key={s} active={slot === s} onClick={() => setSlot(slot === s ? null : s)}>{SLOT_LABEL[s]}</Chip>)}
              </div>
              {date && (
                <p className="mt-3 text-sm text-slate-600">
                  {outcome === 'WILL_VISIT' ? 'Visit' : 'Next call'}: <b>{dayName(date, today)}</b>{slot ? `, ${SLOT_LABEL[slot].toLowerCase()}` : ''}
                </p>
              )}
            </section>
          )}

          {outcome === 'NOT_INTERESTED' && (
            <section>
              <p className="mb-2 text-sm font-medium text-slate-800">Why? <span className="text-red-600">*</span></p>
              <div className="flex flex-wrap gap-2">
                {[...reasons, 'Other'].map(r => <Chip key={r} active={reason === r} onClick={() => setReason(r)}>{r}</Chip>)}
              </div>
            </section>
          )}

          {isForm && (
            <section className="space-y-3">
              <p className="rounded-lg bg-slate-50 px-3 py-2 text-sm text-slate-700">
                Application form number: <b>{form?.form_no || 'given automatically when you save'}</b>
              </p>
              {outcome === 'FORM_TAKEN' && (
                <div>
                  <label htmlFor="call-exp" className="mb-1.5 block text-sm font-medium text-slate-800">Will bring the form back by</label>
                  <input id="call-exp" type="date" className="input" min={today} value={date} onChange={e => setDate(e.target.value)} />
                  <p className="mt-1 text-xs text-slate-500">If it has not come back by then, it shows in Calls the next day.</p>
                </div>
              )}
              {outcome === 'FORM_SUBMITTED' && (
                <p className="rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-800">
                  The filled form goes to <b>Admission forms</b>, to be added as a new student.
                </p>
              )}
              {form?.fee_due && (
                <div className="rounded-lg border border-slate-200 p-3 space-y-2">
                  <p className="text-sm font-medium text-slate-800">Application fee received <span className="text-red-600">*</span></p>
                  <input className="input" inputMode="decimal" value={fee} onChange={e => setFee(e.target.value.replace(/[^\d.]/g, ''))} aria-label="Fee amount" />
                  <div className="flex flex-wrap gap-2">
                    {(['Cash', 'UPI', 'Card', 'Cheque'] as const).map(m => <Chip key={m} active={mode === m} onClick={() => setMode(m)}>{m}</Chip>)}
                  </div>
                  {mode !== 'Cash' && <input className="input" maxLength={100} value={ref} onChange={e => setRef(e.target.value)} placeholder="Reference number" aria-label="Reference number" />}
                </div>
              )}
              {form && !form.fee_due && form.fee && (
                <p className="text-sm text-slate-600">Application fee {rupees(form.fee.amount)} already collected{form.fee.collected_by ? ` by ${form.fee.collected_by}` : ''}.</p>
              )}
            </section>
          )}
          {outcome === 'WRONG_NUMBER' && (
            <p className="rounded-lg bg-slate-50 px-3 py-2.5 text-sm text-slate-700">This enquiry will be closed. If you have the right number, add a new enquiry.</p>
          )}

          <section>
            <label htmlFor="call-note" className="mb-1.5 block text-sm font-medium text-slate-800">
              Note {reason === 'Other' ? <span className="text-red-600">*</span> : <span className="font-normal text-slate-500">(optional)</span>}
            </label>
            <textarea id="call-note" className="input min-h-[72px]" maxLength={1000} value={note} onChange={e => setNote(e.target.value)}
              placeholder={reason === 'Other' ? 'Write the reason' : 'Anything to remember for next time'} />
          </section>

          {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
        </div>
      )}
    </Sheet>
  );
};

export default CallUpdateSheet;
