"""20-mini-state-machine.py — Python port of the JavaScript FSM engine.

A small deterministic finite-state-machine (FSM) engine with guarded
transitions, entry/exit actions, subscriptions, and a transition history.
Demonstrated with two machines: a traffic light cycling on TIMER events,
and a vending machine taking coins and dispensing stock.

Run with:  python 20-unique-codes/20-mini-state-machine.py
Standard library only (``sys``, ``time``).
"""

import sys
import time


class StateMachine:
    """A deterministic finite state machine.

    Transition definitions are either a target-state string, or a dict with
    ``target``, an optional ``guard(context, payload) -> bool``, and an
    optional ``action(context, payload)``. ``entry(context)`` /
    ``exit(context)`` hooks run when entering/leaving a state.
    """

    def __init__(self, initial: str, states: dict, context: dict | None = None):
        """Create a machine.

        Args:
            initial: Name of the starting state (must exist in ``states``).
            states: Mapping of state name to
                ``{"on": {event: transition}, "entry": fn, "exit": fn}``.
            context: Mutable context dict passed to hooks (default ``{}``).

        Raises:
            ValueError: If ``initial`` is not a defined state.
        """
        if initial not in states:
            raise ValueError(f'initial state "{initial}" is not defined in states')
        self._initial = initial
        self._states = states
        self._context = context if context is not None else {}
        self._current = initial
        self._listeners: list = []
        self._log: list[dict] = []
        self._started = time.monotonic()

    @staticmethod
    def _normalise(transition) -> dict:
        """Normalise a transition definition (string shorthand or dict form)."""
        if isinstance(transition, str):
            return {"target": transition}
        return transition

    def can(self, event: str, payload=None) -> bool:
        """Check whether ``event`` would fire from the current state.

        Args:
            event: Event name.
            payload: Event payload passed to the guard.

        Returns:
            True if the transition exists and its guard passes.
        """
        transition_def = self._states[self._current].get("on", {}).get(event)
        if transition_def is None:
            return False
        transition = self._normalise(transition_def)
        guard = transition.get("guard")
        return guard is None or bool(guard(self._context, payload))

    def send(self, event: str, payload=None) -> bool:
        """Attempt a transition for ``event``.

        Fires exit/action/entry hooks, notifies subscribers, and records
        history. Unknown or guard-blocked events are ignored.

        Args:
            event: Event name.
            payload: Event payload.

        Returns:
            True if a transition fired.
        """
        if not self.can(event, payload):
            return False
        state_def = self._states[self._current]
        transition = self._normalise(state_def["on"][event])
        source = self._current
        if state_def.get("exit"):
            state_def["exit"](self._context, payload)
        if transition.get("action"):
            transition["action"](self._context, payload)
        self._current = transition["target"]
        if self._current not in self._states:
            raise ValueError(f'transition target "{self._current}" is not a defined state')
        if self._states[self._current].get("entry"):
            self._states[self._current]["entry"](self._context, payload)
        record = {"from": source, "event": event, "to": self._current,
                  "at": time.time()}
        self._log.append(record)
        for listener in list(self._listeners):
            listener(record, self._current, self._context)
        return True

    def get_state(self) -> str:
        """Return the current state name."""
        return self._current

    def get_context(self) -> dict:
        """Return the (mutable) machine context dict."""
        return self._context

    def subscribe(self, listener):
        """Register a listener called after every transition.

        Args:
            listener: Callable ``(record, state, context) -> None``.

        Returns:
            An unsubscribe callable.
        """
        self._listeners.append(listener)

        def unsubscribe() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return unsubscribe

    def history(self) -> list[dict]:
        """Return a copy of the transition history."""
        return list(self._log)

    def uptime_seconds(self) -> float:
        """Return seconds since machine creation."""
        return time.monotonic() - self._started

    def reset(self) -> None:
        """Return to the initial state and clear history."""
        self._current = self._initial
        self._log.clear()


def create_machine(initial: str, states: dict, context: dict | None = None) -> StateMachine:
    """Factory mirroring the JavaScript ``createMachine`` config style.

    Args:
        initial: Starting state name.
        states: State graph mapping.
        context: Optional mutable context dict.

    Returns:
        A configured :class:`StateMachine`.
    """
    return StateMachine(initial, states, context)


def create_traffic_light() -> StateMachine:
    """Build the traffic-light demo machine: green -> yellow -> red -> green."""
    return create_machine(
        "green",
        {
            "green": {"entry": lambda ctx, payload=None: ctx.update(lamp="●"),
                      "on": {"TIMER": "yellow"}},
            "yellow": {"entry": lambda ctx, payload=None: ctx.update(lamp="●"),
                       "on": {"TIMER": "red"}},
            "red": {"entry": lambda ctx, payload=None: ctx.update(lamp="●"),
                    "on": {"TIMER": {"target": "green",
                                     "action": lambda ctx, payload=None: ctx.update(
                                         cycles=ctx.get("cycles", 0) + 1)}}},
        },
        context={"cycles": 0, "lamp": "●"},
    )


def create_vending_machine(stock: int = 3, prices: dict | None = None) -> StateMachine:
    """Build the vending-machine demo machine with stock/balance guards.

    Args:
        stock: Initial item count.
        prices: Item price list in cents (default cola/crisps/bar).

    Returns:
        A configured vending machine.
    """
    prices = prices if prices is not None else {"cola": 150, "crisps": 100, "bar": 125}

    def insert(ctx, payload):
        ctx["balance"] += (payload or {}).get("amount", 0)

    def select_guard(ctx, payload):
        item = (payload or {}).get("item")
        return (bool(item) and ctx["balance"] >= prices.get(item, float("inf"))
                and ctx["stock"] > 0)

    def select_action(ctx, payload):
        item = payload["item"]
        ctx["balance"] -= prices[item]
        ctx["stock"] -= 1
        ctx["dispensed"].append(item)

    def cancel(ctx, payload):
        ctx["refunded"] = ctx.get("refunded", 0) + ctx["balance"]
        ctx["balance"] = 0

    return create_machine(
        "idle",
        {
            "idle": {"on": {"INSERT_COIN": {"target": "hasMoney", "action": insert}}},
            "hasMoney": {"on": {
                "INSERT_COIN": {"target": "hasMoney", "action": insert},
                "SELECT": {"target": "dispensing", "guard": select_guard,
                           "action": select_action},
                "CANCEL": {"target": "idle", "action": cancel},
            }},
            "dispensing": {"on": {"DONE": "idle"}},
        },
        context={"balance": 0, "stock": stock, "dispensed": []},
    )


def main() -> None:
    """Demo entry point, run when executed as a script."""
    sys.stdout.reconfigure(encoding="utf-8")  # lamp glyph on Windows consoles
    print("=== Traffic light ===")
    light = create_traffic_light()
    lamps = {"green": "\x1b[32m", "yellow": "\x1b[33m", "red": "\x1b[31m"}
    for _ in range(7):
        state = light.get_state()
        print(f"{lamps[state]}{state.upper()}\x1b[0m {light.get_context().get('lamp', '')}")
        light.send("TIMER")
    print(f"Completed full cycles: {light.get_context()['cycles']}")
    print("History: " + ", ".join(
        f"{h['from']}-{h['event']}->{h['to']}" for h in light.history()))

    print("\n=== Vending machine ===")
    vendor = create_vending_machine(stock=2)

    def log_transition(record, state, ctx):
        print(f"  [{record['event']}] {record['from']} -> {record['to']} "
              f"| balance={ctx['balance']}c stock={ctx['stock']}")

    vendor.subscribe(log_transition)
    print("SELECT with no money (should be ignored):",
          vendor.send("SELECT", {"item": "cola"}))
    vendor.send("INSERT_COIN", {"amount": 100})
    print("SELECT cola at 100c (too expensive):",
          vendor.send("SELECT", {"item": "cola"}))
    vendor.send("INSERT_COIN", {"amount": 100})
    print("can SELECT cola now:", vendor.can("SELECT", {"item": "cola"}))
    vendor.send("SELECT", {"item": "cola"})
    vendor.send("DONE")
    vendor.send("INSERT_COIN", {"amount": 200})
    vendor.send("CANCEL")
    ctx = vendor.get_context()
    dispensed = ", ".join(ctx["dispensed"]) if ctx["dispensed"] else "none"
    print(f"Dispensed: {dispensed} | refunded: {ctx.get('refunded', 0)}c "
          f"| final state: {vendor.get_state()}")


if __name__ == "__main__":
    main()
