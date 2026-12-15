import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, session, setUnauthorizedHandler } from "./api.js";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const navigate = useNavigate();
  const [user, setUser] = useState(null); // {role, name, employeeId?, mustChangePassword}
  const [ready, setReady] = useState(false);

  const logout = useCallback(
    (to) => {
      const role = session.role;
      session.clear();
      setUser(null);
      navigate(to || (role === "admin" ? "/admin/login" : "/login"), { replace: true });
    },
    [navigate],
  );

  useEffect(() => {
    setUnauthorizedHandler(() => {
      const role = session.role;
      setUser(null);
      navigate(role === "admin" ? "/admin/login" : "/login", { replace: true, state: { expired: true } });
    });
    if (!session.token) {
      setReady(true);
      return;
    }
    api("/auth/me")
      .then((me) => setUser(me))
      .catch(() => session.clear())
      .finally(() => setReady(true));
  }, [navigate]);

  const login = useCallback(async (kind, username, password) => {
    const data = await api(kind === "admin" ? "/auth/admin/login" : "/auth/login", {
      method: "POST",
      body: { username, password },
    });
    session.set(data.token, data.role);
    const u = { role: data.role, name: data.name, employeeId: data.employeeId, mustChangePassword: data.mustChangePassword };
    setUser(u);
    return u;
  }, []);

  const changePassword = useCallback(async (currentPassword, newPassword) => {
    const data = await api("/auth/change-password", { method: "POST", body: { currentPassword, newPassword } });
    session.set(data.token);
    setUser((u) => ({ ...u, mustChangePassword: false }));
    return data;
  }, []);

  const value = useMemo(() => ({ user, ready, login, logout, changePassword }), [user, ready, login, logout, changePassword]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);
