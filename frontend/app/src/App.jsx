import React, { useCallback, useEffect, useState } from "react";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api/v1";
const ROLES = ["user", "developer", "admin"];

async function api(path, { token, ...options } = {}) {
  const headers = new Headers(options.headers || {});
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (options.body && !(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const response = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const error = await response.json();
      message = typeof error.detail === "string" ? error.detail : message;
    } catch {
      // Retain the HTTP status when the server response isn't JSON.
    }
    throw new Error(message);
  }
  if (response.status === 204) return null;
  return response;
}

function ErrorBanner({ message, onClose }) {
  if (!message) return null;
  return <div className="notice error" role="alert">{message}<button aria-label="Dismiss error" onClick={onClose}>×</button></div>;
}

function Icon({ name, size = 18 }) {
  const paths = {
    overview: <><rect x="3" y="3" width="7" height="7" rx="1.5" /><rect x="14" y="3" width="7" height="5" rx="1.5" /><rect x="14" y="12" width="7" height="9" rx="1.5" /><rect x="3" y="14" width="7" height="7" rx="1.5" /></>,
    projects: <><path d="M3 7.5A2.5 2.5 0 0 1 5.5 5H10l2 2h6.5A2.5 2.5 0 0 1 21 9.5v8a2.5 2.5 0 0 1-2.5 2.5h-13A2.5 2.5 0 0 1 3 17.5z" /><path d="M3 10h18" /></>,
    review: <><path d="m8 12 3 3 5-6" /><path d="M12 22a10 10 0 1 0-10-10 10 10 0 0 0 10 10Z" /></>,
    history: <><path d="M3 12a9 9 0 1 0 2.6-6.4L3 8" /><path d="M3 3v5h5" /><path d="M12 7v5l3 2" /></>,
    support: <><path d="M21 11.5a8.4 8.4 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.4 8.4 0 0 1-3.8-.9L3 21l1.9-5.7a8.4 8.4 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.4 8.4 0 0 1 3.8-.9h.5a8.5 8.5 0 0 1 8 8z" /></>,
    admin: <><path d="M12 22s8-4 8-11V5l-8-3-8 3v6c0 7 8 11 8 11Z" /><path d="m9 12 2 2 4-4" /></>,
    arrow: <><path d="M5 12h14" /><path d="m12 5 7 7-7 7" /></>,
    shield: <><path d="M12 22s8-4 8-11V5l-8-3-8 3v6c0 7 8 11 8 11Z" /><path d="m9 12 2 2 4-4" /></>,
    code: <><path d="m8 8-4 4 4 4" /><path d="m16 8 4 4-4 4" /><path d="m14 4-4 16" /></>,
    users: <><path d="M16 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" /><circle cx="10" cy="7" r="4" /><path d="M20 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8" /></>,
    activity: <><path d="M22 12h-4l-3 9L9 3l-3 9H2" /></>,
    logout: <><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" /><path d="m16 17 5-5-5-5M21 12H9" /></>,
    file: <><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" /><path d="M14 2v6h6M8 13h8M8 17h8" /></>,
    download: <><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" /><path d="m7 10 5 5 5-5M12 15V3" /></>
  };
  return <svg className="icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name] || paths.shield}</svg>;
}

function AuthScreen({ onLogin, setError }) {
  const [mode, setMode] = useState("login");
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      if (mode === "register") {
        await api("/auth/register", {
          method: "POST",
          body: JSON.stringify({
            full_name: form.get("full_name"),
            email: form.get("email"),
            password: form.get("password")
          })
        });
      }
      const response = await api("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email: form.get("email"), password: form.get("password") })
      });
      const tokens = await response.json();
      onLogin(tokens.access_token);
    } catch (error) {
      setError(error.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-page">
      <form className="auth-card" onSubmit={submit}>
        <div className="auth-brand"><span className="brand-mark"><Icon name="shield" size={22} /></span><span>AEGIS<span>REVIEW</span></span></div>
        <p className="eyebrow">APPLICATION SECURITY PLATFORM</p>
        <h1>{mode === "login" ? "Welcome back" : "Create your account"}</h1>
        <p className="muted">Find risk earlier. Ship with confidence.</p>
        {mode === "register" && <label>Full name<input name="full_name" autoComplete="name" required maxLength="255" /></label>}
        <label>Email<input name="email" type="email" autoComplete="email" required /></label>
        <label>Password<input name="password" type="password" autoComplete={mode === "login" ? "current-password" : "new-password"} minLength="8" maxLength="72" required /></label>
        <button className="primary full" disabled={busy}>{busy ? "Please wait…" : mode === "login" ? "Sign in" : "Register and sign in"}</button>
        <button className="text-button" type="button" onClick={() => setMode(mode === "login" ? "register" : "login")}>
          {mode === "login" ? "New here? Create an account" : "Already registered? Sign in"}
        </button>
        <p className="muted tiny">New accounts receive the user role. Administrator access is assigned by an existing administrator.</p>
      </form>
    </main>
  );
}

function App() {
  const [token, setToken] = useState("");
  const [user, setUser] = useState(null);
  const [dashboard, setDashboard] = useState(null);
  const [projects, setProjects] = useState([]);
  const [analyses, setAnalyses] = useState([]);
  const [tickets, setTickets] = useState([]);
  const [adminUsers, setAdminUsers] = useState([]);
  const [features, setFeatures] = useState({ ai_analysis_available: false });
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [selectedAnalysis, setSelectedAnalysis] = useState(null);
  const [section, setSection] = useState("overview");
  const isStaff = user?.role === "admin" || user?.role === "developer";
  const navigation = [
    ["overview", "Overview"],
    ["projects", "Projects"],
    ["review", "New review"],
    ["history", "Review history"],
    ["tickets", isStaff ? "Support queue" : "Support"]
  ];

  const loadData = useCallback(async (accessToken, currentUser) => {
    const [dashboardResponse, projectsResponse, analysesResponse, ticketsResponse, featuresResponse] = await Promise.all([
      api("/dashboard", { token: accessToken }),
      api("/projects", { token: accessToken }),
      api("/analyses", { token: accessToken }),
      api("/tickets", { token: accessToken }),
      api("/system/features")
    ]);
    setDashboard(await dashboardResponse.json());
    setProjects(await projectsResponse.json());
    setAnalyses(await analysesResponse.json());
    setTickets(await ticketsResponse.json());
    setFeatures(await featuresResponse.json());
    if (currentUser.role === "admin") {
      const usersResponse = await api("/admin/users", { token: accessToken });
      setAdminUsers(await usersResponse.json());
    }
  }, []);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    (async () => {
      try {
        const response = await api("/auth/me", { token });
        const currentUser = await response.json();
        if (cancelled) return;
        setUser(currentUser);
        await loadData(token, currentUser);
      } catch (loadError) {
        if (!cancelled) {
          setError(loadError.message);
          setToken("");
          setUser(null);
        }
      }
    })();
    return () => { cancelled = true; };
  }, [token, loadData]);

  async function refresh() {
    if (user && token) await loadData(token, user);
  }

  async function createProject(event) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    setBusy(true);
    try {
      await api("/projects", {
        token, method: "POST",
        body: JSON.stringify({
          name: form.get("name"),
          description: form.get("description") || null,
          language: form.get("language") || null
        })
      });
      formElement.reset();
      setNotice("Project created.");
      await refresh();
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy(false);
    }
  }

  async function runReview(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const useAI = form.get("external_processing_consent") === "on";
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const response = await api("/analyses", {
        token,
        method: "POST",
        body: JSON.stringify({
          file_name: form.get("file_name"),
          source_code: form.get("source_code"),
          project_id: form.get("project_id") || null,
          use_ai: useAI,
          external_processing_consent: useAI
        })
      });
      const result = await response.json();
      setSelectedAnalysis(result);
      setNotice("Review completed and saved to project history.");
      await refresh();
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy(false);
    }
  }

  async function createTicket(event) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    try {
      await api("/tickets", {
        token, method: "POST",
        body: JSON.stringify({ title: form.get("title"), description: form.get("description") })
      });
      formElement.reset();
      setNotice("Support ticket submitted.");
      await refresh();
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function changeTicketStatus(ticket, status) {
    try {
      await api(`/tickets/${ticket.id}`, { token, method: "PATCH", body: JSON.stringify({ status }) });
      await refresh();
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function updateUserRole(target, role) {
    try {
      const response = await api(`/admin/users/${target.id}`, { token, method: "PATCH", body: JSON.stringify({ role }) });
      const updated = await response.json();
      setAdminUsers((previous) => previous.map((item) => item.id === updated.id ? updated : item));
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function toggleUser(target) {
    try {
      const response = await api(`/admin/users/${target.id}`, {
        token, method: "PATCH", body: JSON.stringify({ is_active: !target.is_active })
      });
      const updated = await response.json();
      setAdminUsers((previous) => previous.map((item) => item.id === updated.id ? updated : item));
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function downloadReport(analysis) {
    try {
      const response = await api(`/analyses/${analysis.id}/report.pdf`, { token });
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `${analysis.file_name.replace(/\.[^.]+$/, "")}-review.pdf`;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function openAnalysis(analysis) {
    try {
      const response = await api(`/analyses/${analysis.id}`, { token });
      setSelectedAnalysis(await response.json());
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  if (!token || !user) return <><ErrorBanner message={error} onClose={() => setError("")} /><AuthScreen onLogin={setToken} setError={setError} /></>;

  const totals = dashboard?.findings_by_severity || {};
  return (
    <div className="layout">
      <aside className="sidebar">
        <a className="brand" href="#" onClick={(event) => { event.preventDefault(); setSection("overview"); }}><span className="brand-mark"><Icon name="shield" size={19} /></span><span>Aegis<span className="brand-light">Review</span><small>SECURITY CONSOLE</small></span></a>
        <p className="nav-caption">WORKSPACE</p>
        <nav aria-label="Main navigation">
          {navigation.map(([key, label]) =>
            <button key={key} className={section === key ? "nav-item active" : "nav-item"} onClick={() => setSection(key)}><Icon name={key === "tickets" ? "support" : key} /><span>{label}</span>{key === "tickets" && tickets.filter((ticket) => ticket.status === "open" || ticket.status === "in_progress").length > 0 && <span className="nav-count">{tickets.filter((ticket) => ticket.status === "open" || ticket.status === "in_progress").length}</span>}</button>
          )}
          {user.role === "admin" && <><p className="nav-caption nav-caption-admin">MANAGEMENT</p><button className={section === "admin" ? "nav-item active" : "nav-item"} onClick={() => setSection("admin")}><Icon name="admin" /><span>Administration</span></button></>}
        </nav>
        <div className="sidebar-bottom"><div className="sidebar-status"><span className="online-dot" /><span>Security checks active</span></div><div className="profile"><div className="avatar">{user.full_name.slice(0, 1).toUpperCase()}</div><div className="profile-copy"><strong>{user.full_name}</strong><small>{user.role}</small></div><button className="logout" title="Sign out" aria-label="Sign out" onClick={() => { setToken(""); setUser(null); setSelectedAnalysis(null); }}><Icon name="logout" size={17} /></button></div></div>
      </aside>

      <main className="main">
        <header className="topbar"><div className="topbar-title"><p className="eyebrow">AEGISREVIEW <span>/</span> {sectionTitle(section).toUpperCase()}</p><h1>{sectionTitle(section)}</h1></div><div className="topbar-user"><span className="topbar-date">{new Date().toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" })}</span><div className="topbar-divider" /><div className="avatar small-avatar">{user.full_name.slice(0, 1).toUpperCase()}</div><div className="topbar-identity"><strong>{user.full_name}</strong><span>{user.role}</span></div></div></header>
        <ErrorBanner message={error} onClose={() => setError("")} />
        {notice && <div className="notice success" role="status">{notice}<button aria-label="Dismiss notice" onClick={() => setNotice("")}>×</button></div>}

        {section === "overview" && <section>
          <div className="welcome"><div className="welcome-content"><span className="welcome-icon"><Icon name="shield" size={24} /></span><div><p className="eyebrow">{user.role.toUpperCase()} WORKSPACE</p><h2>{dashboard?.analyses_count ? `Welcome back, ${user.full_name.split(" ")[0]}.` : `Your security workspace is ready, ${user.full_name.split(" ")[0]}.`}</h2><p>{user.role === "admin" ? "Monitor workspace activity and manage access across your organization." : user.role === "developer" ? "Review code and keep your team's support requests moving." : "Review code, track findings, and keep project activity in one place."}</p></div></div><button className="primary" onClick={() => setSection("review")}>Start a review <Icon name="arrow" size={16} /></button><div className="welcome-glow" /></div>
          <div className="stat-grid">
            <Stat label={user.role === "admin" ? "Total projects" : "Your projects"} value={dashboard?.projects_count ?? "—"} icon="projects" tone="blue" />
            <Stat label={user.role === "admin" ? "Reviews completed" : "Code reviews"} value={dashboard?.analyses_count ?? "—"} icon="activity" tone="violet" />
            <Stat label={isStaff ? "Open support queue" : "Open support tickets"} value={dashboard?.open_tickets_count ?? "—"} icon="support" tone="amber" />
            <Stat label="Critical & high findings" value={(totals.critical || 0) + (totals.high || 0)} icon="shield" tone="rose" accent />
          </div>
          <div className="two-col">
            <section className="panel"><div className="panel-heading"><div><p className="eyebrow">LATEST ACTIVITY</p><h3>Recent reviews</h3></div><button className="text-button" onClick={() => setSection("history")}>View history <Icon name="arrow" size={14} /></button></div>
              <AnalysisList items={analyses.slice(0, 5)} onOpen={openAnalysis} onReport={downloadReport} />
            </section>
            <section className="panel severity-panel"><div className="panel-heading"><div><p className="eyebrow">RISK OVERVIEW</p><h3>Findings by severity</h3></div><span className="panel-icon"><Icon name="activity" size={17} /></span></div><div className="severity-summary">
              {["critical", "high", "medium", "low", "info"].map((severity) => { const count = totals[severity] || 0; const max = Math.max(1, ...Object.values(totals)); return <div className="severity-row" key={severity}><span className={`severity-dot ${severity}`} /><span className="severity-label">{severityLabel(severity)}</span><div className="severity-track"><span className={`severity-fill ${severity}`} style={{ width: `${count ? Math.max(5, count / max * 100) : 0}%` }} /></div><strong>{count}</strong></div>; })}
            </div><p className="chart-caption">Based on findings from your completed reviews.</p></section>
          </div>
        </section>}

        {section === "projects" && <section className="two-col project-layout">
          <form className="panel form-panel" onSubmit={createProject}><p className="eyebrow">WORKSPACE</p><h3>Create a project</h3><label>Project name<input name="name" maxLength="255" required /></label><label>Description<textarea name="description" rows="3" /></label><label>Primary language<input name="language" maxLength="50" placeholder="Python, TypeScript…" /></label><button className="primary" disabled={busy}>Create project</button></form>
          <section className="panel"><div className="panel-heading"><div><p className="eyebrow">YOUR WORK</p><h3>Projects</h3></div><span className="count-pill">{projects.length}</span></div>
            {projects.length === 0 ? <Empty text="No projects yet. Create one to group code reviews." /> : <div className="project-list">{projects.map((project) => <article className="project-card" key={project.id}><div className="project-icon"><Icon name="projects" /></div><div><strong>{project.name}</strong><p>{project.description || "No description"}{project.language ? ` · ${project.language}` : ""}</p><small><span className={`project-status ${project.status}`} />{project.status}</small></div><button className="secondary small-button" onClick={() => setSection("review")}>Review code <Icon name="arrow" size={13} /></button></article>)}</div>}
          </section>
        </section>}

        {section === "review" && <section className="two-col review-layout">
          <form className="panel form-panel" onSubmit={runReview}><p className="eyebrow">CODE ANALYSIS</p><h3>Review a source file</h3><p className="muted">The local rules check for concrete risky patterns. Results are saved without storing your full source file.</p>
            <label>File name<input name="file_name" defaultValue="example.py" maxLength="255" required /><small>Supported: Python, JavaScript/TypeScript, Java, C/C++, PHP, Ruby, Go.</small></label>
            <label>Project<select name="project_id"><option value="">No project</option>{projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}</select></label>
            {features.ai_analysis_available && <label className="consent"><input name="external_processing_consent" type="checkbox" /><span><strong>Send this source to the configured AI provider</strong><small>Optional. Source code is sent externally only when selected. The provider may retain submitted data according to its policy.</small></span></label>}
            <label>Source code<textarea className="code-input" name="source_code" rows="15" maxLength="200000" placeholder={"def query(user_input):\n    return db.execute(f\"SELECT * FROM users WHERE name = '{user_input}'\")"} required /></label>
            <button className="primary" disabled={busy}>{busy ? "Reviewing…" : "Run review"}</button>
          </form>
          {selectedAnalysis ? <AnalysisDetail analysis={selectedAnalysis} onReport={downloadReport} /> : <div className="panel blank-state"><div className="blank-icon">⌁</div><h3>Findings appear here</h3><p className="muted">Run a review to see severity, line number, evidence, and suggested fixes.</p></div>}
        </section>}

        {section === "history" && <section className="panel"><div className="panel-heading"><div><p className="eyebrow">AUDIT TRAIL</p><h3>Review history</h3></div><span className="count-pill">{analyses.length} reviews</span></div><AnalysisList items={analyses} onOpen={openAnalysis} onReport={downloadReport} /></section>}

        {section === "tickets" && <section className="two-col ticket-layout">
          <form className="panel form-panel" onSubmit={createTicket}><p className="eyebrow">SUPPORT</p><h3>Open a ticket</h3><label>Subject<input name="title" minLength="3" maxLength="255" required /></label><label>Details<textarea name="description" rows="7" minLength="10" maxLength="10000" required /></label><button className="primary">Submit ticket</button></form>
          <section className="panel"><div className="panel-heading"><div><p className="eyebrow">{isStaff ? "SUPPORT QUEUE" : "YOUR REQUESTS"}</p><h3>Tickets</h3></div></div>
            {tickets.length === 0 ? <Empty text="No support tickets to show." /> : <div className="ticket-list">{tickets.map((ticket) => <article className="ticket-card" key={ticket.id}><div><span className={`status-pill ${ticket.status}`}>{ticket.status.replace("_", " ")}</span><h4>{ticket.title}</h4><p>{ticket.description}</p><small>Opened {new Date(ticket.created_at).toLocaleDateString()}</small></div>{isStaff && <select aria-label={`Update status for ${ticket.title}`} value={ticket.status} onChange={(event) => changeTicketStatus(ticket, event.target.value)}><option value="open">Open</option><option value="in_progress">In progress</option><option value="resolved">Resolved</option><option value="closed">Closed</option></select>}</article>)}</div>}
          </section>
        </section>}

        {section === "admin" && user.role === "admin" && <section>
          <div className="stat-grid">
            <Stat label="Registered users" value={adminUsers.length} icon="users" tone="blue" />
            <Stat label="Projects (all users)" value={dashboard?.projects_count ?? "—"} icon="projects" tone="green" />
            <Stat label="Reviews (all users)" value={dashboard?.analyses_count ?? "—"} icon="activity" tone="violet" />
            <Stat label="Open support tickets" value={dashboard?.open_tickets_count ?? "—"} icon="support" tone="amber" />
          </div>
          <section className="panel"><div className="panel-heading"><div><p className="eyebrow">ACCESS CONTROL</p><h3>Users and roles</h3><p className="panel-subtitle">Manage workspace permissions and account access.</p></div><span className="count-pill"><Icon name="users" size={13} /> {adminUsers.length} accounts</span></div>
            <div className="user-table-wrap"><table><thead><tr><th>User</th><th>Email</th><th>Role</th><th>Access</th></tr></thead><tbody>{adminUsers.map((target) => <tr key={target.id}><td><span className="table-user"><span className="avatar table-avatar">{target.full_name.slice(0, 1).toUpperCase()}</span><strong>{target.full_name}{target.id === user.id && <small className="you-tag">YOU</small>}</strong></span></td><td>{target.email}</td><td><select value={target.role} disabled={target.id === user.id} onChange={(event) => updateUserRole(target, event.target.value)} aria-label={`Role for ${target.email}`}>{ROLES.map((role) => <option key={role} value={role}>{role}</option>)}</select></td><td><button className={target.is_active ? "access-active" : "access-disabled"} disabled={target.id === user.id} onClick={() => toggleUser(target)}><span className="online-dot" />{target.is_active ? "Active" : "Disabled"}</button></td></tr>)}</tbody></table></div>
          </section>
        </section>}

        <footer className="footer">AegisReview AI <span>·</span> Findings are evidence-based signals and should be verified before remediation.</footer>
      </main>
    </div>
  );
}

function sectionTitle(section) {
  return ({ overview: "Overview", projects: "Projects", review: "New review", history: "Review history", tickets: "Support", admin: "Administration" })[section] || "AegisReview";
}

function Stat({ label, value, accent, icon = "activity", tone = "green" }) {
  return <article className={`stat-card ${accent ? "accent" : ""} tone-${tone}`}><div className="stat-top"><span>{label}</span><span className="stat-icon"><Icon name={icon} size={17} /></span></div><strong>{value}</strong><small className="stat-foot"><span className="stat-indicator" />Live workspace data</small></article>;
}

function severityLabel(value) {
  return value.charAt(0).toUpperCase() + value.slice(1);
}

function Empty({ text }) {
  return <div className="empty">{text}</div>;
}

function AnalysisList({ items, onOpen, onReport }) {
  if (items.length === 0) return <Empty text="No completed reviews yet." />;
  return <div className="analysis-list">{items.map((item) => <article className="analysis-row" key={item.id}>
    <button className="analysis-info" onClick={() => onOpen(item)}><span className="file-icon"><Icon name="code" size={17} /></span><span><strong>{item.file_name}</strong><small>{item.language} <span>·</span> {new Date(item.created_at).toLocaleString()}</small></span></button>
    <span className="finding-count"><span className={`finding-count-dot ${item.finding_count ? "has-findings" : ""}`} />{item.finding_count} findings</span><button className="secondary small-button report-button" onClick={() => onReport(item)}><Icon name="download" size={13} /> PDF</button>
  </article>)}</div>;
}

function AnalysisDetail({ analysis, onReport }) {
  const severityOrder = ["critical", "high", "medium", "low", "info"];
  return <section className="panel result-panel"><div className="panel-heading"><div><p className="eyebrow">SAVED REVIEW</p><h3>{analysis.file_name}</h3><p className="panel-subtitle">{analysis.language} <span>·</span> {analysis.engine}</p></div><button className="secondary small-button report-button" onClick={() => onReport(analysis)}><Icon name="download" size={14} /> Export PDF</button></div>
    <div className="result-summary"><div><strong>{analysis.finding_count}</strong><span>Total findings</span></div>{["critical", "high", "medium", "low"].map((level) => <div className={`result-severity ${level}`} key={level}><span>{severityLabel(level)}</span><strong>{analysis.findings.filter((finding) => finding.severity === level).length}</strong></div>)}</div>
    {analysis.findings.length === 0 ? <div className="empty">No findings matched the configured analysis checks. This is not a guarantee that the code is secure.</div> : <div className="finding-list">{analysis.findings.slice().sort((a, b) => severityOrder.indexOf(a.severity) - severityOrder.indexOf(b.severity)).map((finding) =>
      <article className="finding" key={finding.id}><div className="finding-heading"><span className={`status-pill ${finding.severity}`}>{severityLabel(finding.severity)}</span><strong>{finding.title}</strong><small>Line {finding.line_number} · {finding.rule_id} · {finding.source}</small></div><p>{finding.description}</p><pre>{finding.code_snippet}</pre><div className="fix"><strong>Suggested fix</strong><p>{finding.recommendation}</p></div></article>
    )}</div>}
  </section>;
}

export default App;
