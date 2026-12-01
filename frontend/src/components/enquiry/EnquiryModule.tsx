import React, { useEffect, useState } from 'react';
import { ClipboardList, PlusCircle, List, Gift, Phone, BarChart3, FileCheck2, Users, UserRound, Settings, DoorOpen, PhoneCall } from 'lucide-react';
import type { Page } from '../../App';
import { useAuth } from '../../contexts/AuthContext';
import { EmptyState, ErrorState, Field, LoadingState, notify } from '../ui';
import { EnquiryOptions, PrintData, enquiryApi, errorText, followupApi, yearLabel } from './enquiryApi';
import NewEnquiry, { SlipView } from './NewEnquiry';
import EnquiryList from './EnquiryList';
import SchemesSetup from './SchemesSetup';
import CallsList from './CallsList';
import EnquiryDashboard from './EnquiryDashboard';
import EnquiryHistory from './EnquiryHistory';
import ApplicationsList from './ApplicationsList';
import CounsellorDesk from './CounsellorDesk';
import VisitorsBoard from './VisitorsBoard';
import EnquirySettings from './EnquirySettings';

type Tab = 'new' | 'desk' | 'visitors' | 'calls' | 'list' | 'applications' | 'dashboard' | 'schemes';
const BRANCH_KEY = 'kampusops.enquiryBranch';

/**
 * Admission enquiry (front office).
 * New enquiry → Save & Print slip for the parent; list to find and reprint; schemes set up by the admin.
 */
const EnquiryModule: React.FC<{ navigateTo?: (page: Page) => void }> = ({ navigateTo }) => {
  const { hasPermission } = useAuth();
  const canEnquiry = hasPermission('administration.enquiry.enquiry', 'read');
  const canSchemes = hasPermission('administration.enquiry.schemes', 'read');
  const canCalls = hasPermission('administration.enquiry.followup', 'read');
  const canCallWrite = hasPermission('administration.enquiry.followup', 'write');
  const canDashboard = hasPermission('administration.enquiry.dashboard', 'read');
  const canCounsel = hasPermission('administration.enquiry.counsel', 'read');

  // Dashboard first: the module opens on it
  const tabs = ([
    canDashboard && { id: 'dashboard', label: 'Dashboard', short: 'Dashboard', icon: <BarChart3 className="w-4 h-4" /> },
    canCounsel && { id: 'desk', label: 'My parents', short: 'My parents', icon: <UserRound className="w-4 h-4" /> },
    canEnquiry && { id: 'new', label: 'New enquiry', short: 'New', icon: <PlusCircle className="w-4 h-4" /> },
    (canEnquiry || canDashboard) && { id: 'visitors', label: 'Visitors today', short: 'Visitors', icon: <Users className="w-4 h-4" /> },
    canCalls && { id: 'calls', label: 'Calls', short: 'Calls', icon: <Phone className="w-4 h-4" /> },
    canEnquiry && { id: 'list', label: 'Enquiry list', short: 'Enquiries', icon: <List className="w-4 h-4" /> },
    (canEnquiry || canCalls) && { id: 'applications', label: 'Admission forms', short: 'Forms', icon: <FileCheck2 className="w-4 h-4" /> },
    canSchemes && { id: 'schemes', label: 'Settings', short: 'Settings', icon: <Gift className="w-4 h-4" /> },
  ].filter(Boolean)) as { id: Tab; label: string; short: string; icon: React.ReactNode }[];

  // A counsellor who does not take enquiries starts on "My parents" (and sees it first)
  const counsellorOnly = canCounsel && !hasPermission('administration.enquiry.enquiry', 'write');
  // Four main sections; the screens sit inside them
  const groups = ([
    { id: 'home', label: 'Dashboard', icon: <BarChart3 className="w-5 h-5" />, tabs: ['dashboard'] },
    { id: 'frontdesk', label: 'Front desk', icon: <DoorOpen className="w-5 h-5" />, tabs: counsellorOnly ? ['desk', 'new', 'visitors'] : ['new', 'visitors', 'desk'] },
    { id: 'followup', label: 'Follow-up', icon: <PhoneCall className="w-5 h-5" />, tabs: ['calls', 'list', 'applications'] },
    { id: 'settings', label: 'Settings', icon: <Settings className="w-5 h-5" />, tabs: ['schemes'] },
  ] as { id: string; label: string; icon: React.ReactNode; tabs: Tab[] }[])
    .map(g => ({ ...g, tabs: g.tabs.filter(id => tabs.some(t => t.id === id)) }))
    .filter(g => g.tabs.length > 0);
  const groupOf = (id: Tab) => groups.find(g => g.tabs.includes(id));
  const firstOf = (g: { id: string; tabs: Tab[] }) => (g.id === 'frontdesk' && counsellorOnly && g.tabs.includes('desk') ? 'desk' : g.tabs[0]);
  // Open on the Dashboard for those who can see it, else the first section
  const [tab, setTab] = useState<Tab>((groups[0] ? firstOf(groups[0]) : 'new') as Tab);
  const [lastInGroup, setLastInGroup] = useState<Record<string, Tab>>({});
  const goTab = (id: Tab) => {
    setOpened(null); setTab(id);
    const g = groupOf(id);
    if (g) setLastInGroup(m => ({ ...m, [g.id]: id }));
  };
  const [options, setOptions] = useState<EnquiryOptions | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [branchId, setBranchId] = useState<number | null>(null);
  // An opened enquiry shows its details + history; showSlip switches to the printable paper
  const [opened, setOpened] = useState<{ id: number; data: PrintData; year: string; printedAt: string | null; showSlip: boolean } | null>(null);
  const [reload, setReload] = useState(0);
  const [callsDue, setCallsDue] = useState(0);


  useEffect(() => {
    setError(null);
    enquiryApi.options().then(o => {
      setOptions(o);
      let saved: number | null = null;
      try { saved = Number(sessionStorage.getItem(BRANCH_KEY)) || null; } catch { /* ignore */ }
      const pick = o.current_branch_id || (saved && o.branches.some(b => b.id === saved) ? saved : null)
        || (o.branches.length === 1 ? o.branches[0].id : null);
      setBranchId(pick);
    }).catch(err => setError(errorText(err)));
  }, [reload]);

  const chooseBranch = (id: number | null) => {
    setBranchId(id);
    try { if (id) sessionStorage.setItem(BRANCH_KEY, String(id)); } catch { /* ignore */ }
  };

  const openEnquiry = async (id: number, printNow = false) => {
    try {
      const e = await enquiryApi.get(id);
      if (e.print) setOpened({ id: e.id, data: e.print, year: e.academic_year, printedAt: e.printed_at || null, showSlip: printNow });
    } catch (err) {
      notify.error(errorText(err));
    }
  };

  // Badge on the Calls tab: calls due now (late + today)
  useEffect(() => {
    if (!branchId || !canCalls) return;
    followupApi.calls(branchId, 'due', false).then(d => setCallsDue(d.counts.overdue + d.counts.today)).catch(() => { /* badge only */ });
  }, [branchId, canCalls, tab, opened]);

  const headerBranchChosen = !!options?.current_branch_id;

  let body: React.ReactNode;
  if (!tabs.length) {
    body = <div className="card"><EmptyState title="No access" description="You do not have access to enquiries. Ask your school admin." /></div>;
  } else if (error) {
    body = <ErrorState message={error} onRetry={() => setReload(n => n + 1)} />;
  } else if (!options) {
    body = <LoadingState />;
  } else if (!options.academic_years.length) {
    body = <div className="card"><EmptyState title="No academic year set up" description="Ask the admin to add the academic year first." /></div>;
  } else if (!branchId) {
    body = <div className="card"><EmptyState title="Choose a branch" description="Choose the branch above to start." /></div>;
  } else if (opened) {
    body = (
      <div className="space-y-4">
        {opened.showSlip ? (
          <SlipView key={opened.id} enquiryId={opened.id} data={opened.data} yearName={yearLabel(options.academic_years, opened.year)}
            title={`Enquiry ${opened.data.enquiry_no}`} printedAt={opened.printedAt}
            onBack={() => setOpened({ ...opened, showSlip: false })} />
        ) : (
          <EnquiryHistory key={`h-${opened.id}`} enquiryId={opened.id} branchId={branchId}
            onPrint={() => setOpened({ ...opened, showSlip: true })} onBack={() => setOpened(null)} />
        )}
      </div>
    );
  } else if (tab === 'desk') {
    body = <CounsellorDesk key={`desk-${branchId}`} branchId={branchId} onOpen={id => openEnquiry(id)} />;
  } else if (tab === 'visitors') {
    body = <VisitorsBoard key={`vis-${branchId}`} branchId={branchId} onOpen={id => openEnquiry(id)} />;
  } else if (tab === 'new') {
    body = <NewEnquiry key={branchId} options={options} branchId={branchId} onOpenEnquiry={openEnquiry} />;
  } else if (tab === 'calls') {
    body = <CallsList key={`calls-${branchId}`} branchId={branchId} canCall={canCallWrite} onOpen={openEnquiry} onCountChange={setCallsDue} />;
  } else if (tab === 'dashboard') {
    body = <EnquiryDashboard key={`dash-${branchId}`} branchId={branchId} onGoToCalls={canCalls ? () => goTab('calls') : undefined}
      onGoToVisitors={() => goTab('visitors')} />;
  } else if (tab === 'applications') {
    body = <ApplicationsList key={`apps-${branchId}`} branchId={branchId} navigateTo={navigateTo} />;
  } else if (tab === 'list') {
    body = <EnquiryList key={`list-${branchId}`} options={options} branchId={branchId} onOpen={openEnquiry} />;
  } else {
    body = (
      <div className="space-y-6">
        <EnquirySettings key={`set-${branchId}`} options={options} branchId={branchId} />
        <SchemesSetup key={branchId} options={options} branchId={branchId} />
      </div>
    );
  }

  return (
    <div className="min-h-full bg-surface-muted flex flex-col">
      <div className="no-print bg-white border-b border-slate-200">
        <div className="w-full max-w-[1600px] mx-auto px-4 sm:px-6 pt-4 sm:pt-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h1 className="flex items-center gap-2 text-lg sm:text-2xl font-bold text-slate-900 tracking-tight">
              <ClipboardList className="w-6 h-6 text-brand-600" />
              Admission Enquiry
            </h1>
            {options && !headerBranchChosen && options.branches.length > 1 && (
              <Field label="Branch" htmlFor="enq-branch" className="w-full sm:w-64">
                <select id="enq-branch" className="input" value={branchId ?? ''} onChange={e => chooseBranch(Number(e.target.value) || null)}>
                  <option value="">Choose branch</option>
                  {options.branches.map(b => <option key={b.id} value={b.id}>{b.name}</option>)}
                </select>
              </Field>
            )}
          </div>
          {groups.length > 0 && (
            <>
              <nav aria-label="Enquiry sections" className={`mt-2 pb-2 sm:pb-0 grid gap-1 sm:-mx-1 sm:flex ${groups.length >= 4 ? 'grid-cols-4' : groups.length === 3 ? 'grid-cols-3' : 'grid-cols-2'}`}>
                {groups.map(g => {
                  const active = !!groupOf(tab) && groupOf(tab)!.id === g.id && !opened;
                  const due = g.tabs.includes('calls') && callsDue > 0;
                  return (
                    <button key={g.id} type="button" aria-current={active ? 'page' : undefined}
                      onClick={() => goTab(lastInGroup[g.id] || firstOf(g))}
                      className={`relative min-h-[56px] sm:min-h-[48px] px-1 sm:px-4 flex flex-col sm:flex-row items-center justify-center gap-0.5 sm:gap-2 rounded-lg sm:rounded-none whitespace-nowrap text-xs sm:text-[15px] font-semibold transition-colors
                        ${active ? 'text-brand-700 bg-brand-50 sm:bg-transparent' : 'text-slate-500 hover:text-slate-900'}`}>
                      <span className={active ? 'text-brand-600' : 'text-slate-400'}>{g.icon}</span>
                      <span className="leading-tight">{g.label}</span>
                      {due && (
                        <span className="absolute right-1 top-1 sm:static rounded-full bg-red-100 px-1.5 text-[10px] sm:text-xs font-semibold text-red-700 tabular-nums">{callsDue}</span>
                      )}
                      <span className={`hidden sm:block absolute inset-x-2 bottom-0 h-0.5 rounded-full ${active ? 'bg-brand-600' : 'bg-transparent'}`} />
                    </button>
                  );
                })}
              </nav>
              {/* Screens inside the chosen section (only when there is more than one) */}
              {(() => {
                const g = groupOf(tab);
                if (!g || g.tabs.length < 2) return null;
                return (
                  <nav aria-label={`${g.label} screens`} className="-mx-4 flex gap-2 overflow-x-auto border-t border-slate-100 px-4 py-2 sm:mx-0 sm:px-0">
                    {g.tabs.map(id => {
                      const t = tabs.find(x => x.id === id)!;
                      const active = tab === id && !opened;
                      return (
                        <button key={id} type="button" aria-current={active ? 'page' : undefined} onClick={() => goTab(id)}
                          className={`min-h-[40px] shrink-0 inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-3.5 text-sm font-medium
                            ${active ? 'border-brand-300 bg-brand-50 text-brand-800' : 'border-slate-200 bg-white text-slate-600 hover:text-slate-900'}`}>
                          {t.icon}<span className="sm:hidden">{t.short}</span><span className="hidden sm:inline">{t.label}</span>
                          {id === 'calls' && callsDue > 0 && (
                            <span className="rounded-full bg-red-100 px-1.5 text-xs font-semibold text-red-700 tabular-nums">{callsDue}</span>
                          )}
                        </button>
                      );
                    })}
                  </nav>
                );
              })()}
            </>
          )}
        </div>
      </div>
      {/* Extra room at the bottom on phones so the last item is not hidden behind the bottom tab bar */}
      <div className="flex-1 w-full max-w-[1600px] mx-auto p-4 sm:p-6 pb-28 md:pb-6">{body}</div>
    </div>
  );
};

export default EnquiryModule;
