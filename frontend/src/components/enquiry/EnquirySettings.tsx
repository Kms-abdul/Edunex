import React, { useEffect, useState } from 'react';
import QRCode from 'qrcode';
import { Plus, Printer, QrCode, RefreshCw, Save, Trash2 } from 'lucide-react';
import { Button, ErrorState, Field, LoadingState, confirmDialog, notify } from '../ui';
import {
  CustomField, EnquiryOptions, EnquirySettingsData, FieldState, OptionalField, counsellingApi, enquiryApi, enquiryQrLink,
  errorText,
} from './enquiryApi';

const STATE_LABEL: Record<FieldState, string> = { off: 'Do not ask', optional: 'Optional', required: 'Must fill' };
const esc = (s: string) => s.replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c] as string));

/** The reception QR: shown here, printed as a big poster for the reception desk. */
const ReceptionQr: React.FC<{ branchId: number; canEdit: boolean }> = ({ branchId, canEdit }) => {
  const [link, setLink] = useState<string | null>(null);
  const [img, setImg] = useState<string | null>(null);
  const [branchName, setBranchName] = useState('');
  const [error, setError] = useState<string | null>(null);
  const show = (formPath: string) => {
    const l = enquiryQrLink(formPath);
    setLink(l);
    QRCode.toDataURL(l, { width: 640, margin: 2, errorCorrectionLevel: 'M' }).then(setImg).catch(() => setImg(null));
  };
  useEffect(() => {
    counsellingApi.qr(branchId).then(r => { setBranchName(r.branch_name); show(r.form_path); }).catch(err => setError(errorText(err)));
  }, [branchId]);

  const printPoster = () => {
    if (!img) return;
    const w = window.open('', '_blank', 'noopener,width=800,height=1000');
    if (!w) { notify.error('Allow pop-ups to print the QR.'); return; }
    w.document.write(`<!doctype html><html><head><meta charset="utf-8"><title>Admission enquiry QR</title>
      <style>body{font-family:system-ui,sans-serif;text-align:center;padding:40px;color:#0f172a}
      h1{font-size:40px;margin:0 0 8px}p{font-size:22px;margin:6px 0}img{width:440px;height:440px;margin:24px auto;display:block}</style>
      </head><body><h1>Admission Enquiry</h1><p>${esc(branchName)}</p><img src="${img}" alt="QR code"/>
      <p><b>Scan with your phone camera</b></p><p>Fill your details and meet our counsellor</p>
      <script>window.onload=function(){window.print()}</script></body></html>`);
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

/** Each school's own enquiry set-up. */
const EnquirySettings: React.FC<{ options: EnquiryOptions; branchId: number }> = ({ options, branchId }) => {
  const [s, setS] = useState<EnquirySettingsData | null>(null);
  const [labels, setLabels] = useState<Record<OptionalField, string> | null>(null);
  const [canEdit, setCanEdit] = useState(false);
  const [feeTypes, setFeeTypes] = useState<string[]>([]);
  const [heardText, setHeardText] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    counsellingApi.settings(branchId).then(r => {
      setS(r.settings); setLabels(r.labels); setCanEdit(r.can_edit); setHeardText(r.settings.heard_from_options.join('\n'));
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

  return (
    <div className="space-y-4">
      <ReceptionQr branchId={branchId} canEdit={canEdit} />

      <section className="card p-4 sm:p-5 space-y-4" aria-label="Counselling and application fee">
        <h2 className="font-semibold text-slate-900">Counselling &amp; application fee</h2>
        <label className="flex items-start gap-3">
          <input type="checkbox" className="mt-1 h-5 w-5" disabled={ro} checked={s.counselling_on} onChange={e => set('counselling_on', e.target.checked)} />
          <span><b className="text-slate-900">Send parents to a counsellor</b><br />
            <span className="text-sm text-slate-600">Enquiries taken at reception go to a free counsellor automatically (QR enquiries always do).</span></span>
        </label>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Field label="Application form fee (₹)" htmlFor="set-fee" hint="0 = no fee. Collected by the counsellor; receipt made at admission.">
            <input id="set-fee" className="input" inputMode="decimal" disabled={ro} value={String(s.application_fee)}
              onChange={e => set('application_fee', Number(e.target.value.replace(/[^\d.]/g, '')) || 0)} />
          </Field>
          <Field label="Receipt is made under fee" htmlFor="set-feetype" hint="Create an 'Application Fee' fee type in Fee Masters first.">
            <select id="set-feetype" className="input" disabled={ro} value={s.application_fee_type} onChange={e => set('application_fee_type', e.target.value)}>
              <option value="">Choose fee type</option>
              {[...new Set([s.application_fee_type, ...feeTypes].filter(Boolean))].map(f => <option key={f} value={f}>{f}</option>)}
            </select>
          </Field>
          <Field label="Days to bring the form back" htmlFor="set-days" hint="Default date the counsellor picks.">
            <input id="set-days" className="input" inputMode="numeric" disabled={ro} value={String(s.form_return_days)}
              onChange={e => set('form_return_days', Number(e.target.value.replace(/\D/g, '')) || 0)} />
          </Field>
          <Field label="Alert when a parent waits more than (minutes)" htmlFor="set-wait" hint="Shown to principal / admin on the dashboard.">
            <input id="set-wait" className="input" inputMode="numeric" disabled={ro} value={String(s.wait_alert_minutes)}
              onChange={e => set('wait_alert_minutes', Number(e.target.value.replace(/\D/g, '')) || 0)} />
          </Field>
          <Field label="Parents given to one counsellor at a time" htmlFor="set-max">
            <select id="set-max" className="input" disabled={ro} value={s.max_parents_per_counsellor}
              onChange={e => set('max_parents_per_counsellor', Number(e.target.value))}>
              {[1, 2, 3, 4, 5].map(n => <option key={n} value={n}>{n}</option>)}
            </select>
          </Field>
        </div>
        <label className="flex items-center gap-3">
          <input type="checkbox" className="h-5 w-5" disabled={ro} checked={s.form_no_required} onChange={e => set('form_no_required', e.target.checked)} />
          <span className="text-sm text-slate-800">Application form number must be typed</span>
        </label>
        <label className="flex items-center gap-3">
          <input type="checkbox" className="h-5 w-5" disabled={ro} checked={s.print_slip_at_enquiry} onChange={e => set('print_slip_at_enquiry', e.target.checked)} />
          <span className="text-sm text-slate-800">Print the fee slip when the enquiry is saved (off = give it after joining)</span>
        </label>
        <p className="text-sm text-slate-500">Fees per class are set in Finance › Fee Masters. Joining offers and discounts are the Admission schemes on this page.</p>
      </section>

      <section className="card p-4 sm:p-5 space-y-3" aria-label="Enquiry form fields">
        <h2 className="font-semibold text-slate-900">Enquiry form questions</h2>
        <p className="text-sm text-slate-600">Child's name, class, parent's name and mobile are always asked. Choose what else to ask (QR page and reception).</p>
        <ul className="divide-y divide-slate-100">
          {(Object.keys(labels) as OptionalField[]).map(k => (
            <li key={k} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <span className="text-sm text-slate-800">{labels[k]}</span>
              <div className="flex gap-1" role="radiogroup" aria-label={labels[k]}>
                {(['off', 'optional', 'required'] as FieldState[]).map(st => (
                  <button key={st} type="button" role="radio" aria-checked={s.fields[k] === st} disabled={ro}
                    onClick={() => set('fields', { ...s.fields, [k]: st })}
                    className={`min-h-[40px] rounded-full border px-3 text-xs font-medium ${s.fields[k] === st ? 'border-brand-300 bg-brand-50 text-brand-800' : 'border-slate-200 bg-white text-slate-600'}`}>
                    {STATE_LABEL[st]}
                  </button>
                ))}
              </div>
            </li>
          ))}
        </ul>
        {s.fields.heard_from !== 'off' && (
          <Field label='"How did you hear about us" choices (one per line)' htmlFor="set-heard">
            <textarea id="set-heard" className="input min-h-[96px]" disabled={ro} value={heardText} onChange={e => setHeardText(e.target.value)} />
          </Field>
        )}

        <h3 className="pt-2 font-semibold text-slate-900">Your own questions</h3>
        {s.custom_fields.length === 0 && <p className="text-sm text-slate-500">None yet. Example: "Board wanted" with choices CBSE / State.</p>}
        <ul className="space-y-3">
          {s.custom_fields.map((f, i) => (
            <li key={f.key || i} className="rounded-lg border border-slate-200 p-3 space-y-2">
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-[1fr_auto_auto]">
                <input className="input" maxLength={80} disabled={ro} value={f.label} onChange={e => setCustom(i, { label: e.target.value })} placeholder="Question" aria-label="Question" />
                <select className="input" disabled={ro} value={f.type} onChange={e => setCustom(i, { type: e.target.value as CustomField['type'] })} aria-label="Answer type">
                  <option value="text">Text</option><option value="number">Number</option><option value="date">Date</option><option value="select">Choose from list</option>
                </select>
                <label className="flex items-center gap-2 text-sm"><input type="checkbox" disabled={ro} checked={f.required} onChange={e => setCustom(i, { required: e.target.checked })} /> Must fill</label>
              </div>
              {f.type === 'select' && (
                <input className="input" disabled={ro} value={f.options.join(', ')} placeholder="Choices, separated by commas"
                  onChange={e => setCustom(i, { options: e.target.value.split(',').map(x => x.trim()) })} aria-label="Choices" />
              )}
              {canEdit && (
                <Button size="sm" variant="ghost" icon={<Trash2 className="w-4 h-4" />}
                  onClick={() => set('custom_fields', s.custom_fields.filter((_, n) => n !== i))}>Remove</Button>
              )}
            </li>
          ))}
        </ul>
        {canEdit && s.custom_fields.length < 10 && (
          <Button variant="secondary" icon={<Plus className="w-4 h-4" />}
            onClick={() => set('custom_fields', [...s.custom_fields, { key: '', label: '', type: 'text', options: [], required: false }])}>
            Add a question
          </Button>
        )}
      </section>

      {canEdit && (
        <div className="flex justify-end">
          <Button size="lg" icon={<Save className="w-5 h-5" />} loading={saving} onClick={save}>Save settings</Button>
        </div>
      )}
    </div>
  );
};

export default EnquirySettings;
