"""
Context builder — merges graph facts and vector chunks into
a single structured context block for the LLM prompt.

This is Step 7 of the query orchestration flow (PROJECT.md §7).
"""

from __future__ import annotations

from app.models import GraphContext, VectorChunk


def build_context(
    graph_context: GraphContext,
    vector_chunks: list[VectorChunk],
    graph_pointed_chunks: list[VectorChunk],
) -> str:
    """
    Build a structured context string from graph facts + retrieved chunks.

    Sections:
      1. Fault History — from graph FaultEvent nodes
      2. Maintenance Procedures — from graph Procedure summaries + pointed chunks
      3. Regulatory Requirements — from graph RegulatoryRule summaries + pointed chunks
      4. Additional Context — remaining vector chunks not already covered

    Deduplicates chunks that appear in both graph-pointed and vector results.
    """
    sections: list[str] = []

    # ── Section 1: Fault History (structured graph data) ──
    if graph_context.faults:
        lines = ["## Fault History"]
        for fault in graph_context.faults:
            date_str = f" ({fault.event_date})" if fault.event_date else ""
            desc = fault.description or "No description"
            resolution = f" → Resolution: {fault.resolution}" if fault.resolution else ""
            source = f" [Source: {fault.source_file}, Page 1]" if fault.source_file else ""
            lines.append(f"- {desc}{date_str}{resolution}{source}")
        sections.append("\n".join(lines))

    # ── Section 2: Maintenance Procedures ──
    procedure_chunk_ids: set[str] = set()
    if graph_context.procedures:
        lines = ["## Maintenance Procedures"]
        for proc in graph_context.procedures:
            if proc.source_file:
                page = proc.page_number if proc.page_number is not None else 1
                source = f" [Source: {proc.source_file}, Page {page}]"
            else:
                source = ""
            lines.append(f"- {proc.summary or 'Procedure reference'}{source}")
        # Add pointed chunk text
        for chunk in graph_pointed_chunks:
            if _is_procedure_chunk(chunk, graph_context):
                lines.append(f"\n{chunk.chunk_text}\n[Source: {chunk.source_file}, Page {chunk.page_number}]")
                procedure_chunk_ids.add(chunk.id)
        sections.append("\n".join(lines))

    # ── Section 3: Regulatory Requirements ──
    regulatory_chunk_ids: set[str] = set()
    if graph_context.rules:
        lines = ["## Regulatory Requirements"]
        for rule in graph_context.rules:
            clause = f" ({rule.clause_ref})" if rule.clause_ref else ""
            if rule.source_file:
                page = rule.page_number if rule.page_number is not None else 1
                source = f" [Source: {rule.source_file}, Page {page}]"
            else:
                source = ""
            lines.append(f"- {rule.summary or 'Regulatory requirement'}{clause}{source}")
        # Add pointed chunk text
        for chunk in graph_pointed_chunks:
            if chunk.id not in procedure_chunk_ids and _is_regulatory_chunk(chunk, graph_context):
                lines.append(f"\n{chunk.chunk_text}\n[Source: {chunk.source_file}, Page {chunk.page_number}]")
                regulatory_chunk_ids.add(chunk.id)
        sections.append("\n".join(lines))

    # ── Section 4: Additional Context (vector search results) ──
    covered_ids = procedure_chunk_ids | regulatory_chunk_ids
    remaining = [c for c in vector_chunks if c.id not in covered_ids]
    if remaining:
        lines = ["## Additional Context"]
        for chunk in remaining:
            doc_type_label = _doc_type_label(chunk.document_type)
            lines.append(
                f"\n[{doc_type_label} — {chunk.source_file}, Page {chunk.page_number}]\n"
                f"{chunk.chunk_text}"
            )
        sections.append("\n".join(lines))

    # ── Combine ──
    if not sections:
        return "No relevant context was found in the ingested documents."

    return "\n\n---\n\n".join(sections)


def _is_procedure_chunk(chunk: VectorChunk, ctx: GraphContext) -> bool:
    """Check if a chunk matches a graph-pointed procedure reference."""
    for ref in ctx.pointed_references:
        if ref["type"] == "procedure" and ref["document_id"] == chunk.document_id:
            if ref.get("page_number") is None or ref["page_number"] == chunk.page_number:
                return True
    return False


def _is_regulatory_chunk(chunk: VectorChunk, ctx: GraphContext) -> bool:
    """Check if a chunk matches a graph-pointed regulatory reference."""
    for ref in ctx.pointed_references:
        if ref["type"] == "regulatory_rule" and ref["document_id"] == chunk.document_id:
            if ref.get("page_number") is None or ref["page_number"] == chunk.page_number:
                return True
    return False


def _doc_type_label(doc_type: str | None) -> str:
    """Human-readable label for document types."""
    labels = {
        "OEM": "OEM Manual",
        "SOP": "Standard Operating Procedure",
        "FACTORIES_ACT": "Regulatory Document",
        "PID": "P&ID Drawing",
        "MAINTENANCE": "Maintenance Record",
    }
    return labels.get(doc_type or "", "Document")
