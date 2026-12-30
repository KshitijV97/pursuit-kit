"""Separate native process. Never use the model's terminal for private input."""
from threading import Event, Thread
from urllib.parse import quote

import httpx
import qrcode
from PySide6.QtCore import Qt, QTimer, QEasingCurve, QEventLoop, QPropertyAnimation
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QLabel, QLineEdit,
    QPlainTextEdit, QVBoxLayout, QScrollArea, QWidget, QGraphicsOpacityEffect,
)

from chat_tools import CAREER_ACCESS_HELP
from desktop.account import (AccountFlow, CredentialsRejected, INITIAL_CONNECT_BUDGET,
                             SetupError, wait_until_ready)
from desktop.vault import Vault
from hosted.passwords import MAX_LENGTH, MIN_LENGTH, password_error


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
            QDialog, QScrollArea, QWidget#content { background: #f7f9fd; border: none; }
            QLabel, QCheckBox { color: #334563; font-size: 14px; }
            QLabel#brand { background: #14284e; color: #eef4ff; padding: 14px 18px;
                border-radius: 12px; font-size: 15px; font-weight: 650; }
            QLabel#origin { color: #536481; font-size: 12px; }
            QLabel#error { color: #ac2037; font-size: 13px; font-weight: 500; }
            QLabel#title { color: #152747; font-size: 25px; font-weight: 700; padding-top: 6px; }
            QLineEdit, QPlainTextEdit, QComboBox { background: white; color: #152747;
                border: 1px solid #a7b6ce; border-radius: 9px; padding: 9px; font-size: 14px;
                selection-background-color: #2152bf; selection-color: white; }
            QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus { border: 2px solid #2152bf; padding: 8px; }
            QLineEdit:disabled, QPlainTextEdit:disabled { background: #edf1f8; color: #50617c; }
            QPushButton { padding: 10px 20px; font-size: 14px; font-weight: 600;
                color: #2152bf; background: #e4ecfc; border-radius: 10px; }
            QPushButton:hover { background: #d6e2fa; }
            QPushButton:default { color: white; background: #2152bf; }
            QPushButton:default:hover { background: #183e95; }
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

    def show_step(self, action, cancel=True, *, extra_height=0):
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
        height = self.box.totalHeightForWidth(464) + extra_height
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


class CredentialsPanel(Panel):
    def __init__(self, target, mode):
        new_password = mode in ("Create account", "Reset password", "Finish password reset")
        hint = "Use your email address."
        if new_password:
            hint = f"Use your email and a password of {MIN_LENGTH}–{MAX_LENGTH:,} characters."
        super().__init__(target, mode, hint)
        self.errors = {}
        self.address = self.input_field("Email")
        self.password = self.input_field("New password" if new_password else "Password", private=True)
        self.confirm = self.input_field("Confirm password", private=True) if new_password else None
        self.box.addStretch()
        self.submitted = False
        for field in self.errors:
            field.textChanged.connect(self.validate_fields)

    def input_field(self, label, private=False):
        field = self.field(label, private=private)
        error = self.note("")
        error.setObjectName("error")
        error.hide()
        self.errors[field] = error
        return field

    def show_error(self, field, message):
        error = self.errors[field]
        error.setText(message)
        error.setVisible(bool(message))
        field.setAccessibleDescription(message)

    def validate_fields(self):
        secret = self.password.text()
        messages = {}
        if self.submitted and not self.address.text().strip():
            messages[self.address] = "Enter your email address."
        if self.confirm is not None:
            if secret or self.submitted:
                messages[self.password] = password_error(secret)
            if (self.confirm.text() or self.submitted) and self.confirm.text() != secret:
                messages[self.confirm] = "Passwords do not match."
        elif self.submitted and not secret:
            messages[self.password] = "Enter your password."
        for field in self.errors:
            self.show_error(field, messages.get(field, ""))
        return next((field for field, message in messages.items() if message), None)

    def accept(self):
        self.submitted = True
        invalid = self.validate_fields()
        if invalid is not None:
            invalid.setFocus()
            self.reveal_error(invalid)
            return
        super().accept()

    def reveal_error(self, field):
        # Wait for the layout to include newly shown messages before scrolling.
        QTimer.singleShot(0, self, lambda: self.scroller.ensureWidgetVisible(self.errors[field]))

    def submit_password(self, submit):
        while True:
            try:
                submit(self.password.text())
                return
            except CredentialsRejected as error:
                self.show_error(self.password, str(error))
                self.password.setFocus()
                self.password.selectAll()
                self.reveal_error(self.password)
                if not self.exec():
                    raise Cancelled from None


class ConnectionPanel(Panel):
    """Cancellable status while a cold workspace answers the readiness probe."""

    def __init__(self, target, worker, result, cancelled):
        super().__init__(target, "Connecting to your workspace",
                         "Waiting for the server to wake up. The first start can take a moment. "
                         "Cancel to stop waiting and try again.")
        self.worker = worker
        self.result = result
        self.cancelled = cancelled
        self.note("Starting your workspace. You can cancel and try again.")
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self.poll)

    def poll(self):
        if "state" in self.result:
            self.accept()

    def run(self):
        buttons = QDialogButtonBox()
        cancel = buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        cancel.setText("Cancel")
        buttons.rejected.connect(self.reject)
        self.layout_box.addWidget(buttons)
        self.resize(520, 240)
        self.timer.start()
        accepted = self.exec()
        self.timer.stop()
        if not accepted:
            self.cancelled.set()
            raise Cancelled
        return self.result.get("state", "timeout")


def wait_for_connection(flow):
    result = {}
    cancelled = Event()

    def work():
        try:
            result["state"] = wait_until_ready(flow.http, cancelled, budget=INITIAL_CONNECT_BUDGET)
        except Exception:
            result["state"] = "unknown"

    worker = Thread(target=work, name="pursuit-connection", daemon=True)
    worker.start()
    loop = QEventLoop()
    poll = QTimer()
    poll.setInterval(25)
    reveal_done = [False]

    def check():
        if not worker.is_alive():
            loop.quit()

    def reveal():
        reveal_done[0] = True
        loop.quit()

    poll.timeout.connect(check)
    reveal_timer = QTimer()
    reveal_timer.setSingleShot(True)
    reveal_timer.timeout.connect(reveal)
    poll.start()
    reveal_timer.start(200)
    loop.exec()
    poll.stop()
    reveal_timer.stop()
    if not worker.is_alive():
        state = result.get("state", "unknown")
    else:
        state = ConnectionPanel(flow.target, worker, result, cancelled).run()
    if state == "cancelled":
        raise Cancelled
    if state == "timeout":
        raise SetupError(f"The workspace did not respond within {int(INITIAL_CONNECT_BUDGET)} seconds. Try again.")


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
    opt.setToolTip(CAREER_ACCESS_HELP)
    opt.setAccessibleDescription(CAREER_ACCESS_HELP)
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
    wait_for_connection(flow)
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
    panel = CredentialsPanel(target, mode)
    # Leave room for one inline message without moving the action row.
    panel.show_step("Continue", extra_height=panel.fontMetrics().height() + panel.box.spacing())
    if mode == "Create account":
        panel.submit_password(lambda secret: flow.signup(panel.address.text().strip(), secret))
    email = panel.address.text().strip()
    if mode in ("Create account", "Finish email confirmation"):
        verify_mail(flow)
    if recovery:
        panel.address.setReadOnly(True)
        if mode == "Reset password":
            flow.recover(email)
        verify_mail(flow, True)
        verify_factor(flow, email, True)
        panel.submit_password(flow.reset)
        raise SetupError("Password updated. Choose Sign in with your new password and a fresh authenticator code.")
    flow.sign_in(email, panel.password.text())
    verify_factor(flow, email)
    editing = profile(flow)
    consent = Panel(target, "Authorize " + target.client + "?",
                    "This harness can read matched evidence, create and review resumes including contact details, "
                    "edit and approve drafts, and create temporary download links. " +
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
