-- =========================================================================== --
-- AegisReview — migration 20261225000006: RBAC permission-matrix refresh
--
-- role_permissions is a *mirror* of the authoritative matrix in code
-- (aegis/db.py::ROLE_PERMISSIONS). The application never consults this table
-- for authorization decisions (aegis/security.py derives permissions from the
-- user's DB role server-side); it exists so the declared matrix is inspectable
-- and diffable in SQL. The hand-seeded 40-row matrix from 2026-12-23 predates
-- the BYOK/review permissions — this migration replaces it with the canonical
-- 66 rows. Values below are generated from the code, not transcribed.
-- =========================================================================== --

DELETE FROM public.role_permissions;
INSERT INTO public.role_permissions (id, role, permission) VALUES
    (md5('super_admin:users.read'), 'super_admin', 'users.read'),
    (md5('super_admin:users.create'), 'super_admin', 'users.create'),
    (md5('super_admin:users.update'), 'super_admin', 'users.update'),
    (md5('super_admin:users.delete'), 'super_admin', 'users.delete'),
    (md5('super_admin:users.suspend'), 'super_admin', 'users.suspend'),
    (md5('super_admin:projects.read'), 'super_admin', 'projects.read'),
    (md5('super_admin:projects.manage'), 'super_admin', 'projects.manage'),
    (md5('super_admin:projects.delete'), 'super_admin', 'projects.delete'),
    (md5('super_admin:scans.read'), 'super_admin', 'scans.read'),
    (md5('super_admin:scans.manage'), 'super_admin', 'scans.manage'),
    (md5('super_admin:reports.read'), 'super_admin', 'reports.read'),
    (md5('super_admin:tickets.manage'), 'super_admin', 'tickets.manage'),
    (md5('super_admin:api.customers.manage'), 'super_admin', 'api.customers.manage'),
    (md5('super_admin:api.keys.manage'), 'super_admin', 'api.keys.manage'),
    (md5('super_admin:api.usage.read'), 'super_admin', 'api.usage.read'),
    (md5('super_admin:platform.settings.manage'), 'super_admin', 'platform.settings.manage'),
    (md5('super_admin:audit_logs.read'), 'super_admin', 'audit_logs.read'),
    (md5('super_admin:ai.config.own'), 'super_admin', 'ai.config.own'),
    (md5('super_admin:ai.diagnostics.read'), 'super_admin', 'ai.diagnostics.read'),
    (md5('super_admin:tickets.ai_support'), 'super_admin', 'tickets.ai_support'),
    (md5('super_admin:tickets.assign'), 'super_admin', 'tickets.assign'),
    (md5('super_admin:reviews.request.own'), 'super_admin', 'reviews.request.own'),
    (md5('super_admin:reviews.perform'), 'super_admin', 'reviews.perform'),
    (md5('super_admin:reviews.manage'), 'super_admin', 'reviews.manage'),
    (md5('admin:users.read'), 'admin', 'users.read'),
    (md5('admin:users.update'), 'admin', 'users.update'),
    (md5('admin:users.delete'), 'admin', 'users.delete'),
    (md5('admin:users.suspend'), 'admin', 'users.suspend'),
    (md5('admin:projects.read'), 'admin', 'projects.read'),
    (md5('admin:projects.manage'), 'admin', 'projects.manage'),
    (md5('admin:projects.delete'), 'admin', 'projects.delete'),
    (md5('admin:scans.read'), 'admin', 'scans.read'),
    (md5('admin:scans.manage'), 'admin', 'scans.manage'),
    (md5('admin:reports.read'), 'admin', 'reports.read'),
    (md5('admin:tickets.manage'), 'admin', 'tickets.manage'),
    (md5('admin:tickets.ai_support'), 'admin', 'tickets.ai_support'),
    (md5('admin:tickets.assign'), 'admin', 'tickets.assign'),
    (md5('admin:api.keys.manage'), 'admin', 'api.keys.manage'),
    (md5('admin:api.usage.read'), 'admin', 'api.usage.read'),
    (md5('admin:platform.settings.manage'), 'admin', 'platform.settings.manage'),
    (md5('admin:audit_logs.read'), 'admin', 'audit_logs.read'),
    (md5('admin:ai.config.own'), 'admin', 'ai.config.own'),
    (md5('admin:ai.diagnostics.read'), 'admin', 'ai.diagnostics.read'),
    (md5('admin:reviews.request.own'), 'admin', 'reviews.request.own'),
    (md5('admin:reviews.perform'), 'admin', 'reviews.perform'),
    (md5('admin:reviews.manage'), 'admin', 'reviews.manage'),
    (md5('developer:projects.read'), 'developer', 'projects.read'),
    (md5('developer:projects.manage'), 'developer', 'projects.manage'),
    (md5('developer:scans.read'), 'developer', 'scans.read'),
    (md5('developer:scans.manage'), 'developer', 'scans.manage'),
    (md5('developer:reports.read'), 'developer', 'reports.read'),
    (md5('developer:tickets.ai_support'), 'developer', 'tickets.ai_support'),
    (md5('developer:ai.diagnostics.read'), 'developer', 'ai.diagnostics.read'),
    (md5('developer:ai.config.own'), 'developer', 'ai.config.own'),
    (md5('developer:reviews.perform'), 'developer', 'reviews.perform'),
    (md5('developer:reviews.request.own'), 'developer', 'reviews.request.own'),
    (md5('support:tickets.manage'), 'support', 'tickets.manage'),
    (md5('support:tickets.ai_support'), 'support', 'tickets.ai_support'),
    (md5('support:tickets.assign'), 'support', 'tickets.assign'),
    (md5('support:ai.diagnostics.read'), 'support', 'ai.diagnostics.read'),
    (md5('support:ai.config.own'), 'support', 'ai.config.own'),
    (md5('support:users.read'), 'support', 'users.read'),
    (md5('support:audit_logs.read'), 'support', 'audit_logs.read'),
    (md5('support:reviews.request.own'), 'support', 'reviews.request.own'),
    (md5('user:ai.config.own'), 'user', 'ai.config.own'),
    (md5('user:reviews.request.own'), 'user', 'reviews.request.own')
ON CONFLICT (id) DO NOTHING;
