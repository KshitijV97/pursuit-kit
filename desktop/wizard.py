"""Separate native process. Never use the model's terminal for private input."""
from urllib.parse import quote

import httpx
import qrcode
from PySide6.QtCore import Qt, QTimer, QEasingCurve, QPropertyAnimation
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QLabel, QLineEdit,
    QPlainTextEdit, QVBoxLayout, QScrollArea, QWidget, QGraphicsOpacityEffect,
)

from desktop.account import AccountFlow, SetupError
from desktop.vault import Vault


class Cancelled(Exception):
    pass


def qr_image(secret, email):
    uri = f"otpauth://totp/Pursuit%20Kit:{quote(email, safe='')}?secret={secret}&issuer=Pursuit%20Kit"
    qr = qrcode.QRCode(border=4)
    qr.add_data(uri)
    rows = qr.get_matrix()
    image = QImage(len(rows), len(rows), QImage.Format.Format_RGB32)
    for y, row in enumerate(rows):
        for x, dark in enumerate(row):
            image.setPixel(x, y, 0xff000000 if dark else 0xffffffff)
    return QPixmap.fromImage(image).scaled(len(rows) * 4, len(rows) * 4)


class Panel(QDialog):
    def __init__(self, target, title, hint):
        super().__init__()
        self.setWindowTitle("Pursuit Kit · " + target.client)
        self.setMinimumWidth(490)
        self.setStyleSheet("""
            QDialog, QScrollArea, QWidget#content { background: #fbfcfa; border: none; }
            QLabel, QCheckBox { color: #314e44; font-size: 14px; }
            QLabel#brand { background: #103b30; color: #d7f596; padding: 14px 18px;
                border-radius: 12px; font-size: 15px; font-weight: 650; }
            QLabel#origin { color: #52685f; font-size: 12px; }
            QLabel#title { color: #142f29; font-size: 25px; font-weight: 700; padding-top: 6px; }
            QLineEdit, QPlainTextEdit, QComboBox { background: white; color: #142f29;
                border: 1px solid #bacbc1; border-radius: 9px; padding: 9px; font-size: 14px;
                selection-background-color: #105540; selection-color: white; }
            QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus { border: 2px solid #105540; padding: 8px; }
            QLineEdit:disabled, QPlainTextEdit:disabled { background: #edf2ed; color: #53665e; }
            QPushButton { padding: 10px 20px; font-size: 14px; font-weight: 600;
                color: #105540; background: #e6efe7; border-radius: 10px; }
            QPushButton:hover { background: #d7e7da; }
            QPushButton:default { color: white; background: #105540; }
            QPushButton:default:hover { background: #083d30; }
            QPushButton:pressed { padding-top: 12px; padding-bottom: 8px; }
        """)
        self.layout_box = QVBoxLayout(self)
        self.layout_box.setContentsMargins(22, 18, 22, 18)
        self.layout_box.setSpacing(16)
        self.scroller = QScrollArea()
        self.scroller.setWidgetResizable(True)
        self.content = QWidget()
        self.content.setObjectName("content")
        self.box = QVBoxLayout(self.content)
        self.box.setContentsMargins(4, 4, 4, 4)
        self.box.setSpacing(9)
        self.scroller.setWidget(self.content)
        self.layout_box.addWidget(self.scroller)
        self.note("Pursuit Kit     /     " + target.client).setObjectName("brand")
        self.note(target.origin).setObjectName("origin")
        self.note(title).setObjectName("title")
        self.note(hint)
        QTimer.singleShot(900_000, self, self.reject)

    def note(self, text):
        label = QLabel()
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        label.setText(text)
        self.box.addWidget(label)
        return label

    def field(self, label, value="", private=False):
        self.note(label)
        edit = QLineEdit()
        edit.setAccessibleName(label)
        if private:
            edit.setEchoMode(QLineEdit.EchoMode.Password)
        edit.setText(value)
        self.box.addWidget(edit)
        return edit

    def show_step(self, action, cancel=True):
        buttons = QDialogButtonBox()
        ok = buttons.addButton(action, QDialogButtonBox.ButtonRole.AcceptRole)
        if cancel:
            buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        ok.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.layout_box.addWidget(buttons)
        # Keep the action row reachable even on small laptop displays.
        self.ensurePolished()
        height = self.box.totalHeightForWidth(464)
        self.resize(520, min(max(320, height + 108), self.screen().availableGeometry().height() - 70))
        self.style_hints = QApplication.styleHints()
        if self.style_hints.accessibility().motionPreference() == Qt.MotionPreference.NoPreference:
            effect = QGraphicsOpacityEffect(self.content)
            self.content.setGraphicsEffect(effect)
            fade = QPropertyAnimation(effect, b"opacity", self)
            fade.setDuration(210)
            fade.setStartValue(0.25)
            fade.setEndValue(1.0)
            fade.setEasingCurve(QEasingCurve.Type.OutCubic)
            fade.finished.connect(lambda: self.content.setGraphicsEffect(None))
            fade.start()
        QTimer.singleShot(0, self, self.raise_)
        QTimer.singleShot(0, self, self.activateWindow)
        if not self.exec():
            raise Cancelled


def verify_mail(flow, recovery=False):
    panel = Panel(flow.target, "Verify your inbox",
                  "Copy the original link address from the latest email without opening it. "
                  "Paste it here only. The harness checks the sender’s project and destination.")
    link = panel.field("Password reset link" if recovery else "Confirmation link", private=True)
    panel.show_step("Verify link")
    value = link.text().strip()
    if QApplication.clipboard().text().strip() == value:
        QApplication.clipboard().clear()
    flow.verify_mail(value, recovery)


def verify_factor(flow, email, recovery=False):
    form = flow.factors()
    for attempt in range(3):
        panel = Panel(flow.target, "Set up your authenticator" if form.secret else "Verify your authenticator",
                      "Scan this QR code in your authenticator app. Keep the setup key private."
                      if form.secret else "Use the code for your Pursuit Kit account.")
        if form.secret:
            label = panel.note("")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setPixmap(qr_image(form.secret, email))
            panel.note("Manual setup key  " + form.secret)
        selection = QComboBox()
        for i in range(len(form.factors)):
            selection.addItem(f"Authenticator {i+1}")
        if len(form.factors) > 1:
            panel.box.addWidget(selection)
        if attempt:
            panel.note("That code did not work. Wait for the next code and try again.")
        code = panel.field("Six-digit code", private=True)
        code.setMaxLength(6)
        panel.show_step("Verify")
        try:
            flow.verify(form, form.factors[selection.currentIndex()], code.text(), recovery)
            return
        except SetupError:
            if attempt == 2:
                raise


def profile(flow):
    form = flow.form("/profile")
    panel = Panel(flow.target, "Career profile",
                  "Review the saved details. Saving replaces the fields shown here. "
                  "You can also keep the current profile unchanged.")
    edits = {name: panel.field(label, form.values[name]) for name, label in (
        ("name", "Name"), ("contact", "Contact line"), ("linkedin", "LinkedIn URL"),
        ("portfolio", "Portfolio URL"), ("github", "GitHub URL"))}
    panel.note("Career notes · Markdown")
    notes = QPlainTextEdit()
    notes.setAccessibleName("Career notes")
    notes.setMinimumHeight(125)
    notes.setPlainText(form.values["career"])
    panel.box.addWidget(notes)
    opt = QCheckBox("Allow connected apps to read notes, import facts and save decisions")
    opt.setChecked(form.values.get("tools") == "yes")
    panel.box.addWidget(opt)
    skip = QCheckBox("Keep my current profile and permissions unchanged")
    panel.box.addWidget(skip)
    for control in [*edits.values(), notes, opt]:
        skip.toggled.connect(control.setDisabled)
    skip.setChecked(bool(form.values.get("name")))
    panel.show_step("Save and continue")
    if not skip.isChecked():
        flow.save_profile(form, {**{k: v.text() for k, v in edits.items()}, "career": notes.toPlainText()},
                          opt.isChecked())
    return "tools" in form.values if skip.isChecked() else opt.isChecked()


def run_steps(flow, vault):
    target = flow.target
    panel = Panel(target, "Connect your workspace",
                  "Choose how to continue. Your credentials stay outside chat.")
    choices = QComboBox()
    choices.addItems(["Create account", "Sign in", "Finish email confirmation", "Reset password",
                      "Finish password reset", "Disconnect this harness"])
    choices.setAccessibleName("Account action")
    panel.box.addWidget(choices)
    guide = panel.note("")
    descriptions = [
        "New here? Confirm your email, add an authenticator and set up your career profile.",
        "Connect an existing account and keep your saved profile.",
        "Resume signup with the latest confirmation link from your inbox.",
        "Request a reset email. Changing your password disconnects all clients.",
        "Continue with the reset link from your inbox and your authenticator.",
        "Remove only this client’s saved access on this Mac.",
    ]
    choices.currentIndexChanged.connect(lambda index: guide.setText(descriptions[index]))
    guide.setText(descriptions[0])
    panel.show_step("Continue")
    mode = choices.currentText()
    if mode == "Disconnect this harness":
        confirm = Panel(target, "Disconnect this harness?", "This revokes its saved grant on this Mac.")
        confirm.show_step("Disconnect")
        vault.disconnect(flow.http)
        return "Disconnected"
    recovery = mode in ("Reset password", "Finish password reset")
    panel = Panel(target, mode, "Use your invited address. New passwords require at least 12 characters.")
    address = panel.field("Email")
    password = panel.field("New password" if recovery else "Password", private=True)
    repeated = panel.field("Confirm password", private=True) if mode == "Create account" or recovery else None
    panel.show_step("Continue")
    email, secret = address.text().strip(), password.text()
    if not email or not secret or (repeated and (secret != repeated.text() or len(secret) < 12)):
        raise SetupError("Check the address, password length and matching passwords.")
    if mode == "Create account":
        flow.signup(email, secret)
    if mode in ("Create account", "Finish email confirmation"):
        verify_mail(flow)
    if recovery:
        if mode == "Reset password":
            flow.recover(email)
        verify_mail(flow, True)
        verify_factor(flow, email, True)
        flow.reset(secret)
        raise SetupError("Password updated. Choose Sign in with your new password and a fresh authenticator code.")
    flow.sign_in(email, secret)
    verify_factor(flow, email)
    editing = profile(flow)
    consent = Panel(target, "Authorize " + target.client + "?",
                    "This harness can read matched evidence and submit drafts. " +
                    ("Connected apps can also read your notes and excerpts, replace sources and save decisions. "
                     if editing else "Full career editing is off. ") +
                    "Save a renewable grant in macOS Keychain for this client. This replaces its previous harness grant.")
    consent.note("Return address  " + target.callback)
    consent.show_step("Allow " + target.client)
    vault.replace(flow.http, flow.connect())
    return "Connected"


def main(target):
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("Pursuit Kit")
    while True:
        try:
            with httpx.Client(base_url=target.origin, timeout=90, trust_env=False, follow_redirects=False) as http:
                status = run_steps(AccountFlow(http, target), Vault(target))
            try:
                Panel(target, status, "Return to your client and ask for onboarding_status.").show_step("Done", False)
            except Cancelled:
                pass
            return 0
        except Cancelled:
            return 2
        except Exception as exc:
            message = str(exc) if isinstance(exc, SetupError) else "Check connectivity and Keychain access. Try again."
            try:
                Panel(target, "Setup paused", message).show_step("Restart setup")
            except Cancelled:
                return 2
