"""Test de bout en bout de l'interface ClairSinistre (Playwright, API synchrone).

Lancement : python -m pytest -m e2e tests/e2e
Les captures pleine page sont écrites dans results/screenshots/NN-nom.png.
"""
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

import pytest

pytest.importorskip("playwright.sync_api", reason="Playwright n'est pas installé (requirements-e2e.txt)")
from playwright.sync_api import Error as PlaywrightError  # noqa: E402
from playwright.sync_api import expect, sync_playwright  # noqa: E402

pytestmark = pytest.mark.e2e

ROOT = Path(__file__).resolve().parents[2]
SHOTS = ROOT / "results" / "screenshots"
REVIEW_LOG = ROOT / "results" / "tmp" / "review_log.json"
RAW = ROOT / "data" / "raw"
UPLOADS = RAW / "uploads"
SAMPLE_PHOTO = ROOT / "data" / "sample-claim" / "damage-left-side.svg"
WIDTH, HEIGHT = 1440, 900
TIMEOUT_MS = 60_000


# --- Fixtures ---------------------------------------------------------------------------
def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="module")
def demo_state():
    """Sauvegarde le journal de revue et les dépôts, puis les remet à l'état initial."""
    saved_log = REVIEW_LOG.read_bytes() if REVIEW_LOG.exists() else None
    raw_existed, uploads_existed = RAW.exists(), UPLOADS.exists()
    before = set(UPLOADS.iterdir()) if uploads_existed else set()
    REVIEW_LOG.unlink(missing_ok=True)
    yield
    if saved_log is None:
        REVIEW_LOG.unlink(missing_ok=True)
    else:
        REVIEW_LOG.write_bytes(saved_log)
    if UPLOADS.exists():
        for folder in set(UPLOADS.iterdir()) - before:
            shutil.rmtree(folder, ignore_errors=True)
    for folder, existed in ((UPLOADS, uploads_existed), (RAW, raw_existed)):
        if not existed and folder.exists() and not any(folder.iterdir()):
            folder.rmdir()


@pytest.fixture(scope="module")
def server(demo_state, tmp_path_factory):
    port = free_port()
    log = (tmp_path_factory.mktemp("streamlit") / "server.log").open("w", encoding="utf-8")
    process = subprocess.Popen(
        [sys.executable, "-m", "streamlit", "run", "app.py", "--server.headless", "true",
         "--server.port", str(port), "--browser.gatherUsageStats", "false"],
        cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, env=dict(os.environ, PYTHONIOENCODING="utf-8"),
    )
    base = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 90
        while True:
            if process.poll() is not None:
                pytest.fail(f"Le serveur Streamlit s'est arrêté (code {process.returncode}).")
            try:
                with urlopen(f"{base}/_stcore/health", timeout=2) as response:
                    if response.status == 200:
                        break
            except (URLError, OSError):
                pass
            if time.monotonic() > deadline:
                pytest.fail("Le serveur Streamlit ne répond pas sur /_stcore/health.")
            time.sleep(0.5)
        yield base
    finally:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
        log.close()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        try:
            instance = playwright.chromium.launch(channel="chrome", headless=True)
        except PlaywrightError as error:
            pytest.skip(f"Google Chrome est introuvable : {error.message.splitlines()[0]}")
        yield instance
        instance.close()


@pytest.fixture
def page(browser, server):
    context = browser.new_context(viewport={"width": WIDTH, "height": HEIGHT}, locale="fr-FR",
                                  accept_downloads=True)
    tab = context.new_page()
    tab.set_default_timeout(TIMEOUT_MS)
    errors = []
    tab.on("pageerror", lambda error: errors.append(str(error)))
    tab.base = server
    yield tab
    context.close()
    assert not errors, f"Erreurs JavaScript dans la page : {errors}"


# --- Outils -----------------------------------------------------------------------------
def wait_idle(page):
    page.wait_for_timeout(300)
    page.wait_for_function("() => !document.querySelector('[data-testid=\"stStatusWidget\"]')")
    expect(page.locator('[data-testid="stException"]')).to_have_count(0)


def open_page(page, path):
    page.goto(f"{page.base}/{path}")
    expect(page.locator(".cs-header")).to_contain_text("ClairSinistre")
    wait_idle(page)


def capture(page, name):
    """Capture pleine page : la fenêtre est agrandie à la hauteur du contenu, puis restaurée."""
    wait_idle(page)
    height = page.evaluate("() => Math.max(document.querySelector('[data-testid=\"stMain\"]')?.scrollHeight || 0,"
                           " document.documentElement.scrollHeight)")
    page.set_viewport_size({"width": WIDTH, "height": max(HEIGHT, height)})
    page.wait_for_timeout(600)
    SHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=SHOTS / f"{name}.png", full_page=True)
    page.set_viewport_size({"width": WIDTH, "height": HEIGHT})
    expect(page.locator('[data-testid="stException"]')).to_have_count(0)


def decision_card(page):
    card = page.locator("section.cs-decision")
    expect(card).to_be_visible()
    return card


def case_picker(page):
    return page.get_by_role("combobox", name="Dossier à consulter")


def open_result(page, claim_id):
    open_page(page, f"resultat?dossier={claim_id}")
    expect(case_picker(page)).to_have_value(re.compile(re.escape(claim_id)))
    return decision_card(page)


def amount_1550():
    return re.compile(r"1[\s  ]550")


# --- Parcours ---------------------------------------------------------------------------
def test_01_accueil(page):
    open_page(page, "")
    expect(page.locator(".cs-header .cs-name")).to_have_text("ClairSinistre")
    expect(page.locator(".cs-disclaimer")).to_contain_text("ne constitue pas une décision d'assurance réelle")
    expect(page.locator(".cs-kpi")).to_have_count(4)
    expect(page.get_by_text("citations valides")).to_be_visible()
    capture(page, "01-accueil")


def test_02_resultat_syn_001(page):
    card = open_result(page, "CLM-SYN-001")
    expect(card).to_have_attribute("aria-label", "Décision : Couvert")
    expect(card).to_contain_text("Ce sinistre est couvert")
    expect(card).to_contain_text(amount_1550())
    expect(page.locator(".cs-pill", has_text="Faible")).to_be_visible()
    capture(page, "02-resultat-syn-001-couvert")


def test_03_resultat_syn_002(page):
    card = open_result(page, "CLM-SYN-002")
    expect(card).to_have_attribute("aria-label", "Décision : Revue humaine")
    expect(card).to_contain_text("Il manque le devis de réparation")
    expect(page.get_by_text("Aucun devis de réparation exploitable n'a été fourni.")).to_be_visible()
    capture(page, "03-resultat-syn-002-revue-humaine")


def test_04_resultat_syn_003(page):
    card = open_result(page, "CLM-SYN-003")
    expect(card).to_have_attribute("aria-label", "Décision : Revue de vérification")
    expect(page.get_by_text("Le devis est daté avant le sinistre", exact=True)).to_be_visible()
    capture(page, "04-resultat-syn-003-verification")


def test_05_resultat_syn_004(page):
    card = open_result(page, "CLM-SYN-004")
    expect(card).to_have_attribute("aria-label", "Décision : Non couvert")
    expect(card).to_contain_text("n'est pas couvert")
    expect(page.locator(".cs-card", has_text="Règle appliquée")).to_contain_text("C-02")
    capture(page, "05-resultat-syn-004-non-couvert")


def test_06_08_onglets_syn_003(page):
    open_result(page, "CLM-SYN-003")
    page.get_by_role("tab", name="Clauses citées").click()
    expect(page.get_by_text(re.compile(r"Citation vérifiée · niveau 3/3")).first).to_be_visible()
    expect(page.get_by_text(re.compile(r"C-04 · ")).first).to_be_visible()
    capture(page, "06-syn-003-clauses-citees")
    page.get_by_role("tab", name="Parcours du dossier").click()
    expect(page.locator(".cs-timeline")).to_contain_text("Contrôle des citations")
    capture(page, "07-syn-003-parcours")
    page.get_by_role("tab", name="Projet de lettre").click()
    expect(page.locator(".cs-letter")).to_contain_text("CLM-SYN-003")
    expect(page.locator(".st-key-letter_CLM-SYN-003 button")).to_contain_text("Télécharger le projet de lettre")
    capture(page, "08-syn-003-projet-de-lettre")


def test_09_10_declarer_exemple(page):
    open_page(page, "declarer")
    page.get_by_role("button", name="Remplir avec un exemple").click()
    expect(page.get_by_text("Police sélectionnée.")).to_be_visible()
    expect(page.get_by_text("Pièces d'exemple jointes")).to_be_visible()
    analyse = page.locator(".st-key-submit_claim button")
    expect(analyse).to_be_enabled()
    capture(page, "09-declarer-exemple-rempli")
    analyse.click()
    page.wait_for_url(re.compile(r"/resultat"))
    card = decision_card(page)
    expect(case_picker(page)).to_have_value(re.compile(r"^CLM-UPL-.* dossier déposé$"))
    expect(card).to_have_attribute("aria-label", re.compile(r"^Décision : "))
    capture(page, "10-declarer-exemple-resultat")


def test_11_declarer_sans_devis(page):
    open_page(page, "declarer")
    page.get_by_role("button", name="Remplir avec un exemple").click()
    page.get_by_role("button", name="Retirer les pièces d'exemple").click()
    expect(page.get_by_text("Pièces d'exemple jointes")).to_have_count(0)
    photos = page.locator('[data-testid="stFileUploader"]', has_text="Photos des dommages")
    photos.locator('input[type="file"]').set_input_files(SAMPLE_PHOTO)
    expect(photos).to_contain_text(SAMPLE_PHOTO.name)
    expect(page.get_by_text("Aucun devis : le dossier sera confié à un gestionnaire", exact=False)).to_be_visible()
    page.locator(".st-key-submit_claim button").click()
    page.wait_for_url(re.compile(r"/resultat"))
    card = decision_card(page)
    expect(card).to_have_attribute("aria-label", "Décision : Revue humaine")
    expect(card).to_contain_text("Il manque le devis de réparation")
    capture(page, "11-declarer-sans-devis-revue-humaine")


def test_12_formulaire_incomplet(page):
    open_page(page, "declarer")
    expect(page.locator(".st-key-submit_claim button")).to_be_disabled()
    expect(page.get_by_text("Choisissez la police d'assurance.")).to_be_visible()
    capture(page, "12-declarer-formulaire-incomplet")


def test_13_14_file_de_revue(page):
    open_page(page, "revue")
    table = page.locator('[data-testid="stTable"]')
    expect(table).to_contain_text("CLM-SYN-002")
    expect(table).to_contain_text("CLM-SYN-003")
    capture(page, "13-file-de-revue")
    page.locator(".st-key-review_validate_CLM-SYN-002 button").click()
    expect(table).to_contain_text("Orientation validée")
    expect(page.get_by_text("Statut : Orientation validée")).to_be_visible()
    capture(page, "14-file-de-revue-orientation-validee")
    page.get_by_role("switch", name="Masquer les dossiers déjà traités").click(force=True)
    expect(table).not_to_contain_text("CLM-SYN-002")
    expect(table).to_contain_text("CLM-SYN-003")
    wait_idle(page)


def test_15_performance(page):
    open_page(page, "performance")
    expect(page.locator(".cs-kpi", has_text="dossiers de référence conformes")).to_contain_text("4/4")
    expect(page.locator(".cs-kpi", has_text="scénarios conformes")).to_contain_text("11/11")
    expect(page.locator('[data-testid="stVegaLiteChart"]').first).to_be_visible()
    capture(page, "15-performance-et-limites")


def test_16_methode(page):
    open_page(page, "methode")
    expect(page.locator('[data-testid="stTable"]', has_text="S7").first).to_contain_text("Le devis est daté avant le sinistre")
    expect(page.get_by_text("Ce que l'arbitre voit, et ce qu'il ne voit pas")).to_be_visible()
    capture(page, "16-methode")


def test_17_mode_expert_et_rechargement(page):
    open_result(page, "CLM-SYN-001")
    expect(page.get_by_text("ev-form-incident", exact=True)).to_have_count(0)
    page.get_by_role("switch", name="Mode expert").click(force=True)
    expect(page.locator(".cs-ev code", has_text="ev-form-incident")).to_be_visible()
    expect(page.get_by_role("tab", name="Mode expert")).to_be_visible()
    capture(page, "17-mode-expert-syn-001")
    page.reload()
    card = decision_card(page)
    expect(card).to_contain_text("Ce sinistre est couvert")
    wait_idle(page)
