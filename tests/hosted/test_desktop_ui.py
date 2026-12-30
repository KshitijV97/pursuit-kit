"""Headless native wizard coverage using only synthetic information."""
import os
from threading import Event, get_ident
import time
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch
from importlib.util import find_spec

from tests.hosted import test_desktop
from tests.hosted.test_desktop import AUTH, EMAIL, HOST
from tests.hosted.test_paid_workspace import FACTOR
import httpx

@skipUnless(find_spec("PySide6") and find_spec("qrcode"), "Install requirements-harness.txt for UI tests")
class DialogTest(TestCase):
    def setUp(self):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from PySide6.QtWidgets import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.app.setQuitOnLastWindowClosed(False)

    def test_invalid_password_stays_on_form(self):
        from desktop.account import Target
        from desktop.wizard import CredentialsPanel

        target = Target(HOST, AUTH, "Codex", 19877)
        for mode in ("Create account", "Reset password", "Finish password reset"):
            with self.subTest(mode=mode):
                panel = CredentialsPanel(target, mode)
                panel.show()
                panel.address.setText(EMAIL)
                for value, repeated, field, message in [
                    ("a" * 11, "a" * 11, panel.password, "Use at least 12 characters."),
                    ("a" * 1025, "a" * 1025, panel.password, "Use at most 1,024 characters."),
                    ("a" * 12, "b" * 12, panel.confirm, "Passwords do not match."),
                ]:
                    panel.password.setText(value)
                    panel.confirm.setText(repeated)
                    self.assertEqual(field.accessibleDescription(), message)
                    panel.accept()
                    self.assertTrue(panel.isVisible())
                    self.assertTrue(panel.errors[field].isVisible())
                    self.assertEqual(panel.address.text(), EMAIL)
                    self.assertEqual(panel.focusWidget(), field)
                panel.confirm.setText(panel.password.text())
                self.assertFalse(any(label.isVisible() for label in panel.errors.values()))
                panel.accept()
                self.assertFalse(panel.isVisible())

    def test_existing_password_is_not_checked_against_new_rules(self):
        from desktop.account import Target
        from desktop.wizard import CredentialsPanel

        for mode in ("Sign in", "Finish email confirmation"):
            panel = CredentialsPanel(Target(HOST, AUTH, "Codex", 19877), mode)
            panel.address.setText(EMAIL)
            panel.password.setText("short")
            panel.accept()
            self.assertTrue(panel.result())

    def test_dialog_signup(self):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QLabel, QLineEdit, QCheckBox
        from hosted.identity import PasswordRejected
        from desktop.wizard import run_steps

        app = self.app
        case = test_desktop.HarnessTest()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.identity.factors = lambda token: []
        case.identity.enroll = lambda token: {"id": FACTOR, "totp": {"secret": "A" * 32}}
        original = case.http.get

        def get(url, **kwargs):
            if url.startswith(AUTH):
                return httpx.Response(303, headers={"location": HOST + "/sign-up/confirmed?code=test"})
            return original(url, **kwargs)

        seen, masked, retries, permission_help = [], [], [], []
        call = case.identity.call

        def reject_first_password(method, path, data=None, token=None):
            if path.startswith("/signup?") and data["password"] == "weak-example":
                raise PasswordRejected("weak_password")
            return call(method, path, data, token)

        case.identity.call = reject_first_password

        def fill():
            panel = app.activeModalWidget()
            if not panel:
                return
            title = panel.findChild(QLabel, "title").text()
            seen.append(title)
            inputs = panel.findChildren(QLineEdit)
            if title == "Create account":
                if seen.count(title) == 1:
                    inputs[0].setText(EMAIL)
                    value = "weak-example"
                    masked.extend(inputs[1:])
                else:
                    retries.append((inputs[0].text(), inputs[1].accessibleDescription()))
                    value = "test-password"
                for edit in inputs[1:]:
                    edit.setText(value)
            if title == "Verify your inbox":
                inputs[0].setText(AUTH + "/auth/v1/verify?token=test&type=signup&redirect_to=" +
                                  HOST + "/sign-up/confirmed")
                masked.append(inputs[0])
            if title == "Set up your authenticator":
                inputs[0].setText("123456")
                masked.append(inputs[0])
            if title == "Career profile":
                inputs[0].setText("Example")
                permission = panel.findChildren(QCheckBox)[0]
                permission_help.extend([permission.toolTip(), permission.accessibleDescription()])
                permission.setChecked(True)
            for index, field in enumerate(masked):
                if isinstance(field, QLineEdit):
                    masked[index] = field.echoMode() == QLineEdit.EchoMode.Password
            panel.accept()

        timer = QTimer()
        timer.timeout.connect(fill)
        timer.start(40)
        timeout = QTimer()
        timeout.setSingleShot(True)
        timeout.timeout.connect(app.quit)
        timeout.start(15000)
        vault = Mock()
        try:
            with patch.object(case.http, "get", side_effect=get):
                self.assertEqual(run_steps(case.flow, vault), "Connected")
        finally:
            timer.stop()
            timeout.stop()
        self.assertEqual(masked, [True] * 4)
        self.assertEqual(permission_help[0], permission_help[1])
        self.assertIn("still receive selected evidence", permission_help[0])
        self.assertEqual(len(retries), 1)
        self.assertEqual(retries[0][0], EMAIL)
        self.assertIn("too weak", retries[0][1])
        self.assertEqual(seen, ["Connect your workspace", "Create account", "Create account", "Verify your inbox",
                                "Set up your authenticator", "Career profile", "Authorize Codex?"])
        vault.replace.assert_called_once()


@skipUnless(find_spec("PySide6") and find_spec("qrcode"), "Install requirements-harness.txt for UI tests")
class ConnectionDialogTest(TestCase):
    def setUp(self):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from PySide6.QtWidgets import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.app.setQuitOnLastWindowClosed(False)

    def test_connection_status_is_off_ui_thread_and_cancellable(self):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QLabel, QPushButton
        from desktop.account import Target
        from desktop.wizard import Cancelled, wait_for_connection

        main_thread = get_ident()
        seen_threads, seen_titles = [], []
        release = Event()

        class SlowHTTP:
            def get(self, path, timeout=None):
                seen_threads.append(get_ident())
                release.wait(5)
                return SimpleNamespace(status_code=200, headers={},
                                       json=lambda: {"status": "ready"})

        flow = SimpleNamespace(http=SlowHTTP(), target=Target(HOST, AUTH, "Codex", 19877))

        def cancel():
            panel = self.app.activeModalWidget()
            if panel:
                seen_titles.append(panel.findChild(QLabel, "title").text())
                for button in panel.findChildren(QPushButton):
                    if button.text() == "Cancel":
                        button.click()
                        return

        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(cancel)
        timer.start(450)
        started = time.monotonic()
        try:
            with self.assertRaises(Cancelled):
                wait_for_connection(flow)
        finally:
            timer.stop()
            release.set()
        self.assertLess(time.monotonic() - started, 3.0)
        self.assertEqual(seen_titles, ["Connecting to your workspace"])
        self.assertTrue(seen_threads)
        self.assertTrue(all(thread != main_thread for thread in seen_threads))

    def test_connection_status_auto_closes_when_ready(self):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QLabel
        from desktop.account import Target
        from desktop.wizard import wait_for_connection

        release = Event()
        seen = []

        class SlowHTTP:
            def get(self, path, timeout=None):
                release.wait(5)
                return SimpleNamespace(status_code=200, headers={},
                                       json=lambda: {"status": "ready"})

        flow = SimpleNamespace(http=SlowHTTP(), target=Target(HOST, AUTH, "Codex", 19877))

        def inspect():
            panel = self.app.activeModalWidget()
            if panel:
                seen.append(panel.findChild(QLabel, "title").text())
                release.set()

        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(inspect)
        timer.start(450)
        try:
            wait_for_connection(flow)
        finally:
            timer.stop()
            release.set()
        self.assertEqual(seen, ["Connecting to your workspace"])
