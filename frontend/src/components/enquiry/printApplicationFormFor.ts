import { notify } from '../ui';
import { counsellingApi, enquiryApi, errorText } from './enquiryApi';
import { printApplicationForm } from './printApplicationForm';

/** Loads the enquiry + the school's own questions, then prints the box-style application form. */
export const printEnquiryApplicationForm = async (enquiryId: number, branchId: number) => {
  try {
    const [e, s] = await Promise.all([enquiryApi.get(enquiryId), counsellingApi.settings(branchId)]);
    const h = e.print?.header;
    const skipped = await printApplicationForm({
      enquiryId: e.id, enquiryNo: e.enquiry_no, formNo: e.form_no,
      studentName: e.student_name, className: e.class_name, academicYear: e.academic_year,
      schoolName: h?.school_name || null, branchName: h?.branch_name || e.branch_name, logoUrl: h?.logo_url,
    }, s.settings.custom_fields);
    if (skipped.length) notify.warning(`Not enough room on the page for: ${skipped.join(', ')}.`);
  } catch (err: any) {
    notify.error(err?.message?.startsWith('Allow') ? err.message : errorText(err));
  }
};
