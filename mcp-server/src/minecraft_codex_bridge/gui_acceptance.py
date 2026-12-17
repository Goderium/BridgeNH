"""Shared native GUI acceptance evidence; no input, polling or relaxed stock identity."""
from __future__ import annotations

import re


def phantom_items_confirmed(synchronization: dict) -> bool:
    if synchronization.get("fullPhantomSlotsEqual") is True:
        return True
    count = synchronization.get("phantomDisplayInitializedCount")
    total = synchronization.get("phantomItemSlotCount")
    return (type(synchronization.get("phantomDisplayInitializationVersion")) is int
            and synchronization["phantomDisplayInitializationVersion"] == 1
            and synchronization.get("phantomDisplayInitializationVerified") is True
            and synchronization.get("phantomConfigurationConfirmed") is True
            and type(count) is int and type(total) is int and 0 < count <= total <= 512)


def wait_failure(data: dict) -> dict:
    receipt = data.get("guiWait", {})
    diagnostic = receipt.get("diagnostic", {})
    reason = diagnostic.get("reason") or diagnostic.get("container", {}).get("reason")
    if receipt.get("observationReady") is True:
        reason = "declared_conditions_pending" if receipt.get("unmetConditions") else "acceptance_deadline_expired"
    elif diagnostic.get("screenObserved") is False:
        reason = "screen_not_observed"
    if not isinstance(reason, str) or not re.fullmatch(r"[a-z_]{1,80}", reason):
        reason = "synchronization_pending"
    return {"code": "GUI_WAIT_TIMEOUT", "reason": reason,
            "message": f"Native GUI acceptance timed out ({reason}); inspect the retained evidence and never replay clicks.",
            "replayAllowed": False, "guiWait": receipt}


def require_wait_match(data: dict) -> None:
    from .bridge import BridgeError

    receipt = data.get("guiWait")
    if (not isinstance(receipt, dict) or type(receipt.get("version")) is not int or receipt["version"] != 1
            or receipt.get("source") != "normal_client_end_ticks" or type(receipt.get("matched")) is not bool
            or type(receipt.get("timedOut")) is not bool or receipt["timedOut"] == receipt["matched"]):
        raise BridgeError("MALFORMED_RESPONSE", "Native GUI waiting requires a typed completion receipt.")
    if not receipt["matched"]:
        failure = wait_failure(data)
        raise BridgeError(failure["code"], failure["message"], attempts=1)
    synchronization = data.get("containerSynchronization")
    if (not isinstance(synchronization, dict) or synchronization.get("fullNativeSlotsEqual") is not True
            or synchronization.get("fullNbtCompared") is not True or not phantom_items_confirmed(synchronization)
            or synchronization.get("fullPhantomFluidSlotsEqual") is not True
            or synchronization.get("phantomRegistryComplete") is not True):
        raise BridgeError("MALFORMED_RESPONSE", "Native GUI acceptance requires complete synchronized container evidence.")
