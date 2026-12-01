import React, { Suspense, lazy } from "react";
import Login from "./components/Login";
import { LoadingState } from "./components/ui/States";

// The signed-in shell is code-split so the login screen loads fast.
const Dashboard = lazy(() => import("./components/Dashboard"));
import { AuthProvider, useAuth } from "./contexts/AuthContext";

export type Page =
  | "dashboard"
  | "profile"
  | "fee"
  | "fee-type"
  | "class-fee-structure"
  | "assign-special-fee"
  | "fee-installments"
  | "take-fee"
  | "administration"
  | "academic"
  | "academics"
  | "timetable"
  | "online-class"
  | "setup"
  | "classes-management"
  | "student-attendance"
  | "student-administration"
  | "concession-master"
  | "student-concession"
  | "update-student-fee-structure"
  | "update-rebate-date"
  | "delete-fee-receipt"
  | "staffsupport"
  | "create-student"
  | "import-student-data"
  | "fee-reports"
  | "attendance-report"
  | "configuration"
  | "document-administration"
  | "student-document-management"
  | "document-management"
  | "user-management"
  | "role-permissions"
  | "franchise-management"
  | "school-management"
  | "control-panel"
  | "petty-cash"
  | "petty-cash-report"
  | "deleted-receipts"
  | "fee-concession-report"
  | "adjust-fee-report"
  | 'sms-center'
  | 'enquiry'
  | 'fund-allocation'
  | 'month-wise-ledger'
  | 'petty-cash-approval'
  | 'hr-management'
  | 'hr-departments'
  | 'hr-designations'
  | 'hr-shifts'
  | 'hr-staff-master'
  | 'hr-staff-categories'
  | 'hr-staff-statuses'
  | 'hr-staff-document-types'
  | 'hr-biometric-devices'
  | 'hr-biometric-mapping'
  | 'hr-attendance-summary'
  | 'hr-punch-log'
  | 'hr-staff-directory'
  | 'hr-staff-profile-list'
  | 'hr-staff-update-list'
  | 'staff-profile'
  | 'reconciliation-dashboard'
  | 'remittance-approvals'
  | 'remittance-deposit';

// Inner component that can access AuthContext
const AppInner: React.FC = () => {
  const { isAuthenticated, user, setUser, clearUser } = useAuth();
  // Determine the default landing page
  const defaultPage: Page = ['SuperAdmin', 'Admin', 'HR'].includes(user?.role || '') ? 'dashboard' : 'staff-profile';

  const handleLoginSuccess = (user: any) => {
    setUser(user);
  };

  const handleLogout = () => {
    clearUser();
  };

  return (
    <>
      {isAuthenticated ? (
        <Suspense fallback={<LoadingState label="Loading…" className="min-h-screen" />}>
          <Dashboard onLogout={handleLogout} initialPage={defaultPage} />
        </Suspense>
      ) : (
        <Login onLoginSuccess={handleLoginSuccess} />
      )}
    </>
  );
};

// Parent's online admission form (link sent on WhatsApp): opens without login
const PublicAdmissionForm = React.lazy(() => import('./components/enquiry/PublicAdmissionForm'));
const applyToken = (): string | null => {
  // New links: https://school-address/?apply=<token>   Older links: .../#/apply/<token>
  const q = new URLSearchParams(window.location.search).get('apply');
  if (q && /^[A-Za-z0-9_-]{20,100}$/.test(q)) return q;
  const m = window.location.hash.match(/^#\/?apply\/([A-Za-z0-9_-]{20,100})/);
  return m ? m[1] : null;
};

// Reception QR: the parent's enquiry page (?enquire=<code>), also without login
const PublicEnquiryForm = React.lazy(() => import('./components/enquiry/PublicEnquiryForm'));
const enquireCode = (): string | null => {
  const q = new URLSearchParams(window.location.search).get('enquire');
  return q && /^[A-Za-z0-9_-]{16,60}$/.test(q) ? q : null;
};

const App: React.FC = () => {
  const enquire = enquireCode();
  if (enquire) {
    return (
      <Suspense fallback={<LoadingState label="Opening…" className="min-h-screen" />}>
        <PublicEnquiryForm code={enquire} />
      </Suspense>
    );
  }
  const token = applyToken();
  if (token) {
    return (
      <Suspense fallback={<LoadingState label="Opening the form…" className="min-h-screen" />}>
        <PublicAdmissionForm token={token} />
      </Suspense>
    );
  }
  return (
    <AuthProvider>
      <AppInner />
    </AuthProvider>
  );
};

export default App;
