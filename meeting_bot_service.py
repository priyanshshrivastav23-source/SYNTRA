"""Meeting bot provider boundary: Recall.ai (primary) and Vexa Apache-2.0 (self-hosted).

Decouples Syntra from any specific meeting bot implementation. When provider
credentials (RECALL_API_KEY or VEXA_BASE_URL/VEXA_API_KEY) are not configured,
endpoints raise MeetingBotNotConfiguredError (HTTP 501) rather than fabricating state.
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from typing import Any

import requests


class MeetingBotError(RuntimeError):
    """Raised when a meeting bot request fails."""


class MeetingBotNotConfiguredError(MeetingBotError):
    """Raised when no meeting bot provider is configured."""


class MeetingBotProvider(ABC):
    provider_name: str = "base"

    @abstractmethod
    def join_meeting(
        self,
        *,
        meeting_url: str,
        bot_name: str = "Syntra Notetaker",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...

    @abstractmethod
    def get_bot_status(self, *, bot_id: str) -> dict[str, Any]: ...

    @abstractmethod
    def stop_bot(self, *, bot_id: str) -> dict[str, Any]: ...


class RecallBotProvider(MeetingBotProvider):
    """Recall.ai REST v1 adapter with participant-based diarization & participant_events."""

    provider_name = "recall"

    def __init__(
        self,
        *,
        api_key: str,
        region: str = "us-west-2",
        webhook_url: str | None = None,
        timeout_seconds: float = 20.0,
    ) -> None:
        clean_key = (api_key or "").strip()
        clean_region = (region or "us-west-2").strip()
        if not clean_key:
            raise MeetingBotNotConfiguredError(
                "Recall.ai is not configured (set RECALL_API_KEY and RECALL_WEBHOOK_SECRET in .env)."
            )
        self._api_key = clean_key
        self._base_url = f"https://{clean_region}.recall.ai/api/v1"
        self._webhook_url = (webhook_url or "").strip() or None
        self._timeout = timeout_seconds

    def _headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "Authorization": f"Token {self._api_key}",
        }

    def join_meeting(
        self,
        *,
        meeting_url: str,
        bot_name: str = "Syntra Notetaker",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        recording_config: dict[str, Any] = {
            "transcript": {
                "provider": {
                    "recallai_streaming": {
                        "mode": "prioritize_low_latency",
                    }
                },
                "diarization": {
                    "use_separate_streams_when_available": True,
                },
            },
            "participant_events": {},
        }
        if self._webhook_url:
            recording_config["realtime_endpoints"] = [
                {
                    "type": "webhook",
                    "url": self._webhook_url,
                    "events": [
                        "transcript.data",
                        "participant_events.join",
                        "participant_events.leave",
                        "participant_events.update",
                        "participant_events.speech_on",
                        "participant_events.speech_off",
                        "participant_events.webcam_on",
                        "participant_events.webcam_off",
                        "participant_events.screenshare_on",
                        "participant_events.screenshare_off",
                    ],
                }
            ]

        payload: dict[str, Any] = {
            "meeting_url": meeting_url,
            "bot_name": bot_name,
            "recording_config": recording_config,
        }
        if metadata:
            payload["metadata"] = metadata

        resp = requests.post(
            f"{self._base_url}/bot/",
            headers=self._headers(),
            json=payload,
            timeout=self._timeout,
        )
        if not resp.ok:
            raise MeetingBotError(f"Recall join_meeting failed (HTTP {resp.status_code}): {resp.text[:240]}")
        data = resp.json() if resp.content else {}
        return {"provider": self.provider_name, "bot_id": data.get("id"), **data}

    def get_bot_status(self, *, bot_id: str) -> dict[str, Any]:
        resp = requests.get(
            f"{self._base_url}/bot/{bot_id}/",
            headers=self._headers(),
            timeout=self._timeout,
        )
        if not resp.ok:
            raise MeetingBotError(f"Recall get_bot_status failed (HTTP {resp.status_code}): {resp.text[:240]}")
        data = resp.json() if resp.content else {}
        return {"provider": self.provider_name, "bot_id": data.get("id") or bot_id, **data}

    def stop_bot(self, *, bot_id: str) -> dict[str, Any]:
        resp = requests.post(
            f"{self._base_url}/bot/{bot_id}/leave_call/",
            headers=self._headers(),
            timeout=self._timeout,
        )
        if not resp.ok:
            raise MeetingBotError(f"Recall stop_bot failed (HTTP {resp.status_code}): {resp.text[:240]}")
        data = resp.json() if resp.content else {"status": "leaving"}
        return {"provider": self.provider_name, "bot_id": bot_id, **data}


class VexaBotProvider(MeetingBotProvider):
    """Self-hosted Vexa (Apache-2.0) REST adapter (`https://github.com/Vexa-ai/vexa`)."""

    provider_name = "vexa"

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        timeout_seconds: float = 15.0,
    ) -> None:
        clean_base = (base_url or "").strip().rstrip("/")
        clean_key = (api_key or "").strip()
        if not clean_base or not clean_key:
            raise MeetingBotNotConfiguredError(
                "Self-hosted Vexa bot is not configured (set VEXA_BASE_URL and VEXA_API_KEY in .env)."
            )
        self._base_url = clean_base
        self._api_key = clean_key
        self._timeout = timeout_seconds

    def _headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self._api_key}",
        }

    def join_meeting(
        self,
        *,
        meeting_url: str,
        bot_name: str = "Syntra Notetaker",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        resp = requests.post(
            f"{self._base_url}/bots",
            headers=self._headers(),
            json={"meeting_url": meeting_url, "bot_name": bot_name},
            timeout=self._timeout,
        )
        if not resp.ok:
            raise MeetingBotError(f"Vexa join_meeting failed (HTTP {resp.status_code}): {resp.text[:240]}")
        data = resp.json() if resp.content else {}
        return {"provider": self.provider_name, **data}

    def get_bot_status(self, *, bot_id: str) -> dict[str, Any]:
        resp = requests.get(
            f"{self._base_url}/bots/{bot_id}",
            headers=self._headers(),
            timeout=self._timeout,
        )
        if not resp.ok:
            raise MeetingBotError(f"Vexa get_bot_status failed (HTTP {resp.status_code}): {resp.text[:240]}")
        data = resp.json() if resp.content else {}
        return {"provider": self.provider_name, **data}

    def stop_bot(self, *, bot_id: str) -> dict[str, Any]:
        resp = requests.delete(
            f"{self._base_url}/bots/{bot_id}",
            headers=self._headers(),
            timeout=self._timeout,
        )
        if not resp.ok:
            raise MeetingBotError(f"Vexa stop_bot failed (HTTP {resp.status_code}): {resp.text[:240]}")
        data = resp.json() if resp.content else {"status": "stopped"}
        return {"provider": self.provider_name, **data}


def build_meeting_bot_provider() -> MeetingBotProvider:
    preferred = (os.getenv("MEETING_BOT_PROVIDER") or "").strip().lower()
    if not preferred:
        preferred = "recall" if (os.getenv("RECALL_API_KEY") or "").strip() else "vexa"
    if preferred == "recall":
        return RecallBotProvider(
            api_key=os.getenv("RECALL_API_KEY") or "",
            region=os.getenv("RECALL_REGION") or "us-west-2",
            webhook_url=os.getenv("RECALL_WEBHOOK_URL") or None,
        )
    if preferred == "vexa":
        return VexaBotProvider(
            base_url=os.getenv("VEXA_BASE_URL") or "",
            api_key=os.getenv("VEXA_API_KEY") or "",
        )
    raise MeetingBotNotConfiguredError(f"Unsupported meeting bot provider: {preferred}")
