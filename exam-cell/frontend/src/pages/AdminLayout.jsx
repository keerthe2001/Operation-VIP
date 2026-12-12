import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { auth } from "../api.js";

export default function AdminLayout() {
  const nav = useNavigate();
  return (
    <div className="container admin">
      <nav className="admin-tabs no-print" aria-label="Admin">
        <NavLink to="/admin" end>Dashboard</NavLink>
        <NavLink to="/admin/allocate">Allocate</NavLink>
        <NavLink to="/admin/reports">Reports</NavLink>
        <NavLink to="/admin/data">Manage data</NavLink>
        <NavLink to="/admin/settings">Settings</NavLink>
        <button
          className="btn btn-ghost logout"
          onClick={() => {
            auth.clear();
            nav("/admin/login");
          }}
        >
          Log out
        </button>
      </nav>
      <Outlet />
    </div>
  );
}
