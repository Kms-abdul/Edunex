import React, { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Camera, CheckCircle2, Image as ImageIcon, Search, UserPlus } from 'lucide-react';
import type { Page } from '../../App';
import api from '../../api';
import Sheet from '../cash/Sheet';
import { Button, notify } from '../ui';
import { resizeImageToDataUrl } from '../../utils/resizeImage';
import FormCamera, { inPageCameraWorks } from './FormCamera';
import { ADMISSION_PREFILL_KEY, EnquiryRow, applicationApi, enquiryApi, errorText } from './enquiryApi';

interface ReadField {
  key: string; label: string; kind: 'letters' | 'digits' | 'mixed' | 'choice'; required: boolean; custom: boolean;
  value: string; doubtful: boolean; reasons: string[]; crop?: string | null; choices?: string[]; confidence?: number;
}
interface ReadResult {
  print_id: number; message: string; fields: ReadField[];
  enquiry: { id: number; enquiry_no: string; student_name: string; class_name: string; guardian_name: string; contact: string };
}

const isPhone = () => typeof window !== 'undefined' && window.matchMedia('(pointer: coarse)').matches;

/**
 * Read a filled box-style form from a photo or scan (read on the school's own server).
 * The person checks every marked box against the picture, corrects it, and saves.
 */
const ReadFormSheet: React.FC<{ branchId: number; onClose: () => void; onSaved: () => void; navigateTo?: (p: Page) => void }> = ({
  branchId, onClose, onSaved, navigateTo,
}) => {
  const [file, setFile] = useState<File | null>(null);
  const [reading, setReading] = useState(false);
  const [result, setResult] = useState<ReadResult | null>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [needEnquiry, setNeedEnquiry] = useState(false);
  const [q, setQ] = useState('');
  const [found, setFound] = useState<EnquiryRow[] | null>(null);
  const [saving, setSaving] = useState(false);
  const [savedApp, setSavedApp] = useState<number | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);     // gallery / files (no camera app)
  const cameraInput = useRef<HTMLInputElement>(null);   // the phone's camera app
  const camera = isPhone();
  const [liveCamera, setLiveCamera] = useState(false);
  const takePhoto = () => (inPageCameraWorks() ? setLiveCamera(true) : cameraInput.current?.click());

  // Phone photos are 5-15 MB: shrink to 3000 px (still sharp for reading) so less memory and a fast upload
  const shrink = async (f: File): Promise<Blob> => {
    try {
      const url = await resizeImageToDataUrl(f, 3000, 0.9);
      return await (await fetch(url)).blob();
    } catch { return f; }
  };
  const read = async (f: File, enquiryId?: number) => {
    setReading(true); setError(null);
    try {
      const body = new FormData();
      body.append('file', await shrink(f), 'form.jpg');
      body.append('branch_id', String(branchId));
      if (enquiryId) body.append('enquiry_id', String(enquiryId));
      const r = (await api.post<ReadResult>('/enquiry/form-scan', body, {
        timeout: 120000, headers: { 'Content-Type': 'multipart/form-data' },
      })).data;
      setResult(r);
      setValues(Object.fromEntries(r.fields.map(x => [x.key, x.value])));
      setNeedEnquiry(false);
      notify.success(r.message);
    } catch (err: any) {
      if (err?.response?.data?.code === 'no_qr') setNeedEnquiry(true);
      setError(errorText(err));
    } finally { setReading(false); }
  };
  const pick = (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    e.target.value = '';
    if (!f) return;
    if (!f.type.startsWith('image/')) { setError('Please choose a photo (JPG / PNG) of the form.'); return; }
    setFile(f); setResult(null); setSavedApp(null);
    read(f);
  };

  // QR not readable: find the enquiry by name / mobile / number
  useEffect(() => {
    if (!needEnquiry || q.trim().length < 3) { setFound(null); return; }
    let live = true;
    const t = window.setTimeout(() => {
      enquiryApi.list({ branch_id: branchId, q: q.trim(), page: 1 }).then(r => live && setFound(r.enquiries)).catch(() => live && setFound([]));
    }, 300);
    return () => { live = false; window.clearTimeout(t); };
  }, [q, needEnquiry, branchId]);

  const save = async () => {
    if (!result) return;
    setSaving(true); setError(null);
    try {
      const r = (await api.post<{ message: string; application_id: number }>('/enquiry/form-scan/save',
        { print_id: result.print_id, values })).data;
      notify.success(r.message);
      setSavedApp(r.application_id);
      onSaved();
    } catch (err) { setError(errorText(err)); } finally { setSaving(false); }
  };

  const addStudent = async () => {
    if (!savedApp || !navigateTo) return;
    try {
      const full = await applicationApi.get(savedApp);
      sessionStorage.setItem(ADMISSION_PREFILL_KEY, JSON.stringify({
        application_id: full.id, data: full.data || {}, class_name: full.class_name,
        academic_year: full.academic_year, branch_name: full.branch_name, student_name: full.student_name,
      }));
      navigateTo('create-student');
    } catch (err) { notify.error(errorText(err)); }
  };

  const doubtful = result ? result.fields.filter(f => f.doubtful).length : 0;

  return (
    <Sheet size="lg" title="Read a filled form" onClose={onClose}
      subtitle={result ? `${result.enquiry.enquiry_no} · ${result.enquiry.student_name} · Class ${result.enquiry.class_name}` : 'Photo or scan of the box-style application form'}
      footer={result && !savedApp ? (
        <>
          <Button variant="secondary" onClick={() => { setResult(null); setError(null); }} disabled={saving}>Read another photo</Button>
          <Button loading={saving} onClick={save}>Save form</Button>
        </>
      ) : savedApp ? (
        <>
          <Button variant="secondary" onClick={onClose}>Close</Button>
          {navigateTo && <Button icon={<UserPlus className="w-4 h-4" />} onClick={addStudent}>Add student now</Button>}
        </>
      ) : undefined}>
      <input ref={fileInput} type="file" accept="image/*" className="hidden" onChange={pick} />
      <input ref={cameraInput} type="file" accept="image/*" capture="environment" className="hidden" onChange={pick} />
      {liveCamera && (
        <FormCamera onClose={() => setLiveCamera(false)}
          onFail={msg => { setLiveCamera(false); setError(msg); }}
          onPhoto={f => { setLiveCamera(false); setFile(f); setResult(null); setSavedApp(null); read(f); }} />
      )}

      {!result && (
        <div className="space-y-4">
          <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
            <li>Put the form flat, in good light. Keep all <b>four black corner squares</b> in the photo.</li>
            <li>Take the photo straight from above. A scanner works too.</li>
            <li>It is read on your school's own server. Nothing is sent anywhere.</li>
          </ul>
          <div className="flex flex-col gap-2 sm:flex-row">
            {camera && (
              <Button size="lg" className="w-full sm:w-auto" icon={<Camera className="w-5 h-5" />} loading={reading} onClick={takePhoto}>
                {reading ? 'Reading the form…' : 'Take photo'}
              </Button>
            )}
            <Button size="lg" variant={camera ? 'secondary' : 'primary'} className="w-full sm:w-auto" icon={<ImageIcon className="w-5 h-5" />}
              loading={!camera && reading} disabled={camera && reading} onClick={() => fileInput.current?.click()}>
              {!camera && reading ? 'Reading the form…' : camera ? 'Choose from gallery' : 'Choose photo / scan'}
            </Button>
          </div>
          {reading && <p className="text-sm text-slate-500">This takes a few seconds.</p>}
          {camera && (inPageCameraWorks() ? (
            <p className="text-xs text-slate-500">The camera opens here, inside this page.</p>
          ) : (
            <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-900">
              On this address (http) the phone opens its camera app, and Android may close the browser with
              <i> "low memory"</i>. If that happens: take the photo with the camera app first, then tap <b>Choose from gallery</b>.
              On an <b>https</b> address the camera opens inside this page and this does not happen.
            </p>
          ))}
        </div>
      )}

      {error && <p role="alert" className="mt-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}

      {needEnquiry && file && (
        <section className="mt-3 space-y-2">
          <p className="text-sm font-medium text-slate-800">Which enquiry is this form for?</p>
          <label className="relative block">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input autoFocus className="input pl-9" value={q} onChange={e => setQ(e.target.value)} placeholder="Child's name, mobile or enquiry no." />
          </label>
          <ul className="space-y-2">
            {found?.map(e => (
              <li key={e.id}>
                <button type="button" onClick={() => read(file, e.id)}
                  className="flex w-full min-h-[48px] items-center justify-between rounded-lg border border-slate-200 px-3 text-left text-sm hover:border-brand-300">
                  <span><b>{e.student_name}</b> · Class {e.class_name} · {e.guardian_name}</span><span className="text-slate-500">{e.enquiry_no}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {result && !savedApp && (
        <div className="space-y-3">
          <p className={`flex items-center gap-2 rounded-lg px-3 py-2 text-sm ${doubtful ? 'bg-amber-50 text-amber-900' : 'bg-emerald-50 text-emerald-800'}`}>
            {doubtful ? <AlertTriangle className="h-4 w-4" /> : <CheckCircle2 className="h-4 w-4" />}
            {doubtful ? `${doubtful} field${doubtful > 1 ? 's' : ''} need a look (marked in orange). Check them against the picture.`
              : 'Everything was read clearly. Check once and save.'}
          </p>
          <ul className="space-y-3">
            {result.fields.map(f => (
              <li key={f.key} className={`rounded-lg border p-3 ${f.doubtful ? 'border-amber-300 bg-amber-50/50' : 'border-slate-200'}`}>
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <label htmlFor={`rf-${f.key}`} className="text-sm font-medium text-slate-800">
                    {f.label}{f.required && <span className="text-red-600"> *</span>}
                  </label>
                  {f.doubtful && <span className="text-xs font-medium text-amber-800">{f.reasons.join(' · ') || 'Please check'}</span>}
                </div>
                {f.crop && <img src={f.crop} alt={`What is written: ${f.label}`} className="mt-1.5 max-w-full rounded border border-slate-200 bg-white" />}
                {f.kind === 'choice' ? (
                  <div className="mt-2 flex flex-wrap gap-2" role="radiogroup" aria-label={f.label}>
                    {(f.choices || []).map(c => (
                      <button key={c} type="button" role="radio" aria-checked={values[f.key] === c}
                        onClick={() => setValues(v => ({ ...v, [f.key]: v[f.key] === c ? '' : c }))}
                        className={`min-h-[40px] rounded-full border px-3 text-sm font-medium ${values[f.key] === c ? 'border-brand-300 bg-brand-50 text-brand-800 ring-1 ring-brand-300' : 'border-slate-200 bg-white text-slate-700'}`}>
                        {c}
                      </button>
                    ))}
                  </div>
                ) : (
                  <input id={`rf-${f.key}`} className="input mt-2 font-mono tracking-wider uppercase"
                    inputMode={f.kind === 'digits' ? 'numeric' : undefined} value={values[f.key] || ''}
                    onChange={e => setValues(v => ({ ...v, [f.key]: f.kind === 'digits' ? e.target.value.replace(/\D/g, '') : e.target.value.toUpperCase() }))}
                    placeholder={f.key === 'dob' ? 'DDMMYYYY' : undefined} />
                )}
              </li>
            ))}
          </ul>
        </div>
      )}

      {savedApp && (
        <div className="rounded-xl bg-emerald-50 p-4 text-emerald-900">
          <p className="flex items-center gap-2 font-semibold"><CheckCircle2 className="h-5 w-5" /> Form saved</p>
          <p className="mt-1 text-sm">It is in Admission forms as "Form received". Add the student now, or later from there.</p>
        </div>
      )}
    </Sheet>
  );
};

export default ReadFormSheet;
