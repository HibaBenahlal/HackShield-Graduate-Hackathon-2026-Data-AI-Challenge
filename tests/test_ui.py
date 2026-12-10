"""Tests de l'interface ClairSinistre avec streamlit.testing.v1.AppTest."""
import re
import shutil
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
UPLOADS = ROOT / "data" / "raw" / "uploads"
PAGES = ["ui/pages/accueil.py", "ui/pages/declarer.py", "ui/pages/resultat.py", "ui/pages/revue.py",
         "ui/pages/performance.py", "ui/pages/methode.py"]
FORBIDDEN = re.compile(r"fraudeu|frauduleu", re.IGNORECASE)


def open_page(page, **state):
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    for key, value in state.items():
        app.session_state[key] = value
    app.run()
    if page != PAGES[0]:
        app.switch_page(page)
        app.run()
    return app


def visible_text(app):
    parts = [element.value for kind in ("title", "markdown", "caption", "info", "success", "warning", "error")
             for element in getattr(app, kind)]
    return re.sub(r"[  ]", " ", "\n".join(str(part) for part in parts))


class InterfaceTests(unittest.TestCase):
    def test_every_page_loads_without_exception(self):
        for page in PAGES:
            for expert in (False, True):
                with self.subTest(page=page, expert=expert):
                    app = open_page(page, expert_mode=expert)
                    self.assertFalse(app.exception, [error.value for error in app.exception])
                    text = visible_text(app)
                    self.assertIn("ClairSinistre", text)
                    self.assertIsNone(FORBIDDEN.search(text))

    def test_syn_001_result_shows_covered_and_amount(self):
        app = open_page("ui/pages/resultat.py", selected_case="CLM-SYN-001")
        self.assertFalse(app.exception)
        text = visible_text(app)
        self.assertIn("Ce sinistre est couvert", text)
        self.assertIn("1 550", text)
        self.assertIn("Citation vérifiée", text)

    def test_verification_wording_for_syn_003(self):
        app = open_page("ui/pages/resultat.py", selected_case="CLM-SYN-003")
        text = visible_text(app)
        self.assertIn("Revue de vérification", text)
        self.assertIn("Le devis est daté avant le sinistre", text)
        self.assertNotIn("revue fraude", text.lower())

    def test_review_queue_lists_syn_002_and_syn_003(self):
        app = open_page("ui/pages/revue.py")
        self.assertFalse(app.exception)
        table = app.table[0].value
        identifiers = set(table["Dossier"])
        self.assertLessEqual({"CLM-SYN-002", "CLM-SYN-003"}, identifiers)
        self.assertNotIn("CLM-SYN-001", identifiers)
        self.assertEqual(table["Dossier"].iloc[0], "CLM-SYN-003")

    def test_example_submission_produces_a_decision(self):
        before = set(UPLOADS.glob("CLM-UPL-*")) if UPLOADS.exists() else set()
        app = open_page("ui/pages/declarer.py")
        try:
            app.button(key="fill_example").click().run()
            self.assertFalse(app.button(key="submit_claim").disabled)
            app.button(key="submit_claim").click().run()
            self.assertFalse(app.exception, [error.value for error in app.exception])
            claim_id = app.session_state["selected_case"]
            self.assertTrue(claim_id.startswith("CLM-UPL-"))
            self.assertIn(claim_id, app.session_state["uploaded"])
            decision = app.session_state["uploaded"][claim_id]["decision"]
            self.assertIn(decision["decision"], {"covered", "not_covered", "undetermined"})
            self.assertTrue((UPLOADS / claim_id / "claim.json").exists())
            self.assertIn("Résultat d'un dossier", visible_text(app))
        finally:
            for folder in set(UPLOADS.glob("CLM-UPL-*")) - before:
                shutil.rmtree(folder, ignore_errors=True)

    def test_incomplete_form_cannot_be_submitted(self):
        app = open_page("ui/pages/declarer.py")
        self.assertTrue(app.button(key="submit_claim").disabled)


if __name__ == "__main__":
    unittest.main()
