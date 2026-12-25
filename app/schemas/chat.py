"""What the chat with Genie accepts and returns."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class NewMessage(BaseModel):
    """Something to tell Genie."""

    model_config = ConfigDict(json_schema_extra={"example": {"text": "Something spicy under 300, no peanuts"}})

    # Postgres cannot store the null character
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000, pattern=r"^[^\x00]*$")]


class UserText(BaseModel):
    """What the user said. Only in the history."""

    type: Literal["user"] = "user"
    text: str


class GenieText(BaseModel):
    """Some of what Genie says. While streaming, each one continues the last."""

    type: Literal["text"] = "text"
    text: str


class ToolCall(BaseModel):
    """Genie starts using a tool."""

    type: Literal["tool_call"] = "tool_call"
    id: str
    name: str
    arguments: dict[str, Any]


class ToolResult(BaseModel):
    """What a tool answered."""

    type: Literal["tool_result"] = "tool_result"
    id: str = Field(description="The id of the tool call")
    ok: bool
    result: dict[str, Any] = Field(description='The tool\'s own result, or {"error": "why it was refused"}')


class Failed(BaseModel):
    """Genie could not finish. Only while streaming."""

    type: Literal["error"] = "error"
    code: str
    message: str


class Done(BaseModel):
    """Genie has finished and waits for the user. Always the last event, also after an error."""

    type: Literal["done"] = "done"
    input_tokens: int = 0
    output_tokens: int = 0


type HistoryEvent = Annotated[UserText | GenieText | ToolCall | ToolResult, Field(discriminator="type")]
type Event = GenieText | ToolCall | ToolResult | Failed | Done
