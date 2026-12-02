import React, { useEffect, useState } from 'react';
import QRCode from 'qrcode';
import { Plus, Printer, QrCode, RefreshCw, Save, Trash2 } from 'lucide-react';
import { Button, ErrorState, Field, LoadingState, confirmDialog, notify } from '../ui';
import { useAuth } from '../../contexts/AuthContext';
import {
  CustomField, EnquiryOptions, EnquirySettingsData, FieldState, OptionalField, StudentFieldGroup, counsellingApi, enquiryApi,
  enquiryQrLink, errorText,
} from './enquiryApi';

const STATE_LABEL: Record<FieldState, string> = { off: 'Do not ask', optional: 'Optional', required: 'Must fill' };
const esc = (s: string) => s.replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c] as string));

/** The reception QR: shown here, printed as a big poster for the reception desk. */
const ReceptionQr: React.FC<{ branchId: number; canEdit: boolean }> = ({ branchId, canEdit }) => {
  const [link, setLink] = useState<string | null>(null);
  const [img, setImg] = useState<string | null>(null);
  const [branchName, setBranchName] = useState('');
  // The school shown at the top of the app: used when the server does not send the school's details
  const { user } = useAuth();
  const [school, setSchool] = useState<{ name: string | null; logo: string | null; address: string | null; phone: string | null }>(
    { name: null, logo: null, address: null, phone: null });
  const [error, setError] = useState<string | null>(null);
  const show = (formPath: string) => {
    const l = enquiryQrLink(formPath);
    setLink(l);
    QRCode.toDataURL(l, { width: 640, margin: 2, errorCorrectionLevel: 'M' }).then(setImg).catch(() => setImg(null));
  };
  useEffect(() => {
    counsellingApi.qr(branchId).then(r => {
      setBranchName(r.branch_name);
      let current: string | null = null;
      try { current = localStorage.getItem('currentSchool'); } catch { /* ignore */ }
      setSchool({
        name: r.school_name || user?.school_name || current || null,
        logo: r.logo_url || user?.school_logo || null,
        address: r.address || null, phone: r.phone || null,
      });
      show(r.form_path);
    }).catch(err => setError(errorText(err)));
  }, [branchId]);

  // A4 poster for the reception: school logo + name on top, the QR, then what to do
  const printPoster = () => {
    if (!img) return;
    const w = window.open('', '_blank', 'width=820,height=1100');
    if (!w) { notify.error('Allow pop-ups for this site to print the QR.'); return; }
    const logo = school.logo
      ? (/^(https?:|data:)/.test(school.logo) ? school.logo
        : new URL(school.logo.startsWith('/') && !school.logo.startsWith('/static') ? `${import.meta.env.VITE_API_URL || ''}${school.logo}` : school.logo,
          window.location.origin).href)
      : null;
    const contact = [school.address, school.phone ? `Phone: ${school.phone}` : ''].filter(Boolean).join(' · ');
    w.document.write(`<!doctype html><html><head><meta charset="utf-8"><title>Admission enquiry QR</title>
      <style>
        @page { size: A4 portrait; margin: 0 }
        * { box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact }
        html, body { margin: 0; padding: 0 }
        body { font-family: Arial, Helvetica, sans-serif; color: #0f172a }
        .page { width: 210mm; height: 297mm; margin: 0 auto; padding: 16mm 16mm 12mm; display: flex; flex-direction: column; align-items: center; text-align: center }
        .top { display: flex; flex-direction: column; align-items: center; gap: 4mm }
        .top img { height: 30mm; max-width: 60mm; object-fit: contain }
        .school { font-size: 30pt; font-weight: 700; line-height: 1.15; margin: 0 }
        .branch { font-size: 15pt; color: #475569; margin: 0 }
        .band { margin: 9mm 0 7mm; padding: 4mm 12mm; border-radius: 4mm; background: #1d4ed8; color: #fff; font-size: 26pt; font-weight: 700; letter-spacing: .02em }
        .qr { width: 105mm; height: 105mm; padding: 4mm; border: 1mm solid #0f172a; border-radius: 4mm }
        .lead { font-size: 19pt; font-weight: 700; margin: 8mm 0 4mm; max-width: 165mm; line-height: 1.3 }
        ol { text-align: left; font-size: 15pt; line-height: 1.55; margin: 0; padding-left: 9mm; max-width: 155mm }
        .foot { margin-top: auto; padding-top: 5mm; border-top: .4mm solid #cbd5e1; width: 100%; font-size: 12pt; color: #334155 }
        @media screen { body { background: #e5e7eb; padding: 6mm 0 } .page { background: #fff; box-shadow: 0 2px 10px rgba(0,0,0,.2) } }
      </style></head><body><div class="page">
      <div class="top">
        ${logo ? `<img src="${esc(logo)}" alt="">` : ''}
        <p class="school">${esc(school.name || 'Our School')}</p>
        ${branchName ? `<p class="branch">${esc(branchName)}</p>` : ''}
      </div>
      <div class="band">Admission Enquiry</div>
      <img class="qr" src="${img}" alt="QR code">
      <p class="lead">For admission enquiries, please scan this QR code and fill the form</p>
      <ol>
        <li>Open your phone camera and point it at the QR code.</li>
        <li>Fill your child's details. It takes less than a minute.</li>
        <li>You get an enquiry number. Please meet our counsellor.</li>
      </ol>
      ${contact ? `<div class="foot">${esc(contact)}</div>` : ''}
      </div><script>window.onload=function(){setTimeout(function(){window.print()},300)}</script></body></html>`);
    w.document.close();
  };
  const renew = async () => {
    if (!(await confirmDialog('Make a new QR code? The QR printed now will stop working.', { confirmText: 'Make new QR', tone: 'danger' }))) return;
    try { const r = await counsellingApi.newQr(branchId); notify.success(r.message); show(r.form_path); } catch (err) { notify.error(errorText(err)); }
  };

  return (
    <section className="card p-4 sm:p-5" aria-label="Reception QR">
      <h2 className="flex items-center gap-2 font-semibold text-slate-900"><QrCode className="w-5 h-5 text-brand-600" /> Reception QR code{branchName ? ` · ${branchName}` : ''}</h2>
      <p className="mt-1 text-sm text-slate-600">Print it and keep it at the reception. Parents scan it, fill their details, and are sent to a free counsellor.</p>
      {error ? <ErrorState message={error} /> : !img ? <LoadingState className="py-6" /> : (
        <div className="mt-3 flex flex-wrap items-center gap-4">
          <img src={img} alt="Reception QR code" className="h-44 w-44 rounded-lg border border-slate-200" />
          <div className="min-w-0 space-y-2">
            <p className="break-all text-xs text-slate-500">{link}</p>
            <div className="flex flex-wrap gap-2">
              <Button icon={<Printer className="w-4 h-4" />} onClick={printPoster}>Print QR poster</Button>
              {canEdit && <Button variant="secondary" icon={<RefreshCw className="w-4 h-4" />} onClick={renew}>Make new QR</Button>}
            </div>
          </div>
        </div>
      )}
    </section>
  );
};

// Defined outside the settings screen so inputs keep focus while typing
const Group: React.FC<{ title: string; children: React.ReactNode }> = ({ title, children }) => (
  <div className="space-y-3">
    <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">{title}</h3>
    {children}
  </div>
);

/** Each school's own enquiry set-up (one part at a time: QR, fees & counselling, form questions). */
export type SettingsPart = 'qr' | 'fees' | 'questions';

const EnquirySettings: React.FC<{ options: EnquiryOptions; branchId: number; part: SettingsPart }> = ({ options, branchId, part }) => {
  const [s, setS] = useState<EnquirySettingsData | null>(null);
  const [labels, setLabels] = useState<Record<OptionalField, string> | null>(null);
  const [canEdit, setCanEdit] = useState(false);
  const [recordFields, setRecordFields] = useState<StudentFieldGroup[]>([]);
  const [feeTypes, setFeeTypes] = useState<string[]>([]);
  const [heardText, setHeardText] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    counsellingApi.settings(branchId).then(r => {
      setS(r.settings); setLabels(r.labels); setCanEdit(r.can_edit); setHeardText(r.settings.heard_from_options.join('\n'));
      setRecordFields(r.student_fields || []);
    }).catch(err => setError(errorText(err)));
    if (options.default_year) enquiryApi.feeTypes(branchId, options.default_year).then(setFeeTypes).catch(() => setFeeTypes([]));
  }, [branchId, options.default_year]);

  if (error) return <ErrorState message={error} />;
  if (!s || !labels) return <LoadingState />;
  const set = <K extends keyof EnquirySettingsData>(k: K, v: EnquirySettingsData[K]) => setS({ ...s, [k]: v });
  const setCustom = (i: number, patch: Partial<CustomField>) =>
    set('custom_fields', s.custom_fields.map((f, n) => (n === i ? { ...f, ...patch } : f)));

  const save = async () => {
    setSaving(true);
    try {
      const r = await counsellingApi.saveSettings(branchId, {
        ...s, heard_from_options: heardText.split('\n').map(x => x.trim()).filter(Boolean),
      });
      setS(r.settings); notify.success(r.message);
    } catch (err) { notify.error(errorText(err)); } finally { setSaving(false); }
  };
  const ro = !canEdit;

  const saveBar = canEdit && (
    // Phones: a full-width bar above the bottom menu (does not cover the fields); computers: right-aligned
    <div className="sticky bottom-16 md:bottom-4 z-10 -mx-4 border-t border-slate-200 bg-white/95 px-4 py-2 backdrop-blur
                    sm:mx-0 sm:flex sm:justify-end sm:border-0 sm:bg-transparent sm:p-0 sm:backdrop-blur-none">
      <Button size="lg" className="w-full sm:w-auto" icon={<Save className="w-5 h-5" />} loading={saving} onClick={save}>Save</Button>
    </div>
  );

  if (part === 'qr') return <ReceptionQr branchId={branchId} canEdit={canEdit} />;

  if (part === 'fees') return (
    <div className="space-y-4">
      <section className="card divide-y divide-slate-100" aria-label="Fees and counselling">
        <div className="p-4 sm:p-5">
          <Group title="Application fee">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Field label="Fee for the application form (₹)" htmlFor="set-fee" hint="0 = no fee">
                <input id="set-fee" className="input" inputMode="decimal" disabled={ro} value={String(s.application_fee)}
                  onChange={e => set('application_fee', Number(e.target.value.replace(/[^\d.]/g, '')) || 0)} />
              </Field>
              <Field label="Receipt under fee type" htmlFor="set-feetype" hint="From Finance › Fee Masters">
                <select id="set-feetype" className="input" disabled={ro} value={s.application_fee_type} onChange={e => set('application_fee_type', e.target.value)}>
                  <option value="">Choose fee type</option>
                  {[...new Set([s.application_fee_type, ...feeTypes].filter(Boolean))].map(f => <option key={f} value={f}>{f}</option>)}
                </select>
              </Field>
            </div>
            <p className="text-sm text-slate-500">The counsellor collects it; the receipt is made when the student is admitted.</p>
          </Group>
        </div>
        <div className="p-4 sm:p-5">
          <Group title="Counsellors">
            <label className="flex items-center gap-3">
              <input type="checkbox" className="h-5 w-5" disabled={ro} checked={s.counselling_on} onChange={e => set('counselling_on', e.target.checked)} />
              <span className="text-sm text-slate-800">Send reception enquiries to a free counsellor <span className="text-slate-500">(QR enquiries always go)</span></span>
            </label>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Field label="Parents per counsellor at a time" htmlFor="set-max">
                <select id="set-max" className="input" disabled={ro} value={s.max_parents_per_counsellor}
                  onChange={e => set('max_parents_per_counsellor', Number(e.target.value))}>
                  {[1, 2, 3, 4, 5].map(n => <option key={n} value={n}>{n}</option>)}
                </select>
              </Field>
              <Field label="Alert if a parent waits more than" htmlFor="set-wait" hint="minutes · shown on the dashboard">
                <input id="set-wait" className="input" inputMode="numeric" disabled={ro} value={String(s.wait_alert_minutes)}
                  onChange={e => set('wait_alert_minutes', Number(e.target.value.replace(/\D/g, '')) || 0)} />
              </Field>
            </div>
          </Group>
        </div>
        <div className="p-4 sm:p-5">
          <Group title="Application form">
            <Field label="Days to bring the form back" htmlFor="set-days" hint="A reminder call comes after this" className="sm:w-1/2">
              <input id="set-days" className="input" inputMode="numeric" disabled={ro} value={String(s.form_return_days)}
                onChange={e => set('form_return_days', Number(e.target.value.replace(/\D/g, '')) || 0)} />
            </Field>
            <label className="flex items-center gap-3">
              <input type="checkbox" className="h-5 w-5" disabled={ro} checked={s.print_slip_at_enquiry} onChange={e => set('print_slip_at_enquiry', e.target.checked)} />
              <span className="text-sm text-slate-800">Print the fee slip when the enquiry is saved <span className="text-slate-500">(off = after joining)</span></span>
            </label>
            <p className="text-sm text-slate-500">Form numbers (AF-2026-0001…) are given by the ERP.</p>
          </Group>
        </div>
      </section>
      {saveBar}
    </div>
  );

  // part === 'questions'
  return (
    <div className="space-y-4">
      <section className="card p-4 sm:p-5 space-y-4" aria-label="Enquiry form questions">
        <p className="text-sm text-slate-600">Always asked: child's name, class, parent's name, mobile. Choose the rest (QR page and reception).</p>
        <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200">
          {(Object.keys(labels) as OptionalField[]).map(k => (
            <li key={k} className="flex items-center justify-between gap-3 px-3 py-2">
              <label htmlFor={`q-${k}`} className="text-sm text-slate-800">{labels[k]}</label>
              <select id={`q-${k}`} className={`input w-36 shrink-0 ${s.fields[k] === 'off' ? 'text-slate-500' : 'font-medium'}`} disabled={ro}
                value={s.fields[k]} onChange={e => set('fields', { ...s.fields, [k]: e.target.value as FieldState })}>
                {(['off', 'optional', 'required'] as FieldState[]).map(st => <option key={st} value={st}>{STATE_LABEL[st]}</option>)}
              </select>
            </li>
          ))}
        </ul>
        {s.fields.heard_from !== 'off' && (
          <Field label='Choices for "How did you hear about us"' htmlFor="set-heard" hint="One per line">
            <textarea id="set-heard" className="input min-h-[88px]" disabled={ro} value={heardText} onChange={e => setHeardText(e.target.value)} />
          </Field>
        )}
      </section>

      <section className="card p-4 sm:p-5 space-y-3" aria-label="Your own questions">
        <div className="flex items-center justify-between gap-2">
          <div>
            <h3 className="font-semibold text-slate-900">Your own questions</h3>
            <p className="text-sm text-slate-500">Asked on the enquiry (QR page and reception) and printed on the application form.</p>
          </div>
          {canEdit && s.custom_fields.length < 10 && (
            <Button size="sm" variant="secondary" icon={<Plus className="w-4 h-4" />}
              onClick={() => set('custom_fields', [...s.custom_fields, { key: '', label: '', type: 'text', options: [], required: false }])}>
              Add
            </Button>
          )}
        </div>
        {!s.custom_fields.some(f => !f.student_field) && <p className="text-sm text-slate-500">None yet. Example: "Board wanted" with choices CBSE, State.</p>}
        <ul className="space-y-2">
          {s.custom_fields.map((f, i) => f.student_field ? null : (
            <li key={f.key || i} className="rounded-lg border border-slate-200 p-3 space-y-2">
              <div className="flex gap-2">
                <input className="input flex-1" maxLength={80} disabled={ro} value={f.label} onChange={e => setCustom(i, { label: e.target.value })} placeholder="Question" aria-label="Question" />
                {canEdit && (
                  <button type="button" className="btn-icon shrink-0" aria-label="Remove question"
                    onClick={() => set('custom_fields', s.custom_fields.filter((_, n) => n !== i))}><Trash2 className="w-4 h-4" /></button>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <select className="input w-auto" disabled={ro} value={f.type} onChange={e => setCustom(i, { type: e.target.value as CustomField['type'] })} aria-label="Answer type">
                  <option value="text">Text</option><option value="number">Number</option><option value="date">Date</option><option value="select">Choose from list</option>
                </select>
                <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="h-4 w-4" disabled={ro} checked={f.required} onChange={e => setCustom(i, { required: e.target.checked })} /> Must fill</label>
              </div>
              {f.type === 'select' && (
                <input className="input" disabled={ro} value={f.options.join(', ')} placeholder="Choices, separated by commas"
                  onChange={e => setCustom(i, { options: e.target.value.split(',').map(x => x.trim()) })} aria-label="Choices" />
              )}
            </li>
          ))}
        </ul>
      </section>

      <RecordFields groups={recordFields} fields={s.custom_fields} ro={ro} canAdd={canEdit && s.custom_fields.length < 10}
        onChange={v => set('custom_fields', v)} />
      {saveBar}
    </div>
  );
};

/** Fields of the student record (Add Student) printed on the paper application form. Parents fill them on the
 *  paper; when the photo of the form is read, the answers go straight into Add Student. Not asked on the enquiry. */
const RecordFields: React.FC<{
  groups: StudentFieldGroup[]; fields: CustomField[]; ro: boolean; canAdd: boolean; onChange: (v: CustomField[]) => void;
}> = ({ groups, fields, ro, canAdd, onChange }) => {
  const chosen = new Set(fields.map(f => f.student_field).filter(Boolean));
  const meta = new Map(groups.flatMap(g => g.fields.map(f => [f.key, { ...f, group: g.group }] as const)));
  const patch = (i: number, p: Partial<CustomField>) => onChange(fields.map((f, n) => (n === i ? { ...f, ...p } : f)));
  const add = (key: string) => {
    const m = meta.get(key);
    if (!m) return;
    onChange([...fields, { key, student_field: key, label: m.label, type: m.kind === 'text' ? 'text' : m.kind, options: [], required: false }]);
  };
  return (
    <section className="card p-4 sm:p-5 space-y-3" aria-label="Student details on the application form">
      <div>
        <h3 className="font-semibold text-slate-900">Student details on the application form</h3>
        <p className="text-sm text-slate-500">
          Pick fields of the student record. They are printed on the application form (not asked on the enquiry).
          When the filled form is read, the answers go straight into Add Student.
        </p>
      </div>
      {canAdd && !ro && (
        <select className="input" value="" onChange={e => { add(e.target.value); e.target.value = ''; }} aria-label="Add a field of the student record">
          <option value="">+ Add a field…</option>
          {groups.map(g => {
            const free = g.fields.filter(f => !chosen.has(f.key));
            return free.length ? (
              <optgroup key={g.group} label={g.group}>
                {free.map(f => <option key={f.key} value={f.key}>{f.label}</option>)}
              </optgroup>
            ) : null;
          })}
        </select>
      )}
      {!fields.some(f => f.student_field) && <p className="text-sm text-slate-500">None yet. Example: Religion with choices Hindu, Muslim, Christian, Other.</p>}
      <ul className="space-y-2">
        {fields.map((f, i) => {
          if (!f.student_field) return null;
          const m = meta.get(f.student_field);
          const canChoose = !m || m.kind === 'text';
          return (
            <li key={f.key} className="rounded-lg border border-slate-200 p-3 space-y-2">
              <div className="flex items-start gap-2">
                <div className="flex-1 min-w-0">
                  <div className="font-medium text-slate-900">{f.label}</div>
                  <div className="text-xs text-slate-500">
                    {m?.group ? `${m.group} · ` : ''}
                    {f.options.filter(Boolean).length >= 2 ? 'Tick one on paper'
                      : m?.kind === 'digits' ? `${m.length || ''} digit boxes` : m?.kind === 'number' ? 'Number boxes'
                        : m?.short ? 'Short answer (half row)' : 'Long answer (full row)'}
                  </div>
                </div>
                {!ro && (
                  <button type="button" className="btn-icon shrink-0" aria-label={`Remove ${f.label}`}
                    onClick={() => onChange(fields.filter((_, n) => n !== i))}><Trash2 className="w-4 h-4" /></button>
                )}
              </div>
              {canChoose && (
                <input className="input" disabled={ro} value={f.options.join(', ')}
                  placeholder="Choices (optional), separated by commas. Empty = parents write it"
                  onChange={e => {
                    const options = e.target.value.split(',').map(x => x.trimStart());
                    patch(i, { options, type: options.filter(x => x.trim()).length ? 'select' : 'text' });
                  }} aria-label={`Choices for ${f.label}`} />
              )}
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" className="h-4 w-4" disabled={ro} checked={f.required} onChange={e => patch(i, { required: e.target.checked })} /> Must fill
              </label>
            </li>
          );
        })}
      </ul>
      <p className="text-xs text-slate-500">
        The form is one A4 page: there is room for about 4 short fields (choices or short answers share a row) or 2 long ones.
        Save tells you if something does not fit.
      </p>
    </section>
  );
};

export default EnquirySettings;
