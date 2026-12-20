"""Headless native wizard coverage using only synthetic information."""
import os
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch
from importlib.util import find_spec

from tests.hosted import test_desktop
from tests.hosted.test_desktop import AUTH, EMAIL, HOST
from tests.hosted.test_paid_workspace import FACTOR
import httpx

@skipUnless(find_spec("PySide6") and find_spec("qrcode"), "Install requirements-harness.txt for UI tests")
class DialogTest(TestCase):
    def test_dialog_signup(self):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QCheckBox
        from desktop.wizard import run_steps

        app = QApplication.instance() or QApplication([])
        app.setQuitOnLastWindowClosed(False)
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

        seen, masked = [], []

        def fill():
            panel = app.activeModalWidget()
            if not panel:
                return
            title = panel.findChild(QLabel, "title").text()
            seen.append(title)
            inputs = panel.findChildren(QLineEdit)
            if title == "Create account":
                for edit, value in zip(inputs, [EMAIL, "test-password", "test-password"]):
                    edit.setText(value)
                masked.extend(inputs[1:])
            if title == "Verify your inbox":
                inputs[0].setText(AUTH + "/auth/v1/verify?token=test&type=signup&redirect_to=" +
                                  HOST + "/sign-up/confirmed")
                masked.append(inputs[0])
            if title == "Set up your authenticator":
                inputs[0].setText("123456")
                masked.append(inputs[0])
            if title == "Career profile":
                inputs[0].setText("Example")
                panel.findChildren(QCheckBox)[0].setChecked(True)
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
        self.assertEqual(seen, ["Connect your workspace", "Create account", "Verify your inbox",
                                "Set up your authenticator", "Career profile", "Authorize Codex?"])
        vault.replace.assert_called_once()
