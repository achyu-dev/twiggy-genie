"""Types shared by the schemas."""

from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator

# Always shown in UTC. The database answers in whatever time zone its server is set to.
UtcTime = Annotated[datetime, AfterValidator(lambda time: time.astimezone(UTC))]
