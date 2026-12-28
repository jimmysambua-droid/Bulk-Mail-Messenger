# Bulk Mail Messenger

An Outlook-style mail client that sends personalised emails to contacts in a Google Sheet, one separate message per contact, and records each result in the sheet's Status column.

It runs as a **web app** on your computer and as a **Windows desktop app**. Both use the same React interface and the same Python backend.

- Read, search, reply, forward, draft and delete mail in Inbox (Focused), Drafts, Sent, Deleted and Junk.
- Load contacts from a sheet by row range, check who is eligible, preview every email, then confirm.
- Pause, resume or stop a send. It survives a restart, and nobody is emailed twice.
- Status is written as `Email sent Dec 26, 2026 07:30 PM`. Notes already in the cell are kept.

## Install

You need [Node.js](https://nodejs.org) 22.12 or newer and [Python](https://www.python.org) 3.11 or newer.

```bash
git clone https://github.com/jimmysambua-droid/Bulk-Mail-Messenger.git
cd Bulk-Mail-Messenger
git checkout dev
npm install
npm run setup
```

`npm run setup` creates `backend/.venv` and installs the Python packages.

## Run

| Command | What it does |
| --- | --- |
| `npm run dev` | Web app and backend together, at http://localhost:5173 |
| `npm run electron:dev` | Desktop app in development |
| `npm run dev:demo` | Web app with a local simulator instead of Microsoft and Google |
| `npm run electron:demo` | Desktop app with the simulator |
| `npm run build` | Production build of the interface |
| `npm run electron:build` | Windows app and installer, in `release/` |
| `npm test` | Backend tests |
| `npm run test:desktop` | Drives the packaged Windows app (run `electron:build` first) |
| `npm run typecheck`, `npm run lint` | Static checks |

**Try the demo first.** It needs no accounts, and no email leaves your computer.

The web and desktop versions share one sending history, so only one of them can be open at a time.

## Connect Outlook

Microsoft requires every app to be registered once. It takes a few minutes and involves no secret.

1. Open the [Azure portal](https://portal.azure.com) > **App registrations** > **New registration**.
2. Under supported account types, choose **Accounts in any organizational directory and personal Microsoft accounts**.
3. After creating it, open **Authentication** > **Add a platform** > **Mobile and desktop applications**, and add the redirect URI `http://localhost`.
4. On the same page, set **Allow public client flows** to **Yes**.
5. Under **API permissions**, add the Microsoft Graph *delegated* permissions `User.Read`, `Mail.ReadWrite`, `Mail.Send` and `offline_access`. A work or school tenant may need an administrator to approve them.
6. Copy the **Application (client) ID** into the app when it asks, or into `.env` as `BMM_MICROSOFT_CLIENT_ID`.

Then choose **Sign in with Microsoft**.

### App passwords

App passwords work only where the mail server still accepts them. Microsoft [ended them for Outlook.com, Hotmail and Live accounts](https://support.microsoft.com/en-us/office/f4202ebf-89c6-4a8a-bec3-3d60cf7deaef) in September 2024, and is [phasing them out for sending from Exchange Online](https://techcommunity.microsoft.com/blog/exchange/updated-exchange-online-smtp-auth-basic-authentication-deprecation-timeline/4489835). Use Microsoft sign-in unless your administrator has told you otherwise. For another server, set `BMM_IMAP_HOST` and `BMM_SMTP_HOST`.

## Connect Google Sheets

1. In the [Google Cloud console](https://console.cloud.google.com), create a project.
2. Under **APIs & Services** > **Library**, enable the **Google Sheets API** and the **Google Drive API**. Drive is used only to list your spreadsheets by name.
3. Set up the **OAuth consent screen**. While its status is *Testing*, add your own address as a test user.
4. Under **Credentials** > **Create credentials** > **OAuth client ID**, choose the type **Desktop app**.
5. Enter the client ID and secret in the app when it asks, or in `.env` as `BMM_GOOGLE_CLIENT_ID` and `BMM_GOOGLE_CLIENT_SECRET`.

While the consent screen is in *Testing*, Google ends each sign-in after 7 days and you have to reconnect.

To use `.env`, copy `.env.example` to `.env` and fill it in. Git ignores that file. The packaged desktop app doesn't read `.env`; enter the IDs in the app.

## Send to contacts

1. Choose **Google Sheets**, pick the spreadsheet, worksheet and rows, and load the contacts. The last sheet you used is loaded for you. Columns are found by their headers; use **Match columns** to correct them. The sheet needs an Email and a Status column.
2. Write the email beside the contacts, starting from the default email or a saved draft. **Preview** shows it for any contact. **Save as default** keeps your changes for next time; otherwise they are used for this send only. **Drafting** edits the same default email.
3. Review the emails, send yourself a test, then confirm.

`{{First Name}}`, `{{Name}}`, `{{Email}}`, `{{Phone}}`, `{{LinkedIn}}`, `{{Stack}}` and `{{Location}}` are filled in for each contact, and so is any other column header. `{{Stack|your work}}` gives a fallback for empty cells.

`{{First Name}}` comes from the sheet's First Name column if it has one, and otherwise from the full name. Common double names stay together, so "Juan Carlos Medina Ríos" becomes "Juan Carlos". When it can't be told, as in "J. Medina", it is left empty. You can correct it in the contact list before sending; the sheet isn't changed.

The checkbox at the top of the list selects everyone who can be emailed, including contacts already emailed. The panel shows how many of those are selected and can unselect them in one click.

A contact is skipped when the address is missing, invalid or a duplicate, when they were already emailed, or when they opted out. A Status such as `Unsubscribed` or `Do not contact` counts as opting out. Other text there is treated as a note and doesn't stop an email.

Settings holds the time between emails, the daily limit and the timezone for timestamps.

Many countries require bulk email to say who you are and how to opt out. Add a line for this to your template; the app doesn't add one.

### When something goes wrong

- **The connection drops during a send.** The app looks in your mailbox to find out whether that email went out before doing anything else. If it can't tell, it marks the email *Not confirmed*, never resends it by itself, and asks you to check.
- **The sheet can't be updated.** The email stays recorded as sent, and only the sheet update is retried.
- **The app closes or crashes.** The send is paused when you reopen it. Nothing is sent until you choose Resume.
- **Rows moved in the sheet.** The contact is found again by address, so a status never lands on someone else's row.

## How it works

```
frontend/   React, TypeScript, Vite, Tailwind, shadcn/ui
backend/    FastAPI: mail, sheets, sending queue, SQLite
electron/   Desktop shell that starts and supervises the backend
shared/     API types and demo data
scripts/    Setup, development and packaging
tests/      Backend tests, desktop test, and the Microsoft and Google simulator
```

Each email is created in the mailbox and its ID saved *before* it is submitted. A draft can be sent only once, so a crash or lost connection leads to a lookup instead of a second email.

### Security

- App passwords are stored in the operating system's keychain. OAuth tokens are encrypted in the local database with a key kept in the keychain. The interface never receives either.
- The backend listens only on this computer. Every request needs a random token that is added outside the page.
- History, contacts and tokens are kept in `%APPDATA%\BulkMailMessenger`, outside the repository.
- Remote pictures in messages are blocked until you ask for them.

The app is meant to run on your own computer. The sign-in returns to the machine the backend runs on, so hosting the backend elsewhere isn't supported as it stands, and would need HTTPS and user accounts.

### Limits

- The installer isn't code-signed, so Windows SmartScreen warns about it on first run.
- Attachments can be downloaded, and are included when forwarding, but can't be added to new emails.
- Only the Windows desktop build has been tested.
