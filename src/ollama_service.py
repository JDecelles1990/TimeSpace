"""Pure-Python native Ollama HTTP service and declarative TimeSpace action registry."""
from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any, Callable, Dict, Literal, Optional, Sequence, Tuple
import urllib.error
import urllib.request

OLLAMA_BASE_URL = "http://127.0.0.1:11434"
OLLAMA_MODEL = "qwen3.5:4b"
OLLAMA_NUM_CTX = 16384
DOCUMENT_MAX_CHARS = 24_000
FINAL_TEXT_ONLY_SUFFIX = (
    "Return ONLY the final text. No preamble, no quotes, no markdown code fences, and no closing remarks."
)

ActionScope = Literal["selection", "document", "clipboard_text", "clipboard_image"]
ActionMode = Literal["replace", "insert_below", "insert_at_cursor", "preview"]
TransportCallable = Callable[[str, Optional[Dict[str, Any]], float], Dict[str, Any]]


class OllamaClientError(RuntimeError):
    """Raised when Ollama is unreachable, times out, returns an error, or sends invalid JSON."""


def normalize_qt_text(text: str) -> str:
    """Normalize Qt paragraph separators (\\u2029) and CRLF/CR line endings to LF."""
    if not text:
        return ""
    return text.replace("\u2029", "\n").replace("\r\n", "\n").replace("\r", "\n")


@dataclass(frozen=True)
class OllamaActionSpec:
    """Declarative specification for a local Ollama context-menu action."""

    id: str
    label: str
    scope: ActionScope
    mode: ActionMode
    temperature: float
    system_prompt: str
    user_prefix: str = ""


SELECTION_ACTIONS: Tuple[OllamaActionSpec, ...] = (
    OllamaActionSpec(
        id="fix_grammar",
        label="Fix Grammar & Clarity",
        scope="selection",
        mode="replace",
        temperature=0.0,
        system_prompt=(
            "You are a precise copy editor for IT and productivity notes. "
            "Fix spelling, grammar, and clarity in the user's text while strictly preserving "
            "timestamps, Client/Ticket # tags, URLs, original language (en-CA or fr-CA), and meaning. "
            + FINAL_TEXT_ONLY_SUFFIX
        ),
    ),
    OllamaActionSpec(
        id="translate_en_fr_ca",
        label="Translate (EN / FR-CA)",
        scope="selection",
        mode="preview",
        temperature=0.1,
        system_prompt=(
            "You are a bilingual English and Canadian French (fr-CA) translator. "
            "Auto-detect whether the user's text is in English or French and translate it naturally "
            "into the other language. Keep ticket IDs, URLs, code snippets, and timestamps intact. "
            + FINAL_TEXT_ONLY_SUFFIX
        ),
    ),
    OllamaActionSpec(
        id="summarize_bullets",
        label="Summarize to Bullets",
        scope="selection",
        mode="insert_below",
        temperature=0.1,
        system_prompt=(
            "Condense the user's highlighted note into 3 to 5 concise bullet points starting with '- '. "
            "Match the language of the input (English or French) and preserve key facts, ticket IDs, and dates. "
            + FINAL_TEXT_ONLY_SUFFIX
        ),
    ),
    OllamaActionSpec(
        id="extract_reminder",
        label="Extract Timer / RDV Reminder",
        scope="selection",
        mode="preview",
        temperature=0.0,
        system_prompt=(
            "Extract any time, date, Client/Ticket #, and reminder title from the highlighted note "
            "into clean labeled lines ready to copy into TimeSpace's Hero Deck or RDV fields: "
            "Title, Ref/Ticket, Date/Time, Note. "
            "If no time or schedule is mentioned, explicitly state what is missing instead of inventing one. "
            + FINAL_TEXT_ONLY_SUFFIX
        ),
    ),
    OllamaActionSpec(
        id="polish_client_update",
        label="Polish for Client / Follow-Up",
        scope="selection",
        mode="preview",
        temperature=0.2,
        system_prompt=(
            "Rewrite the user's rough scratchpad notes into a polite, clear, jargon-free client update "
            "or follow-up message. Do not invent facts, timelines, or promises not present in the source text. "
            "Match the input language (en-CA or fr-CA). "
            + FINAL_TEXT_ONLY_SUFFIX
        ),
    ),
    OllamaActionSpec(
        id="redact_sensitive",
        label="Redact Sensitive Info",
        scope="selection",
        mode="replace",
        temperature=0.0,
        system_prompt=(
            "Redact sensitive information in the user's text by replacing emails with [REDACTED_EMAIL], "
            "phone numbers with [REDACTED_PHONE], personal names with [REDACTED_NAME], "
            "IP addresses with [REDACTED_IP], passwords with [REDACTED_PASSWORD], and tokens or API keys "
            "with [REDACTED_TOKEN]. Preserve structure, ticket IDs, non-sensitive wording, and timestamps. "
            + FINAL_TEXT_ONLY_SUFFIX
        ),
    ),
)

NO_SELECTION_ACTIONS: Tuple[OllamaActionSpec, ...] = (
    OllamaActionSpec(
        id="summarize_scratchpad",
        label="Summarize Timestamped Scratchpad",
        scope="document",
        mode="preview",
        temperature=0.1,
        system_prompt=(
            "Summarize the full timestamped scratchpad into a clear chronological recap. "
            "Preserve [HH:MM] timestamps, Client/Ticket # tags, key outcomes, and open blockers. "
            "Match the dominant language of the notes (en-CA or fr-CA). "
            + FINAL_TEXT_ONLY_SUFFIX
        ),
    ),
    OllamaActionSpec(
        id="extract_action_items",
        label="Extract Action Items & Follow-Ups",
        scope="document",
        mode="preview",
        temperature=0.0,
        system_prompt=(
            "Extract actionable tasks and follow-ups from the scratchpad as Markdown checklist items "
            "starting with '- [ ] ', including any suggested follow-up timing mentioned in the text. "
            "If there are no action items, output exactly: None found. "
            + FINAL_TEXT_ONLY_SUFFIX
        ),
    ),
    OllamaActionSpec(
        id="draft_timelog_summary",
        label="Draft Time-Log / Ticket Summary",
        scope="document",
        mode="preview",
        temperature=0.2,
        system_prompt=(
            "Convert the timestamped scratchpad entries into a clean, copy-ready chronological ticket "
            "or timesheet recap suitable for pasting into a work log. Preserve timestamps, ticket numbers, "
            "and concrete actions without inventing details. Match the note's language (en-CA or fr-CA). "
            + FINAL_TEXT_ONLY_SUFFIX
        ),
    ),
    OllamaActionSpec(
        id="clean_paste_clipboard",
        label="Clean & Paste Clipboard",
        scope="clipboard_text",
        mode="insert_at_cursor",
        temperature=0.0,
        system_prompt=(
            "Clean the clipboard text by removing email signatures, confidentiality disclaimers, "
            "broken hard line wraps, and stray formatting noise while keeping the core message intact. "
            "Match the input language and preserve URLs, IDs, and numbers. "
            + FINAL_TEXT_ONLY_SUFFIX
        ),
    ),
    OllamaActionSpec(
        id="triage_clipboard_image",
        label="Triage Clipboard Screenshot",
        scope="clipboard_image",
        mode="preview",
        temperature=0.1,
        system_prompt=(
            "Analyze the attached screenshot offline to diagnose errors, dialogs, warnings, or UI states. "
            "Provide a concise summary of what is shown, the likely root cause, and practical next steps. "
            + FINAL_TEXT_ONLY_SUFFIX
        ),
    ),
)

ALL_OLLAMA_ACTIONS: Tuple[OllamaActionSpec, ...] = SELECTION_ACTIONS + NO_SELECTION_ACTIONS
OLLAMA_ACTIONS_BY_ID: Dict[str, OllamaActionSpec] = {action.id: action for action in ALL_OLLAMA_ACTIONS}


class OllamaClient:
    """Client for the local native Ollama API (`/api/chat` and `/api/tags`)."""

    def __init__(
        self,
        base_url: str = OLLAMA_BASE_URL,
        model: str = OLLAMA_MODEL,
        num_ctx: int = OLLAMA_NUM_CTX,
        timeout: float = 60.0,
        transport: Optional[TransportCallable] = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.num_ctx = int(num_ctx)
        self.timeout = float(timeout)
        self._transport = transport or self._default_transport

    def _default_transport(
        self,
        url: str,
        payload: Optional[Dict[str, Any]],
        timeout: float,
    ) -> Dict[str, Any]:
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                url,
                data=data,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
        else:
            req = urllib.request.Request(url, method="GET")

        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw_bytes = resp.read()
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                body = exc.read().decode("utf-8", errors="replace").strip()
                if body:
                    detail = f": {body[:200]}"
            except Exception:
                pass
            raise OllamaClientError(f"Ollama HTTP {exc.code}{detail}") from exc
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            raise OllamaClientError(f"Ollama is unreachable at {self.base_url} ({reason})") from exc
        except (TimeoutError, OSError) as exc:
            raise OllamaClientError(f"Ollama request failed ({exc})") from exc

        try:
            decoded = raw_bytes.decode("utf-8")
            parsed = json.loads(decoded)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise OllamaClientError(f"Ollama returned invalid JSON ({exc})") from exc

        if not isinstance(parsed, dict):
            raise OllamaClientError("Ollama returned an unexpected non-object JSON payload")
        return parsed

    def build_chat_payload(
        self,
        action: OllamaActionSpec,
        text: str = "",
        images: Optional[Sequence[str]] = None,
    ) -> Dict[str, Any]:
        """Build the native Ollama `/api/chat` payload with fixed `num_ctx` and `think=False`."""
        cleaned_text = normalize_qt_text(text)
        if action.scope == "document" and len(cleaned_text) > DOCUMENT_MAX_CHARS:
            cleaned_text = cleaned_text[:DOCUMENT_MAX_CHARS]

        if action.user_prefix:
            user_content = f"{action.user_prefix}{cleaned_text}"
        elif action.scope == "clipboard_image" and not cleaned_text:
            user_content = "Analyze the attached screenshot."
        else:
            user_content = cleaned_text

        user_message: Dict[str, Any] = {
            "role": "user",
            "content": user_content,
        }
        if images:
            user_message["images"] = list(images)

        return {
            "model": self.model,
            "think": False,
            "stream": False,
            "options": {
                "num_ctx": self.num_ctx,
                "temperature": action.temperature,
            },
            "messages": [
                {"role": "system", "content": action.system_prompt},
                user_message,
            ],
        }

    def run_action(
        self,
        action: OllamaActionSpec,
        text: str = "",
        images: Optional[Sequence[str]] = None,
    ) -> str:
        """Execute an `OllamaActionSpec` against native `/api/chat` and return trimmed text."""
        url = f"{self.base_url}/api/chat"
        payload = self.build_chat_payload(action, text=text, images=images)
        response = self._transport(url, payload, self.timeout)

        if not isinstance(response, dict):
            raise OllamaClientError("Ollama returned an invalid response object")
        message = response.get("message")
        if not isinstance(message, dict):
            raise OllamaClientError("Ollama response is missing 'message' object")
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise OllamaClientError("Ollama returned an empty response")
        return normalize_qt_text(content).strip()

    def check_available(self) -> bool:
        """Return True if the local Ollama endpoint answers `/api/tags`."""
        try:
            response = self._transport(f"{self.base_url}/api/tags", None, min(self.timeout, 5.0))
            return isinstance(response, dict)
        except OllamaClientError:
            return False
