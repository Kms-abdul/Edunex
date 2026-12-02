import api from '../../api';

export interface YearOption { code: string; name: string }
export interface BranchOption { id: number; name: string }

export interface EnquiryOptions {
  academic_years: YearOption[];
  default_year: string | null;
  branches: BranchOption[];
  current_branch_id: number | null;
  can_write: boolean;
  can_manage_schemes: boolean;
}

export type DiscountType = 'NONE' | 'PERCENT' | 'AMOUNT';
export type StudentType = 'NEW' | 'OLD';
export const studentTypeLabel = (t?: StudentType | null) => (t === 'OLD' ? 'Old student (already in school)' : 'New student');

export interface Scheme {
  id: number;
  branch_id: number;
  academic_year: string;
  name: string;
  valid_from: string | null;
  valid_to: string | null;
  tuition_fee_type: string;
  discount_type: DiscountType;
  discount_value: number;
  benefits: string;
  display_order: number;
  is_active: boolean;
}

export interface SchemeQuote {
  name: string;
  valid_from: string | null;
  valid_to: string | null;
  benefits: string[];
  discount_type: DiscountType;
  discount_value: number;
  discount_amount: number | null;
  tuition_after: number | null;
}

export interface Quote {
  class_name: string;
  academic_year: string;
  student_type?: StudentType;
  tuition_fee_type: string | null;
  tuition_fee: number | null;
  tuition_installments?: { name: string; amount: number }[];
  fee_note: string | null;
  schemes: SchemeQuote[];
}

export interface PrintData extends Quote {
  header: { school_name: string | null; logo_url: string | null; address: string | null; phone: string | null; branch_name: string };
  enquiry_no: string;
  enquiry_date: string;
  student_name: string;
  guardian_name: string;
  contact: string;
  aadhaar_masked: string | null;
}

export interface EnquiryRow {
  id: number;
  enquiry_no: string;
  enquiry_date: string;
  academic_year: string;
  branch_id: number;
  branch_name: string | null;
  student_name: string;
  guardian_name: string;
  class_name: string;
  contact: string;
  aadhaar_masked: string | null;
  status: string;
  student_type?: StudentType;
  next_call_date?: string | null;
  next_call_slot?: 'MORNING' | 'AFTERNOON' | 'EVENING' | null;
  last_outcome?: string | null;
  call_count?: number;
  close_reason?: string | null;
  printed_at?: string | null;
  print_count?: number;
  /** Details changed after the paper was printed */
  needs_reprint?: boolean;
  match?: 'aadhaar' | 'phone';
  form_no?: string | null;
  source?: 'RECEPTION' | 'QR' | 'PHONE';
  print?: PrintData;
}

export interface CheckResult {
  same_year: EnquiryRow | null;
  enquiries: EnquiryRow[];
  students: { admission_no: string; name: string; class_name: string; branch: string; status: string; match: 'aadhaar' | 'phone' }[];
}

// Verhoeff check digit used by Aadhaar: a failure means a likely typing mistake (warning only)
const V_D = [[0,1,2,3,4,5,6,7,8,9],[1,2,3,4,0,6,7,8,9,5],[2,3,4,0,1,7,8,9,5,6],[3,4,0,1,2,8,9,5,6,7],[4,0,1,2,3,9,5,6,7,8],
  [5,9,8,7,6,0,4,3,2,1],[6,5,9,8,7,1,0,4,3,2],[7,6,5,9,8,2,1,0,4,3],[8,7,6,5,9,3,2,1,0,4],[9,8,7,6,5,4,3,2,1,0]];
const V_P = [[0,1,2,3,4,5,6,7,8,9],[1,5,7,6,2,8,3,0,9,4],[5,8,0,3,7,9,6,1,4,2],[8,9,1,6,0,4,3,5,2,7],[9,4,5,3,1,2,6,8,7,0],
  [4,2,8,6,5,7,3,9,0,1],[2,7,9,3,8,0,6,4,1,5],[7,0,4,6,9,1,3,2,5,8]];
export const aadhaarLooksRight = (digits: string) => {
  let c = 0;
  digits.split('').reverse().forEach((ch, i) => { c = V_D[c][V_P[i % 8][Number(ch)]]; });
  return c === 0;
};

/** True on tablets / computers, where a printer is usually attached. */
export const isDeskScreen = () => typeof window !== 'undefined' && window.matchMedia('(min-width: 768px)').matches;

/** Plain-words message for any failed request. */
export const errorText = (err: any): string =>
  err?.response?.data?.error || 'Could not reach the server. Check the internet and try again.';

export const errorField = (err: any): string | undefined => err?.response?.data?.field;

export const enquiryApi = {
  options: () => api.get<EnquiryOptions>('/enquiry/options').then(r => r.data),
  classes: (branchId: number) =>
    api.get<{ classes: string[] }>('/enquiry/classes', { params: { branch_id: branchId } }).then(r => r.data.classes),
  feeTypes: (branchId: number, year: string) =>
    api.get<{ fee_types: string[] }>('/enquiry/fee-types', { params: { branch_id: branchId, academic_year: year } }).then(r => r.data.fee_types),
  schemes: (branchId: number, year: string) =>
    api.get<{ schemes: Scheme[] }>('/enquiry/schemes', { params: { branch_id: branchId, academic_year: year } }).then(r => r.data.schemes),
  saveScheme: (body: Partial<Scheme>, id?: number) =>
    (id ? api.put(`/enquiry/schemes/${id}`, body) : api.post('/enquiry/schemes', body)).then(r => r.data),
  copySchemes: (branchId: number, fromYear: string, toYear: string) =>
    api.post<{ message: string; copied: number }>('/enquiry/schemes/copy', { branch_id: branchId, from_year: fromYear, to_year: toYear }).then(r => r.data),
  quote: (branchId: number, year: string, className: string, studentType: StudentType) =>
    api.get<Quote>('/enquiry/quote', { params: { branch_id: branchId, academic_year: year, class_name: className, student_type: studentType } }).then(r => r.data),
  // POST so Aadhaar never appears in a URL
  check: (branchId: number, year: string, aadhaar: string, contact: string) =>
    api.post<CheckResult>('/enquiry/check', { branch_id: branchId, academic_year: year, aadhaar, contact }).then(r => r.data),
  create: (body: Record<string, unknown>) =>
    api.post<{ message: string; enquiry: EnquiryRow; visit?: VisitRow; print_slip?: boolean }>('/enquiry', body).then(r => r.data),
  list: (params: Record<string, unknown>) =>
    api.get<{ enquiries: EnquiryRow[]; total: number; page: number; page_size: number; not_printed: number }>('/enquiry', { params }).then(r => r.data),
  markPrinted: (id: number) => api.post<{ enquiry: EnquiryRow }>(`/enquiry/${id}/printed`).then(r => r.data.enquiry),
  get: (id: number) => api.get<{ enquiry: EnquiryRow }>(`/enquiry/${id}`).then(r => r.data.enquiry),
  /** aadhaar: leave out = keep, '' = remove, 12 digits = replace */
  update: (id: number, body: Record<string, unknown>) =>
    api.put<{ message: string; enquiry: EnquiryRow }>(`/enquiry/${id}`, body).then(r => r.data),
  cancel: (id: number, reason: string, note: string) =>
    api.post<{ message: string; enquiry: EnquiryRow }>(`/enquiry/${id}/cancel`, { reason, note }).then(r => r.data),
};

export const CANCEL_REASONS = ['Entered by mistake', 'Duplicate enquiry', 'Other'] as const;

export const rupees = (v: number | null | undefined) =>
  v === null || v === undefined ? '—' : `₹${Number(v).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;

export const niceDate = (v?: string | null) => {
  if (!v) return '';
  const d = new Date(`${v.slice(0, 10)}T00:00:00`);
  return isNaN(d.getTime()) ? v : d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
};

export const yearLabel = (years: YearOption[], code: string) => years.find(y => y.code === code)?.name || code;

/** "Join between 1 Jun 2026 and 31 Dec 2026" / "Join before …" / "Join from …" */
export const joinWindow = (from: string | null, to: string | null) => {
  if (from && to) return `Join between ${niceDate(from)} and ${niceDate(to)}`;
  if (to) return `Join on or before ${niceDate(to)}`;
  if (from) return `Join on or after ${niceDate(from)}`;
  return '';
};

export const discountLabel = (type: DiscountType, value: number) =>
  type === 'PERCENT' ? `${value}% off tuition fee` : type === 'AMOUNT' ? `${rupees(value)} off tuition fee` : '';

/* ------------------------------------------------------------------ follow-up calls (step 2) */
export type Outcome = 'CALL_LATER' | 'NO_ANSWER' | 'WILL_VISIT' | 'JOINED' | 'NOT_INTERESTED' | 'WRONG_NUMBER' | 'FORM_TAKEN' | 'FORM_SUBMITTED';
export type CallSlot = 'MORNING' | 'AFTERNOON' | 'EVENING';
export type EnquiryStatus = 'NEW' | 'FOLLOW_UP' | 'FORM_TAKEN' | 'JOINED' | 'ADMITTED' | 'CLOSED' | 'CANCELLED';

export const SLOT_LABEL: Record<CallSlot, string> = { MORNING: 'Morning', AFTERNOON: 'Afternoon', EVENING: 'Evening' };
export const STATUS_LABEL: Record<EnquiryStatus, string> = {
  NEW: 'New', FOLLOW_UP: 'Follow-up', FORM_TAKEN: 'Form taken', JOINED: 'Confirmed', ADMITTED: 'Admitted',
  CLOSED: 'Not interested', CANCELLED: 'Cancelled',
};
export const statusTone = (s?: string) =>
  (s === 'JOINED' || s === 'ADMITTED' || s === 'FORM_TAKEN' ? 'success' : s === 'CLOSED' ? 'danger' : s === 'FOLLOW_UP' ? 'brand' : s === 'CANCELLED' ? 'neutral' : 'warning') as
    'success' | 'danger' | 'brand' | 'warning' | 'neutral';

export interface CallRow {
  id: number; enquiry_no: string; enquiry_date: string; academic_year: string;
  student_name: string; guardian_name: string; class_name: string; contact: string; status: EnquiryStatus;
  next_call_date: string | null; next_call_slot: CallSlot | null;
  last_outcome: Outcome | null; last_outcome_label: string | null; last_call_at: string | null;
  last_called_by: string | null; call_count: number;
}

export interface HistoryItem {
  id: number; called_at: string; called_by: string | null; outcome: Outcome; outcome_label: string;
  reason: string | null; note: string | null; next_call_date: string | null; next_call_slot: CallSlot | null;
}

export interface DropdownOption { id: number; kind: 'REJECT_REASON' | 'BENEFIT' | 'CALL_RESULT'; label: string; display_order: number; is_active: boolean }

export interface DashboardData {
  from: string; to: string; today: string;
  tiles: {
    enquiries: number; called: number; not_called: number; in_follow_up: number; visits_planned: number;
    joined: number; not_interested: number; joined_percent: number; calls_made: number; to_call_today: number; overdue: number;
    forms_taken?: number; form_pending?: number; admitted?: number; admitted_percent?: number;
  };
  counsellors?: { name: string; parents: number; forms: number; admitted: number; fee_held: number }[];
  reasons: { reason: string; count: number }[];
  callers: { name: string; calls: number; joined: number }[];
}

export const followupApi = {
  calls: (branchId: number, bucket: 'due' | 'upcoming', mine: boolean) =>
    api.get<{ today: string; counts: { overdue: number; today: number; upcoming: number }; calls: CallRow[] }>(
      '/enquiry/calls', { params: { branch_id: branchId, bucket, mine: mine ? '1' : undefined } }).then(r => r.data),
  record: (enquiryId: number, body: Record<string, unknown>) =>
    api.post<{ message: string; call: CallRow }>(`/enquiry/${enquiryId}/followups`, body).then(r => r.data),
  history: (enquiryId: number) =>
    api.get<{ enquiry: CallRow; close_reason: string | null; can_call: boolean; can_reopen: boolean; history: HistoryItem[] }>(
      `/enquiry/${enquiryId}/followups`).then(r => r.data),
  reopen: (enquiryId: number) => api.post<{ message: string }>(`/enquiry/${enquiryId}/reopen`).then(r => r.data),
  dashboard: (branchId: number, period: string, range?: { from: string; to: string }) =>
    api.get<DashboardData>('/enquiry/dashboard', { params: { branch_id: branchId, period, ...(range || {}) } }).then(r => r.data),
  dropdowns: (branchId: number, all = false) =>
    api.get<{ reject_reasons: DropdownOption[]; benefits: DropdownOption[]; call_results: DropdownOption[] }>(
      '/enquiry/dropdowns', { params: { branch_id: branchId, all: all ? '1' : undefined } }).then(r => r.data),
  addDropdown: (branchId: number, kind: DropdownOption['kind'], label: string) =>
    api.post<{ message: string; option: DropdownOption }>('/enquiry/dropdowns', { branch_id: branchId, kind, label }).then(r => r.data),
  updateDropdown: (branchId: number, id: number, body: Partial<DropdownOption>) =>
    api.put<{ message: string; option: DropdownOption }>(`/enquiry/dropdowns/${id}`, { branch_id: branchId, ...body }).then(r => r.data),
};

/** Add days to a yyyy-mm-dd date (no time-zone surprises). */
export const addDays = (iso: string, days: number) => {
  const [y, m, d] = iso.split('-').map(Number);
  const t = new Date(Date.UTC(y, m - 1, d + days));
  return t.toISOString().slice(0, 10);
};

/** "Today", "Tomorrow", "Yesterday", or "Mon 18 Nov" */
export const dayName = (iso: string | null, today: string) => {
  if (!iso) return '';
  if (iso === today) return 'Today';
  if (iso === addDays(today, 1)) return 'Tomorrow';
  if (iso === addDays(today, -1)) return 'Yesterday';
  const d = new Date(`${iso}T00:00:00`);
  return d.toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' });
};

export const timeAgo = (isoDateTime: string | null) => {
  if (!isoDateTime) return '';
  const mins = Math.round((Date.now() - new Date(isoDateTime).getTime()) / 60000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.round(mins / 60);
  if (hours < 24) return `${hours} hour${hours > 1 ? 's' : ''} ago`;
  const days = Math.round(hours / 24);
  return `${days} day${days > 1 ? 's' : ''} ago`;
};

/* ------------------------------------------------------------------ online admission form (step 3) */
export type ApplicationStatus = 'SENT' | 'SUBMITTED' | 'ADMITTED' | 'CANCELLED';
export const APPLICATION_STATUS_LABEL: Record<ApplicationStatus, string> = {
  SENT: 'Waiting for parent', SUBMITTED: 'Form received', ADMITTED: 'Admitted', CANCELLED: 'Cancelled',
};

export interface ApplicationRow {
  id: number; enquiry_id: number; status: ApplicationStatus; student_name: string; guardian_name: string | null;
  class_name: string | null; academic_year: string | null; contact: string | null; enquiry_no: string | null;
  expires_at: string | null; expired: boolean; submitted_at: string | null; opened_at: string | null;
  student_id: number | null; has_aadhaar_doc: boolean; send_count: number; channel?: 'ONLINE' | 'PAPER';
  data?: Record<string, any>; branch_name?: string | null; aadhaar_doc_name?: string | null;
}

export interface SentLink {
  application_id: number; token: string; form_path: string; expires_at: string; parent_phone: string; text: string;
}

/** Address parents open: the configured public address, else the address this app is opened at
 *  (192.168.x.x on the school Wi-Fi in development, the real domain on the server). */
export const publicAppBase = () => {
  const configured = import.meta.env.VITE_PUBLIC_APP_URL;
  if (configured) return configured.replace(/\/+$/, '');
  const { protocol, hostname, port } = window.location;
  // Opened by an IP address (e.g. http://192.168.10.172:8001 on the school Wi-Fi): WhatsApp only makes
  // the IP part tappable, so use <ip>.nip.io, a free name that points to the same address.
  // On the live server the real domain is used as it is.
  const host = /^\d{1,3}(\.\d{1,3}){3}$/.test(hostname) ? `${hostname}.nip.io` : hostname;
  return `${protocol}//${host}${port ? `:${port}` : ''}`;
};

export const formLink = (formPath: string) => `${publicAppBase()}/${formPath}`;

/** WhatsApp "click to chat" with the message ready; the staff member only taps Send. */
export const whatsappUrl = (phone: string, text: string) => {
  const digits = phone.replace(/\D/g, '');
  const intl = digits.length === 10 ? `91${digits}` : digits;
  return `https://wa.me/${intl}?text=${encodeURIComponent(text)}`;
};

export const applicationApi = {
  list: (branchId: number, status?: ApplicationStatus) =>
    api.get<{ applications: ApplicationRow[]; counts: Partial<Record<ApplicationStatus, number>> }>(
      '/enquiry/applications', { params: { branch_id: branchId, status } }).then(r => r.data),
  get: (id: number) => api.get<{ application: ApplicationRow }>(`/enquiry/applications/${id}`).then(r => r.data.application),
  doc: (id: number) => api.get(`/enquiry/applications/${id}/aadhaar-doc`, { responseType: 'blob' }).then(r => r.data as Blob),
  admit: (id: number, studentId: number) =>
    api.post<{ message: string; fee_note?: string | null }>(`/enquiry/applications/${id}/admit`, { student_id: studentId }).then(r => r.data),
};

/** Hand-over to Add Student: the office opens the parent's form as a filled-in Add Student form. */
export const ADMISSION_PREFILL_KEY = 'kampusops.admissionPrefill';


/* ------------------------------------------------------------------ counselling (QR enquiry, counsellors) */
export type FieldState = 'off' | 'optional' | 'required';
export type OptionalField = 'relation' | 'aadhaar' | 'dob' | 'previous_school' | 'heard_from' | 'email' | 'address';
export interface CustomField {
  key: string; label: string; type: 'text' | 'number' | 'date' | 'select' | 'digits'; options: string[]; required: boolean;
  /** A field of the student record (Add Student): printed on the application form only, never asked on the enquiry */
  student_field?: string; length?: number;
}
export interface StudentFieldOption { key: string; label: string; kind: 'text' | 'number' | 'digits'; length?: number; short?: boolean }
export interface StudentFieldGroup { group: string; fields: StudentFieldOption[] }
export interface FormConfig {
  fields: Record<OptionalField, FieldState>;
  labels: Record<OptionalField, string>;
  heard_from_options: string[];
  custom_fields: CustomField[];
}
export interface EnquirySettingsData {
  counselling_on: boolean; application_fee: number; application_fee_type: string;
  form_return_days: number; wait_alert_minutes: number; max_parents_per_counsellor: number; print_slip_at_enquiry: boolean;
  fields: Record<OptionalField, FieldState>; heard_from_options: string[]; custom_fields: CustomField[];
}
export type VisitStatus = 'WAITING' | 'ASSIGNED' | 'IN_PROGRESS' | 'DONE' | 'LEFT';
export type VisitOutcome = 'FORM_TAKEN' | 'FORM_FILLED' | 'FORM_SUBMITTED' | 'FOLLOW_UP' | 'DECLINED';
export interface FeeRow {
  id: number; enquiry_id: number; amount: number; payment_mode: string; transaction_ref: string | null;
  status: 'HELD' | 'RECEIPTED' | 'RETURNED'; receipt_no: string | null; collected_by: string | null;
  collected_at: string | null; enquiry_no?: string | null; student_name?: string | null; form_no?: string | null;
}
export interface VisitRow {
  id: number; enquiry_id: number; visit_no: number; purpose: 'ENQUIRY' | 'SUBMIT_FORM' | 'REVISIT';
  source: 'RECEPTION' | 'QR' | 'PHONE'; status: VisitStatus; outcome: VisitOutcome | null; note: string | null;
  arrived_at: string | null; assigned_at: string | null; started_at: string | null; finished_at: string | null;
  counsellor_id: number | null; counsellor: string | null; desk: string | null; waiting_minutes: number;
  enquiry_no: string | null; student_name: string | null; guardian_name: string | null; class_name: string | null;
  contact: string | null; enquiry_status: EnquiryStatus | null; owner_id: number | null; owner: string | null;
  form_no: string | null; too_long?: boolean; fee?: FeeRow | null;
}
export const VISIT_PURPOSE_LABEL: Record<VisitRow['purpose'], string> = {
  ENQUIRY: 'New enquiry', SUBMIT_FORM: 'Bringing the form back', REVISIT: 'Came again',
};
export const VISIT_STATUS_LABEL: Record<VisitStatus, string> = {
  WAITING: 'Waiting for counsellor', ASSIGNED: 'Sent to counsellor', IN_PROGRESS: 'With counsellor', DONE: 'Done', LEFT: 'Left',
};
export const OUTCOME_TEXT: Record<VisitOutcome, string> = {
  FORM_TAKEN: 'Form given, will bring later', FORM_FILLED: 'Form given and filled', FORM_SUBMITTED: 'Filled form received',
  FOLLOW_UP: 'Will think, follow up', DECLINED: 'Not joining',
};
export interface CounsellorMe {
  state: 'AVAILABLE' | 'AWAY'; desk: string; can_take: boolean; queue: VisitRow[]; done_today: number;
  waiting_in_branch: number; fees_held: { count: number; amount: number };
  settings: { application_fee: number; form_return_days: number };
  today: string; reject_reasons: string[]; call_results: string[];
}
export interface BoardData {
  visits: VisitRow[]; counts: Record<VisitStatus, number>; wait_alert_minutes: number; can_manage: boolean;
  counsellors: { user_id: number; name: string | null; state: 'AVAILABLE' | 'AWAY'; desk: string | null; with_parents: number }[];
}
export const minutesText = (m: number) => (m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`);

export const counsellingApi = {
  settings: (branchId: number) =>
    api.get<{ settings: EnquirySettingsData; labels: Record<OptionalField, string>; can_edit: boolean;
              student_fields: StudentFieldGroup[] }>(
      '/enquiry/settings', { params: { branch_id: branchId } }).then(r => r.data),
  saveSettings: (branchId: number, settings: Partial<EnquirySettingsData>) =>
    api.put<{ message: string; settings: EnquirySettingsData }>('/enquiry/settings', { branch_id: branchId, settings }).then(r => r.data),
  qr: (branchId: number) =>
    api.get<{ token: string; form_path: string; branch_name: string; school_name?: string | null; logo_url?: string | null;
      address?: string | null; phone?: string | null }>('/enquiry/qr', { params: { branch_id: branchId } }).then(r => r.data),
  newQr: (branchId: number) =>
    api.post<{ message: string; token: string; form_path: string }>('/enquiry/qr/new', { branch_id: branchId }).then(r => r.data),
  me: (branchId: number) => api.get<CounsellorMe>('/enquiry/counsel/me', { params: { branch_id: branchId } }).then(r => r.data),
  setState: (branchId: number, state: 'AVAILABLE' | 'AWAY', desk?: string) =>
    api.post<{ message: string }>('/enquiry/counsel/state', { branch_id: branchId, state, desk }).then(r => r.data),
  start: (visitId: number) => api.post<{ message: string }>(`/enquiry/visits/${visitId}/start`).then(r => r.data),
  finish: (visitId: number, body: Record<string, unknown>) =>
    api.post<{ message: string; enquiry_status: EnquiryStatus }>(`/enquiry/visits/${visitId}/finish`, body).then(r => r.data),
  left: (visitId: number) => api.post<{ message: string }>(`/enquiry/visits/${visitId}/left`).then(r => r.data),
  assign: (visitId: number, counsellorId: number) =>
    api.post<{ message: string }>(`/enquiry/visits/${visitId}/assign`, { counsellor_id: counsellorId }).then(r => r.data),
  cameAgain: (enquiryId: number) =>
    api.post<{ message: string; visit: VisitRow }>(`/enquiry/${enquiryId}/visit`).then(r => r.data),
  board: (branchId: number) => api.get<BoardData>('/enquiry/visits/board', { params: { branch_id: branchId } }).then(r => r.data),
  fees: (branchId: number, status: FeeRow['status'] = 'HELD') =>
    api.get<{ collections: FeeRow[]; by_counsellor: { name: string; count: number; amount: number }[]; total: number }>(
      '/enquiry/fee-collections', { params: { branch_id: branchId, status } }).then(r => r.data),
  returnFee: (feeId: number, note: string) =>
    api.post<{ message: string }>(`/enquiry/fee-collections/${feeId}/return`, { note }).then(r => r.data),
};

/** The reception QR opens this address (no login). */
export const enquiryQrLink = (formPath: string) => `${publicAppBase()}/${formPath}`;
