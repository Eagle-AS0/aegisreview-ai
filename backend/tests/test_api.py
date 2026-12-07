import unittest
from uuid import UUID
from unittest.mock import patch
from io import BytesIO
import zipfile

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.deps import get_db
from app.core.security import create_access_token, create_refresh_token
from app.db.base_class import Base
from app.main import app
from app.models.project import ProjectStatus
from app.models.user import User, UserRole


class APIFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)

        def override_get_db():
            with Session(self.engine) as db:
                yield db

        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.client.close()
        self.engine.dispose()

    def register(self, email: str, **extra) -> dict:
        response = self.client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Test Account",
                "email": email,
                "password": "valid-password-123",
                **extra,
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def login(self, email: str) -> str:
        response = self.client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "valid-password-123"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["access_token"]

    def login_tokens(self, email: str) -> dict:
        response = self.client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "valid-password-123"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    @staticmethod
    def project_zip(files: dict[str, str]) -> bytes:
        output = BytesIO()
        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as archive:
            for path, content in files.items():
                archive.writestr(path, content)
        return output.getvalue()

    @staticmethod
    def headers(token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    def test_registration_cannot_assign_admin_role_and_login_is_required(self) -> None:
        user = self.register("user@example.com", role="admin")

        self.assertEqual(user["role"], "user")
        self.assertEqual(self.client.get("/api/v1/projects").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/admin/users", headers=self.headers(self.login(user["email"]))).status_code, 403)

    def test_registration_duplicate_email_is_case_insensitive(self) -> None:
        self.register("MixedCase@example.com")

        duplicate = self.client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Duplicate Account",
                "email": "mixedcase@example.com",
                "password": "valid-password-123",
            },
        )

        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(duplicate.json()["detail"], "An account with this email already exists")

    def test_login_rejects_invalid_password_hash_without_server_error(self) -> None:
        user = self.register("invalid-hash@example.com")
        with Session(self.engine) as db:
            db.get(User, UUID(user["id"])).hashed_password = "not-a-bcrypt-hash"
            db.commit()

        response = self.client.post(
            "/api/v1/auth/login",
            json={"email": user["email"], "password": "valid-password-123"},
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "Incorrect email or password")

    def test_refresh_rotates_tokens_and_logout_revokes_the_session(self) -> None:
        user = self.register("session@example.com")
        initial = self.login_tokens(user["email"])

        refreshed = self.client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": initial["refresh_token"]},
        )
        self.assertEqual(refreshed.status_code, 200, refreshed.text)
        rotated = refreshed.json()
        self.assertNotEqual(rotated["refresh_token"], initial["refresh_token"])
        self.assertEqual(
            self.client.get("/api/v1/projects", headers=self.headers(initial["access_token"])).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/refresh",
                json={"refresh_token": initial["refresh_token"]},
            ).status_code,
            401,
        )
        self.assertEqual(
            self.client.get("/api/v1/projects", headers=self.headers(rotated["access_token"])).status_code,
            200,
        )

        logout = self.client.post(
            "/api/v1/auth/logout",
            json={"refresh_token": rotated["refresh_token"]},
        )
        self.assertEqual(logout.status_code, 204)
        self.assertEqual(
            self.client.get("/api/v1/projects", headers=self.headers(rotated["access_token"])).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/refresh",
                json={"refresh_token": rotated["refresh_token"]},
            ).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/logout",
                json={"refresh_token": rotated["refresh_token"]},
            ).status_code,
            204,
        )

    def test_disabled_account_cannot_refresh_an_existing_session(self) -> None:
        user = self.register("disabled-refresh@example.com")
        tokens = self.login_tokens(user["email"])
        with Session(self.engine) as db:
            db.get(User, UUID(user["id"])).is_active = False
            db.commit()

        response = self.client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": tokens["refresh_token"]},
        )

        self.assertEqual(response.status_code, 401)

    def test_admin_can_assign_roles_and_disable_accounts(self) -> None:
        admin = self.register("admin@example.com")
        target = self.register("target@example.com")
        with Session(self.engine) as db:
            admin_user = db.get(User, UUID(admin["id"]))
            admin_user.role = UserRole.ADMIN
            db.commit()
        admin_token = self.login(admin["email"])

        promoted = self.client.patch(
            f"/api/v1/admin/users/{target['id']}",
            headers=self.headers(admin_token),
            json={"role": "developer"},
        )
        self.assertEqual(promoted.status_code, 200, promoted.text)
        self.assertEqual(promoted.json()["role"], "developer")

        disabled = self.client.patch(
            f"/api/v1/admin/users/{target['id']}",
            headers=self.headers(admin_token),
            json={"is_active": False},
        )
        self.assertEqual(disabled.status_code, 200, disabled.text)
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/login",
                json={"email": target["email"], "password": "valid-password-123"},
            ).status_code,
            403,
        )

    def test_admin_can_view_platform_projects_reports_and_activity(self) -> None:
        admin = self.register("platform-admin@example.com")
        owner = self.register("project-owner@example.com")
        with Session(self.engine) as db:
            db.get(User, UUID(admin["id"])).role = UserRole.ADMIN
            db.commit()
        admin_headers = self.headers(self.login(admin["email"]))
        owner_headers = self.headers(self.login(owner["email"]))

        project = self.client.post(
            "/api/v1/projects",
            headers=owner_headers,
            json={"name": "Platform report project", "language": "Python"},
        )
        self.assertEqual(project.status_code, 201, project.text)
        review = self.client.post(
            f"/api/v1/projects/{project.json()['id']}/reviews",
            headers=owner_headers,
            files={"archive": ("project.zip", self.project_zip({"src/app.py": "eval(user_input)\n"}), "application/zip")},
        )
        self.assertEqual(review.status_code, 201, review.text)

        projects = self.client.get("/api/v1/admin/projects", headers=admin_headers)
        self.assertEqual(projects.status_code, 200, projects.text)
        self.assertEqual(projects.json()[0]["owner_email"], owner["email"])
        self.assertEqual(projects.json()[0]["health_score"], review.json()["health_score"])

        analyses = self.client.get("/api/v1/admin/analyses", headers=admin_headers)
        self.assertEqual(analyses.status_code, 200, analyses.text)
        self.assertEqual(analyses.json()[0]["owner_email"], owner["email"])
        self.assertEqual(analyses.json()[0]["findings"][0]["file_path"], "src/app.py")
        activity = self.client.get("/api/v1/admin/activity", headers=admin_headers)
        self.assertEqual(activity.status_code, 200, activity.text)
        self.assertTrue(any(event["action"] == "project.reviewed" for event in activity.json()))

        self.assertEqual(self.client.get("/api/v1/admin/projects", headers=owner_headers).status_code, 403)
        self.assertEqual(self.client.get("/api/v1/admin/analyses", headers=owner_headers).status_code, 403)

    def test_vite_localhost_origins_are_allowed_by_cors(self) -> None:
        response = self.client.options(
            "/api/v1/auth/login",
            headers={
                "Origin": "http://127.0.0.1:5173",
                "Access-Control-Request-Method": "POST",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["access-control-allow-origin"], "http://127.0.0.1:5173")

    def test_signed_tokens_with_malformed_user_ids_return_401(self) -> None:
        access = self.client.get(
            "/api/v1/projects",
            headers=self.headers(create_access_token("not-a-uuid", "user")),
        )
        refresh = self.client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": create_refresh_token("not-a-uuid")},
        )

        self.assertEqual(access.status_code, 401)
        self.assertEqual(refresh.status_code, 401)

    def test_openapi_uses_bearer_auth_for_json_login_contract(self) -> None:
        schema = self.client.get("/openapi.json").json()

        self.assertEqual(schema["components"]["securitySchemes"]["HTTPBearer"]["type"], "http")
        self.assertEqual(schema["components"]["securitySchemes"]["HTTPBearer"]["scheme"], "bearer")

    def test_project_and_analysis_data_are_owner_scoped_and_report_is_real_pdf(self) -> None:
        first = self.register("first@example.com")
        second = self.register("second@example.com")
        first_token = self.login(first["email"])
        second_token = self.login(second["email"])
        project_response = self.client.post(
            "/api/v1/projects",
            headers=self.headers(first_token),
            json={"name": "backend", "description": None, "language": "Python"},
        )
        self.assertEqual(project_response.status_code, 201, project_response.text)
        project_id = project_response.json()["id"]

        review = self.client.post(
            "/api/v1/analyses",
            headers=self.headers(first_token),
            json={
                "file_name": "query.py",
                "source_code": 'cursor.execute(f"SELECT * FROM users WHERE id = {user_id}")',
                "project_id": project_id,
            },
        )
        self.assertEqual(review.status_code, 201, review.text)
        data = review.json()
        self.assertEqual(data["finding_count"], 1)
        self.assertEqual(data["findings"][0]["severity"], "high")
        self.assertEqual(data["findings"][0]["line_number"], 1)
        self.assertEqual(data["engine"], "AegisReview static rules")
        history = self.client.get(
            f"/api/v1/analyses?project_id={project_id}",
            headers=self.headers(first_token),
        )
        self.assertEqual([item["id"] for item in history.json()], [data["id"]])

        self.assertEqual(
            self.client.get(f"/api/v1/projects/{project_id}", headers=self.headers(second_token)).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(f"/api/v1/analyses/{data['id']}", headers=self.headers(second_token)).status_code,
            404,
        )
        report = self.client.get(
            f"/api/v1/analyses/{data['id']}/report.pdf",
            headers=self.headers(first_token),
        )
        self.assertEqual(report.status_code, 200, report.text[:200])
        self.assertEqual(report.headers["content-type"], "application/pdf")
        self.assertTrue(report.content.startswith(b"%PDF-"))

    def test_project_archive_review_persists_findings_structure_score_and_pdf(self) -> None:
        user = self.register("archive-owner@example.com")
        token = self.login(user["email"])
        project = self.client.post(
            "/api/v1/projects",
            headers=self.headers(token),
            json={"name": "sample-service", "description": None, "language": None},
        ).json()
        archive = self.project_zip(
            {
                "src/api.py": 'cursor.execute(f"SELECT * FROM accounts WHERE id = {user_id}")\n',
                "package.json": '{"dependencies":{"react":"*"}}',
                "README.md": "Project overview",
            }
        )

        response = self.client.post(
            f"/api/v1/projects/{project['id']}/reviews",
            headers=self.headers(token),
            files={"archive": ("sample-service.zip", archive, "application/zip")},
        )

        self.assertEqual(response.status_code, 201, response.text)
        report = response.json()
        self.assertEqual(report["health_score"], 74)
        self.assertEqual(report["reviewed_file_count"], 2)
        self.assertEqual(report["skipped_file_count"], 1)
        self.assertIn("React", report["technologies"])
        self.assertIn("Python", report["technologies"])
        sql_finding = next(item for item in report["findings"] if item["rule_id"] == "PY-SQLI-001")
        self.assertEqual(sql_finding["file_path"], "src/api.py")
        self.assertIn("src/", report["project_structure"])

        saved_project = self.client.get(
            f"/api/v1/projects/{project['id']}",
            headers=self.headers(token),
        ).json()
        self.assertEqual(saved_project["health_score"], 74)
        self.assertIn("React", saved_project["technology_stack"])
        self.assertIsNotNone(saved_project["last_reviewed_at"])

        pdf = self.client.get(
            f"/api/v1/analyses/{report['id']}/report.pdf",
            headers=self.headers(token),
        )
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b"%PDF-"))

    def test_unsafe_project_archive_fails_without_saving_a_report(self) -> None:
        user = self.register("archive-unsafe@example.com")
        token = self.login(user["email"])
        project = self.client.post(
            "/api/v1/projects",
            headers=self.headers(token),
            json={"name": "unsafe-archive", "description": None, "language": None},
        ).json()

        response = self.client.post(
            f"/api/v1/projects/{project['id']}/reviews",
            headers=self.headers(token),
            files={
                "archive": (
                    "unsafe.zip",
                    self.project_zip({"../outside.py": "print('not extracted')"}),
                    "application/zip",
                )
            },
        )

        self.assertEqual(response.status_code, 422)
        self.assertIn("Unsafe archive path", response.json()["detail"])
        self.assertEqual(
            self.client.get("/api/v1/analyses", headers=self.headers(token)).json(),
            [],
        )
        failed_project = self.client.get(
            f"/api/v1/projects/{project['id']}",
            headers=self.headers(token),
        ).json()
        self.assertEqual(failed_project["status"], ProjectStatus.FAILED.value)

    def test_external_ai_review_requires_explicit_consent(self) -> None:
        user = self.register("consent@example.com")
        response = self.client.post(
            "/api/v1/analyses",
            headers=self.headers(self.login(user["email"])),
            json={
                "file_name": "review.py",
                "source_code": "print('local only')",
                "use_ai": True,
                "external_processing_consent": False,
            },
        )

        self.assertEqual(response.status_code, 422)
        self.assertIn("Explicit consent", response.json()["detail"])

    def test_unavailable_ai_provider_fails_explicitly_instead_of_faking_results(self) -> None:
        user = self.register("ai-disabled@example.com")
        with patch("app.services.ai_review.settings.AI_ENABLED", False):
            response = self.client.post(
                "/api/v1/analyses",
                headers=self.headers(self.login(user["email"])),
                json={
                    "file_name": "review.py",
                    "source_code": "print('local only')",
                    "use_ai": True,
                    "external_processing_consent": True,
                },
            )

        self.assertEqual(response.status_code, 502)
        self.assertIn("not configured", response.json()["detail"])
        self.assertEqual(self.client.get("/api/v1/analyses", headers=self.headers(self.login(user["email"]))).json(), [])

    def test_developer_can_process_tickets_but_users_only_see_their_own(self) -> None:
        customer = self.register("customer@example.com")
        developer = self.register("developer@example.com")
        other_developer = self.register("other-developer@example.com")
        admin = self.register("support-admin@example.com")
        with Session(self.engine) as db:
            developer_user = db.get(User, UUID(developer["id"]))
            developer_user.role = UserRole.DEVELOPER
            db.get(User, UUID(other_developer["id"])).role = UserRole.DEVELOPER
            db.get(User, UUID(admin["id"])).role = UserRole.ADMIN
            db.commit()
        customer_token = self.login(customer["email"])
        developer_token = self.login(developer["email"])
        other_developer_token = self.login(other_developer["email"])
        admin_token = self.login(admin["email"])
        ticket = self.client.post(
            "/api/v1/tickets",
            headers=self.headers(customer_token),
            json={"title": "Help with a review", "description": "I need help understanding the scan results."},
        )
        self.assertEqual(ticket.status_code, 201, ticket.text)
        ticket_id = ticket.json()["id"]
        self.assertEqual(ticket.json()["created_by_name"], "Test Account")
        self.assertEqual(ticket.json()["created_by_email"], customer["email"])

        self.assertEqual(
            self.client.get("/api/v1/tickets", headers=self.headers(developer_token)).json(),
            [],
        )
        staff_queue = self.client.get("/api/v1/tickets", headers=self.headers(developer_token))
        self.assertEqual(staff_queue.status_code, 200)
        assigned = self.client.post(
            f"/api/v1/tickets/{ticket_id}/assign",
            headers=self.headers(admin_token),
            json={"assigned_to_id": developer["id"]},
        )
        self.assertEqual(assigned.status_code, 200, assigned.text)
        self.assertEqual(assigned.json()["assigned_to_id"], developer["id"])
        self.assertEqual(assigned.json()["assigned_to_name"], "Test Account")
        self.assertEqual(len(self.client.get("/api/v1/tickets", headers=self.headers(developer_token)).json()), 1)
        self.assertEqual(
            self.client.get(
                f"/api/v1/tickets/{ticket_id}",
                headers=self.headers(other_developer_token),
            ).status_code,
            404,
        )
        developer_notifications = self.client.get(
            "/api/v1/notifications", headers=self.headers(developer_token)
        ).json()
        assignment_notification = next(
            item for item in developer_notifications if "assigned to you" in item["message"]
        )
        self.assertEqual(
            self.client.patch(
                f"/api/v1/notifications/{assignment_notification['id']}/read",
                headers=self.headers(customer_token),
            ).status_code,
            404,
        )

        message = self.client.post(
            f"/api/v1/tickets/{ticket_id}/messages",
            headers=self.headers(developer_token),
            json={"body": "I reviewed the report and can help with the finding."},
        )
        self.assertEqual(message.status_code, 201, message.text)
        self.assertEqual(message.json()["sender_name"], "Test Account")
        self.assertEqual(
            len(self.client.get(
                f"/api/v1/tickets/{ticket_id}/messages",
                headers=self.headers(customer_token),
            ).json()),
            1,
        )
        reply = self.client.post(
            f"/api/v1/tickets/{ticket_id}/messages",
            headers=self.headers(customer_token),
            json={"body": "Thank you for the explanation."},
        )
        self.assertEqual(reply.status_code, 201, reply.text)
        self.assertTrue(
            any(
                "New message" in item["message"]
                for item in self.client.get(
                    "/api/v1/notifications",
                    headers=self.headers(developer_token),
                ).json()
            )
        )

        update = self.client.patch(
            f"/api/v1/tickets/{ticket_id}",
            headers=self.headers(developer_token),
            json={"status": "in_progress"},
        )
        self.assertEqual(update.status_code, 200, update.text)
        self.assertEqual(update.json()["status"], "in_progress")
        self.assertEqual(
            self.client.get(
                f"/api/v1/tickets/{ticket_id}",
                headers=self.headers(customer_token),
            ).json()["status"],
            "in_progress",
        )
        customer_notifications = self.client.get(
            "/api/v1/notifications", headers=self.headers(customer_token)
        ).json()
        self.assertTrue(any("Ticket status changed" in item["message"] for item in customer_notifications))

        self.assertEqual(
            self.client.patch(
                f"/api/v1/tickets/{ticket_id}",
                headers=self.headers(developer_token),
                json={"status": "closed"},
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/tickets/{ticket_id}/messages",
                headers=self.headers(customer_token),
                json={"body": "This reply should be rejected after closure."},
            ).status_code,
            409,
        )
        activity = self.client.get("/api/v1/admin/activity", headers=self.headers(admin_token))
        self.assertEqual(activity.status_code, 200, activity.text)
        self.assertTrue(any(item["action"] == "ticket.message_created" for item in activity.json()))


if __name__ == "__main__":
    unittest.main()
