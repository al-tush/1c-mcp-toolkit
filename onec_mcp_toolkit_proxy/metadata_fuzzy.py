"""
Fallback fuzzy search for get_metadata(name_mask=...).

An exact name_mask search is a case-insensitive substring match against
ПолноеИмя/Синоним. When it finds nothing, this module ranks the full
candidate list for the same meta_type by character-level similarity to the
mask, so typos and minor spelling/declension differences still surface a
suggestion.

This is NOT semantic search: a mask that differs from the real name in
wording rather than spelling (e.g. a business synonym) will not be found —
see "Задача 3" in docs/1c-mcp-toolkit-fork-tz.md for a worked example of
that limitation.
"""

import difflib
from typing import Any, Dict, List, Sequence

_FUZZY_CUTOFF = 0.45
_DEFAULT_LIMIT = 5


def _name_without_type_prefix(full_name: str) -> str:
    """"Отчет.ТоварыКПоступлению" -> "ТоварыКПоступлению"."""
    return full_name.split(".", 1)[1] if "." in full_name else full_name


def _candidate_score(mask_lower: str, candidate: Dict[str, Any]) -> float:
    full_name = str(candidate.get("ПолноеИмя") or "")
    synonym = str(candidate.get("Синоним") or "")
    name_part = _name_without_type_prefix(full_name)

    best = difflib.SequenceMatcher(None, mask_lower, name_part.lower()).ratio()
    if synonym:
        best = max(best, difflib.SequenceMatcher(None, mask_lower, synonym.lower()).ratio())
    return best


def find_similar_metadata_names(
    mask: str,
    candidates: Sequence[Dict[str, Any]],
    limit: int = _DEFAULT_LIMIT,
) -> List[Dict[str, Any]]:
    """
    Rank `candidates` (each at least {"ПолноеИмя": ...}, optionally "Синоним")
    by character-level similarity to `mask`.

    Returns the top `limit` candidates whose similarity is at or above the
    fuzzy cutoff, most similar first — the original candidate dicts,
    unmodified. Empty list if `mask`/`candidates` is empty or nothing
    qualifies.
    """
    if not mask or not candidates:
        return []

    mask_lower = mask.lower()
    scored = [(_candidate_score(mask_lower, c), c) for c in candidates]
    scored = [(score, c) for score, c in scored if score >= _FUZZY_CUTOFF]
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [c for _, c in scored[:limit]]
