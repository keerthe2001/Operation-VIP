import { useState } from "react";
import { Link, NavLink, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { auth, useSettings } from "./api.js";
import { Crest } from "./components.jsx";
import Home from "./pages/Home.jsx";
import StudentPortal from "./pages/StudentPortal.jsx";
import FacultyPortal from "./pages/FacultyPortal.jsx";
import Login from "./pages/Login.jsx";
import AdminLayout from "./pages/AdminLayout.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import Allocate from "./pages/Allocate.jsx";
import Reports from "./pages/Reports.jsx";
import ManageData from "./pages/ManageData.jsx";
import Settings from "./pages/Settings.jsx";

function Header() {
  const [open, setOpen] = useState(false);
  useLocation(); // re-render on navigation so the admin link reflects login state
  const close = () => setOpen(false);
  const s = useSettings();
  return (
    <header className="site-header no-print">
      <div className="container header-inner">
        <Link to="/" className="brand" onClick={close}>
          <Crest />
          <span>
            <strong>{s.college_name}</strong>
            <small>{s.exam_cell_name}</small>
          </span>
        </Link>
        <button className="menu-btn" aria-label="Menu" aria-expanded={open} onClick={() => setOpen(!open)}>
          <span />
          <span />
          <span />
        </button>
        <nav className={open ? "main-nav open" : "main-nav"}>
          <NavLink to="/" end onClick={close}>Home</NavLink>
          <NavLink to="/student" onClick={close}>Student</NavLink>
          <NavLink to="/faculty" onClick={close}>Faculty</NavLink>
          <NavLink to="/admin" className="nav-cta" onClick={close}>
            {auth.token ? "Admin panel" : "Admin login"}
          </NavLink>
        </nav>
      </div>
    </header>
  );
}

function RequireAdmin({ children }) {
  return auth.token ? children : <Navigate to="/admin/login" replace />;
}

function Footer() {
  const s = useSettings();
  return (
    <footer className="site-footer no-print">
      <div className="container">
        © {new Date().getFullYear()} {s.college_name} · {s.exam_cell_name}
        {s.contact && <> · {s.contact}</>}
      </div>
    </footer>
  );
}

export default function App() {
  return (
    <div className="app">
      <Header />
      <main>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/student" element={<StudentPortal />} />
          <Route path="/faculty" element={<FacultyPortal />} />
          <Route path="/admin/login" element={<Login />} />
          <Route
            path="/admin"
            element={
              <RequireAdmin>
                <AdminLayout />
              </RequireAdmin>
            }
          >
            <Route index element={<Dashboard />} />
            <Route path="allocate" element={<Allocate />} />
            <Route path="reports" element={<Reports />} />
            <Route path="data" element={<ManageData />} />
            <Route path="settings" element={<Settings />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
      <Footer />
    </div>
  );
}
