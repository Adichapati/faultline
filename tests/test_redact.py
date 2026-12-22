"""Every key, token, password and person in these tests is invented. Secret scanners will flag them; none opens anything."""
import unittest

from faultline.redact import Redactor


class RedactTest(unittest.TestCase):
    def setUp(self):
        self.r = Redactor()

    def assertHidden(self, secret, text):
        self.assertNotIn(secret, self.r.mask(text))

    def test_credentials_are_hidden(self):
        cases = {
            "pcl_7sh2k9fjq3mzx8v4bn6tw5rcd2pyg8ha": "headers=Authorization: Bearer pcl_7sh2k9fjq3mzx8v4bn6tw5rcd2pyg8ha",
            "hunter2pass": "db password=hunter2pass host=db1",
            "s3cr3tPw": "postgresql://etl:s3cr3tPw@db.internal:5432/dw",
            "AKIAIOSFODNN7EXAMPLE": "using key AKIAIOSFODNN7EXAMPLE",
            "AIzaSyA1234567890abcdefghijklmnopqrstuv": "key AIzaSyA1234567890abcdefghijklmnopqrstuv",
            "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abcDEF123_-x": "jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abcDEF123_-x",
            "MIIEvQIBADANBg": "-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBg\n-----END PRIVATE KEY-----",
            "Zx81kQ02": '{"api_key": "Zx81kQ02"}',
        }
        for secret, text in cases.items():
            with self.subTest(text=text[:30]):
                self.assertHidden(secret, text)

    def test_personal_data_is_hidden(self):
        cases = {
            "priya.s@gmail.com": "row rejected for priya.s@gmail.com",
            "98765 43210": "call +91 98765 43210",
            "4111 1111 1111 1111": "card 4111 1111 1111 1111",
            "Priya Sharma": '{"customer_name": "Priya Sharma"}',
        }
        for secret, text in cases.items():
            with self.subTest(text=text):
                self.assertHidden(secret, text)

    def test_the_same_secret_keeps_one_label_so_a_rotation_stays_visible(self):
        first = self.r.mask("token=abcd1234efgh5678")
        self.assertEqual(first, self.r.mask("token=abcd1234efgh5678"))
        self.assertNotEqual(first, self.r.mask("token=zzzz9999yyyy8888"))

    def test_diagnostic_identifiers_survive(self):
        for text in ("commit 9f8c1d2e3b4a5968778695a4b3c2d1e0f9a8b7c6", 'secret = "source_token"', "secret_version = 3",
                     "shipment SH48201733 scan SC2026111700042", "run=2026-11-17 rows=1229 at 02:00:20.078",
                     "etl-runner@acme-prod.iam.gserviceaccount.com lacks bigquery.tables.get",
                     "job 3f2b8c1e-55aa-4f10-9c3e-8d7a6b5c4d3e", "tokens used: 1200", "max_file_kb=256"):
            with self.subTest(text=text):
                self.assertEqual(self.r.mask(text), text)


if __name__ == "__main__":
    unittest.main()
