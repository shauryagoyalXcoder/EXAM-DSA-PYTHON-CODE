"""Render every Streamlit page against a temporary database."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import logic as L
from streamlit.testing.v1 import AppTest


class SmokeTest(unittest.TestCase):
    def test_pages(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(L, 'DB_PATH', str(Path(tmp) / 'db.json')):
            app = AppTest.from_file(str(Path(__file__).with_name('app.py')), default_timeout=30).run()
            self.assertFalse(app.exception, str(app.exception))
            for page in ['Marketplace', 'Wallet', 'My Sessions', 'Mentor Desk']:
                with self.subTest(page=page):
                    app.radio(key='page').set_value(page).run()
                    self.assertFalse(app.exception, str(app.exception))
                    self.assertEqual(app.radio(key='page').value, page)


if __name__ == '__main__':
    unittest.main(verbosity=2)
