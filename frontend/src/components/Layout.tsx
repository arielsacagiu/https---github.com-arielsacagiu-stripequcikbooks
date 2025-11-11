import React from "react";
import { Link, Outlet, useLocation, useNavigate } from "react-router-dom";

const Layout: React.FC = () => {
  const loc = useLocation();
  const navigate = useNavigate();
  const logout = () => {
    localStorage.removeItem("token");
    navigate("/login");
  };
  const linkClass = (path: string) =>
    `px-3 py-2 rounded ${loc.pathname.startsWith(path) ? "bg-blue-600 text-white" : "text-gray-700"}`;
  return (
    <div className="min-h-screen bg-gray-100 flex">
      <aside className="w-56 bg-white shadow flex flex-col">
        <div className="p-4 font-bold text-xl">Stripe↔QBO</div>
        <nav className="flex-1 flex flex-col gap-1 px-2">
          <Link to="/dashboard" className={linkClass("/dashboard")}>Dashboard</Link>
          <Link to="/sync" className={linkClass("/sync")}>Sync</Link>
          <Link to="/exceptions" className={linkClass("/exceptions")}>Exceptions</Link>
          <Link to="/settings" className={linkClass("/settings")}>Settings</Link>
        </nav>
        <button onClick={logout} className="m-4 px-3 py-2 bg-red-500 text-white rounded">
          Logout
        </button>
      </aside>
      <main className="flex-1 p-6">
        <Outlet />
      </main>
    </div>
  );
};

export default Layout;
