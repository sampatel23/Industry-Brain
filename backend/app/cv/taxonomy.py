"""
Shared P&ID symbol taxonomy — single source of truth for both
YOLO and Faster R-CNN detectors.

The 32 raw DigitizePID classes are merged into a 16-class taxonomy
that collapses visually-confusable subtypes.  Both detectors use
Symbol_N naming from the dataset; the SYMBOL_TO_DESCRIPTIVE map
translates those generic labels to best-effort human-readable names
(from data.yaml), and MERGED_TAXONOMY collapses them further.
"""

from __future__ import annotations

# ── Symbol_N → descriptive name mapping ─────────────────────────
# Source: ml/dataset_scripts/data.yaml (Paliwal et al., arXiv 2109.03794)
# Index 0-based for YOLO, 1-based for Faster R-CNN (index 0 = background).

YOLO_CLASS_NAMES: dict[int, str] = {
    0: "gate_valve",
    1: "plug_valve",
    2: "ball_valve",
    3: "ball_valve_alt",
    4: "butterfly_valve",
    5: "needle_valve",
    6: "gate_valve_alt",
    7: "check_valve",
    8: "globe_valve",
    9: "relief_valve",
    10: "gate_valve_shaded",
    11: "needle_valve_alt_a",
    12: "needle_valve_alt_b",
    13: "control_valve",
    14: "ball_valve_small",
    15: "orifice_plate",
    16: "instrument_tap_a",
    17: "instrument_tap_b",
    18: "instrument_tap_c",
    19: "reducer",
    20: "flange_connection",
    21: "strainer",
    22: "insulated_pipe_section",
    23: "check_valve_alt",
    24: "motor_operated_valve",
    25: "instrument_bubble_type_a",
    26: "instrument_bubble_type_b",
    27: "instrument_bubble_type_c",
    28: "instrument_bubble_type_d",
    29: "local_panel_station",
    30: "special_instrument_diamond",
    31: "equipment_tag_box",
}

# Faster R-CNN uses Symbol_N naming with 1-based indexing (0 = background).
# The class ordering is identical to YOLO (Symbol_1 = gate_valve, etc.)
FASTERRCNN_CLASS_NAMES: dict[int, str] = {0: "background"}
for _yolo_idx, _name in YOLO_CLASS_NAMES.items():
    FASTERRCNN_CLASS_NAMES[_yolo_idx + 1] = _name

# Reverse: Symbol_N → descriptive
SYMBOL_TO_DESCRIPTIVE: dict[str, str] = {
    f"Symbol_{i}": YOLO_CLASS_NAMES[i - 1]
    for i in range(1, 33)
}

NUM_FASTERRCNN_CLASSES = 33  # 32 foreground + 1 background


# ── 16-class merged taxonomy ────────────────────────────────────
# Maps raw descriptive class names → merged class name.

MERGED_TAXONOMY: dict[str, str] = {
    # Isolation valves → generic_isolation_valve
    "gate_valve": "generic_isolation_valve",
    "plug_valve": "generic_isolation_valve",
    "ball_valve": "generic_isolation_valve",
    "ball_valve_alt": "generic_isolation_valve",
    "butterfly_valve": "generic_isolation_valve",
    "gate_valve_alt": "generic_isolation_valve",
    "globe_valve": "generic_isolation_valve",
    "relief_valve": "generic_isolation_valve",
    "gate_valve_shaded": "generic_isolation_valve",
    "ball_valve_small": "generic_isolation_valve",
    "generic_isolation_valve": "generic_isolation_valve",
    # Needle valves
    "needle_valve_alt_a": "needle_valve_alt_a",
    "needle_valve_alt_b": "needle_valve_alt_b",
    "needle_valve": "needle_valve_alt_a",
    # Control + orifice
    "control_valve": "control_valve",
    "orifice_plate": "orifice_plate",
    # Instrument taps → instrument_tap
    "instrument_tap_a": "instrument_tap",
    "instrument_tap_b": "instrument_tap",
    "instrument_tap_c": "instrument_tap",
    "instrument_tap": "instrument_tap",
    # Pipe fittings
    "reducer": "reducer",
    "flange_connection": "flange_connection",
    "strainer": "strainer",
    "insulated_pipe_section": "insulated_pipe_section",
    # Check valves
    "check_valve": "check_valve_alt",
    "check_valve_alt": "check_valve_alt",
    # Motor operated
    "motor_operated_valve": "motor_operated_valve",
    # Instrument bubbles → field_instrument_bubble
    "instrument_bubble_type_a": "field_instrument_bubble",
    "instrument_bubble_type_b": "field_instrument_bubble",
    "instrument_bubble_type_c": "field_instrument_bubble",
    "instrument_bubble_type_d": "field_instrument_bubble",
    "field_instrument_bubble": "field_instrument_bubble",
    # Stations / special
    "local_panel_station": "local_panel_station",
    "special_instrument_diamond": "special_instrument_diamond",
    "equipment_tag_box": "equipment_tag_box",
}


def merge_class(raw_class: str) -> str:
    """Map a raw class name to its merged taxonomy label."""
    return MERGED_TAXONOMY.get(raw_class, raw_class)
