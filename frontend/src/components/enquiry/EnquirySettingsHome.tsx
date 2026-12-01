import React, { useState } from 'react';
import { ChevronRight, Gift, ListChecks, QrCode, SlidersHorizontal, Wallet } from 'lucide-react';
import { Alert } from '../ui';
import type { EnquiryOptions } from './enquiryApi';
import EnquirySettings from './EnquirySettings';
import SchemesSetup from './SchemesSetup';
import DropdownSettings from './DropdownSettings';

type Section = 'qr' | 'fees' | 'questions' | 'schemes' | 'lists';
const SECTIONS: { id: Section; label: string; hint: string; icon: React.ReactNode }[] = [
  { id: 'qr', label: 'Reception QR', hint: 'Print the QR parents scan', icon: <QrCode className="w-5 h-5" /> },
  { id: 'fees', label: 'Fees & counselling', hint: 'Application fee, counsellors, form', icon: <Wallet className="w-5 h-5" /> },
  { id: 'questions', label: 'Form questions', hint: 'What the enquiry form asks', icon: <ListChecks className="w-5 h-5" /> },
  { id: 'schemes', label: 'Schemes', hint: 'Joining offers and discounts', icon: <Gift className="w-5 h-5" /> },
  { id: 'lists', label: 'Dropdown lists', hint: 'Call results, reasons, benefits', icon: <SlidersHorizontal className="w-5 h-5" /> },
];
const KEY = 'kampusops.enquirySettingsSection';

/** Settings: one short section at a time (a list on computers, chips on phones). Same features as before. */
const EnquirySettingsHome: React.FC<{ options: EnquiryOptions; branchId: number }> = ({ options, branchId }) => {
  const [section, setSection] = useState<Section>(() => {
    try { const s = sessionStorage.getItem(KEY) as Section | null; return s && SECTIONS.some(x => x.id === s) ? s : 'qr'; } catch { return 'qr'; }
  });
  const choose = (s: Section) => { setSection(s); try { sessionStorage.setItem(KEY, s); } catch { /* ignore */ } };
  const current = SECTIONS.find(s => s.id === section)!;

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-[260px_1fr] lg:gap-6">
      {/* Phones: chips that swipe. Computers: a list on the left. */}
      <nav aria-label="Settings sections" className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1 lg:mx-0 lg:block lg:space-y-1 lg:px-0">
        {SECTIONS.map(s => {
          const active = s.id === section;
          return (
            <button key={s.id} type="button" aria-current={active ? 'page' : undefined} onClick={() => choose(s.id)}
              className={`shrink-0 whitespace-nowrap rounded-full border px-4 min-h-[44px] text-sm font-medium lg:flex lg:w-full lg:items-center lg:gap-3 lg:rounded-xl lg:border-transparent lg:px-3 lg:py-2.5 lg:text-left
                ${active ? 'border-brand-300 bg-brand-50 text-brand-800 lg:bg-white lg:shadow-sm lg:ring-1 lg:ring-brand-200' : 'border-slate-200 bg-white text-slate-700 lg:bg-transparent hover:lg:bg-white'}`}>
              <span className={`hidden lg:inline-flex ${active ? 'text-brand-600' : 'text-slate-400'}`}>{s.icon}</span>
              <span className="lg:flex-1">
                <span className="block">{s.label}</span>
                <span className="hidden text-xs font-normal text-slate-500 lg:block">{s.hint}</span>
              </span>
              <ChevronRight className={`hidden w-4 h-4 lg:block ${active ? 'text-brand-500' : 'text-slate-300'}`} />
            </button>
          );
        })}
      </nav>

      <div className="min-w-0 space-y-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">{current.label}</h2>
          <p className="text-sm text-slate-500">{current.hint}</p>
        </div>
        {(section === 'qr' || section === 'fees' || section === 'questions') && (
          <EnquirySettings key={`${section}-${branchId}`} options={options} branchId={branchId} part={section} />
        )}
        {section === 'schemes' && <SchemesSetup key={`sch-${branchId}`} options={options} branchId={branchId} showLists={false} />}
        {section === 'lists' && (options.can_manage_schemes
          ? <DropdownSettings branchId={branchId} onChanged={() => { /* lists are read fresh by each screen */ }} />
          : <Alert tone="info">Only the admin can change these lists.</Alert>)}
      </div>
    </div>
  );
};

export default EnquirySettingsHome;
