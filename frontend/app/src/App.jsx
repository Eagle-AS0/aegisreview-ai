import React, { useCallback, useEffect, useRef, useState } from "react";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api/v1";
const ROLES = ["user", "developer", "admin"];

let refreshInFlight = null;
let refreshInFlightToken = null;

async function responseError(response) {
  let message = `Request failed (${response.status})`;
  try {
    const error = await response.json();
    if (typeof error.detail === "string") {
      message = error.detail;
    } else if (Array.isArray(error.detail)) {
      const details = error.detail.map((item) => {
        const field = Array.isArray(item.loc) ? item.loc.filter((part) => part !== "body").join(".") : "";
        return `${field ? `${field}: ` : ""}${item.msg || "Invalid value"}`;
      });
      if (details.length) message = details.join("; ");
    }
  } catch {
    // Keep the HTTP status when the server response isn't JSON.
  }
  return new Error(message);
}

async function refreshTokens(refreshToken) {
  if (!refreshInFlight || refreshInFlightToken !== refreshToken) {
    refreshInFlightToken = refreshToken;
    refreshInFlight = (async () => {
      const response = await fetch(`${API_BASE}/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refreshToken })
      });
      if (!response.ok) throw await responseError(response);
      return response.json();
    })();
  }
  const operation = refreshInFlight;
  try {
    return await operation;
  } finally {
    if (refreshInFlight === operation) {
      refreshInFlight = null;
      refreshInFlightToken = null;
    }
  }
}

async function api(path, { token, refreshToken, getSession, onSessionChange, ...options } = {}) {
  const performRequest = (accessToken) => {
    const headers = new Headers(options.headers || {});
    if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
    if (options.body && !(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
    return fetch(`${API_BASE}${path}`, { ...options, headers });
  };
  let response = await performRequest(token);

  if (response.status === 401 && refreshToken && path !== "/auth/refresh" && path !== "/auth/logout") {
    const currentSession = getSession?.();
    try {
      if (!currentSession) throw new Error("Your session has ended. Please sign in again.");
      if (currentSession?.access_token && currentSession.access_token !== token) {
        response = await performRequest(currentSession.access_token);
      } else {
        const activeRefreshToken = currentSession.refresh_token || refreshToken;
        const tokens = await refreshTokens(activeRefreshToken);
        const latestSession = getSession?.();
        if (!latestSession) throw new Error("Your session has ended. Please sign in again.");
        if (latestSession.refresh_token !== activeRefreshToken) {
          response = await performRequest(latestSession.access_token);
        } else {
          onSessionChange?.(tokens);
          response = await performRequest(tokens.access_token);
        }
      }
    } catch (error) {
      if (getSession?.()) onSessionChange?.(null);
      throw error;
    }
    if (response.status === 401) {
      onSessionChange?.(null);
      throw new Error("Your session has expired. Please sign in again.");
    }
  }

  if (!response.ok) {
    throw await responseError(response);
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
    notifications: <><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9" /><path d="M10 21h4" /></>,
    logout: <><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" /><path d="m16 17 5-5-5-5M21 12H9" /></>,
    file: <><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" /><path d="M14 2v6h6M8 13h8M8 17h8" /></>,
    download: <><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" /><path d="m7 10 5 5 5-5M12 15V3" /></>
  };
  return <svg className="icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name] || paths.shield}</svg>;
}

function AuthScreen({ onLogin, setError, initialMode, onBack }) {
  const [mode, setMode] = useState(initialMode);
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
      onLogin(tokens);
    } catch (error) {
      setError(error.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-page">
      <form className="auth-card" onSubmit={submit}>
        {onBack && <button className="text-button auth-back" type="button" onClick={onBack}>Back to home</button>}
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

function LandingScreen({ onContinue }) {
  return <main className="landing-page">
    <header className="landing-nav">
      <a className="auth-brand" href="#" onClick={(event) => event.preventDefault()}><span className="brand-mark"><Icon name="shield" size={22} /></span><span>AEGIS<span>REVIEW</span></span></a>
      <div><button className="text-button" onClick={() => onContinue("login")}>Sign in</button><button className="primary" onClick={() => onContinue("register")}>Create account</button></div>
    </header>
    <section className="landing-hero">
      <span className="eyebrow">PROJECT SECURITY REVIEW PLATFORM</span>
      <h1>Review the whole project.<br /><span>See risk in context.</span></h1>
      <p>Upload a ZIP to inspect supported source files, dependency manifests, and security configuration. Review evidence, affected paths, and actionable fixes in one report.</p>
      <div className="landing-actions"><button className="primary" onClick={() => onContinue("register")}>Get started <Icon name="arrow" size={16} /></button><button className="secondary" onClick={() => onContinue("login")}>Sign in</button></div>
      <p className="landing-caveat">Static checks are evidence-based signals, not a guarantee of security. Project archives are inspected without executing their contents.</p>
    </section>
    <section className="landing-features">
      <article><span className="landing-feature-icon"><Icon name="projects" /></span><h2>Project-wide context</h2><p>Review supported files and configuration across a bounded project archive.</p></article>
      <article><span className="landing-feature-icon"><Icon name="shield" /></span><h2>Traceable findings</h2><p>See severity, evidence, file paths, and suggested remediation for each result.</p></article>
      <article><span className="landing-feature-icon"><Icon name="support" /></span><h2>Role-aware workspace</h2><p>Keep review history and support conversations scoped to the right account.</p></article>
    </section>
    <footer className="landing-footer">AegisReview AI · Rule-based checks do not replace a professional security assessment.</footer>
  </main>;
}

function App() {
  const [session, setSession] = useState(null);
  const [user, setUser] = useState(null);
  const [dashboard, setDashboard] = useState(null);
  const [projects, setProjects] = useState([]);
  const [analyses, setAnalyses] = useState([]);
  const [tickets, setTickets] = useState([]);
  const [adminUsers, setAdminUsers] = useState([]);
  const [adminProjects, setAdminProjects] = useState([]);
  const [adminAnalyses, setAdminAnalyses] = useState([]);
  const [activity, setActivity] = useState([]);
  const [notifications, setNotifications] = useState([]);
  const [ticketMessages, setTicketMessages] = useState([]);
  const [selectedTicketId, setSelectedTicketId] = useState("");
  const [features, setFeatures] = useState({ ai_analysis_available: false });
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [selectedAnalysis, setSelectedAnalysis] = useState(null);
  const [section, setSection] = useState("overview");
  const [projectForReview, setProjectForReview] = useState("");
  const [sourceFileName, setSourceFileName] = useState("example.py");
  const [sourceCode, setSourceCode] = useState("");
  const [authVisible, setAuthVisible] = useState(false);
  const [authMode, setAuthMode] = useState("login");
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const sessionRef = useRef(null);
  const authGeneration = useRef(0);
  const isLoggedIn = Boolean(session?.access_token);
  const isStaff = user?.role === "admin" || user?.role === "developer";
  const navigation = [
    ["overview", "Overview"],
    ["projects", "Projects"],
    ["review", "New review"],
    ["history", "Review history"],
    ["tickets", isStaff ? "Support queue" : "Support"]
  ];

  const resetWorkspace = useCallback(() => {
    setUser(null);
    setDashboard(null);
    setProjects([]);
    setAnalyses([]);
    setTickets([]);
    setAdminUsers([]);
    setAdminProjects([]);
    setAdminAnalyses([]);
    setActivity([]);
    setNotifications([]);
    setTicketMessages([]);
    setSelectedTicketId("");
    setFeatures({ ai_analysis_available: false });
    setSelectedAnalysis(null);
    setProjectForReview("");
    setSourceFileName("example.py");
    setSourceCode("");
    setSection("overview");
    setNotice("");
  }, []);

  const updateSession = useCallback((nextSession) => {
    if (!nextSession) {
      authGeneration.current += 1;
      sessionRef.current = null;
      resetWorkspace();
    } else {
      sessionRef.current = nextSession;
    }
    setSession(nextSession);
  }, [resetWorkspace]);

  const startSession = useCallback((nextSession) => {
    authGeneration.current += 1;
    resetWorkspace();
    setError("");
    updateSession(nextSession);
  }, [resetWorkspace, updateSession]);

  const request = useCallback((path, options = {}) => api(path, {
    ...options,
    token: sessionRef.current?.access_token,
    refreshToken: sessionRef.current?.refresh_token,
    getSession: () => sessionRef.current,
    onSessionChange: updateSession
  }), [updateSession]);

  const loadData = useCallback(async (currentUser, generation) => {
    const [dashboardResponse, projectsResponse, analysesResponse, ticketsResponse, featuresResponse, notificationsResponse] = await Promise.all([
      request("/dashboard"),
      request("/projects"),
      request("/analyses"),
      request("/tickets"),
      request("/system/features"),
      request("/notifications")
    ]);
    if (authGeneration.current !== generation) return;
    setDashboard(await dashboardResponse.json());
    setProjects(await projectsResponse.json());
    setAnalyses(await analysesResponse.json());
    setTickets(await ticketsResponse.json());
    setFeatures(await featuresResponse.json());
    setNotifications(await notificationsResponse.json());
    if (currentUser.role === "admin") {
      const [usersResponse, projectsAdminResponse, analysesAdminResponse, activityResponse] = await Promise.all([
        request("/admin/users"),
        request("/admin/projects"),
        request("/admin/analyses"),
        request("/admin/activity")
      ]);
      if (authGeneration.current === generation) {
        setAdminUsers(await usersResponse.json());
        setAdminProjects(await projectsAdminResponse.json());
        setAdminAnalyses(await analysesAdminResponse.json());
        setActivity(await activityResponse.json());
      }
    }
  }, [request]);

  useEffect(() => {
    if (!isLoggedIn) return;
    let cancelled = false;
    const generation = authGeneration.current;
    (async () => {
      try {
        const response = await request("/auth/me");
        const currentUser = await response.json();
        if (cancelled || authGeneration.current !== generation) return;
        setUser(currentUser);
        await loadData(currentUser, generation);
      } catch (loadError) {
        if (!cancelled) {
          setError(loadError.message);
          updateSession(null);
        }
      }
    })();
    return () => { cancelled = true; };
  }, [isLoggedIn, loadData, request, updateSession]);

  async function refresh() {
    if (user && sessionRef.current) await loadData(user, authGeneration.current);
  }

  async function createProject(event) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    setBusy(true);
    try {
      await request("/projects", {
        method: "POST",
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
      const response = await request("/analyses", {
        method: "POST",
        body: JSON.stringify({
          file_name: sourceFileName,
          source_code: sourceCode,
          project_id: projectForReview || null,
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

  async function reviewProjectArchive(event, project) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const archive = new FormData(formElement).get("archive");
    if (!(archive instanceof File) || archive.size === 0) {
      setError("Choose a ZIP archive before starting the project review.");
      return;
    }
    if (archive.size > 25 * 1024 * 1024) {
      setError("Project archives must be 25 MB or smaller.");
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const response = await request(`/projects/${project.id}/reviews`, {
        method: "POST",
        body: new FormData(formElement)
      });
      const result = await response.json();
      setSelectedAnalysis(result);
      setSection("review");
      setNotice("Project security review completed and saved to history.");
      await refresh();
    } catch (requestError) {
      setError(requestError.message);
      try {
        await refresh();
      } catch (refreshError) {
        setError(`${requestError.message} (Also failed to refresh project status: ${refreshError.message})`);
      }
    } finally {
      setBusy(false);
    }
  }

  async function createTicket(event) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    try {
      await request("/tickets", {
        method: "POST",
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
      await request(`/tickets/${ticket.id}`, { method: "PATCH", body: JSON.stringify({ status }) });
      await refresh();
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function assignTicket(ticket, assignedToId) {
    try {
      await request(`/tickets/${ticket.id}/assign`, {
        method: "POST",
        body: JSON.stringify({ assigned_to_id: assignedToId || null })
      });
      await refresh();
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function openTicket(ticket) {
    try {
      const response = await request(`/tickets/${ticket.id}/messages`);
      setTicketMessages(await response.json());
      setSelectedTicketId(ticket.id);
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function sendTicketMessage(event) {
    event.preventDefault();
    if (!selectedTicketId) return;
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    try {
      await request(`/tickets/${selectedTicketId}/messages`, {
        method: "POST",
        body: JSON.stringify({ body: form.get("body") })
      });
      formElement.reset();
      const selectedTicket = tickets.find((ticket) => ticket.id === selectedTicketId);
      if (selectedTicket) await openTicket(selectedTicket);
      await refresh();
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function openNotifications() {
    setNotificationsOpen((open) => !open);
    try {
      const response = await request("/notifications");
      setNotifications(await response.json());
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function markNotificationRead(notification) {
    if (notification.read_at) return;
    try {
      const response = await request(`/notifications/${notification.id}/read`, { method: "PATCH" });
      const updated = await response.json();
      setNotifications((previous) => previous.map((item) => item.id === updated.id ? updated : item));
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function updateUserRole(target, role) {
    try {
      const response = await request(`/admin/users/${target.id}`, { method: "PATCH", body: JSON.stringify({ role }) });
      const updated = await response.json();
      setAdminUsers((previous) => previous.map((item) => item.id === updated.id ? updated : item));
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function toggleUser(target) {
    try {
      const response = await request(`/admin/users/${target.id}`, {
        method: "PATCH", body: JSON.stringify({ is_active: !target.is_active })
      });
      const updated = await response.json();
      setAdminUsers((previous) => previous.map((item) => item.id === updated.id ? updated : item));
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function downloadReport(analysis) {
    try {
      const response = await request(`/analyses/${analysis.id}/report.pdf`);
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `${analysis.file_name.replace(/\.[^.]+$/, "")}-review.pdf`;
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function openAnalysis(analysis) {
    try {
      const response = await request(`/analyses/${analysis.id}`);
      setSelectedAnalysis(await response.json());
      setSection("review");
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function signOut() {
    const activeSession = sessionRef.current;
    updateSession(null);
    try {
      if (activeSession?.refresh_token) {
        await api("/auth/logout", {
          method: "POST",
          token: activeSession.access_token,
          body: JSON.stringify({ refresh_token: activeSession.refresh_token })
        });
      }
    } catch (logoutError) {
      setError(`Signed out locally, but server session revocation failed: ${logoutError.message}`);
    }
  }

  if (!isLoggedIn && !authVisible) return <><ErrorBanner message={error} onClose={() => setError("")} /><LandingScreen onContinue={(mode) => { setError(""); setAuthMode(mode); setAuthVisible(true); }} /></>;
  if (!isLoggedIn) return <><ErrorBanner message={error} onClose={() => setError("")} /><AuthScreen initialMode={authMode} onLogin={startSession} setError={setError} onBack={() => setAuthVisible(false)} /></>;
  if (!user) return <main className="auth-page"><div className="auth-card" role="status">Validating your session…</div></main>;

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
        <div className="sidebar-bottom"><div className="sidebar-status"><span className="online-dot" /><span>Security checks active</span></div><div className="profile"><div className="avatar">{user.full_name.slice(0, 1).toUpperCase()}</div><div className="profile-copy"><strong>{user.full_name}</strong><small>{user.role}</small></div><button className="logout" title="Sign out" aria-label="Sign out" onClick={signOut}><Icon name="logout" size={17} /></button></div></div>
      </aside>

      <main className="main">
        <header className="topbar"><div className="topbar-title"><p className="eyebrow">AEGISREVIEW <span>/</span> {sectionTitle(section).toUpperCase()}</p><h1>{sectionTitle(section)}</h1></div><div className="topbar-user"><span className="topbar-date">{new Date().toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" })}</span><div className="topbar-divider" /><div className="notification-wrap"><button className="notification-button" title="Notifications" aria-label={`Notifications${notifications.some((item) => !item.read_at) ? ", unread items" : ""}`} aria-expanded={notificationsOpen} onClick={openNotifications}><Icon name="notifications" size={17} />{notifications.some((item) => !item.read_at) && <span className="notification-dot" />}</button>{notificationsOpen && <div className="notification-popover"><div className="notification-heading"><strong>Notifications</strong><span>{notifications.filter((item) => !item.read_at).length} unread</span></div>{notifications.length === 0 ? <Empty text="You're all caught up." /> : notifications.map((item) => <button className={`notification-item ${item.read_at ? "read" : ""}`} key={item.id} onClick={() => markNotificationRead(item)}><span>{item.message}</span><small>{new Date(item.created_at).toLocaleString()}</small></button>)}</div>}</div><div className="avatar small-avatar">{user.full_name.slice(0, 1).toUpperCase()}</div><div className="topbar-identity"><strong>{user.full_name}</strong><span>{user.role}</span></div><button className="logout topbar-logout" title="Sign out" aria-label="Sign out" onClick={signOut}><Icon name="logout" size={17} /></button></div></header>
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
            {projects.length === 0 ? <Empty text="No projects yet. Create one to group code reviews." /> : <div className="project-list">{projects.map((project) => <article className="project-card project-card-full" key={project.id}><div className="project-icon"><Icon name="projects" /></div><div className="project-copy"><strong>{project.name}</strong><p>{project.description || "No description"}{project.language ? ` · ${project.language}` : ""}</p><small><span className={`project-status ${project.status}`} />{project.status}{project.health_score !== null && project.health_score !== undefined ? ` · Health ${project.health_score}/100` : ""}</small>{project.technology_stack?.length > 0 && <div className="technology-list">{project.technology_stack.map((technology) => <span key={technology}>{technology}</span>)}</div>}</div><form className="archive-upload" onSubmit={(event) => reviewProjectArchive(event, project)}><label className="archive-picker">Choose ZIP<input name="archive" type="file" accept=".zip,application/zip" /></label><button className="secondary small-button" disabled={busy}>{busy ? "Reviewing…" : "Review ZIP"}</button></form><button className="secondary small-button" onClick={() => { setProjectForReview(project.id); setSection("review"); }}>Review file</button></article>)}</div>}
          </section>
        </section>}

        {section === "review" && <section className="two-col review-layout">
          <form className="panel form-panel" onSubmit={runReview}><p className="eyebrow">CODE ANALYSIS</p><h3>Review a source file</h3><p className="muted">The local rules check for concrete risky patterns. Results are saved without storing your full source file.</p>
            <label>Choose source file<input type="file" accept=".py,.js,.jsx,.ts,.tsx,.java,.c,.h,.cpp,.hpp,.php,.rb,.go" onChange={async (event) => {
              const file = event.currentTarget.files?.[0];
              if (!file) return;
              if (file.size > 200000) {
                setError("Source files must be 200 KB or smaller.");
                event.currentTarget.value = "";
                return;
              }
              try {
                const text = await file.text();
                setSourceFileName(file.name);
                setSourceCode(text);
                setError("");
              } catch {
                setError("Could not read the selected source file.");
              }
            }} /><small>Optional. Source is read locally and submitted only when you run a review.</small></label>
            <label>File name<input name="file_name" value={sourceFileName} maxLength="255" onChange={(event) => setSourceFileName(event.target.value)} required /><small>Supported: Python, JavaScript/TypeScript, Java, C/C++, PHP, Ruby, Go.</small></label>
            <label>Project<select name="project_id" value={projectForReview} onChange={(event) => setProjectForReview(event.target.value)}><option value="">No project</option>{projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}</select></label>
            {features.ai_analysis_available && <label className="consent"><input name="external_processing_consent" type="checkbox" /><span><strong>Send this source to the configured AI provider</strong><small>Optional. Source code is sent externally only when selected. The provider may retain submitted data according to its policy.</small></span></label>}
            <label>Source code<textarea className="code-input" name="source_code" rows="15" maxLength="200000" value={sourceCode} onChange={(event) => setSourceCode(event.target.value)} placeholder={"def query(user_input):\n    return db.execute(f\"SELECT * FROM users WHERE name = '{user_input}'\")"} required /></label>
            <button className="primary" disabled={busy}>{busy ? "Reviewing…" : "Run review"}</button>
          </form>
          {selectedAnalysis ? <AnalysisDetail analysis={selectedAnalysis} onReport={downloadReport} /> : <div className="panel blank-state"><div className="blank-icon">⌁</div><h3>Findings appear here</h3><p className="muted">Run a review to see severity, line number, evidence, and suggested fixes.</p></div>}
        </section>}

        {section === "history" && <section className="panel"><div className="panel-heading"><div><p className="eyebrow">AUDIT TRAIL</p><h3>Review history</h3></div><span className="count-pill">{analyses.length} reviews</span></div><AnalysisList items={analyses} onOpen={openAnalysis} onReport={downloadReport} /></section>}

        {section === "tickets" && <section className="two-col ticket-layout">
          <form className="panel form-panel" onSubmit={createTicket}><p className="eyebrow">SUPPORT</p><h3>Open a ticket</h3><label>Subject<input name="title" minLength="3" maxLength="255" required /></label><label>Details<textarea name="description" rows="7" minLength="10" maxLength="10000" required /></label><button className="primary">Submit ticket</button></form>
          <section className="panel"><div className="panel-heading"><div><p className="eyebrow">{isStaff ? "SUPPORT QUEUE" : "YOUR REQUESTS"}</p><h3>Tickets</h3></div></div>
            {tickets.length === 0 ? <Empty text="No support tickets to show." /> : <div className="ticket-list">{tickets.map((ticket) => <article className={`ticket-card ${selectedTicketId === ticket.id ? "ticket-selected" : ""}`} key={ticket.id}><div className="ticket-main"><button className="ticket-open" onClick={() => openTicket(ticket)}><span className={`status-pill ${ticket.status}`}>{ticket.status.replace("_", " ")}</span><h4>{ticket.title}</h4><p>{ticket.description}</p><small>Opened by {ticket.created_by_name} · {new Date(ticket.created_at).toLocaleDateString()}{ticket.assigned_to_name ? ` · Assigned to ${ticket.assigned_to_name}` : ""}</small></button>{isStaff && user.role === "admin" && <label className="assignment-field">Assigned developer<select aria-label={`Assign ${ticket.title}`} value={ticket.assigned_to_id || ""} onChange={(event) => assignTicket(ticket, event.target.value)}><option value="">Unassigned</option>{adminUsers.filter((target) => target.role === "developer" && target.is_active).map((developer) => <option key={developer.id} value={developer.id}>{developer.full_name}</option>)}</select></label>}{isStaff && <label className="ticket-status-field">Status<select aria-label={`Update status for ${ticket.title}`} value={ticket.status} onChange={(event) => changeTicketStatus(ticket, event.target.value)}><option value="open">Open</option><option value="in_progress">In progress</option><option value="resolved">Resolved</option><option value="closed">Closed</option></select></label>}</div></article>)}</div>}
            {selectedTicketId && <div className="ticket-conversation"><div className="panel-heading"><div><p className="eyebrow">TICKET CONVERSATION</p><h3>{tickets.find((ticket) => ticket.id === selectedTicketId)?.title || "Messages"}</h3></div><button className="text-button" onClick={() => { setSelectedTicketId(""); setTicketMessages([]); }}>Close</button></div><div className="message-list">{ticketMessages.map((message) => <article className="ticket-message" key={message.id}><div><strong>{message.sender_name}</strong><small>{new Date(message.created_at).toLocaleString()}</small></div><p>{message.body}</p></article>)}</div><form className="message-form" onSubmit={sendTicketMessage}><textarea name="body" placeholder="Write a reply…" rows="3" maxLength="10000" required /><button className="primary">Send message</button></form></div>}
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
          <div className="two-col admin-data-grid"><section className="panel"><div className="panel-heading"><div><p className="eyebrow">PROJECT INVENTORY</p><h3>All projects</h3></div><span className="count-pill">{adminProjects.length} projects</span></div>{adminProjects.length === 0 ? <Empty text="No projects have been created." /> : <div className="admin-project-list">{adminProjects.map((project) => <article key={project.id}><div><strong>{project.name}</strong><small>{project.owner_full_name} · {project.owner_email}</small>{project.technology_stack?.length > 0 && <small>{project.technology_stack.join(" · ")}</small>}</div><span className="health-score">{project.health_score === null ? "Not reviewed" : `${project.health_score}/100`}</span></article>)}</div>}</section>
            <section className="panel"><div className="panel-heading"><div><p className="eyebrow">PLATFORM ACTIVITY</p><h3>Recent events</h3></div><span className="count-pill">Latest {activity.length}</span></div>{activity.length === 0 ? <Empty text="No platform activity recorded yet." /> : <div className="activity-list">{activity.map((item) => <article key={item.id}><strong>{item.action.replaceAll(".", " ")}</strong><p>{item.summary}</p><small>{new Date(item.created_at).toLocaleString()}</small></article>)}</div>}</section>
          </div>
          <section className="panel admin-reviews"><div className="panel-heading"><div><p className="eyebrow">PLATFORM-WIDE REVIEWS</p><h3>Recent security reports</h3></div><span className="count-pill">{adminAnalyses.length} reports</span></div>{adminAnalyses.length === 0 ? <Empty text="No reviews have been completed." /> : <div className="admin-review-list">{adminAnalyses.map((analysis) => <article key={analysis.id}><button className="analysis-info" onClick={() => openAnalysis(analysis)}><span className="file-icon"><Icon name="code" size={17} /></span><span><strong>{analysis.file_name}</strong><small>{analysis.owner_email} · {new Date(analysis.created_at).toLocaleString()}</small></span></button><span className="finding-count">{analysis.finding_count} findings</span><button className="secondary small-button report-button" onClick={() => downloadReport(analysis)}><Icon name="download" size={13} /> PDF</button></article>)}</div>}</section>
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
    {analysis.health_score !== null && analysis.health_score !== undefined && <section className="project-report"><div className="project-health"><div><span className="eyebrow">PROJECT HEALTH SCORE</span><strong>{analysis.health_score}<small>/100</small></strong></div><div className="health-meter"><span style={{ width: `${analysis.health_score}%` }} /></div></div><div className="project-report-facts"><span><strong>{analysis.reviewed_file_count}</strong> supported files reviewed</span>{analysis.skipped_file_count > 0 && <span><strong>{analysis.skipped_file_count}</strong> files skipped (unsupported, binary, or over size limits)</span>}<span>Heuristic score: starts at 100 and deducts 25/15/8/3 for Critical/High/Medium/Low findings</span></div>{analysis.technologies?.length > 0 && <div className="report-metadata"><strong>Detected technologies</strong><div className="technology-list">{analysis.technologies.map((technology) => <span key={technology}>{technology}</span>)}</div></div>}{analysis.project_structure?.length > 0 && <details className="structure-details"><summary>Project structure ({analysis.project_structure.length} paths)</summary><ul>{analysis.project_structure.slice(0, 40).map((path) => <li key={path}>{path}</li>)}</ul>{analysis.project_structure.length > 40 && <small>Showing the first 40 paths.</small>}</details>}<p className="project-report-note">This score reflects configured static checks only. It is not a guarantee of security or a substitute for a professional assessment.</p></section>}
    {analysis.findings.length === 0 ? <div className="empty">No findings matched the configured analysis checks. This is not a guarantee that the code is secure.</div> : <div className="finding-list">{analysis.findings.slice().sort((a, b) => severityOrder.indexOf(a.severity) - severityOrder.indexOf(b.severity)).map((finding) =>
      <article className="finding" key={finding.id}><div className="finding-heading"><span className={`status-pill ${finding.severity}`}>{severityLabel(finding.severity)}</span><strong>{finding.title}</strong><small>{finding.file_path && <><span className="finding-path">{finding.file_path}</span> · </>}Line {finding.line_number} · {finding.rule_id} · {finding.source}</small></div><p>{finding.description}</p><pre>{finding.code_snippet}</pre><div className="fix"><strong>Suggested fix</strong><p>{finding.recommendation}</p></div></article>
    )}</div>}
  </section>;
}

export default App;
