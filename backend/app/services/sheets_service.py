"""Contacts in Google Sheets. Reads the chosen rows, and writes only to Status cells."""

import logging
import re

import httpx

from ..config import Config
from ..database.db import Database
from ..models.settings import CONTACT_FIELDS, ContactField, SheetSource
from ..models.sheets import (
    Contact,
    GoogleStatus,
    SheetColumn,
    SheetPreview,
    SpreadsheetFile,
    SpreadsheetInfo,
    Worksheet,
)
from ..security.oauth import NEVER_SENT, OAuthApp, OAuthClient
from ..security.secrets import SecretStore
from ..utils import addresses, status
from ..utils.errors import AppError, NotConnected, NotFound, RateLimited, ServiceError, Unreachable
from ..utils.names import first_name
from .settings_service import SettingsService
from .template_service import normalize

logger = logging.getLogger("bmm.sheets")

SCOPES = (
    "openid",
    "email",
    "https://www.googleapis.com/auth/spreadsheets",
    # Only used to list spreadsheets by name. Pasting a link works without it.
    "https://www.googleapis.com/auth/drive.metadata.readonly",
)
MAX_ROWS = 5000
HEADER_NAMES: dict[ContactField, tuple[str, ...]] = {
    "name": ("name", "fullname", "contactname", "candidate", "candidatename", "firstname"),
    "email": ("email", "emailaddress", "mail", "emailid", "workemail", "contactemail"),
    "phone": ("phone", "phonenumber", "mobile", "telephone", "tel", "cell"),
    "linkedin": ("linkedin", "linkedinurl", "linkedinprofile", "linkedinlink"),
    "stack": ("stack", "techstack", "skills", "technologies", "tech"),
    "location": ("location", "city", "country", "address"),
    "status": ("status", "emailstatus", "contactstatus", "outcome", "outreachstatus"),
}
PLACEHOLDER_NAMES: dict[ContactField, str] = {
    "name": "Name",
    "email": "Email",
    "phone": "Phone",
    "linkedin": "LinkedIn",
    "stack": "Stack",
    "location": "Location",
}
FIRST_NAME_KEY = "firstname"
_URL = re.compile(r"docs\.google\.com/spreadsheets/(?:u/\d+/)?d/([A-Za-z0-9_-]+)")
_ID = re.compile(r"^[A-Za-z0-9_-]{2,200}$")


class SheetWriteFailed(ServiceError):
    """The Status cell can't be updated until someone changes something, so retrying alone won't help."""

    code = "sheet_write_failed"


def set_first_name(values: dict[str, str], name: str) -> None:
    """Fills {{First Name}}, whatever the spelling of a column that already has that name."""
    title = next((title for title in values if normalize(title) == FIRST_NAME_KEY), "First Name")
    values[title] = name


def spreadsheet_id(url_or_id: str) -> str:
    text = url_or_id.strip()
    match = _URL.search(text)
    if match:
        return match[1]
    if _ID.match(text):
        return text
    raise AppError("That isn't a Google Sheets link. It should start with https://docs.google.com/spreadsheets/d/")


def column_letter(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def detect_columns(headers: list[str], manual: dict[ContactField, int | None]) -> dict[ContactField, int | None]:
    """Finds each field's column by its header, unless the person chose one."""
    normalized = [normalize(header) for header in headers]
    mapping: dict[ContactField, int | None] = {}
    for field in CONTACT_FIELDS:
        if field in manual:
            chosen = manual[field]
            if chosen is not None and not 0 <= chosen < len(headers):
                raise AppError(f"The column chosen for {field} isn't in this sheet any more. Match the columns again.")
            mapping[field] = chosen
        else:
            mapping[field] = next((normalized.index(name) for name in HEADER_NAMES[field] if name in normalized), None)
    return mapping


class SheetsService:
    def __init__(
        self, config: Config, db: Database, secrets: SecretStore, settings: SettingsService, http: httpx.Client
    ):
        self._config = config
        self._db = db
        self._settings = settings
        self._http = http
        self._oauth = OAuthClient("google", self._app, secrets, http)

    def _app(self) -> OAuthApp:
        return OAuthApp(
            label="Google",
            auth_url=self._config.google_auth_url,
            token_url=self._config.google_token_url,
            client_id=self._settings.google_client_id,
            client_secret=self._settings.google_client_secret,
            scopes=SCOPES,
            redirect_host="127.0.0.1",
            auth_params=(("access_type", "offline"), ("prompt", "consent")),
        )

    # Account

    def status(self) -> GoogleStatus:
        email = self._db.get_setting("google_account")
        return GoogleStatus(
            connected=email is not None, email=email, oauth_configured=self._oauth.configured, sign_in=self._oauth.sign_in
        )

    def start_sign_in(self) -> str:
        def check(token: str):
            try:
                response = self._http.get(
                    self._config.google_userinfo_url, headers={"Authorization": f"Bearer {token}"}
                )
            except httpx.TransportError as error:
                raise Unreachable("Can't reach Google. Check your internet connection.") from error
            if not response.is_success:
                raise ServiceError("Google signed you in but didn't share the account's address. Try again.")
            email = response.json()["email"]
            return lambda: self._db.set_setting("google_account", email)

        return self._oauth.start_sign_in(check)

    def disconnect(self) -> None:
        self._oauth.forget()
        self._db.delete_setting("google_account")

    def close(self) -> None:
        self._oauth.cancel()

    # Reading

    def spreadsheets(self) -> list[SpreadsheetFile]:
        params = {
            "q": "mimeType='application/vnd.google-apps.spreadsheet' and trashed=false",
            "orderBy": "modifiedTime desc",
            "pageSize": "50",
            "fields": "files(id,name,modifiedTime)",
        }
        files = self._request("GET", self._config.google_drive_url, params=params).get("files", [])
        return [SpreadsheetFile(id=file["id"], name=file["name"], modified=file.get("modifiedTime")) for file in files]

    def worksheets(self, url_or_id: str) -> SpreadsheetInfo:
        book = spreadsheet_id(url_or_id)
        fields = "properties.title,sheets.properties(sheetId,title,sheetType,gridProperties.rowCount)"
        data = self._request("GET", f"{self._config.google_sheets_url}/{book}", params={"fields": fields})
        return SpreadsheetInfo(
            id=book,
            title=data["properties"]["title"],
            worksheets=[
                Worksheet(
                    id=sheet["properties"].get("sheetId", 0),
                    title=sheet["properties"]["title"],
                    row_count=sheet["properties"]["gridProperties"]["rowCount"],
                )
                for sheet in data["sheets"]
                if sheet["properties"].get("sheetType", "GRID") == "GRID"
            ],
        )

    def load(self, source: SheetSource) -> SheetPreview:
        """Reads the header and the chosen rows. Decides nothing yet about who can be emailed."""
        info = self.worksheets(source.spreadsheet_id)
        sheet = next((sheet for sheet in info.worksheets if sheet.id == source.sheet_id), None)
        if sheet is None:
            raise NotFound("That worksheet isn't in the spreadsheet any more. Choose another.")
        if source.start_row > sheet.row_count:
            raise AppError(f"The worksheet has only {sheet.row_count} rows, so it can't start at row {source.start_row}.")
        last = min(source.last_row or sheet.row_count, sheet.row_count)

        header, rows = self._read(
            source.spreadsheet_id,
            {"sheetId": source.sheet_id, "startRowIndex": source.header_row - 1, "endRowIndex": source.header_row},
            {"sheetId": source.sheet_id, "startRowIndex": source.start_row - 1, "endRowIndex": last},
        )
        headers = [text.strip() for text in header[0]] if header else []
        if not any(headers):
            raise AppError(f"Row {source.header_row} is empty, so there are no column names. Check the header row.")
        if len(rows) > MAX_ROWS:
            raise AppError(f"That's {len(rows)} rows. Choose at most {MAX_ROWS} at a time.")
        mapping = detect_columns(headers, source.mapping)
        if source.end_row is None and source.count is None:
            last = max(source.start_row, source.start_row + len(rows) - 1)

        contacts = []
        for offset, cells in enumerate(rows):
            cells = [cell.strip() for cell in cells] + [""] * (len(headers) - len(cells))
            if not any(cells):
                continue

            def value(field: ContactField, cells: list[str] = cells) -> str:
                column = mapping[field]
                return cells[column] if column is not None else ""

            values = {name: value(field) for field, name in PLACEHOLDER_NAMES.items() if mapping[field] is not None}
            for index, title in enumerate(headers):
                if title and index != mapping["status"]:
                    values.setdefault(title, cells[index])
            # The sheet's own First Name column wins; otherwise it comes from the full name.
            first = next((text for title, text in values.items() if text and normalize(title) == FIRST_NAME_KEY), "")
            first = first or first_name(value("name"))
            if mapping["name"] is not None:
                set_first_name(values, first)
            contacts.append(
                Contact(
                    row=source.start_row + offset,
                    email=value("email"),
                    name=value("name"),
                    first_name=first,
                    values=values,
                    status=value("status"),
                    status_kind=status.classify(value("status")),
                )
            )
        return SheetPreview(
            title=info.title,
            worksheet=sheet.title,
            columns=[SheetColumn(index=i, letter=column_letter(i), header=title) for i, title in enumerate(headers)],
            mapping=mapping,
            start_row=source.start_row,
            end_row=last,
            contacts=contacts,
        )

    # Writing

    def write_sent_status(
        self, book: str, sheet_id: int, row: int, email: str, email_column: int, status_column: int, header_row: int, text: str
    ) -> None:
        """Records a sent email in the contact's Status cell, and touches no other cell."""

        def cells(first: int, last: int, column: int) -> dict:
            return {
                "sheetId": sheet_id,
                "startRowIndex": first - 1,
                "endRowIndex": last,
                "startColumnIndex": column,
                "endColumnIndex": column + 1,
            }

        def single(values: list[list[str]]) -> str:
            return values[0][0] if values and values[0] else ""

        found, current = self._read(book, cells(row, row, email_column), cells(row, row, status_column))
        if addresses.key(single(found)) != addresses.key(email):
            # Rows were sorted, inserted or deleted while sending. Follow the contact to its new row.
            (column,) = self._read(
                book, {"sheetId": sheet_id, "startRowIndex": header_row, "startColumnIndex": email_column, "endColumnIndex": email_column + 1}
            )
            matches = [
                header_row + 1 + index
                for index, line in enumerate(column)
                if line and addresses.key(line[0]) == addresses.key(email)
            ]
            if len(matches) != 1:
                problem = "isn't in the sheet any more" if not matches else "is in the sheet more than once"
                raise SheetWriteFailed(f"Row {row} now belongs to someone else, and {email} {problem}.")
            row = matches[0]
            (current,) = self._read(book, cells(row, row, status_column))

        body = {
            # RAW keeps the text as written, and leaves the cell's formatting alone.
            "valueInputOption": "RAW",
            "data": [
                {
                    "dataFilter": {"gridRange": cells(row, row, status_column)},
                    "majorDimension": "ROWS",
                    "values": [[status.with_sent(single(current), text)]],
                }
            ],
        }
        self._request("POST", f"{self._config.google_sheets_url}/{book}/values:batchUpdateByDataFilter", json=body)

    # Transport

    def _read(self, book: str, *areas: dict) -> list[list[list[str]]]:
        body = {
            "dataFilters": [{"gridRange": area} for area in areas],
            "majorDimension": "ROWS",
            "valueRenderOption": "FORMATTED_VALUE",
        }
        data = self._request("POST", f"{self._config.google_sheets_url}/{book}/values:batchGetByDataFilter", json=body)
        found: list[list[list[str]]] = [[] for _ in areas]
        for entry in data.get("valueRanges", []):
            # Match answers to questions by range rather than trusting their order.
            position = _area_index(areas, entry["dataFilters"][0]["gridRange"])
            found[position] = [[str(cell) for cell in line] for line in entry["valueRange"].get("values", [])]
        return found

    def _request(self, method: str, url: str, **options) -> dict:
        token = self._oauth.access_token()
        response = self._attempt(method, url, token, options)
        if response.status_code == 401:
            response = self._attempt(method, url, self._oauth.access_token(rejected=token), options)
        if response.is_success:
            return response.json()
        try:
            error = response.json()["error"]
            message, state = str(error.get("message", "")), str(error.get("status", ""))
        except (ValueError, KeyError, AttributeError):
            message = state = ""
        logger.warning("Google answered %s %s", response.status_code, state)
        if response.status_code == 401:
            raise NotConnected("Google no longer accepts this sign-in. Reconnect the account.", code="sign_in_expired")
        if response.status_code == 403:
            if "has not been used" in message or "disabled" in message:
                raise SheetWriteFailed("The Google Sheets or Drive API isn't enabled for your Google Cloud project. Enable it and try again.")
            raise SheetWriteFailed("This Google account doesn't have permission for that spreadsheet. It needs edit access.")
        if response.status_code == 404:
            raise NotFound("That spreadsheet wasn't found. Check the link, and that this Google account can open it.")
        if response.status_code == 429:
            raise RateLimited("Google Sheets asked the app to slow down. Try again shortly.")
        raise ServiceError(f"Google Sheets couldn't do that. {message}".strip())

    def _attempt(self, method: str, url: str, token: str, options: dict) -> httpx.Response:
        try:
            return self._http.request(method, url, headers={"Authorization": f"Bearer {token}"}, **options)
        except NEVER_SENT as error:
            raise Unreachable("Can't reach Google Sheets. Check your internet connection.") from error
        except httpx.TransportError as error:
            raise ServiceError("The connection to Google Sheets dropped. Try again.") from error


def _area_index(areas: tuple[dict, ...], echoed: dict) -> int:
    keys = ("startRowIndex", "endRowIndex", "startColumnIndex", "endColumnIndex")
    for index, area in enumerate(areas):
        # Google leaves out zeros and may fill in open ends.
        if all(area.get(key) is None or area.get(key, 0) == echoed.get(key, 0) for key in keys):
            return index
    raise ServiceError("Google Sheets returned an unexpected answer. Try again.")
