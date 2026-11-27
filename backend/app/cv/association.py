"""
Spatial symbol-to-tag association module.

Links detected P&ID symbols (from Faster R-CNN or YOLO) with recognized
text regions (detected by EasyOCR, recognized by PaddleOCR) using
geometric proximity, containment/overlap, and one-to-one candidate ranking.

Design rules:
  - Candidate ranking only: never fabricates UNKNOWN-* identifiers.
  - Only valid tag-pattern text regions are eligible for asset matching.
  - Marks each symbol as "matched", "ambiguous", or "unmatched".
  - Ambiguous pairs (competing tags for one symbol or competing symbols
    for one tag within the ambiguity margin) are flagged rather than
    silently guessing.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field

from app.models import DetectedSymbol, TextRegion

logger = logging.getLogger(__name__)


@dataclass
class AssociationCandidate:
    """Candidate pairing between a symbol and a text region."""
    symbol_index: int
    text_index: int
    score: float
    normalized_distance: float
    overlap_ratio: float


@dataclass
class AssociationSummary:
    """Full association output including matched, ambiguous, and unmatched."""
    detections: list[DetectedSymbol]
    matched_indices: list[int] = field(default_factory=list)
    ambiguous_indices: list[int] = field(default_factory=list)
    unmatched_indices: list[int] = field(default_factory=list)
    candidates: list[AssociationCandidate] = field(default_factory=list)


def _box_edges(x: float, y: float, w: float, h: float) -> tuple[float, float, float, float]:
    """Return (x1, y1, x2, y2) for a normalized bbox."""
    return x, y, x + max(w, 0.0), y + max(h, 0.0)


def _edge_distance(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> float:
    """Euclidean distance between two axis-aligned boxes (0.0 if overlapping)."""
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    dx = max(0.0, max(bx1 - ax2, ax1 - bx2))
    dy = max(0.0, max(by1 - ay2, ay1 - by2))
    return math.hypot(dx, dy)


def _center_distance(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> float:
    """Euclidean distance between box centers."""
    acx, acy = (a[0] + a[2]) * 0.5, (a[1] + a[3]) * 0.5
    bcx, bcy = (b[0] + b[2]) * 0.5, (b[1] + b[3]) * 0.5
    return math.hypot(acx - bcx, acy - bcy)


def _text_containment_ratio(
    sym_box: tuple[float, float, float, float],
    txt_box: tuple[float, float, float, float],
) -> float:
    """Fraction of the text region area lying inside the symbol bbox."""
    ix1 = max(sym_box[0], txt_box[0])
    iy1 = max(sym_box[1], txt_box[1])
    ix2 = min(sym_box[2], txt_box[2])
    iy2 = min(sym_box[3], txt_box[3])
    if ix2 <= ix1 or iy2 <= iy1:
        return 0.0
    inter_area = (ix2 - ix1) * (iy2 - iy1)
    txt_area = max((txt_box[2] - txt_box[0]) * (txt_box[3] - txt_box[1]), 1e-9)
    return min(1.0, inter_area / txt_area)


def _axis_alignment_bonus(
    sym_box: tuple[float, float, float, float],
    txt_box: tuple[float, float, float, float],
) -> float:
    """
    Small bonus when text is horizontally or vertically aligned with the symbol
    (typical for callout labels above/below/beside valves and instruments).
    """
    x_overlap = max(0.0, min(sym_box[2], txt_box[2]) - max(sym_box[0], txt_box[0]))
    y_overlap = max(0.0, min(sym_box[3], txt_box[3]) - max(sym_box[1], txt_box[1]))
    txt_w = max(txt_box[2] - txt_box[0], 1e-6)
    txt_h = max(txt_box[3] - txt_box[1], 1e-6)
    horiz_align = min(1.0, x_overlap / txt_w)
    vert_align = min(1.0, y_overlap / txt_h)
    return 0.08 * max(horiz_align, vert_align)


def score_symbol_text_pair(
    symbol: DetectedSymbol,
    text_region: TextRegion,
    *,
    max_distance: float = 3.0,
) -> AssociationCandidate | None:
    """
    Score a candidate (symbol, text_region) pairing in [0.0, 1.0].

    Returns None if the text region is beyond `max_distance` symbol-diagonals
    away from the symbol.
    """
    sym_box = _box_edges(symbol.bbox_x, symbol.bbox_y, symbol.bbox_width, symbol.bbox_height)
    txt_box = _box_edges(
        text_region.bbox_x,
        text_region.bbox_y,
        text_region.bbox_width,
        text_region.bbox_height,
    )

    sym_diag = math.hypot(symbol.bbox_width, symbol.bbox_height)
    scale = max(sym_diag, 0.02)

    edge_dist = _edge_distance(sym_box, txt_box)
    norm_edge_dist = edge_dist / scale
    if norm_edge_dist > max_distance:
        return None

    center_dist = _center_distance(sym_box, txt_box)
    norm_center_dist = center_dist / scale

    containment = _text_containment_ratio(sym_box, txt_box)
    align_bonus = _axis_alignment_bonus(sym_box, txt_box)

    # Spatial proximity score: close edge distance and close center distance
    spatial_score = (
        0.65 * math.exp(-0.75 * norm_edge_dist)
        + 0.35 * math.exp(-0.40 * norm_center_dist)
    )
    spatial_score = min(1.0, spatial_score + 0.25 * containment + align_bonus)

    # Blend with OCR confidence while keeping spatial distance dominant
    ocr_conf = max(0.0, min(1.0, float(text_region.ocr_confidence or 0.0)))
    combined_score = min(1.0, 0.85 * spatial_score + 0.15 * ocr_conf)

    return AssociationCandidate(
        symbol_index=-1,
        text_index=-1,
        score=round(combined_score, 4),
        normalized_distance=round(norm_edge_dist, 4),
        overlap_ratio=round(containment, 4),
    )


def _solve_assignment(
    num_symbols: int,
    num_texts: int,
    score_matrix: dict[tuple[int, int], AssociationCandidate],
) -> list[tuple[int, int]]:
    """
    Solve one-to-one symbol-to-tag assignment maximizing total score.
    Uses scipy.optimize.linear_sum_assignment when available, with greedy fallback.
    """
    if num_symbols == 0 or num_texts == 0 or not score_matrix:
        return []

    try:
        import numpy as np
        from scipy.optimize import linear_sum_assignment

        # Pad/assign with a large penalty for disallowed pairs so valid edges
        # can still be left unmatched rather than forced into bad pairings.
        disallow = 1e6
        cost = np.full((num_symbols, num_texts), disallow, dtype=np.float64)
        for (si, ti), cand in score_matrix.items():
            cost[si, ti] = -cand.score

        row_ind, col_ind = linear_sum_assignment(cost)
        pairs: list[tuple[int, int]] = []
        for r, c in zip(row_ind.tolist(), col_ind.tolist()):
            if (r, c) in score_matrix:
                pairs.append((r, c))
        return pairs
    except Exception:
        # Deterministic greedy one-to-one fallback
        sorted_cands = sorted(
            score_matrix.items(),
            key=lambda kv: (-kv[1].score, kv[1].normalized_distance),
        )
        used_s: set[int] = set()
        used_t: set[int] = set()
        pairs = []
        for (si, ti), _ in sorted_cands:
            if si not in used_s and ti not in used_t:
                used_s.add(si)
                used_t.add(ti)
                pairs.append((si, ti))
        return pairs


def associate_symbols_and_tags(
    detections: list[DetectedSymbol],
    text_regions: list[TextRegion],
    *,
    max_distance: float = 3.0,
    min_score: float = 0.35,
    ambiguity_margin: float = 0.12,
) -> AssociationSummary:
    """
    Associate detected symbols with recognized P&ID tag text regions.

    Updates each `DetectedSymbol` in-place with:
      - `association_status`: "matched" | "ambiguous" | "unmatched"
      - `association_score`: float in [0, 1]
      - `ocr_text`: best candidate text if any
      - `ocr_confidence`: recognition confidence of best candidate
      - `asset_tag`: populated ONLY when `association_status == "matched"`
                     (cleared to "" for ambiguous/unmatched symbols)

    Args:
        detections: List of DetectedSymbol from YOLO or Faster R-CNN.
        text_regions: List of TextRegion from EasyOCR detection + PaddleOCR rec.
        max_distance: Maximum edge distance in symbol-diagonal units.
        min_score: Minimum candidate score required to consider a match.
        ambiguity_margin: If a competing valid candidate is within this score
                          gap, mark as "ambiguous" instead of "matched".

    Returns:
        AssociationSummary with updated detections and status index lists.
    """
    if not detections:
        return AssociationSummary(detections=detections)

    # Reset association fields deterministically
    for det in detections:
        det.asset_tag = ""
        det.ocr_text = ""
        det.ocr_confidence = 0.0
        det.association_score = 0.0
        det.association_status = "unmatched"

    # Only valid tag patterns are eligible for asset matching
    eligible_texts = [
        (idx, tr) for idx, tr in enumerate(text_regions)
        if tr.is_tag_pattern and tr.normalized_tag
    ]

    if not eligible_texts:
        logger.info("Association: 0 valid tag regions for %d symbols", len(detections))
        return AssociationSummary(
            detections=detections,
            unmatched_indices=list(range(len(detections))),
        )

    # Build sparse candidate matrix over eligible text indices (0..M-1)
    score_matrix: dict[tuple[int, int], AssociationCandidate] = {}
    symbol_cands: dict[int, list[AssociationCandidate]] = {i: [] for i in range(len(detections))}
    text_cands: dict[int, list[AssociationCandidate]] = {j: [] for j in range(len(eligible_texts))}

    for si, sym in enumerate(detections):
        for tj, (_, tr) in enumerate(eligible_texts):
            cand = score_symbol_text_pair(sym, tr, max_distance=max_distance)
            if cand is None or cand.score < min_score:
                continue
            cand.symbol_index = si
            cand.text_index = tj
            score_matrix[(si, tj)] = cand
            symbol_cands[si].append(cand)
            text_cands[tj].append(cand)

    for cands in symbol_cands.values():
        cands.sort(key=lambda c: (-c.score, c.normalized_distance))
    for cands in text_cands.values():
        cands.sort(key=lambda c: (-c.score, c.normalized_distance))

    assigned_pairs = _solve_assignment(len(detections), len(eligible_texts), score_matrix)

    matched_indices: list[int] = []
    ambiguous_indices: list[int] = []
    unmatched_indices: list[int] = []
    assigned_symbols: set[int] = set()

    for si, tj in assigned_pairs:
        assigned_symbols.add(si)
        det = detections[si]
        cand = score_matrix[(si, tj)]
        _, tr = eligible_texts[tj]

        det.association_score = cand.score
        det.ocr_confidence = round(float(tr.ocr_confidence or 0.0), 4)
        det.ocr_text = tr.normalized_tag

        # Check ambiguity:
        # 1) Symbol has another competing tag within ambiguity_margin
        s_list = symbol_cands[si]
        symbol_ambiguous = (
            len(s_list) > 1
            and (cand.score - s_list[1].score) < ambiguity_margin
            and cand.overlap_ratio < 0.8
        )

        # 2) Tag is nearly equally claimed by another competing symbol
        t_list = text_cands[tj]
        tag_ambiguous = (
            len(t_list) > 1
            and any(
                other.symbol_index != si
                and (cand.score - other.score) < ambiguity_margin
                and cand.overlap_ratio < 0.8
                for other in t_list
            )
        )

        if symbol_ambiguous or tag_ambiguous:
            det.association_status = "ambiguous"
            det.asset_tag = ""  # Do NOT assign unverified tag to assets_registry
            ambiguous_indices.append(si)
        else:
            det.association_status = "matched"
            det.asset_tag = tr.normalized_tag
            matched_indices.append(si)

    # Handle symbols not assigned a unique tag in the 1-to-1 pass
    for si in range(len(detections)):
        if si in assigned_symbols:
            continue
        det = detections[si]
        s_list = symbol_cands[si]
        if s_list:
            # Had valid tag candidate(s), but lost them to a closer/higher-scoring symbol
            best = s_list[0]
            _, tr = eligible_texts[best.text_index]
            det.association_status = "ambiguous"
            det.association_score = best.score
            det.ocr_confidence = round(float(tr.ocr_confidence or 0.0), 4)
            det.ocr_text = tr.normalized_tag
            det.asset_tag = ""
            ambiguous_indices.append(si)
        else:
            det.association_status = "unmatched"
            unmatched_indices.append(si)

    logger.info(
        "Association complete: %d matched, %d ambiguous, %d unmatched (from %d tag regions)",
        len(matched_indices),
        len(ambiguous_indices),
        len(unmatched_indices),
        len(eligible_texts),
    )

    return AssociationSummary(
        detections=detections,
        matched_indices=sorted(matched_indices),
        ambiguous_indices=sorted(ambiguous_indices),
        unmatched_indices=sorted(unmatched_indices),
        candidates=list(score_matrix.values()),
    )
