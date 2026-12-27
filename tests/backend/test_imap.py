"""App-password accounts, against a real IMAP server (pymap) and a real SMTP server (aiosmtpd)."""

import email.policy
import imaplib
import socket
import subprocess
import sys
from email.message import EmailMessage
from pathlib import Path

import pytest
from aiosmtpd.controller import Controller
from aiosmtpd.smtp import AuthResult

from app.models.mail import Account, ComposePayload, OutgoingEmail
from app.services.imap_provider import ImapSmtpProvider, MailServers
from app.services.mail_provider import SendingBlocked, SendRejected, SendUncertain
from app.utils.errors import NotConnected, NotFound, RateLimited, Unreachable
from conftest import wait_until

USER, PASSWORD = "alex@example.com", "app-password"
FOLDERS = ("Drafts", "Sent", '"Deleted Items"', '"Junk Email"')
SEED = [
    ("Priya Raman <priya@example.com>", "Potential Opportunity", "Sounds interesting. Is the role remote?"),
    ("Zofia Kamińska <zofia@example.com>", "Zażółć gęślą jaźń", "Dzień dobry"),
    ("daniel@example.com", "Schedule", "See the attachment."),
]


class Inbox:
    """Collects delivered messages, and answers as told."""

    def __init__(self):
        self.delivered = []
        self.answer = None

    async def handle_DATA(self, server, session, envelope):
        if self.answer == "drop":
            server.transport.abort()
            return "250 OK"
        if self.answer:
            return self.answer
        self.delivered.append((envelope.rcpt_tos, envelope.content.decode()))
        return "250 OK"


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def accepts(port):
    try:
        socket.create_connection(("127.0.0.1", port), 0.2).close()
    except OSError:
        return False
    return True


@pytest.fixture
def smtp():
    inbox = Inbox()

    def check(server, session, envelope, mechanism, data):
        return AuthResult(success=(data.login, data.password) == (USER.encode(), PASSWORD.encode()))

    controller = Controller(inbox, "127.0.0.1", free_port(), authenticator=check, auth_require_tls=False, server_hostname="localhost")
    controller.start()
    inbox.port = controller.port
    yield inbox
    controller.stop()


@pytest.fixture(scope="module")
def imap_server():
    port = free_port()
    program = Path(__file__).parents[1] / "simulator" / "imap_server.py"
    options = ["--no-tls", "--host", "127.0.0.1", "--port", str(port), "--no-service", "managesieve", "--no-service", "admin"]
    account = ["--demo-user", USER, "--demo-password", PASSWORD]
    process = subprocess.Popen(
        [sys.executable, program, *options, "dict", *account], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
    )
    wait_until(lambda: accepts(port) or process.poll() is not None, 30, "IMAP server")
    assert process.poll() is None, process.stderr.read().decode()
    yield port
    process.kill()
    process.wait()


@pytest.fixture
def imap_port(imap_server):
    """The shared server, reset to three messages in the inbox."""
    with imaplib.IMAP4("127.0.0.1", imap_server) as setup:
        setup.login(USER, PASSWORD)
        for name in FOLDERS:
            setup.create(name)
        for name in ("INBOX", *FOLDERS):
            assert setup.select(name)[0] == "OK"
            setup.store("1:*", "+FLAGS", "(\\Deleted)")
            setup.expunge()
        for index, (sender, subject, text) in enumerate(SEED):
            message = EmailMessage()
            message["From"], message["To"], message["Subject"] = sender, USER, subject
            message["Message-ID"] = f"<seed-{index}@example.com>"
            message.set_content(text)
            if "attachment" in text:
                message.add_attachment(b"%PDF-", maintype="application", subtype="pdf", filename="plan ł.pdf")
            assert setup.append("INBOX", None, None, message.as_bytes(policy=email.policy.SMTP))[0] == "OK"
    return imap_server


def provider_for(imap_port, smtp_port, password=PASSWORD):
    servers = MailServers("127.0.0.1", "127.0.0.1", imap_port, smtp_port, encrypted=False)
    return ImapSmtpProvider(servers, Account(method="app_password", email=USER, name=USER), password)


@pytest.fixture
def provider(imap_port, smtp):
    provider = provider_for(imap_port, smtp.port)
    provider.test_connection()
    yield provider
    provider.close()


def compose(**fields):
    return ComposePayload(**{"to": ["priya@example.com"], "subject": "Hello", "html": "<p>Hi <b>Priya</b></p>", **fields})


def test_wrong_password_explains_what_to_do(imap_port, smtp):
    with pytest.raises(NotConnected, match="Sign in with Microsoft"):
        provider_for(imap_port, smtp.port, "wrong").test_connection()


def test_unreachable_server_is_reported():
    with pytest.raises(Unreachable):
        provider_for(free_port(), free_port()).test_connection()


def test_folders_listing_and_reading(provider):
    folders = {folder.id: folder for folder in provider.folders()}
    assert list(folders) == ["inbox", "drafts", "sent", "deleted", "junk"]
    assert (folders["inbox"].total, folders["inbox"].unread) == (3, 3)
    newest, polish, first = provider.messages("inbox", "", None).items
    assert (first.sender.name, first.sender.email) == ("Priya Raman", "priya@example.com")
    assert (polish.sender.name, polish.subject, polish.preview) == ("Zofia Kamińska", "Zażółć gęślą jaźń", "Dzień dobry")
    assert (newest.has_attachments, polish.has_attachments) == (True, False)
    message = provider.message(newest.id)
    assert "See the attachment." in message.html and message.date.endswith("Z")
    assert [(a.name, a.size) for a in message.attachments] == [("plan ł.pdf", 5)]
    assert provider.attachment(newest.id, "0").data == b"%PDF-"


def test_paging_and_search(provider, imap_port):
    with imaplib.IMAP4("127.0.0.1", imap_port) as setup:
        setup.login(USER, PASSWORD)
        for index in range(30):
            setup.append("INBOX", None, None, f"Subject: Extra {index}\r\n\r\nText".encode())
    first = provider.messages("inbox", "", None)
    second = provider.messages("inbox", "", first.next_cursor)
    assert (len(first.items), len(second.items), second.next_cursor) == (25, 8, None)
    assert len({item.id for item in first.items + second.items}) == 33
    assert [item.sender.name for item in provider.messages("inbox", "remote", None).items] == ["Priya Raman"]
    assert provider.messages("inbox", 'nothing" UNSEEN', None).items == []


def test_read_state_and_delete(provider):
    item = provider.messages("inbox", "", None).items[0]
    provider.set_read(item.id, True)
    assert provider.message(item.id).is_read is True
    provider.set_read(item.id, False)
    assert provider.message(item.id).is_read is False
    provider.delete(item.id, permanent=False)
    with pytest.raises(NotFound):
        provider.message(item.id)
    trash = provider.messages("deleted", "", None).items
    assert [entry.subject for entry in trash] == [item.subject]
    provider.delete(trash[0].id, permanent=True)
    assert provider.messages("deleted", "", None).items == []


def test_drafts_are_saved_and_replaced(provider):
    first = provider.save_draft(compose(subject="Zażółć draft"))
    second = provider.save_draft(compose(subject="Zażółć final", draft_id=first))
    items = provider.messages("drafts", "", None).items
    assert [(item.id, item.subject, item.is_draft) for item in items] == [(second, "Zażółć final", True)]


def test_sending_reaches_the_recipient_and_sent_items(provider, smtp):
    provider.send_message(compose())
    recipients, content = smtp.delivered[0]
    assert recipients == ["priya@example.com"]
    assert "text/plain" in content and "text/html" in content
    assert provider.messages("sent", "", None).items[0].subject == "Hello"


def test_reply_keeps_the_thread(provider, smtp):
    source = provider.messages("inbox", "", None).items[-1]
    provider.send_message(compose(mode="reply", source_id=source.id))
    content = smtp.delivered[0][1]
    assert "In-Reply-To: <seed-0@example.com>" in content
    assert "Is the role remote?" in content


def test_bulk_submission_can_be_checked_afterwards(provider, smtp):
    outgoing = OutgoingEmail(to="pablo@example.com", to_name="Pablo Guimarães", subject="Hi", html="<p>Olá</p>")
    identifier = provider.prepare(outgoing)
    assert provider.check(identifier).state == "unknown"
    provider.submit(identifier, outgoing)
    assert provider.check(identifier).state == "sent"
    assert identifier in smtp.delivered[0][1]


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("550 5.1.1 User unknown", SendRejected),
        ("451 4.7.0 Try later", RateLimited),
        ("554 5.2.0 Submission quota exceeded", SendingBlocked),
        ("drop", SendUncertain),
    ],
)
def test_send_problems_are_told_apart(provider, smtp, answer, expected):
    smtp.answer = answer
    outgoing = OutgoingEmail(to="pablo@example.com", subject="Hi", html="<p>Hi</p>")
    with pytest.raises(expected) as raised:
        provider.submit(provider.prepare(outgoing), outgoing)
    assert type(raised.value) is expected
    assert smtp.delivered == []


def test_a_dropped_idle_connection_is_reopened(provider):
    provider.folders()
    provider._imap.sock.close()
    assert provider.folders()
