import React, { useEffect, useState } from 'react';
import axios from 'axios';
import { CheckCircle2, Clock, UserRound } from 'lucide-react';
import { API_URL } from '../../config';
import ExtraFields, { EMPTY_EXTRA, ExtraValues, checkExtra, extraPayload } from './ExtraFields';
import type { FormConfig } from './enquiryApi';

/**
 * Reception QR page (?enquire=<code>): the parent types the basic details on their own phone.
 * The enquiry number comes at once and the screen says which counsellor to meet.
 * No login; its own plain HTTP client (no staff token or headers).
 */
const http = axios.create({ baseURL: API_URL, timeout: 30000 });
const errText = (err: any) => err?.response?.data?.error || 'No internet or the school server is busy. Please try again.';
const logoSrc = (url: string | null) => !url ? null : (url.startsWith('/') && !url.startsWith('/static') ? `${import.meta.env.VITE_API_URL || ''}${url}` : url);
const VISIT_KEY = 'kampusops.enquiryVisit';

type FormInfo = FormConfig & {
  school_name: string | null; logo_url: string | null; branch_name: string | null;
  classes: string[]; academic_year: { code: string; name: string } | null;
};
type Visit = { status: string; enquiry_no: string | null; student_first_name: string | null; counsellor: string | null;
  desk: string | null; ahead: number; purpose: string };

const input = 'block w-full rounded-xl border border-slate-300 bg-white px-3.5 py-3 text-base text-slate-900 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-200';

const PublicEnquiryForm: React.FC<{ code: string }> = ({ code }) => {
  const [info, setInfo] = useState<FormInfo | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [form, setForm] = useState({ student_name: '', guardian_name: '', class_name: '', contact: '' });
  const [extra, setExtra] = useState<ExtraValues>(EMPTY_EXTRA);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [trap, setTrap] = useState('');
  // After sending: the visit code (kept for this browser tab so a refresh still shows the counsellor)
  // Kept on the phone for today, so opening the QR again still shows who to meet
  const [visitCode, setVisitCode] = useState<string | null>(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(VISIT_KEY) || 'null');
      return saved && saved.day === new Date().toDateString() && saved.qr === code ? saved.code : null;
    } catch { return null; }
  });
  const forget = () => { try { localStorage.removeItem(VISIT_KEY); } catch { /* ignore */ } };
  const [visit, setVisit] = useState<Visit | null>(null);
  // The enquiry number comes only once (when the enquiry is made here); kept on this phone with the code
  const [enquiryNo, setEnquiryNo] = useState<string | null>(() => {
    try { return JSON.parse(localStorage.getItem(VISIT_KEY) || 'null')?.no || null; } catch { return null; }
  });
  const [welcome, setWelcome] = useState<string | null>(null);

  useEffect(() => {
    http.get(`/public/enquire/${encodeURIComponent(code)}`).then(r => setInfo(r.data)).catch(err => setLoadError(errText(err)));
  }, [code]);

  // While waiting, check every 10 seconds who to meet
  useEffect(() => {
    if (!visitCode) return;
    let live = true;
    const load = () => http.get(`/public/enquire/visit/${encodeURIComponent(visitCode)}`)
      .then(r => live && setVisit(r.data.visit))
      .catch(() => { if (live) { setVisitCode(null); forget(); } });
    load();
    const t = window.setInterval(() => { if (!document.hidden) load(); }, 10000);
    return () => { live = false; window.clearInterval(t); };
  }, [visitCode]);

  const set = (k: keyof typeof form, v: string) => {
    setForm(f => ({ ...f, [k]: v }));
    if (errors[k]) setErrors(e => { const n = { ...e }; delete n[k]; return n; });
  };

  const send = async () => {
    if (!info || busy) return;
    const e: Record<string, string> = {};
    if (form.student_name.trim().length < 2) e.student_name = "Please type the child's name.";
    if (form.guardian_name.trim().length < 2) e.guardian_name = 'Please type your name.';
    if (!form.class_name) e.class_name = 'Please choose the class.';
    if (!/^[6-9]\d{9}$/.test(form.contact)) e.contact = 'Please type your 10-digit mobile number.';
    Object.assign(e, checkExtra(info, extra));
    setErrors(e);
    if (Object.keys(e).length) { setError('Please check the boxes marked in red.'); return; }
    setBusy(true); setError(null);
    try {
      const r = await http.post(`/public/enquire/${encodeURIComponent(code)}`, { ...form, ...extraPayload(extra), website: trap });
      setVisit(r.data.visit); setWelcome(r.data.message); setVisitCode(r.data.visit_code);
      setEnquiryNo(r.data.visit.enquiry_no || null);
      try {
        localStorage.setItem(VISIT_KEY, JSON.stringify({ code: r.data.visit_code, qr: code, day: new Date().toDateString(),
          no: r.data.visit.enquiry_no || null }));
      } catch { /* ignore */ }
      window.scrollTo({ top: 0 });
    } catch (err: any) {
      const field = err?.response?.data?.field;
      const map: Record<string, string> = { 'student name': 'student_name', 'parent name': 'guardian_name' };
      if (field) setErrors(x => ({ ...x, [map[field] || field]: errText(err) }));
      setError(errText(err));
    } finally { setBusy(false); }
  };

  const header = (
    <header className="bg-white border-b border-slate-200">
      <div className="mx-auto max-w-xl px-4 py-4 flex items-center gap-3">
        {logoSrc(info?.logo_url || null) && <img src={logoSrc(info!.logo_url)!} alt="" className="h-12 w-auto max-w-[110px] object-contain" />}
        <div>
          <p className="text-lg font-bold text-slate-900 leading-tight">{info?.school_name || 'School'}</p>
          <p className="text-sm text-slate-500">Admission enquiry{info?.branch_name ? ` · ${info.branch_name}` : ''}</p>
        </div>
      </div>
    </header>
  );

  if (loadError) {
    return (
      <div className="min-h-screen bg-slate-50">{header}
        <main className="mx-auto max-w-xl px-4 py-8"><div className="rounded-2xl bg-white border border-slate-200 p-6 text-center text-slate-700">{loadError}</div></main>
      </div>
    );
  }
  if (!info) return <div className="min-h-screen grid place-items-center text-slate-500">Opening…</div>;

  // After sending: who to meet
  if (visit && visitCode) {
    const withCounsellor = visit.status === 'ASSIGNED' || visit.status === 'IN_PROGRESS';
    const finished = visit.status === 'DONE' || visit.status === 'LEFT';
    return (
      <div className="min-h-screen bg-slate-50">{header}
        <main className="mx-auto max-w-xl px-4 py-6 space-y-4">
          <div className="rounded-2xl bg-white border border-slate-200 p-6 text-center" aria-live="polite">
            <CheckCircle2 className="mx-auto h-12 w-12 text-emerald-600" />
            {welcome && <p className="mt-2 text-slate-700">{welcome}</p>}
            {enquiryNo && (<>
              <p className="mt-3 text-sm text-slate-500">Enquiry number</p>
              <p className="text-3xl font-bold tracking-wide text-slate-900">{enquiryNo}</p>
            </>)}
          </div>
          <div className={`rounded-2xl border p-6 text-center ${withCounsellor ? 'bg-emerald-50 border-emerald-200' : 'bg-white border-slate-200'}`}>
            {finished ? (
              <p className="text-lg font-semibold text-slate-900">Thank you for visiting!</p>
            ) : withCounsellor ? (
              <>
                <UserRound className="mx-auto h-10 w-10 text-emerald-700" />
                <p className="mt-2 text-sm text-emerald-800">Please meet</p>
                <p className="text-2xl font-bold text-emerald-900">{visit.counsellor}</p>
                {visit.desk && <p className="mt-1 text-lg font-semibold text-emerald-800">at {visit.desk}</p>}
              </>
            ) : (
              <>
                <Clock className="mx-auto h-10 w-10 text-amber-600" />
                <p className="mt-2 text-lg font-semibold text-slate-900">Please take a seat</p>
                <p className="text-slate-600">A counsellor will meet you soon.{visit.ahead > 0 ? ` ${visit.ahead} parent${visit.ahead > 1 ? 's' : ''} before you.` : ''}</p>
                <p className="mt-2 text-xs text-slate-500">This screen updates by itself.</p>
              </>
            )}
          </div>
          <button type="button" className="w-full min-h-[48px] rounded-xl border border-slate-300 bg-white font-medium text-slate-700"
            onClick={() => { forget(); setVisitCode(null); setVisit(null); setWelcome(null); setEnquiryNo(null);
              setForm(f => ({ ...f, student_name: '', class_name: '' })); setExtra(EMPTY_EXTRA); }}>
            Fill for another child
          </button>
        </main>
      </div>
    );
  }

  const Err: React.FC<{ k: string }> = ({ k }) => errors[k] ? <p role="alert" className="mt-1 text-sm text-red-600">{errors[k]}</p> : null;
  return (
    <div className="min-h-screen bg-slate-50">{header}
      <main className="mx-auto max-w-xl px-4 py-5 pb-28 space-y-4">
        <p className="text-slate-700">Welcome! Please fill these few details. It takes less than a minute.</p>
        <div className="rounded-2xl bg-white border border-slate-200 p-4 space-y-4">
          <div>
            <label htmlFor="q-student" className="block text-[15px] font-medium text-slate-800 mb-1.5">Child's full name <span className="text-red-600">*</span></label>
            <input id="q-student" className={input} autoCapitalize="words" maxLength={100} value={form.student_name}
              onChange={e => set('student_name', e.target.value)} placeholder="e.g. Ravi Kumar" />
            <Err k="student_name" />
          </div>
          <div>
            <label htmlFor="q-class" className="block text-[15px] font-medium text-slate-800 mb-1.5">
              Admission for class <span className="text-red-600">*</span>
              {info.academic_year && <span className="font-normal text-slate-500"> ({info.academic_year.name})</span>}
            </label>
            <select id="q-class" className={input} value={form.class_name} onChange={e => set('class_name', e.target.value)}>
              <option value="">Choose class</option>
              {info.classes.map(c => <option key={c} value={c}>{c}</option>)}
            </select>
            <Err k="class_name" />
          </div>
          <div>
            <label htmlFor="q-parent" className="block text-[15px] font-medium text-slate-800 mb-1.5">Your name (parent) <span className="text-red-600">*</span></label>
            <input id="q-parent" className={input} autoCapitalize="words" maxLength={100} value={form.guardian_name}
              onChange={e => set('guardian_name', e.target.value)} />
            <Err k="guardian_name" />
          </div>
          <div>
            <label htmlFor="q-mobile" className="block text-[15px] font-medium text-slate-800 mb-1.5">Your mobile number <span className="text-red-600">*</span></label>
            <input id="q-mobile" className={input} type="tel" inputMode="numeric" autoComplete="tel-national" maxLength={10}
              value={form.contact} onChange={e => set('contact', e.target.value.replace(/\D/g, '').slice(0, 10))} placeholder="10 digits" />
            <Err k="contact" />
          </div>
          <ExtraFields cfg={info} value={extra} onChange={v => { setExtra(v); setErrors({}); }} errors={errors} variant="public" idPrefix="q" />
          {/* Robots fill every box; people never see this one */}
          <input tabIndex={-1} autoComplete="off" aria-hidden="true" className="hidden" value={trap} onChange={e => setTrap(e.target.value)} name="website" />
        </div>
        {error && <p role="alert" className="rounded-xl bg-red-50 px-4 py-3 text-red-700">{error}</p>}
      </main>
      <div className="fixed inset-x-0 bottom-0 border-t border-slate-200 bg-white/95 backdrop-blur px-4 py-3">
        <div className="mx-auto max-w-xl">
          <button type="button" onClick={send} disabled={busy}
            className="w-full min-h-[52px] rounded-xl bg-emerald-600 text-lg font-semibold text-white active:bg-emerald-700 disabled:opacity-60">
            {busy ? 'Sending…' : 'Send'}
          </button>
        </div>
      </div>
    </div>
  );
};

export default PublicEnquiryForm;
