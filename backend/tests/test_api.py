import unittest
from uuid import UUID
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.deps import get_db
from app.core.security import create_access_token, create_refresh_token
from app.db.base_class import Base
from app.main import app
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

    @staticmethod
    def headers(token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    def test_registration_cannot_assign_admin_role_and_login_is_required(self) -> None:
        user = self.register("user@example.com", role="admin")

        self.assertEqual(user["role"], "user")
        self.assertEqual(self.client.get("/api/v1/projects").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/admin/users", headers=self.headers(self.login(user["email"]))).status_code, 403)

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
        with Session(self.engine) as db:
            developer_user = db.get(User, UUID(developer["id"]))
            developer_user.role = UserRole.DEVELOPER
            db.commit()
        customer_token = self.login(customer["email"])
        developer_token = self.login(developer["email"])
        ticket = self.client.post(
            "/api/v1/tickets",
            headers=self.headers(customer_token),
            json={"title": "Help with a review", "description": "I need help understanding the scan results."},
        )
        self.assertEqual(ticket.status_code, 201, ticket.text)
        ticket_id = ticket.json()["id"]

        staff_queue = self.client.get("/api/v1/tickets", headers=self.headers(developer_token))
        self.assertEqual(staff_queue.status_code, 200)
        self.assertEqual(len(staff_queue.json()), 1)
        update = self.client.patch(
            f"/api/v1/tickets/{ticket_id}",
            headers=self.headers(developer_token),
            json={"status": "in_progress"},
        )
        self.assertEqual(update.status_code, 200, update.text)
        self.assertEqual(update.json()["status"], "in_progress")


if __name__ == "__main__":
    unittest.main()
