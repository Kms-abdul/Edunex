/**
 * Box-style application form (like bank forms): one letter or digit per box, tick circles for choices.
 *
 * Everything is placed in millimetres on an A4 page (210 x 297). The same layout is what a scanner /
 * reader uses later: the four corner squares fix the page position, the QR code says which enquiry the
 * paper belongs to, and each field's boxes are at known places, so every box can be cut out and read.
 * Keys match the Add Student form, so what is read goes straight into it.
 */
import type { CustomField } from './enquiryApi';

export const PAGE = { w: 210, h: 297, margin: 12 };
export const BOX = { w: 6, h: 7.5 };
export const BUBBLE = 4.2;
export const MARK = 7; // corner square size

export type FieldKind = 'letters' | 'digits' | 'choice';
export interface LayoutField {
  key: string;            // Add Student field name (or custom question key)
  label: string;
  kind: FieldKind;
  boxes?: number;         // letters / digits
  groups?: number[];      // digit grouping shown with small gaps, e.g. DOB [2, 2, 4]
  choices?: string[];     // choice
  required?: boolean;
  x: number; y: number;   // top-left of the first box / circle (mm)
  hint?: string;
}

interface Spec { key: string; label: string; kind: FieldKind; boxes?: number; groups?: number[]; choices?: string[];
  required?: boolean; hint?: string; half?: boolean }

const STANDARD: Spec[] = [
  { key: 'first_name', label: "Student's first name", kind: 'letters', boxes: 30, required: true },
  { key: 'last_name', label: "Student's surname", kind: 'letters', boxes: 30, required: true },
  { key: 'dob', label: 'Date of birth (DD MM YYYY)', kind: 'digits', groups: [2, 2, 4], required: true, half: true },
  { key: 'gender', label: 'Gender', kind: 'choice', choices: ['Boy', 'Girl'], required: true, half: true },
  { key: 'Adharcardno', label: "Student's Aadhaar number", kind: 'digits', groups: [4, 4, 4], required: true },
  { key: 'BloodGroup', label: 'Blood group', kind: 'choice', choices: ['A+', 'A-', 'B+', 'B-', 'O+', 'O-', 'AB+', 'AB-'] },
  { key: 'Fatherfirstname', label: "Father's name", kind: 'letters', boxes: 30, required: true },
  { key: 'FatherPhone', label: "Father's mobile", kind: 'digits', boxes: 10, required: true, half: true },
  { key: 'SecondaryPhone', label: "Mother's mobile", kind: 'digits', boxes: 10, half: true },
  { key: 'Motherfirstname', label: "Mother's name", kind: 'letters', boxes: 30, required: true },
  { key: 'address', label: 'Address (house no., street)', kind: 'letters', boxes: 30 },
  { key: 'address_2', label: 'Address (area / locality)', kind: 'letters', boxes: 30 },
  { key: 'presentCity', label: 'City / town', kind: 'letters', boxes: 15, half: true },
  { key: 'presentPin', label: 'PIN code', kind: 'digits', boxes: 6, half: true },
  { key: 'previous_school', label: 'Previous school (leave empty if first school)', kind: 'letters', boxes: 30 },
];

const ROW_H = 13.5;        // label + boxes + gap
const LAST_ROW_Y = 250;    // keep room for signatures and the office strip
const TOP = 62;            // below the header block
const HALF_X = PAGE.w / 2 + 2;

/** Builds the page layout: standard fields + the school's own questions (Enquiry settings).
 *  Questions that do not fit on the page are left out (see `skippedQuestions`). */
export const buildLayout = (custom: CustomField[] = []): LayoutField[] => layoutWithSkipped(custom).fields;

export const layoutWithSkipped = (custom: CustomField[] = []): { fields: LayoutField[]; skipped: string[] } => {
  const specs: Spec[] = [...STANDARD];
  for (const c of custom) {
    if (c.type === 'select') specs.push({ key: c.key, label: c.label, kind: 'choice', choices: c.options.slice(0, 8), required: c.required });
    else if (c.type === 'date') specs.push({ key: c.key, label: `${c.label} (DD MM YYYY)`, kind: 'digits', groups: [2, 2, 4], required: c.required, half: true });
    else if (c.type === 'number') specs.push({ key: c.key, label: c.label, kind: 'digits', boxes: 10, required: c.required, half: true });
    else specs.push({ key: c.key, label: c.label, kind: 'letters', boxes: 30, required: c.required });
  }
  const out: LayoutField[] = [];
  const skipped: string[] = [];
  let y = TOP;
  let leftHalfOpen = false;
  for (const s of specs) {
    const boxes = s.groups ? s.groups.reduce((a, b) => a + b, 0) : s.boxes;
    if (s.half && leftHalfOpen) {
      out.push({ ...s, boxes, x: HALF_X, y: y - ROW_H + 4.5 });
      leftHalfOpen = false;
      continue;
    }
    if (y + 4.5 > LAST_ROW_Y) { skipped.push(s.label); continue; }
    out.push({ ...s, boxes, x: PAGE.margin, y: y + 4.5 });
    y += ROW_H;
    leftHalfOpen = !!s.half;
  }
  return { fields: out, skipped };
};

/** Width of a field's boxes in mm (groups get a 2 mm gap between them). */
export const fieldWidth = (f: LayoutField) => {
  if (f.kind === 'choice') return (f.choices || []).length * 18;
  const gaps = f.groups ? (f.groups.length - 1) * 2 : 0;
  return (f.boxes || 0) * BOX.w + gaps;
};

/** x position (mm) of box i, counting group gaps. */
export const boxX = (f: LayoutField, i: number) => {
  let gap = 0;
  if (f.groups) {
    let n = 0;
    for (let g = 0; g < f.groups.length; g++) {
      n += f.groups[g];
      if (i < n) break;
      gap += 2;
    }
  }
  return f.x + i * BOX.w + gap;
};
