import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.cli import create_initial_admin
from app.core.security import verify_password
from app.db.base_class import Base
from app.models.user import User, UserRole


class AdminBootstrapTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()

    def test_creates_first_admin_with_a_hashed_password(self) -> None:
        admin = create_initial_admin(
            self.db,
            "First Administrator",
            "FIRST.ADMIN@example.com",
            "secure-bootstrap-password",
        )

        self.assertEqual(admin.role, UserRole.ADMIN)
        self.assertEqual(admin.email, "first.admin@example.com")
        self.assertNotEqual(admin.hashed_password, "secure-bootstrap-password")
        self.assertTrue(verify_password("secure-bootstrap-password", admin.hashed_password))

    def test_promotes_an_existing_account_and_refuses_a_second_bootstrap(self) -> None:
        existing = User(
            full_name="Existing Account",
            email="existing@example.com",
            hashed_password="unused",
            role=UserRole.USER,
        )
        self.db.add(existing)
        self.db.commit()

        promoted = create_initial_admin(
            self.db,
            "Ignored Name",
            "EXISTING@example.com",
            "secure-bootstrap-password",
        )
        self.assertEqual(promoted.id, existing.id)
        self.assertEqual(promoted.role, UserRole.ADMIN)
        self.assertTrue(verify_password("secure-bootstrap-password", promoted.hashed_password))

        with self.assertRaisesRegex(ValueError, "administrator already exists"):
            create_initial_admin(
                self.db,
                "Second Administrator",
                "second@example.com",
                "another-secure-password",
            )


if __name__ == "__main__":
    unittest.main()
