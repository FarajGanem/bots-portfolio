"""Google Calendar next to the bot's own database, through a service account."""

from __future__ import annotations

import datetime as dt
import logging
from collections import defaultdict
from pathlib import Path
from urllib.parse import quote

from .config import Settings
from .desk import CalendarDown
from .slots import Busy
from .store import Appointment

log = logging.getLogger(__name__)

SCOPE = "https://www.googleapis.com/auth/calendar.events"
API = "https://www.googleapis.com/calendar/v3"
FIELDS = "nextPageToken,items(id,status,transparency,start,end)"


class GoogleCalendar:
    def __init__(self, settings: Settings, key_file: Path, api: str = API):
        try:
            import requests
            from google.auth.exceptions import GoogleAuthError
            from google.auth.transport.requests import AuthorizedSession
            from google.oauth2.service_account import Credentials
        except ImportError as error:
            raise SystemExit('Google Calendar needs: pip install -e ".[google]"') from error
        credentials = Credentials.from_service_account_file(str(key_file), scopes=[SCOPE])
        self._http = AuthorizedSession(credentials)
        self._errors = (requests.RequestException, GoogleAuthError)
        self._api = api
        self.settings = settings
        self.calendars = {p.name: p.calendar for p in settings.staff if p.calendar}

    def _call(self, method: str, staff: str, path: str = "", allowed: tuple = (), **options):
        url = f"{self._api}/calendars/{quote(self.calendars[staff], safe='')}/events{path}"
        try:
            response = self._http.request(method, url, timeout=15, **options)
        except self._errors as error:
            raise CalendarDown(f"{staff}: {error}") from error
        if not response.ok and response.status_code not in allowed:
            raise CalendarDown(f"{staff}: Google answered {response.status_code}")
        return response

    def busy(self, start: dt.datetime, end: dt.datetime, own: set[str]) -> Busy:
        """Events that people put in the calendars. The bot's own events are left out."""
        busy: Busy = defaultdict(list)
        for staff in self.calendars:
            query = {
                "timeMin": start.isoformat(),
                "timeMax": end.isoformat(),
                "singleEvents": "true",
                "maxResults": 2500,
                "fields": FIELDS,
            }
            while True:
                page = self._call("GET", staff, params=query).json()
                for event in page.get("items", []):
                    ignored = (
                        event["id"] in own
                        or event.get("status") == "cancelled"
                        or event.get("transparency") == "transparent"
                    )
                    if not ignored:
                        busy[staff].append(
                            (self._moment(event["start"]), self._moment(event["end"]))
                        )
                if not page.get("nextPageToken"):
                    break
                query["pageToken"] = page["nextPageToken"]
        return busy

    def _moment(self, value: dict) -> dt.datetime:
        if "dateTime" in value:
            return dt.datetime.fromisoformat(value["dateTime"])
        day = dt.date.fromisoformat(value["date"])
        return dt.datetime.combine(day, dt.time.min, self.settings.timezone)

    def push(self, appointment: Appointment) -> None:
        """Create or delete the event. The fixed event id makes a repeated call harmless."""
        if appointment.staff not in self.calendars:
            return
        if appointment.sync == "delete":
            path = f"/{appointment.uid}"
            self._call("DELETE", appointment.staff, path, allowed=(404, 410))
            return
        service = self.settings.services[appointment.service]
        body = {
            "id": appointment.uid,
            "summary": f"{service.name}: {appointment.customer}",
            "description": "Booked by booking-bot",
            "start": {"dateTime": appointment.starts.isoformat()},
            "end": {"dateTime": appointment.ends.isoformat()},
        }
        # 409 means that an earlier attempt already created it.
        self._call("POST", appointment.staff, json=body, allowed=(409,))
