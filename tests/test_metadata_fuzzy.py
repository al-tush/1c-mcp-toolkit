"""
Unit tests for metadata_fuzzy.find_similar_metadata_names.

Candidate list is a fixture (mock of what a real get_metadata(meta_type=...)
call without name_mask would return) — no live 1C connection.
"""

from onec_mcp_toolkit_proxy.metadata_fuzzy import find_similar_metadata_names

REPORT_CANDIDATES = [
    {"ПолноеИмя": "Отчет.ИсполнениеПланаЗакупок", "Синоним": "Исполнение плана закупок"},
    {"ПолноеИмя": "Отчет.ОтклоненияОтУсловийЗакупок", "Синоним": "Отклонения от условий закупок"},
    {"ПолноеИмя": "Отчет.ПланЗакупок", "Синоним": "План закупок"},
    {"ПолноеИмя": "Отчет.УсловияЗакупок", "Синоним": "Условия закупок"},
    {"ПолноеИмя": "Отчет.АнализПричинОтменыЗаказовКлиентов", "Синоним": "Причины отмены заказов клиентов"},
    {"ПолноеИмя": "Отчет.ТоварыКПоступлению", "Синоним": "Товары к поступлению"},
]


def test_typo_finds_close_matches_ranked_first():
    # "закупак" is a one-letter typo of "закупок".
    suggestions = find_similar_metadata_names("закупак", REPORT_CANDIDATES)

    names = [s["ПолноеИмя"] for s in suggestions]
    assert names[0] == "Отчет.ПланЗакупок"
    assert "Отчет.УсловияЗакупок" in names
    assert "Отчет.АнализПричинОтменыЗаказовКлиентов" not in names


def test_limit_is_respected():
    suggestions = find_similar_metadata_names("закуп", REPORT_CANDIDATES, limit=1)
    assert len(suggestions) == 1


def test_no_close_match_returns_empty_list():
    suggestions = find_similar_metadata_names("совершеннонепохожаямаска", REPORT_CANDIDATES)
    assert suggestions == []


def test_empty_mask_or_candidates_returns_empty_list():
    assert find_similar_metadata_names("", REPORT_CANDIDATES) == []
    assert find_similar_metadata_names("закуп", []) == []


def test_semantic_synonym_is_a_known_limitation_not_found():
    # Documents case #1 from session 683f3041: "приемк" and "Товары к
    # поступлению" are business synonyms, not similar strings — character
    # fuzzy matching cannot and is not expected to bridge that gap.
    suggestions = find_similar_metadata_names("приемк", REPORT_CANDIDATES)
    names = [s["ПолноеИмя"] for s in suggestions]
    assert "Отчет.ТоварыКПоступлению" not in names
