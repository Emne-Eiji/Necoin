"""Phase 3 (objective C): corporate-action and return-integrity checks.

What Yahoo's chart API actually exposes for the fields this project
consumes (verified against the v8 chart payload structure used by
data.fetch_daily):

  - indicators.quote[].close  : split- and dividend-adjusted close,
    adjusted RETROSPECTIVELY by the provider. The series is already on a
    consistent total-return-ish price basis (Yahoo's default adjustment),
    which is why features and outcomes can be computed on it directly.
  - indicators.adjclose[]     : same adjusted series (Yahoo v8 duplicates
    it). The project consumes 'close' only; 'adjclose' is never mixed in.
  - events[]                  : dividend/split events WITH DATES. This is
    the one place corporate actions are visible. fetch_daily currently
    discards events; this module defines the honest handling.

Honest position (do not upgrade):
  - Because 'close' is retroactively adjusted, a split inside the history
    is ALREADY smoothed out of the series: a 4:1 split shows as a -75%
    move on the raw historical values the provider served, but Yahoo's
    adjusted series back-factors, so computed returns do NOT show the
    split as a loss. That is exactly the guarantee objective C asks for
    (a split must not be mistaken for a genuine market move) AND exactly
    the integrity risk (the adjustment embeds future corporate-action
    knowledge into historical values). Both statements must travel with
    any result computed on adjusted data.
  - Dividends: Yahoo's adjustment folds cash dividends into the adjusted
    series as well, so the realized simple return on 'close' is
    dividend-INCLUSIVE in provider-adjusted terms. The declared return
    definition is therefore "simple return on the provider-adjusted close
    series (dividend-inclusive by construction)". This is explicit, not
    assumed.
  - Unadjusted close is NOT consumed anywhere in this project. If a future
    change mixes fields, the field-mix guard below flags it.

What CANNOT be established here (stated, not fixed):
  - We cannot verify WHEN Yahoo last re-adjusted a historical value, nor
    reconstruct the adjustment knowledge available at each past date.
  - We cannot detect an ambiguous or unresolved corporate action from the
    fields we consume; where an outcome window contains a dividend/split
    event that the consumer must reason about, the event record (when
    present in the payload) is preserved and the observation classified.
"""
from dataclasses import dataclass, field

RETURN_BASIS = ("simple_return_on_provider_adjusted_close_"
                "dividend_inclusive_by_construction")
PRICE_FIELDS_CONSUMED = {"close"}  # single-field discipline: never mix

SPLIT_LOSS_GUARD_NOTE = (
    "returns are computed on the provider's retrospectively adjusted close "
    "series; splits inside the history are back-factored by the provider and "
    "do NOT appear as market losses, but the adjustment embeds corporate-"
    "action knowledge from AFTER the observation date (data-vintage "
    "limitation)")


@dataclass
class CorporateActionCheck:
    """Result of validating a fetched payload's corporate-action handling."""
    field_discipline_ok: bool
    fields_consumed: set
    fields_seen_in_payload: set
    events_preserved: list = field(default_factory=list)
    ambiguous_windows: list = field(default_factory=list)  # [(start,end,kind)]
    notes: list = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.field_discipline_ok


def check_field_discipline(consumed: set, present: set) -> bool:
    """True iff every field used by computation is in the allowed set and no
    adjusted/unadjusted mixing occurred. Raises nothing; returns status."""
    return consumed.issubset(PRICE_FIELDS_CONSUMED) or not consumed


def extract_events(payload: dict) -> list[dict]:
    """Preserve dividend/split events from a Yahoo chart payload, with their
    dates, so downstream consumers can classify windows. Never fabricates:
    absent events means an empty list, not 'no events existed'."""
    try:
        events = payload["chart"]["result"][0].get("events") or {}
    except (KeyError, IndexError, TypeError):
        return []
    out = []
    for kind, items in sorted(events.items()):
        if not isinstance(items, list):
            continue
        for it in items:
            if isinstance(it, dict) and "startDate" in it:
                out.append({"event_type": kind,
                            "date": it.get("startDate"),
                            "amount": it.get("amount")})
    return out


def windows_containing_events(event_dates: list, window: tuple) -> list[dict]:
    """Which corporate-action events fall inside [start_date, end_date]?
    A window containing an event is NOT automatically invalid (the adjusted
    series absorbs it), but it must be classifiable, never silently ignored.
    Returns the matching events with the window they fall in."""
    out = []
    for ev in event_dates:
        d = ev.get("date")
        if d is None:
            out.append({**ev, "window": window,
                        "reason": "event without a date; ambiguity unresolved"})
        elif window[0] <= d <= window[1]:
            out.append({**ev, "window": [w.isoformat() if hasattr(w, 'isoformat') else w
                                         for w in window]})
    return out


def outcome_admissibility(start_date, end_date, events_in_payload: list) -> dict:
    """Classify a realized-return window for corporate-action ambiguity.

    Policy (fail-closed only where the data genuinely cannot support it):
      - events list absent from the payload entirely -> admissible with the
        standing adjusted-series caveat (we consume the provider-adjusted
        series; events are informational).
      - events present and none inside the window -> admissible.
      - events present with undated entries inside/near the window ->
        'ambiguous': the caller must mark the outcome unscorable with a
        precise reason rather than guessing.
    """
    if not events_in_payload:
        return {"admissible": True, "status": "admissible_no_events_list",
                "note": SPLIT_LOSS_GUARD_NOTE}
    undated = [e for e in events_in_payload if not e.get("date")]
    if undated:
        return {"admissible": False, "status": "ambiguous_corporate_action",
                "reason": f"{len(undated)} undated corporate-action event(s) "
                          f"in payload; adjustment ambiguity unresolved"}
    inside = [e for e in events_in_payload
              if e.get("date") and start_date <= e["date"] <= end_date]
    return {"admissible": True,
            "status": "admissible_events_outside_or_adjusted",
            "events_inside_window": inside,
            "note": SPLIT_LOSS_GUARD_NOTE}