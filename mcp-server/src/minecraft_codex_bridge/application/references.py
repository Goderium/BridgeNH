"""Opaque, expiring observations. The client checks guards on its owning thread."""
from collections import OrderedDict
from dataclasses import dataclass
from secrets import token_urlsafe
from time import monotonic

from ..bridge import BridgeError


def stale(reason):
    raise BridgeError("stale_reference", reason, outcome_unknown=False, replayAllowed=False)


@dataclass(frozen=True)
class Context:
    binding: tuple
    session: str
    world: str
    dimension: int
    epoch: int
    policy: int
    release: int

    @classmethod
    def from_health(cls, binding, h):
        session = h.get("sessionId")
        world = (h.get("lifecycleTarget") or {}).get("expectedWorld")
        dimension = ((h.get("readiness") or {}).get("world") or {}).get("dimension")
        epoch = h.get("referenceEpoch")
        revision = (h.get("operationPolicy") or {}).get("revision")
        release = (h.get("background") or {}).get("emergencyReleaseCount")
        if binding and session and world and all(type(i) is int for i in (dimension, epoch, revision, release)):
            return cls(tuple(binding), session, world, dimension, epoch, revision, release)


class References:
    def __init__(self):
        self.current = None
        self.entries = OrderedDict()
        self.invalidated = OrderedDict()

    def clear(self, reason):
        self.invalidated.update((ref, reason) for ref in self.entries)
        while len(self.invalidated) > 512:
            self.invalidated.popitem(last=False)
        self.entries.clear()
        self.current = None

    def observe_window(self, screen_id, window_id):
        """Retire only GUI-bound references. Player inventory slots and world targets survive."""
        for ref, (_, kind, value) in list(self.entries.items()):
            if kind not in ("windowRef", "stackRef") or not value.get("screenId"):
                continue
            if screen_id != value["screenId"] or value.get("windowId") != window_id:
                self.invalidated[ref] = "Screen changed. Read mcb_gui op=window for a fresh windowRef."
                del self.entries[ref]
        while len(self.invalidated) > 512:
            self.invalidated.popitem(last=False)

    def observe(self, binding, health):
        context = Context.from_health(binding, health)
        if context != self.current:
            self.clear("Binding, session, world or control changed. Observe the current target again.")
            self.current = context

    def issue(self, kind, data):
        if self.current is None:
            return None
        ref = token_urlsafe(10)
        self.entries[ref] = (monotonic() + 90, kind, data)
        if len(self.entries) > 512:
            self.entries.popitem(last=False)
        return ref

    def resolve(self, refs, binding, spec, args):
        ctx = self.current
        for ref in refs.values():
            if ref in self.invalidated:
                stale(self.invalidated[ref])
        if not ctx or tuple(binding) != ctx.binding:
            stale("Observe the selected client again.")
        guard = {"session": ctx.session, "epoch": ctx.epoch, "policyRev": ctx.policy,
                 "operation": spec.operation, "dimension": ctx.dimension, "release": ctx.release}
        fields = spec.schema.get("properties", {})

        def merge(obj, key, value):
            if key in obj and obj[key] != value:
                stale("Conflicting " + key + " for this observation.")
            obj[key] = value

        for kind, ref in refs.items():
            record = self.entries.get(ref)
            if not record or record[0] <= monotonic() or record[1] != kind:
                stale("Unknown, expired or mismatched reference. Refresh the target or read mcb_gui op=window.")
            if not spec.operation:
                stale("Use a native operation for this reference.")
            value = record[2]
            if kind == "targetRef":
                if not all(k in fields for k in ("x", "y", "z")):
                    stale("Operation has no block coordinates.")
                guard["block"] = {k: v for k, v in value.items() if k not in ("parts","terminalParts")}
                if getattr(spec, "goal", None) in ("ae.craft", "interact.open"):
                    options = value.get("terminalParts" if spec.goal == "ae.craft" else "parts", [])
                    if len(options) == 1:
                        merge(args, "part", options[0])
                    elif "part" in args and options and args["part"] not in options:
                        stale("Part is absent from this observation. Read observe.at again.")
                for k in ("x", "y", "z", "registryName", "metadata"):
                    if k in fields:
                        merge(args, k, value[k])
            if "screenId" in value:
                if not ({"screenId", "windowId"} & fields.keys() or spec.operation in ("gui.inspect", "gui.close")):
                    stale("Operation does not accept a GUI reference.")
                for key in ("screenId", "windowId"):
                    if key in value:
                        merge(guard, key, value[key])
                        if key in fields:
                            merge(args, key, value[key])
            if kind == "stackRef":
                if "windowId" in value:
                    if "slot" not in fields or "windowId" not in fields:
                        stale("Container references require a window slot.")
                    slot = "slot"
                elif spec.operation == "player.hotbar":
                    slot = "slot"
                elif "playerSlot" in fields:
                    slot = "playerSlot"
                elif "hotbarSlot" in fields:
                    slot = "hotbarSlot"
                else:
                    stale("Player stack requires a player slot.")
                merge(args, slot, value["slot"])
                guard.update(slot=value["slot"], item=value["item"])
                if spec.operation == "gui.chest_transfer":
                    for key in ("registryName", "metadata", "count"):
                        merge(args, key, value["item"][key])
        for key, val in (("expectedSessionId", ctx.session), ("expectedWorld", ctx.world), ("dimension", ctx.dimension)):
            if key in fields:
                merge(args, key, val)
        return guard
