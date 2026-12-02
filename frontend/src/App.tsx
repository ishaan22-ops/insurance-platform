import { createBrowserRouter, Navigate, RouterProvider } from "react-router";

import { AuthProvider, RequireRole } from "./auth";
import { Layout } from "./components/Layout";
import { ClaimDetail } from "./pages/ClaimDetail";
import { Claims } from "./pages/Claims";
import { Dashboard } from "./pages/Dashboard";
import { Login } from "./pages/Login";
import { NewClaim } from "./pages/NewClaim";
import { NewPolicy } from "./pages/NewPolicy";
import { Notifications } from "./pages/Notifications";
import { Policies } from "./pages/Policies";
import { PolicyDetail } from "./pages/PolicyDetail";
import { Profile } from "./pages/Profile";
import { Register } from "./pages/Register";
import { StaffClaim } from "./pages/staff/StaffClaim";
import { StaffQueue } from "./pages/staff/StaffQueue";

const router = createBrowserRouter([
  { path: "/login", element: <Login /> },
  { path: "/register", element: <Register /> },
  {
    element: <RequireRole roles={["CUSTOMER"]}><Layout /></RequireRole>,
    children: [
      { path: "/", element: <Dashboard /> },
      { path: "/policies", element: <Policies /> },
      { path: "/policies/new", element: <NewPolicy /> },
      { path: "/policies/:policyId", element: <PolicyDetail /> },
      { path: "/claims", element: <Claims /> },
      { path: "/claims/new", element: <NewClaim /> },
      { path: "/claims/:claimId", element: <ClaimDetail /> },
      { path: "/notifications", element: <Notifications /> },
      { path: "/profile", element: <Profile /> },
    ],
  },
  {
    element: <RequireRole roles={["ADJUSTER", "ADMIN"]}><Layout /></RequireRole>,
    children: [
      { path: "/staff", element: <StaffQueue /> },
      { path: "/staff/claims/:claimId", element: <StaffClaim /> },
      { path: "/staff/alerts", element: <Notifications /> },
    ],
  },
  { path: "*", element: <Navigate to="/" replace /> },
]);

export function App() {
  return (
    <AuthProvider>
      <RouterProvider router={router} />
    </AuthProvider>
  );
}
