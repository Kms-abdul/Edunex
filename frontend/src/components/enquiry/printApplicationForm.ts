import QRCode from 'qrcode';

/** The paper layout made (and kept) by the server: every box and circle in millimetres on A4. */
export interface PaperLayout {
  version: number;
  page: { w: number; h: number; margin: number };
  marks: { x: number; y: number; size: number }[];
  qr: { x: number; y: number; size: number };
  fields: {
    key: string; label: string; kind: 'letters' | 'digits' | 'mixed' | 'choice'; required?: boolean; x: number; y: number;
    boxes?: { x: number; y: number; w: number; h: number }[];
    bubbles?: { x: number; y: number; d: number; label: string }[];
  }[];
  skipped: string[];
}
export interface FormPaper {
  print_id: number; qr_text: string; layout: PaperLayout; skipped: string[];
  info: { enquiry_no: string; form_no: string | null; student_name: string; class_name: string; academic_year: string;
    school_name: string | null; branch_name: string | null };
}

const esc = (s: string) => s.replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c] as string));
const mm = (v: number) => `${v.toFixed(2)}mm`;
const KIND_NOTE: Record<string, string> = { digits: 'numbers', mixed: 'letters and numbers' };

const fieldHtml = (f: PaperLayout['fields'][number]) => {
  const note = KIND_NOTE[f.kind] ? ` <i>(${KIND_NOTE[f.kind]})</i>` : '';
  const parts = [`<div class="lbl" style="left:${mm(f.x)};top:${mm(f.y - 4.6)}">${esc(f.label)}${f.required ? ' <b>*</b>' : ''}${f.kind === 'mixed' ? note : ''}</div>`];
  (f.bubbles || []).forEach(b => {
    parts.push(`<div class="bub" style="left:${mm(b.x)};top:${mm(b.y)};width:${mm(b.d)};height:${mm(b.d)}"></div>`);
    parts.push(`<div class="opt" style="left:${mm(b.x + b.d + 1.2)};top:${mm(b.y - 0.2)}">${esc(b.label)}</div>`);
  });
  (f.boxes || []).forEach(b => {
    parts.push(`<div class="box${f.kind === 'digits' ? ' dg' : ''}" style="left:${mm(b.x)};top:${mm(b.y)};width:${mm(b.w)};height:${mm(b.h)}"></div>`);
  });
  return parts.join('');
};

/** The printable page as HTML, drawn exactly from the server's layout (the reader uses the same one). */
export const applicationFormHtml = async (paper: FormPaper) => {
  const { layout: L, info } = paper;
  const P = L.page;
  const qr = await QRCode.toDataURL(paper.qr_text, { margin: 0, width: 300, errorCorrectionLevel: 'M' });
  const lastY = Math.max(...L.fields.map(f => f.y)) + 14;
  return `<!doctype html><html><head><meta charset="utf-8"><title>Application form ${esc(info.enquiry_no)}</title>
<style>
  @page { size: A4 portrait; margin: 0 }
  * { box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact }
  html, body { margin: 0; padding: 0 }
  body { font-family: Arial, Helvetica, sans-serif; color: #111 }
  .tip { display: none }
  @media print { html, body { width: ${P.w}mm; height: ${P.h}mm } .page { margin: 0; box-shadow: none; page-break-after: avoid } }
  .page { position: relative; width: ${P.w}mm; height: ${P.h}mm; margin: 0 auto; background: #fff; overflow: hidden }
  .mark { position: absolute; background: #000 }
  .box { position: absolute; border: 0.3mm solid #222; background: #fff }
  .box.dg { background: #fafafa }
  .lbl { position: absolute; font-size: 8.5pt; color: #333; white-space: nowrap }
  .lbl b { color: #c00 } .lbl i { color: #666 }
  .opt { position: absolute; font-size: 9.5pt }
  .bub { position: absolute; border: 0.35mm solid #222; border-radius: 50% }
  .hdr { position: absolute; left: ${P.margin}mm; right: ${P.w - L.qr.x + 4}mm; top: 16mm }
  .hdr h1 { margin: 0; font-size: 16pt } .hdr h2 { margin: 1mm 0 0; font-size: 11pt; font-weight: normal }
  .meta { position: absolute; left: ${P.margin}mm; top: 34mm; width: ${L.qr.x - P.margin - 5}mm; font-size: 9.5pt;
          display: grid; grid-template-columns: repeat(3, 1fr); gap: 1.5mm 4mm; border: 0.3mm solid #999; padding: 2mm 3mm }
  .how { position: absolute; left: ${P.margin}mm; top: 52mm; font-size: 8.5pt; color: #444 }
  .sign { position: absolute; left: ${P.margin}mm; width: ${P.w - 2 * P.margin}mm; font-size: 9pt; display: flex; justify-content: space-between }
  .sign span { border-top: 0.3mm solid #333; padding-top: 1mm; width: 60mm; text-align: center }
  .office { position: absolute; left: ${P.margin}mm; width: ${P.w - 2 * P.margin}mm; font-size: 8pt; color: #555; border-top: 0.3mm dashed #999; padding-top: 1.5mm }
  @media screen { body { background: #e5e7eb; padding: 0 0 8mm } .page { box-shadow: 0 2px 10px rgba(0,0,0,.2) }
    .tip { display: block; max-width: ${P.w}mm; margin: 0 auto 6mm; padding: 10px 14px; background: #fff7ed; border: 1px solid #fdba74;
           border-radius: 8px; font-size: 14px; line-height: 1.5 } }
</style></head><body>
<div class="tip"><b>Print settings:</b> Paper <b>A4</b> · Layout <b>Portrait</b> · Margins <b>None</b> · Scale <b>100%</b>
(turn off "Fit to page"). The four black corner squares must be printed.</div>
<div class="page">
${L.marks.map(m => `<div class="mark" style="left:${mm(m.x)};top:${mm(m.y)};width:${mm(m.size)};height:${mm(m.size)}"></div>`).join('')}
<div class="hdr"><h1>${esc(info.school_name || 'School')}</h1><h2>Application for admission · ${esc(info.branch_name || '')}</h2></div>
<img src="${qr}" alt="" style="position:absolute;left:${mm(L.qr.x)};top:${mm(L.qr.y)};width:${mm(L.qr.size)};height:${mm(L.qr.size)}">
<div class="meta">
  <div>Enquiry no: <b>${esc(info.enquiry_no)}</b></div>
  <div>Form no: <b>${esc(info.form_no || '________')}</b></div>
  <div>Year: <b>${esc(info.academic_year)}</b></div>
  <div>Student: <b>${esc(info.student_name)}</b></div>
  <div>Class: <b>${esc(info.class_name)}</b></div>
  <div>Date: ____ / ____ / ________</div>
</div>
<div class="how">Write in CAPITAL letters, one letter in each box, with a black or blue pen. Leave a box empty for a space. Fill the circle fully: ●</div>
${L.fields.map(fieldHtml).join('')}
<div class="sign" style="top:${mm(Math.min(lastY + 8, P.h - 36))}"><span>Signature of parent</span><span>Signature of counsellor</span></div>
<div class="office" style="top:${mm(P.h - 22)}">For office use · Admission no: ____________ · Section: ______ · Entered by: ____________ · Fee receipt no: ____________</div>
</div><script>window.onload=function(){setTimeout(function(){window.print()},200)}</script></body></html>`;
};

/** Writes the paper into a window opened on the click (so pop-up blockers allow it) and prints it. */
export const printApplicationForm = async (paper: FormPaper, w: Window) => {
  w.document.open();
  w.document.write(await applicationFormHtml(paper));
  w.document.close();
};

/** Open the print window straight away, on the click. */
export const openPrintWindow = () => {
  const w = window.open('', '_blank', 'width=900,height=1100');
  if (w) w.document.write('<p style="font-family:sans-serif;padding:24px">Preparing the form…</p>');
  return w;
};
