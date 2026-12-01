import api from '../../api';
import { notify } from '../ui';
import { errorText } from './enquiryApi';
import { FormPaper, openPrintWindow, printApplicationForm } from './printApplicationForm';

/** Makes a new printed paper on the server (its layout is kept for reading it back), then prints it. */
export const printEnquiryApplicationForm = async (enquiryId: number, _branchId?: number) => {
  const w = openPrintWindow();
  if (!w) { notify.error('Allow pop-ups for this site to print the form.'); return; }
  try {
    const paper = (await api.post<FormPaper>(`/enquiry/${enquiryId}/form-paper`)).data;
    await printApplicationForm(paper, w);
    if (paper.skipped.length) notify.warning(`Not enough room on the page for: ${paper.skipped.join(', ')}.`);
  } catch (err) {
    w.close();
    notify.error(errorText(err));
  }
};
