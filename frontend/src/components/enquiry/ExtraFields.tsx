import React from 'react';
import { FormConfig, OptionalField } from './enquiryApi';

export type ExtraValues = {
  relation: string; aadhaar: string; dob: string; previous_school: string; heard_from: string; email: string; address: string;
  custom: Record<string, string>;
};
export const EMPTY_EXTRA: ExtraValues = {
  relation: '', aadhaar: '', dob: '', previous_school: '', heard_from: '', email: '', address: '', custom: {},
};

const RELATIONS = [{ id: 'FATHER', label: 'Father' }, { id: 'MOTHER', label: 'Mother' }, { id: 'GUARDIAN', label: 'Guardian' }];
const groupAadhaar = (v: string) => v.replace(/\D/g, '').slice(0, 12).replace(/(\d{4})(?=\d)/g, '$1 ');

/** Body fields sent to the API (the server checks everything again). */
export const extraPayload = (v: ExtraValues) => ({
  relation: v.relation || undefined, aadhaar: v.aadhaar.replace(/\D/g, ''), dob: v.dob || undefined,
  previous_school: v.previous_school.trim() || undefined, heard_from: v.heard_from || undefined,
  email: v.email.trim() || undefined, address: v.address.trim() || undefined, custom: v.custom,
});

/** Quick check before sending, so the parent sees the message next to the field. */
export const checkExtra = (cfg: FormConfig, v: ExtraValues): Record<string, string> => {
  const e: Record<string, string> = {};
  const req = (k: OptionalField) => cfg.fields[k] === 'required';
  if (req('relation') && !v.relation) e.relation = 'Please choose Father, Mother or Guardian.';
  const a = v.aadhaar.replace(/\D/g, '');
  if (cfg.fields.aadhaar !== 'off') {
    if (req('aadhaar') && !a) e.aadhaar = 'Please type the Aadhaar number.';
    else if (a && (a.length !== 12 || /^[01]/.test(a))) e.aadhaar = 'Aadhaar has 12 digits and never starts with 0 or 1.';
  }
  if (req('dob') && !v.dob) e.dob = 'Please choose the date of birth.';
  if (req('previous_school') && !v.previous_school.trim()) e.previous_school = 'Please type the previous school.';
  if (req('heard_from') && !v.heard_from) e.heard_from = 'Please choose one.';
  if (req('address') && !v.address.trim()) e.address = 'Please type the area.';
  if (cfg.fields.email !== 'off' && v.email.trim() && !/^[^@\s]+@[^@\s]+\.[a-z]{2,}$/i.test(v.email.trim())) e.email = 'Please check the email.';
  else if (req('email') && !v.email.trim()) e.email = 'Please type the email.';
  for (const f of cfg.custom_fields) {
    if (f.required && !(v.custom[f.key] || '').trim()) e[f.key] = `Please fill: ${f.label}.`;
  }
  return e;
};

// Defined outside the form so inputs keep focus while typing
const Row: React.FC<{ id: string; label: string; required?: boolean; error?: string; hint?: string; big?: boolean; children: React.ReactNode }> =
  ({ id, label, required, error, hint, big, children }) => (
    <div>
      <label htmlFor={id} className={`block font-medium text-slate-800 mb-1.5 ${big ? 'text-[15px]' : 'text-sm'}`}>
        {label}{required ? <span className="text-red-600"> *</span> : <span className="font-normal text-slate-500"> (optional)</span>}
      </label>
      {children}
      {hint && !error && <p className="mt-1 text-sm text-slate-500">{hint}</p>}
      {error && <p role="alert" className="mt-1 text-sm text-red-600">{error}</p>}
    </div>
  );

/**
 * The school's own optional questions and extra questions (set in Enquiry settings).
 * Used on the parent's QR page and on the reception screen, so both ask the same things.
 */
const ExtraFields: React.FC<{
  cfg: FormConfig;
  value: ExtraValues;
  onChange: (v: ExtraValues) => void;
  errors: Record<string, string>;
  /** "public" = big, friendly inputs for the parent's phone */
  variant?: 'staff' | 'public';
  idPrefix?: string;
}> = ({ cfg, value, onChange, errors, variant = 'staff', idPrefix = 'x' }) => {
  const input = variant === 'public'
    ? 'block w-full rounded-xl border border-slate-300 bg-white px-3.5 py-3 text-base text-slate-900 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-200'
    : 'input';
  const set = (k: keyof ExtraValues, v: string) => onChange({ ...value, [k]: v });
  const setCustom = (k: string, v: string) => onChange({ ...value, custom: { ...value.custom, [k]: v } });
  const on = (k: OptionalField) => cfg.fields[k] && cfg.fields[k] !== 'off';

  const req = (k: OptionalField) => cfg.fields[k] === 'required';
  return (
    <>
      {on('relation') && (
        <div>
          <p className={`font-medium text-slate-800 mb-1.5 ${variant === 'public' ? 'text-[15px]' : 'text-sm'}`}>
            Parent is{req('relation') ? <span className="text-red-600"> *</span> : <span className="font-normal text-slate-500"> (optional)</span>}
          </p>
          <div className="grid grid-cols-3 gap-2" role="radiogroup" aria-label="Parent is">
            {RELATIONS.map(r => (
              <button key={r.id} type="button" role="radio" aria-checked={value.relation === r.id}
                onClick={() => set('relation', value.relation === r.id ? '' : r.id)}
                className={`min-h-[48px] rounded-xl border px-2 text-[15px] font-medium
                  ${value.relation === r.id ? 'border-emerald-500 bg-emerald-50 text-emerald-800 ring-1 ring-inset ring-emerald-500' : 'border-slate-300 bg-white text-slate-700'}`}>
                {r.label}
              </button>
            ))}
          </div>
          {errors.relation && <p role="alert" className="mt-1 text-sm text-red-600">{errors.relation}</p>}
        </div>
      )}
      {on('aadhaar') && (
        <Row big={variant === 'public'} id={`${idPrefix}-aadhaar`} label="Student's Aadhaar number" required={req('aadhaar')} error={errors.aadhaar}
          hint="Kept safe. Only the last 4 digits are shown.">
          <input id={`${idPrefix}-aadhaar`} className={`${input} tracking-wider`} inputMode="numeric" autoComplete="off" maxLength={14}
            value={value.aadhaar} onChange={e => set('aadhaar', groupAadhaar(e.target.value))} placeholder="1234 5678 9012" />
        </Row>
      )}
      {on('dob') && (
        <Row big={variant === 'public'} id={`${idPrefix}-dob`} label="Student's date of birth" required={req('dob')} error={errors.dob}>
          <input id={`${idPrefix}-dob`} type="date" className={input} value={value.dob} onChange={e => set('dob', e.target.value)} />
        </Row>
      )}
      {on('previous_school') && (
        <Row big={variant === 'public'} id={`${idPrefix}-prev`} label="Previous school" required={req('previous_school')} error={errors.previous_school}>
          <input id={`${idPrefix}-prev`} className={input} maxLength={120} value={value.previous_school}
            onChange={e => set('previous_school', e.target.value)} placeholder="Leave empty if first school" />
        </Row>
      )}
      {on('address') && (
        <Row big={variant === 'public'} id={`${idPrefix}-area`} label="Area / locality" required={req('address')} error={errors.address}>
          <input id={`${idPrefix}-area`} className={input} maxLength={150} value={value.address} onChange={e => set('address', e.target.value)} />
        </Row>
      )}
      {on('email') && (
        <Row big={variant === 'public'} id={`${idPrefix}-email`} label="Parent's email" required={req('email')} error={errors.email}>
          <input id={`${idPrefix}-email`} type="email" className={input} maxLength={120} autoComplete="email" value={value.email}
            onChange={e => set('email', e.target.value)} />
        </Row>
      )}
      {on('heard_from') && cfg.heard_from_options.length > 0 && (
        <Row big={variant === 'public'} id={`${idPrefix}-heard`} label="How did you hear about us?" required={req('heard_from')} error={errors.heard_from}>
          <select id={`${idPrefix}-heard`} className={input} value={value.heard_from} onChange={e => set('heard_from', e.target.value)}>
            <option value="">Choose</option>
            {cfg.heard_from_options.map(o => <option key={o} value={o}>{o}</option>)}
          </select>
        </Row>
      )}
      {cfg.custom_fields.map(f => (
        <Row big={variant === 'public'} key={f.key} id={`${idPrefix}-${f.key}`} label={f.label} required={f.required} error={errors[f.key]}>
          {f.type === 'select' ? (
            <select id={`${idPrefix}-${f.key}`} className={input} value={value.custom[f.key] || ''} onChange={e => setCustom(f.key, e.target.value)}>
              <option value="">Choose</option>
              {f.options.map(o => <option key={o} value={o}>{o}</option>)}
            </select>
          ) : (
            <input id={`${idPrefix}-${f.key}`} className={input} maxLength={200}
              type={f.type === 'date' ? 'date' : 'text'} inputMode={f.type === 'number' ? 'decimal' : undefined}
              value={value.custom[f.key] || ''} onChange={e => setCustom(f.key, e.target.value)} />
          )}
        </Row>
      ))}
    </>
  );
};

export default ExtraFields;
