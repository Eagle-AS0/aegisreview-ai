import unittest

from app.core.security import hash_password, verify_password


class PasswordTests(unittest.TestCase):
    def test_password_hash_and_verification(self) -> None:
        hashed = hash_password("correct horse battery staple")

        self.assertTrue(verify_password("correct horse battery staple", hashed))
        self.assertFalse(verify_password("incorrect horse battery staple", hashed))

    def test_passwords_over_bcrypt_byte_limit_are_rejected_not_truncated(self) -> None:
        with self.assertRaises(ValueError):
            hash_password("é" * 37)
        self.assertFalse(verify_password("é" * 37, "$2b$12$invalid"))


if __name__ == "__main__":
    unittest.main()
