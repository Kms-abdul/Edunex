import QRCode from 'qrcode';
import type { CustomField } from './enquiryApi';
import { BOX, BUBBLE, LayoutField, MARK, PAGE, boxX, layoutWithSkipped } from './applicationFormLayout';

export interface FormPaperInfo {
  enquiryId: number;
  enquiryNo: string;
  formNo?: string | null;
  studentName: string;
  className: string;
  academicYear: string;
  schoolName: string | null;
  branchName: string | null;
  logoUrl?: string | null;
}

const esc = (s: string) => s.replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c] as string));
const mm = (v: number) => `${v.toFixed(2)}mm`;

const fieldHtml = (f: LayoutField) => {
  const parts: string[] = [
    `<div class="lbl" style="left:${mm(f.x)};top:${mm(f.y - 4.6)}">${esc(f.label)}${f.required ? ' <b>*</b>' : ''}</div>`,
  ];
  if (f.kind === 'choice') {
    (f.choices || []).forEach((c, i) => {
      const x = f.x + i * 18;
      parts.push(`<div class="bub" style="left:${mm(x)};top:${mm(f.y + 1.6)};width:${mm(BUBBLE)};height:${mm(BUBBLE)}"></div>`);
      parts.push(`<div class="opt" style="left:${mm(x + BUBBLE + 1.2)};top:${mm(f.y + 1.4)}">${esc(c)}</div>`);
    });
  } else {
    for (let i = 0; i < (f.boxes || 0); i++) {
      parts.push(`<div class="box${f.kind === 'digits' ? ' dg' : ''}" style="left:${mm(boxX(f, i))};top:${mm(f.y)};width:${mm(BOX.w)};height:${mm(BOX.h)}"></div>`);
    }
  }
  return parts.join('');
};

/** The whole printable page as HTML. The QR code holds "EDX-APP:<enquiry id>" so a scanned page is matched without typing. */
export const applicationFormHtml = async (info: FormPaperInfo, custom: CustomField[] = []) => {
  const { fields: layout, skipped } = layoutWithSkipped(custom);
  const qr = await QRCode.toDataURL(`EDX-APP:${info.enquiryId}`, { margin: 0, width: 300, errorCorrectionLevel: 'M' });
  const corners = [[PAGE.margin - 4, 8], [PAGE.w - PAGE.margin + 4 - MARK, 8], [PAGE.margin - 4, PAGE.h - 8 - MARK], [PAGE.w - PAGE.margin + 4 - MARK, PAGE.h - 8 - MARK]]
    .map(([x, y]) => `<div class="mark" style="left:${mm(x)};top:${mm(y)}"></div>`).join('');
  const lastY = Math.max(...layout.map(f => f.y)) + 14;
  const html = `<!doctype html><html><head><meta charset="utf-8"><title>Application form ${esc(info.enquiryNo)}</title>
<style>
  @page { size: A4; margin: 0 }
  * { box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact }
  body { margin: 0; font-family: Arial, Helvetica, sans-serif; color: #111 }
  .page { position: relative; width: ${PAGE.w}mm; height: ${PAGE.h}mm; margin: 0 auto; background: #fff; overflow: hidden }
  .mark { position: absolute; width: ${MARK}mm; height: ${MARK}mm; background: #000 }
  .box { position: absolute; border: 0.3mm solid #222; background: #fff }
  .box.dg { background: #fafafa }
  .lbl { position: absolute; font-size: 8.5pt; color: #333; white-space: nowrap }
  .lbl b { color: #c00 }
  .opt { position: absolute; font-size: 9.5pt }
  .bub { position: absolute; border: 0.35mm solid #222; border-radius: 50% }
  .hdr { position: absolute; left: ${PAGE.margin}mm; right: ${PAGE.margin + 32}mm; top: 16mm }
  .hdr h1 { margin: 0; font-size: 16pt } .hdr h2 { margin: 1mm 0 0; font-size: 11pt; font-weight: normal }
  .meta { position: absolute; left: ${PAGE.margin}mm; top: 34mm; width: ${PAGE.w - 2 * PAGE.margin - 30}mm; font-size: 9.5pt;
          display: grid; grid-template-columns: repeat(3, 1fr); gap: 1.5mm 4mm; border: 0.3mm solid #999; padding: 2mm 3mm }
  .how { position: absolute; left: ${PAGE.margin}mm; top: 52mm; font-size: 8.5pt; color: #444 }
  .qr { position: absolute; right: ${PAGE.margin}mm; top: 19mm; width: 25mm; height: 25mm }
  .sign { position: absolute; left: ${PAGE.margin}mm; width: ${PAGE.w - 2 * PAGE.margin}mm; font-size: 9pt; display: flex; justify-content: space-between }
  .sign span { border-top: 0.3mm solid #333; padding-top: 1mm; width: 60mm; text-align: center }
  .office { position: absolute; left: ${PAGE.margin}mm; width: ${PAGE.w - 2 * PAGE.margin}mm; font-size: 8pt; color: #555; border-top: 0.3mm dashed #999; padding-top: 1.5mm }
  @media screen { body { background: #e5e7eb; padding: 8mm 0 } .page { box-shadow: 0 2px 10px rgba(0,0,0,.2) } }
</style></head><body><div class="page">
${corners}
<div class="hdr"><h1>${esc(info.schoolName || 'School')}</h1><h2>Application for admission · ${esc(info.branchName || '')}</h2></div>
<img class="qr" src="${qr}" alt="">
<div class="meta">
  <div>Enquiry no: <b>${esc(info.enquiryNo)}</b></div>
  <div>Form no: <b>${esc(info.formNo || '________')}</b></div>
  <div>Year: <b>${esc(info.academicYear)}</b></div>
  <div>Student: <b>${esc(info.studentName)}</b></div>
  <div>Class: <b>${esc(info.className)}</b></div>
  <div>Date: ____ / ____ / ________</div>
</div>
<div class="how">Write in CAPITAL letters, one letter in each box, with a black or blue pen. Leave a box empty for a space. Fill the circle fully: ●</div>
${layout.map(fieldHtml).join('')}
<div class="sign" style="top:${mm(Math.min(lastY + 8, PAGE.h - 36))}"><span>Signature of parent</span><span>Signature of counsellor</span></div>
<div class="office" style="top:${mm(PAGE.h - 22)}">For office use · Admission no: ____________ · Section: ______ · Entered by: ____________ · Fee receipt no: ____________</div>
</div><script>window.onload=function(){setTimeout(function(){window.print()},200)}</script></body></html>`;
  return { html, skipped };
};

/** Opens the box-style application form in a new window and prints it. Returns questions that did not fit. */
export const printApplicationForm = async (info: FormPaperInfo, custom: CustomField[] = []) => {
  const { html, skipped } = await applicationFormHtml(info, custom);
  const w = window.open('', '_blank', 'noopener,width=900,height=1100');
  if (!w) throw new Error('Allow pop-ups to print the form.');
  w.document.write(html);
  w.document.close();
  return skipped;
};
