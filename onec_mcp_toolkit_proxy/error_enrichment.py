"""
Error enrichment for execute_code / execute_query platform errors.

The 1C platform raises bare errors ("Поле не найдено", "Таблица не найдена",
"Неверные параметры") without suggesting the correct name. This module adds a
fuzzy-matched hint to such errors, using real metadata already known to the
toolkit (register virtual tables, resources/dimensions, system enumerations).

Pure string/logic layer: no network, no 1C connection. The caller is
responsible for fetching any metadata slice needed (see `MetadataLookup`)
and for leaving the response envelope (`success`/`data`/`error`) untouched —
this module only returns an enriched `error` string.
"""

import difflib
import re
from typing import Dict, List, Optional, Sequence

# Fuzzy matching here is deliberately limited to typo-level similarity
# (transpositions, missing/extra suffixes, declension). It is NOT semantic
# search: a mask like "приемк" will not surface a differently-worded synonym
# such as "поступление" — no character-level distance metric bridges that.
_FUZZY_CUTOFF = 0.5
_MAX_SUGGESTIONS = 5

# Virtual tables available per register kind (static 1C platform knowledge,
# independent of any specific configuration's metadata).
REGISTER_KIND_VIRTUAL_TABLES: Dict[str, List[str]] = {
    "РегистрНакопления": ["Остатки", "Обороты", "ОстаткиИОбороты"],
    "РегистрБухгалтерии": [
        "Остатки", "Обороты", "ОстаткиИОбороты", "ДвиженияСРасшифровкой",
        "Субконто", "СубконтоДвижения", "Проводки", "РасширениеДанныхРасшифровки",
    ],
    "РегистрСведений": ["СрезПоследних", "СрезПервых"],
    "РегистрРасчета": [
        "Факт", "ФактическийПериодДействия", "БазовыйПериод",
        "ГрафикЗначенийПериода", "ПерерасчетЗапись", "Данные", "СрезПоследних",
    ],
}

# Known system enumerations accessible as global types without the
# "Перечисление." prefix (e.g. ВидДвиженияНакопления.Приход, not
# Перечисление.ВидДвиженияНакопления.Приход). Not exhaustive — extend as new
# confusions are observed.
SYSTEM_ENUMS: List[str] = [
    "ВидДвиженияНакопления",
    "ВидСчетаБухгалтерского",
    "ВидСравнения",
    "ДопустимаяДлина",
    "ДопустимыйЗнак",
    "ИспользованиеАтрибута",
    "ИспользованиеПериодаРасчета",
    "НаправлениеПорядка",
    "СпособЗаписиИменованныхТипов",
    "ХранениеПериодическихДанных",
]

_TABLE_NOT_FOUND_RE = re.compile(r'Таблица не найдена\s+"([^"]+)"')
_FIELD_NOT_FOUND_RE = re.compile(r'Поле не найдено\s+"([^"]+)"')
_BAD_PARAMS_ENUM_RE = re.compile(r'Неверные параметры\s+"Перечисление\.([^".]+)\.([^".]+)"')

# `ИЗ table КАК alias` / `... СОЕДИНЕНИЕ table КАК alias` — captures the table
# expression (virtual-table call args stripped separately) and its alias.
_FROM_ALIAS_RE = re.compile(
    r'(?:^|\s)(?:ИЗ|СОЕДИНЕНИЕ)\s+([A-ЯЁA-Z][\w.]*)\s*(?:\([^)]*\))?\s+КАК\s+(\w+)',
    re.IGNORECASE,
)


class MetadataSlice:
    """Real field names for one metadata object, used as fuzzy-match candidates."""

    def __init__(
        self,
        resources: Optional[Sequence[str]] = None,
        dimensions: Optional[Sequence[str]] = None,
        attributes: Optional[Sequence[str]] = None,
    ):
        self.resources = list(resources or [])
        self.dimensions = list(dimensions or [])
        self.attributes = list(attributes or [])

    def all_field_names(self) -> List[str]:
        return [*self.resources, *self.dimensions, *self.attributes]


def _fuzzy_top(mask: str, candidates: Sequence[str], limit: int = _MAX_SUGGESTIONS) -> List[str]:
    scored = [
        (difflib.SequenceMatcher(None, mask.lower(), c.lower()).ratio(), c)
        for c in candidates
    ]
    scored = [(score, c) for score, c in scored if score >= _FUZZY_CUTOFF]
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [c for _, c in scored[:limit]]


def _split_register_kind(full_name: str) -> Optional[tuple]:
    """"РегистрНакопления.ТоварыКПоступлению.Движения" -> ("РегистрНакопления", "ТоварыКПоступлению", "Движения")."""
    parts = full_name.split(".")
    if len(parts) < 3:
        return None
    return parts[0], parts[1], ".".join(parts[2:])


def _enrich_unknown_virtual_table(identifier: str) -> Optional[str]:
    split = _split_register_kind(identifier)
    if split is None:
        return None
    kind, register_name, _bad_table = split
    real_tables = REGISTER_KIND_VIRTUAL_TABLES.get(kind)
    if not real_tables:
        return None
    joined = ", ".join(real_tables)
    return (
        f'Подсказка: у "{kind}.{register_name}" нет виртуальной таблицы из запроса. '
        f"Доступные виртуальные таблицы для {kind}: {joined}."
    )


def _resolve_alias_table(source_text: str, alias: str) -> Optional[str]:
    for match in _FROM_ALIAS_RE.finditer(source_text or ""):
        table_expr, found_alias = match.groups()
        if found_alias.lower() == alias.lower():
            return table_expr
    return None


def _base_register_name(table_expr: str) -> str:
    """Strip a virtual-table suffix, e.g. "РегистрНакопления.X.Обороты" -> "РегистрНакопления.X"."""
    parts = table_expr.split(".")
    if len(parts) >= 3 and parts[0] in REGISTER_KIND_VIRTUAL_TABLES:
        return ".".join(parts[:2])
    return table_expr


def _enrich_unknown_field(
    identifier: str,
    source_text: str,
    metadata_lookup,
) -> Optional[str]:
    if "." not in identifier:
        return None
    alias, field_name = identifier.split(".", 1)
    table_expr = _resolve_alias_table(source_text, alias)
    if table_expr is None:
        return None

    base_name = _base_register_name(table_expr)
    metadata = metadata_lookup(base_name) if metadata_lookup else None
    if metadata is None:
        return None

    candidates = metadata.all_field_names()
    suggestions = _fuzzy_top(field_name, candidates)
    if not suggestions:
        return None

    joined = ", ".join(suggestions)
    return f'Подсказка: похожие поля "{base_name}": {joined}.'


def _enrich_enum_as_metadata_object(enum_name: str, value_name: str) -> Optional[str]:
    matches = _fuzzy_top(enum_name, SYSTEM_ENUMS, limit=1)
    if not matches:
        return None
    real_enum = matches[0]
    return (
        f'Подсказка: "{enum_name}" — не объект метаданных "Перечисление", а похожее '
        f'системное перечисление платформы. Используйте без префикса: '
        f"{real_enum}.{value_name}."
    )


def resolve_field_lookup_target(error_text: str, source_text: str) -> Optional[str]:
    """
    For a "Поле не найдено" error, resolve which metadata object's fields
    should be fetched to build a suggestion (e.g. "РегистрНакопления.X").

    Returns None when the error is not this pattern, or the alias could not
    be resolved from source_text (no metadata fetch needed/possible).
    """
    match = _FIELD_NOT_FOUND_RE.search(error_text or "")
    if not match:
        return None
    identifier = match.group(1)
    if "." not in identifier:
        return None
    alias, _field_name = identifier.split(".", 1)
    table_expr = _resolve_alias_table(source_text, alias)
    if table_expr is None:
        return None
    return _base_register_name(table_expr)


def enrich_platform_error(
    error_text: str,
    source_text: str = "",
    metadata_lookup=None,
) -> str:
    """
    Append a fuzzy-matched hint to a raw 1C platform error, if recognized.

    Args:
        error_text: raw `error` string returned by execute_code/execute_query.
        source_text: the query/code that produced the error (used to resolve
            table aliases for "Поле не найдено").
        metadata_lookup: optional callable `full_name -> Optional[MetadataSlice]`
            used to fetch real field names for the "unknown field" case.

    Returns:
        The original error_text, with a hint line appended when a known
        pattern is recognized and a suggestion could be produced. Never
        raises; degrades to returning error_text unchanged.
    """
    if not error_text:
        return error_text

    hint: Optional[str] = None
    try:
        match = _TABLE_NOT_FOUND_RE.search(error_text)
        if match:
            hint = _enrich_unknown_virtual_table(match.group(1))

        if hint is None:
            match = _FIELD_NOT_FOUND_RE.search(error_text)
            if match:
                hint = _enrich_unknown_field(match.group(1), source_text, metadata_lookup)

        if hint is None:
            match = _BAD_PARAMS_ENUM_RE.search(error_text)
            if match:
                hint = _enrich_enum_as_metadata_object(match.group(1), match.group(2))
    except Exception:
        # Enrichment must never break the original error response.
        return error_text

    if not hint:
        return error_text
    return f"{error_text}\n{hint}"
