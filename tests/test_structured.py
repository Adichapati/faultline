import unittest

from faultline.structured import parse


class ParseTest(unittest.TestCase):
    def test_yaml_with_nested_lists_quotes_and_blocks(self):
        value, lines = parse(
            "---\n"
            "name: etl  # the job\n"
            "tasks:\n"
            "- id: pull\n"
            "  url: \"https://x.example/#frag\"\n"
            "  tags: [a, 'b c', 3]\n"
            "- id: load\n"
            "  env: {MODE: fast, RETRIES: 2}\n"
            "  script: |\n"
            "    line one\n"
            "    line two\n"
            "  after:\n"
            "    - pull\n"
            "on: true\n", ".yaml")
        self.assertEqual(value, {
            "name": "etl", "on": True, "tasks": [
                {"id": "pull", "url": "https://x.example/#frag", "tags": ["a", "b c", 3]},
                {"id": "load", "env": {"MODE": "fast", "RETRIES": 2}, "script": "line one\nline two", "after": ["pull"]}]})
        self.assertEqual((lines["/tasks/1/env"], lines["/tasks/1/after/0"], lines["/on"]), (8, 13, 14))

    def test_toml_arrays_of_tables(self):
        value, lines = parse('[a]\nx = 1\n[[checks]]\nmin = 5\n[[checks]]\nmin = 6\n', ".toml")
        self.assertEqual(value["checks"][1]["min"], 6)
        self.assertEqual((lines["/a/x"], lines["/checks/1/min"]), (2, 6))

    def test_terraform_blocks(self):
        value, lines = parse('resource "google_storage_bucket" "raw" {\n  location = "US"\n  versioning {\n'
                             '    enabled = true\n  }\n}\n', ".tf")
        self.assertEqual(value["resource.google_storage_bucket.raw"], {"location": "US", "versioning": {"enabled": True}})
        self.assertEqual(lines["/resource.google_storage_bucket.raw/versioning/enabled"], 4)

    def test_ini_and_env(self):
        self.assertEqual(parse("[core]\nparallelism = 32\n", ".cfg")[0], {"core": {"parallelism": 32}})
        self.assertEqual(parse("export MODE=fast\nN=3\n", ".env")[0], {"MODE": "fast", "N": 3})


if __name__ == "__main__":
    unittest.main()
