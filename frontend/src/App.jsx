import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth.jsx";
import LoginPage from "./pages/LoginPage.jsx";
import ChangePasswordPage from "./pages/ChangePasswordPage.jsx";
import EmployeeDashboard from "./pages/EmployeeDashboard.jsx";
import AdminDashboard from "./pages/AdminDashboard.jsx";
import { Spinner } from "./components/ui.jsx";

function Protected({ role, children }) {
  const { user, ready } = useAuth();
  if (!ready) return <Spinner full />;
  if (!user) return <Navigate to={role === "admin" ? "/admin/login" : "/login"} replace />;
  if (user.role !== role) return <Navigate to={user.role === "admin" ? "/admin" : "/"} replace />;
  if (user.mustChangePassword) return <Navigate to="/change-password" replace />;
  return children;
}

function GuestOnly({ children }) {
  const { user, ready } = useAuth();
  if (!ready) return <Spinner full />;
  if (user) return <Navigate to={user.mustChangePassword ? "/change-password" : user.role === "admin" ? "/admin" : "/"} replace />;
  return children;
}

function NeedsLogin({ children }) {
  const { user, ready } = useAuth();
  if (!ready) return <Spinner full />;
  if (!user) return <Navigate to="/login" replace />;
  return children;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<GuestOnly><LoginPage kind="employee" /></GuestOnly>} />
      <Route path="/admin/login" element={<GuestOnly><LoginPage kind="admin" /></GuestOnly>} />
      <Route path="/change-password" element={<NeedsLogin><ChangePasswordPage /></NeedsLogin>} />
      <Route path="/" element={<Protected role="employee"><EmployeeDashboard /></Protected>} />
      <Route path="/admin" element={<Protected role="admin"><AdminDashboard /></Protected>} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
