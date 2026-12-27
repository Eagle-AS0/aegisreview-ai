/* API client: token storage, refresh, typed errors. */
const AegisAPI = (() => {
  const KEY = 'aegis.tokens';
  /* Remember-me: persistent sessions live in localStorage; sessions with
     remember-me unticked live only in sessionStorage (cleared when the tab
     closes). Both are cleared on logout / refresh failure. */
  let storage = localStorage;
  let tokens = null;
  try {
    tokens = JSON.parse(localStorage.getItem(KEY) || sessionStorage.getItem(KEY) || 'null');
    if (tokens && !localStorage.getItem(KEY)) storage = sessionStorage;
  } catch { tokens = null; }
  /* fired when a refresh attempt fails — the app shows the sign-in screen */
  let sessionEndHandler = null;

  const save = () => {
    try {
      localStorage.removeItem(KEY);
      sessionStorage.removeItem(KEY);
      if (tokens) storage.setItem(KEY, JSON.stringify(tokens));
    } catch { /* storage unavailable (private mode) — session is in-memory only */ }
  };

  /* remember=true → localStorage, remember=false → sessionStorage,
     remember=undefined → keep the storage the current session uses */
  const setAuth = (data, remember) => {
    if (remember !== undefined) storage = remember ? localStorage : sessionStorage;
    tokens = { access: data.access_token, refresh: data.refresh_token, user: data.user };
    save();
  };
  /* replace only the user object (profile/onboarding responses) */
  const setUser = (data) => {
    if (!tokens) return;
    tokens.user = data?.user || data;
    save();
  };

  class ApiError extends Error {
    constructor(message, status, body) { super(message); this.status = status; this.body = body; }
  }

  async function raw(path, options = {}, retry = true) {
    const headers = { ...(options.headers || {}) };
    if (tokens?.access) headers.Authorization = `Bearer ${tokens.access}`;
    if (options.body && !(options.body instanceof FormData)) headers['Content-Type'] = 'application/json';

    const res = await fetch(`/api${path}`, { ...options, headers });

    if (res.status === 401 && retry && tokens?.refresh) {
      const ok = await refresh();
      if (ok) return raw(path, options, false);
    }
    if (res.status === 204) return null;

    const type = res.headers.get('content-type') || '';
    const body = type.includes('application/json') ? await res.json() : await res.text();
    if (!res.ok) {
      let msg = 'Request failed';
      if (typeof body === 'string') msg = body;
      else if (Array.isArray(body?.detail)) msg = body.detail.map(d => d.msg).join(', ');
      else if (body?.detail) msg = body.detail;
      /* bare 401 without a reason (expired/absent token) → session message;
         a server-supplied detail always wins so the user sees the truth */
      if (res.status === 401 && !body?.detail) {
        msg = 'Your session expired. Please sign in again.';
      }
      throw new ApiError(msg, res.status, body);
    }
    return body;
  }

  async function refresh() {
    try {
      const res = await fetch('/api/auth/refresh', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: tokens.refresh }),
      });
      if (!res.ok) throw new Error('refresh failed');
      setAuth(await res.json());
      return true;
    } catch {
      tokens = null; save();
      if (sessionEndHandler) sessionEndHandler();
      return false;
    }
  }

  return {
    ApiError,
    get tokens() { return tokens; },
    user: () => tokens?.user || null,
    isAuthed: () => !!tokens?.access,
    setAuth,
    setUser,
    logout() { tokens = null; save(); },
    /* register a callback fired when the session can no longer be refreshed */
    onSessionEnd(fn) { sessionEndHandler = fn; },

    login: (email, password, remember = true) => raw('/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) }).then(d => (setAuth(d, remember), d)),
    register: (email, full_name, password, role, developer, accept_terms) => raw('/auth/register', { method: 'POST', body: JSON.stringify({ email, full_name, password, role, developer, accept_terms }) }).then(d => (setAuth(d), d)),
    /* §17 onboarding, sessions, identities, developer application */
    consent: () => raw('/auth/consent'),
    acceptConsent: () => raw('/auth/consent', { method: 'POST', body: JSON.stringify({}) }),
    onboarding: (payload) => raw('/auth/onboarding', { method: 'PATCH', body: JSON.stringify(payload) }).then(d => (setUser(d), d)),
    onboardingComplete: () => raw('/auth/onboarding/complete', { method: 'POST' }).then(d => (setUser(d), d)),
    changePassword: (currentPassword, newPassword) => raw('/auth/change-password', { method: 'POST', body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }) }),
    logoutAll: () => raw('/auth/logout-all', { method: 'POST' }),
    identities: () => raw('/auth/identities'),
    unlinkIdentity: (provider) => raw('/auth/identities/unlink', { method: 'POST', body: JSON.stringify({ provider }) }),
    developerRequest: () => raw('/auth/developer-request'),
    resubmitDeveloperRequest: () => raw('/auth/developer-request/resubmit', { method: 'POST' }),
    createDeveloperRequest: (payload) => raw('/auth/developer-request', { method: 'POST', body: JSON.stringify(payload || {}) }),
    /* Developer Management (Super Admin only — enforced server-side) */
    adminDeveloperRequests: () => raw('/admin/developer-requests'),
    adminDeveloperSummary: () => raw('/admin/developer-requests/summary'),
    adminDeveloperDetail: (id) => raw(`/admin/developer-requests/${id}`),
    approveDeveloper: (id, body) => raw(`/admin/developer-requests/${id}/approve`, { method: 'POST', body: JSON.stringify(body || {}) }),
    rejectDeveloper: (id, note) => raw(`/admin/developer-requests/${id}/reject`, { method: 'POST', body: JSON.stringify({ note }) }),
    developerInfoRequired: (id, note) => raw(`/admin/developer-requests/${id}/info-required`, { method: 'POST', body: JSON.stringify({ note }) }),
    suspendDeveloper: (id, reason) => raw(`/admin/developer-requests/${id}/suspend`, { method: 'POST', body: JSON.stringify({ reason: reason || null }) }),
    reactivateDeveloper: (id) => raw(`/admin/developer-requests/${id}/reactivate`, { method: 'POST', body: JSON.stringify({}) }),
    setDeveloperPermissions: (id, permissions, reason) => raw(`/admin/developer-requests/${id}/permissions`, { method: 'POST', body: JSON.stringify({ permissions, reason: reason || null }) }),
    revokeDeveloper: (id, reason) => raw(`/admin/developer-requests/${id}/revoke-permissions`, { method: 'POST', body: JSON.stringify({ reason: reason || null }) }),
    requestAccountDeletion: () => raw('/account/delete-request', { method: 'POST' }),
    /* multi-auth: providers + one-time exchange + e-mail flows */
    oauthProviders: () => raw('/auth/oauth/providers'),
    oauthExchange: (code) => raw('/auth/oauth/exchange', { method: 'POST', body: JSON.stringify({ code }) }),
    /* Google Identity Services (FedCM): official button → ID token → server validation */
    gisNonce: () => raw('/auth/google/gis-nonce'),
    googleGis: (credential, nonce) => raw('/auth/google/gis', { method: 'POST', body: JSON.stringify({ credential, nonce }) }).then(d => (setAuth(d), d)),
    forgot: (email) => raw('/auth/forgot', { method: 'POST', body: JSON.stringify({ email }) }),
    resetPassword: (token, password) => raw('/auth/reset', { method: 'POST', body: JSON.stringify({ token, password }) }),
    verifyEmail: (token) => raw('/auth/verify', { method: 'POST', body: JSON.stringify({ token }) }),
    resendVerify: (email) => raw('/auth/verify/resend', { method: 'POST', body: JSON.stringify({ email }) }),
    me: () => raw('/auth/me'),

    scanSnippet: (code, filename, language) => raw('/scans/snippet', { method: 'POST', body: JSON.stringify({ code, filename, language }) }),
    scanRepo: (url) => raw('/scans/repo', { method: 'POST', body: JSON.stringify({ url }) }),
    scanUpload: (file, projectId, language) => {
      const fd = new FormData(); fd.append('file', file);
      if (projectId) fd.append('project_id', projectId);
      if (language) fd.append('language', language);
      return raw('/scans/upload', { method: 'POST', body: fd });
    },
    scans: (limit = 50) => raw(`/scans?limit=${limit}`),
    findings: (limit = 200, severity = '') => raw(`/findings?limit=${limit}${severity ? `&severity=${severity}` : ''}`),
    scan: (id) => raw(`/scans/${id}`),
    deleteScan: (id) => raw(`/scans/${id}`, { method: 'DELETE' }),
    triage: (id, status, note) => raw(`/findings/${id}`, { method: 'PATCH', body: JSON.stringify({ status, note }) }),

    projects: () => raw('/projects'),
    createProject: (name, description, language) => raw('/projects', { method: 'POST', body: JSON.stringify({ name, description, language }) }),
    deleteProject: (id) => raw(`/projects/${id}`, { method: 'DELETE' }),
    assignProject: (projectId, assignedToId) =>
      raw(`/projects/${projectId}`, { method: 'PATCH', body: JSON.stringify({ assigned_to_id: assignedToId }) }),

    stats: () => raw('/stats'),
    rules: () => raw('/rules'),
    health: () => raw('/health'),

    /* profile (PDF DFD Developer 4.0) */
    updateProfile: (data) => raw('/auth/profile', { method: 'PATCH', body: JSON.stringify(data) }),

    /* support tickets (PDF M4) */
    tickets: () => raw('/tickets'),
    ticket: (id) => raw(`/tickets/${id}`),
    createTicket: (subject, message) => raw('/tickets', { method: 'POST', body: JSON.stringify({ subject, message }) }),
    respondTicket: (id, response) => raw(`/tickets/${id}/respond`, { method: 'POST', body: JSON.stringify({ response }) }),
    ticketStatus: (id, status) => raw(`/tickets/${id}/status`, { method: 'PATCH', body: JSON.stringify({ status }) }),

    /* notifications (PDF M14) */
    notifications: (unreadOnly = false) => raw(`/notifications${unreadOnly ? '?unread_only=true' : ''}`),
    markNotificationRead: (id) => raw(`/notifications/${id}/read`, { method: 'POST' }),
    markAllNotificationsRead: () => raw('/notifications/read-all', { method: 'POST' }),

    /* supported languages (PDF M15) */
    languages: (enabledOnly = true) => raw(`/languages${enabledOnly ? '' : '?enabled_only=false'}`),
    createLanguage: (name, file_extensions) => raw('/admin/languages', { method: 'POST', body: JSON.stringify({ name, file_extensions }) }),
    updateLanguage: (id, data) => raw(`/admin/languages/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
    deleteLanguage: (id) => raw(`/admin/languages/${id}`, { method: 'DELETE' }),

    /* reports (PDF M13) */
    generateReport: (scanId, format) => raw(`/scans/${scanId}/reports`, { method: 'POST', body: JSON.stringify({ format }) }),
    reports: () => raw('/reports'),
    /* raw report content for the in-browser viewer (print → Save as PDF) */
    fetchReportText: async (id) => {
      const res = await fetch(`/api/reports/${id}`, {
        headers: tokens?.access ? { Authorization: `Bearer ${tokens.access}` } : {},
      });
      if (!res.ok) throw new ApiError('Report fetch failed', res.status);
      return { text: await res.text(), type: res.headers.get('content-type') || '' };
    },
    downloadReport: async (id) => {
      const res = await fetch(`/api/reports/${id}`, {
        headers: tokens?.access ? { Authorization: `Bearer ${tokens.access}` } : {},
      });
      if (!res.ok) throw new ApiError('Report download failed', res.status);
      const blob = await res.blob();
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      const cd = res.headers.get('content-disposition') || '';
      const m = cd.match(/filename="([^"]+)"/);
      a.download = m ? m[1] : `report-${id.slice(0, 8)}.html`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 4000);
    },

    /* project health (PDF M11) */
    projectHealth: (projectId) => raw(`/projects/${projectId}/health`),

    /* AI recommendations (PDF M10) — bring your own key */
    aiStatus: () => raw('/ai/status'),
    aiProviders: () => raw('/ai/providers'),
    aiReview: (scanId, consent) => raw(`/scans/${scanId}/ai-review`, { method: 'POST', body: JSON.stringify({ consent }) }),
    recommendations: (scanId) => raw(`/scans/${scanId}/recommendations`),

    /* AI provider configuration — the key is sent once over HTTPS, stored
       encrypted server-side and never returned. Nothing is kept in the browser. */
    aiConfig: () => raw('/ai-provider/config'),
    saveAiConfig: (payload) => raw('/ai-provider/config', { method: 'PUT', body: JSON.stringify(payload) }),
    deleteAiConfig: () => raw('/ai-provider/config', { method: 'DELETE' }),
    testAiConfig: (payload) => raw('/ai-provider/test', { method: 'POST', body: JSON.stringify(payload || {}) }),
    aiDiagnostics: (limit = 20) => raw(`/ai-provider/diagnostics?limit=${limit}`),

    /* Background scan jobs (Redis queue + worker; inline fallback when off) */
    jobsStatus: () => raw('/jobs/status'),
    scanUploadJob: (file, projectId, includeTests) => {
      const fd = new FormData();
      fd.append('file', file);
      if (projectId) fd.append('project_id', projectId);
      fd.append('include_tests', includeTests ? 'true' : 'false');
      return raw('/scans/jobs', { method: 'POST', body: fd });
    },
    job: (id) => raw(`/jobs/${id}`),
    myJobs: () => raw('/jobs'),

    /* Project chat — user <-> assigned developer, persisted server-side */
    projectMessages: (id) => raw(`/projects/${id}/messages`),
    sendProjectMessage: (id, body) =>
      raw(`/projects/${id}/messages`, { method: 'POST', body: JSON.stringify({ body }) }),
    chatUnread: () => raw('/chat/unread'),
    ticketUserMessage: (id, body) =>
      raw(`/tickets/${id}/messages`, { method: 'POST', body: JSON.stringify({ body }) }),
    closeOwnTicket: (id) => raw(`/tickets/${id}/close`, { method: 'POST' }),
    setReviewStatus: (id, status, note) =>
      raw(`/reviews/${id}/status`, { method: 'POST', body: JSON.stringify({ status, note: note || '' }) }),

    /* Human developer review (Layer C) — request verification of YOUR scan,
       converse with the assigned Developer, record verdicts (assigned only) */
    requestReview: (scanId, question) =>
      raw(`/scans/${scanId}/review-request`, { method: 'POST', body: JSON.stringify({ question }) }),
    reviews: () => raw('/reviews'),
    review: (id) => raw(`/reviews/${id}`),
    assignReview: (id, developerId) =>
      raw(`/reviews/${id}/assign`, { method: 'POST', body: JSON.stringify({ developer_id: developerId }) }),
    reviewDevelopers: (id) => raw(`/reviews/${id}/developers`),
    startReview: (id) => raw(`/reviews/${id}/start`, { method: 'POST' }),
    recordVerdict: (reviewId, findingId, payload) =>
      raw(`/reviews/${reviewId}/findings/${findingId}/verdict`, { method: 'POST', body: JSON.stringify(payload) }),
    reviewMessage: (id, body, isInternal) =>
      raw(`/reviews/${id}/message`, { method: 'POST', body: JSON.stringify({ body, is_internal: !!isInternal }) }),
    requestReviewInfo: (id) => raw(`/reviews/${id}/request-info`, { method: 'POST' }),
    completeReview: (id, summary) =>
      raw(`/reviews/${id}/complete`, { method: 'POST', body: JSON.stringify({ summary }) }),
    cancelReview: (id) => raw(`/reviews/${id}/cancel`, { method: 'POST' }),
    reviewQueue: () => raw('/developer/review-queue'),

    /* BYOK support workflow — sanitized diagnostics only, never API keys */
    supportAiTickets: (params = '') => raw(`/support/ai-tickets${params}`),
    supportAiTicket: (id) => raw(`/support/ai-tickets/${id}`),
    supportReplyTicket: (id, body, isInternal) =>
      raw(`/support/ai-tickets/${id}/message`, { method: 'POST', body: JSON.stringify({ body, is_internal: !!isInternal }) }),
    supportAssignDeveloper: (id, developerId) =>
      raw(`/support/ai-tickets/${id}/assign-developer`, { method: 'POST', body: JSON.stringify({ developer_id: developerId }) }),
    supportResolveTicket: (id, notes) =>
      raw(`/support/ai-tickets/${id}/resolve`, { method: 'POST', body: JSON.stringify({ resolution_notes: notes }) }),
    supportDevelopers: () => raw('/support/developers'),
    developerAiSupport: () => raw('/developer/ai-support'),
    developerAiSupportDetail: (id) => raw(`/developer/ai-support/${id}`),
    developerAiDiagnostics: (limit = 50) => raw(`/developer/ai-diagnostics?limit=${limit}`),
    createCategorizedTicket: (payload) => raw('/tickets', { method: 'POST', body: JSON.stringify(payload) }),

    /* admin console (PDF M2) */
    adminOverview: () => raw('/admin/overview'),
    // --- API keys (customer v1 API; JWT session required) ---
    apiKeys: () => raw('/v1/keys'),
    createApiKey: (name) => raw('/v1/keys', { method: 'POST', body: JSON.stringify({ name }) }),
    revokeApiKey: (id) => raw(`/v1/keys/${encodeURIComponent(id)}`, { method: 'DELETE' }),
    apiUsage: () => raw('/v1/usage'),
    adminUsers: () => raw('/admin/users'),
    adminUpdateUser: (id, data) => raw(`/admin/users/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
    adminProjects: () => raw('/admin/projects'),
    adminScans: () => raw('/admin/scans'),
    adminLogs: () => raw('/admin/logs'),
    adminTickets: () => raw('/admin/tickets'),
    adminReports: () => raw('/admin/reports'),

    exportUrl: (id, fmt) => `/api/scans/${id}/export?fmt=${fmt}`,
    downloadExport: async (id, fmt) => {
      const res = await fetch(`/api/scans/${id}/export?fmt=${fmt}`, {
        headers: tokens?.access ? { Authorization: `Bearer ${tokens.access}` } : {},
      });
      if (!res.ok) throw new ApiError('Export failed', res.status);
      const blob = await res.blob();
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = `aegis-${id.slice(0, 8)}.${fmt === 'markdown' ? 'md' : fmt}`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 4000);
    },
  };
})();
