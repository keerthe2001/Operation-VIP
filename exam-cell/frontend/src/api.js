import { useEffect, useState } from "react";

const TOKEN_KEY = "examcell_token";

export const auth = {
  get token() {
    return localStorage.getItem(TOKEN_KEY);
  },
  set(token) {
    localStorage.setItem(TOKEN_KEY, token);
  },
  clear() {
    localStorage.removeItem(TOKEN_KEY);
  },
};

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function request(method, path, { body, params, form, raw } = {}) {
  let url = `/api${path}`;
  if (params) url += `?${new URLSearchParams(params)}`;
  const headers = {};
  if (auth.token) headers.Authorization = `Bearer ${auth.token}`;
  let payload;
  if (form) payload = form;
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  const res = await fetch(url, { method, headers, body: payload });
  if (res.status === 401 && auth.token && path !== "/login") {
    auth.clear();
    window.location.assign("/admin/login");
  }
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (typeof data.detail === "string") msg = data.detail;
      else if (Array.isArray(data.detail))
        msg = data.detail.map((d) => `${d.loc?.slice(-1)[0]}: ${d.msg}`).join("; ");
    } catch {
      /* not JSON */
    }
    throw new ApiError(msg, res.status);
  }
  return raw ? res : res.json();
}

export const api = {
  get: (path, params) => request("GET", path, { params }),
  post: (path, body) => request("POST", path, { body }),
  put: (path, body) => request("PUT", path, { body }),
  del: (path, params) => request("DELETE", path, { params }),
  upload: (path, file) => {
    const form = new FormData();
    form.append("file", file);
    return request("POST", path, { form });
  },
  download: async (path, params, filename) => {
    const res = await request("GET", path, { params, raw: true });
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  },
};

export const DEPT_ORDER = ["BCA", "BCOM", "BSC"];
export const sortDepts = (depts) =>
  [...depts].sort((a, b) => {
    const ia = DEPT_ORDER.indexOf(a), ib = DEPT_ORDER.indexOf(b);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib) || a.localeCompare(b);
  });

export function fmtDate(iso) {
  if (!iso) return "";
  const d = new Date(`${iso}T00:00:00`);
  return d.toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
}

export const shiftLabel = (s) => `Shift ${s}`;

/** "13:30" -> "1:30 PM" */
export function fmtTime(t) {
  if (!t) return "";
  const [h, m] = t.split(":").map(Number);
  return `${((h + 11) % 12) + 1}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`;
}

export const timeRange = (start, end) =>
  start ? (end ? `${fmtTime(start)} – ${fmtTime(end)}` : `From ${fmtTime(start)}`) : "";

/** "Main Block · Ground floor · Room 101" */
export const place = (r) => [r.building, r.floor, `Room ${r.room_no}`].filter(Boolean).join(" · ");

/** POST JSON and save the response as a file (e.g. an Excel export). */
export async function downloadPost(path, body, filename) {
  const res = await request("POST", path, { body, raw: true });
  saveBlob(await res.blob(), filename);
}

export function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Rows to a CSV file, quoting where needed. */
export function downloadCsv(headers, rows, filename) {
  const q = (v) => {
    const s = v === null || v === undefined ? "" : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const text = [headers, ...rows].map((r) => r.map(q).join(",")).join("\n");
  saveBlob(new Blob(["﻿" + text], { type: "text/csv" }), filename);
}

// ---------- college branding (public settings) ----------

const DEFAULT_SETTINGS = {
  college_name: "SSS Jain College",
  exam_cell_name: "Exam Cell",
  tagline: "Exam room allocation & faculty duty system",
  contact: "",
  slip_note: "Bring this slip and your college ID card. Be seated 15 minutes before the exam starts.",
};
let settingsCache = DEFAULT_SETTINGS;
let settingsLoaded = null;
const listeners = new Set();

export function loadSettings(force = false) {
  if (!settingsLoaded || force) {
    settingsLoaded = request("GET", "/settings/public")
      .then((s) => {
        settingsCache = { ...DEFAULT_SETTINGS, ...s };
        listeners.forEach((fn) => fn(settingsCache));
        document.title = `${settingsCache.college_name} · ${settingsCache.exam_cell_name}`;
        return settingsCache;
      })
      .catch(() => settingsCache);
  }
  return settingsLoaded;
}

export function useSettings() {
  const [s, setS] = useState(settingsCache);
  useEffect(() => {
    listeners.add(setS);
    loadSettings();
    return () => listeners.delete(setS);
  }, []);
  return s;
}
