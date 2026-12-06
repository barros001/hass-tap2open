"""Constants for the Tap2Open integration."""

from datetime import timedelta
from typing import Final

DOMAIN: Final = "tap2open"
MANUFACTURER: Final = "Tap2Open"

BASE_URL: Final = "https://tap2open.com/portal"

TOKEN_TTL: Final = timedelta(minutes=15)
UPDATE_INTERVAL: Final = timedelta(minutes=5)
# After a failed poll, retry sooner so a short outage does not leave gates
# unavailable for a whole update interval.
RETRY_INTERVAL: Final = timedelta(seconds=30)

# Tap2Open cannot report gate state, so the state is simulated after an open
# command: "opening" for OPENING_TIME seconds, "open" for OPEN_TIME seconds,
# then "closed" again.
OPENING_TIME: Final = 10
OPEN_TIME: Final = 5
