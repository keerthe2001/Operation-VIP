import { useState } from "react";

export function Alert({ kind = "info", children, onClose }) {
  if (!children) return null;
  return (
    <div className={`alert alert-${kind}`} role={kind === "error" ? "alert" : "status"}>
      <div>{children}</div>
      {onClose && (
        <button className="alert-x" onClick={onClose} aria-label="Dismiss">
          ×
        </button>
      )}
    </div>
  );
}

export function DeptTag({ dept }) {
  return <span className={`tag tag-${dept.toLowerCase()}`}>{dept}</span>;
}

export function Empty({ title, children }) {
  return (
    <div className="empty">
      <strong>{title}</strong>
      {children && <p>{children}</p>}
    </div>
  );
}

/** A search box with a button; calls onSearch(value). */
export function SearchBox({ label, placeholder, onSearch, loading, initial = "" }) {
  const [value, setValue] = useState(initial);
  return (
    <form
      className="search-box"
      onSubmit={(e) => {
        e.preventDefault();
        if (value.trim()) onSearch(value.trim());
      }}
    >
      <label className="sr-only" htmlFor="lookup">
        {label}
      </label>
      <input
        id="lookup"
        value={value}
        onChange={(e) => setValue(e.target.value)}
        placeholder={placeholder}
        autoComplete="off"
        autoCapitalize="characters"
        spellCheck={false}
      />
      <button className="btn btn-primary" disabled={loading || !value.trim()}>
        {loading ? "Searching…" : "Search"}
      </button>
    </form>
  );
}

export function Crest({ size = 40 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <rect width="64" height="64" rx="14" fill="#13294b" />
      <path d="M32 12 52 22v4H12v-4z" fill="#c8962e" />
      <path d="M16 29h6v16h-6zM29 29h6v16h-6zM42 29h6v16h-6zM12 48h40v5H12z" fill="#fff" />
    </svg>
  );
}
