"""
Unit tests for error_enrichment.enrich_platform_error.

Cases #7, #9, #10 reproduce the exact platform error strings observed in
session 683f3041 (see docs/1c-mcp-toolkit-fork-tz.md in the 1c-ai project).
No live 1C connection is used: the metadata slice a real get_metadata call
would return is supplied as a mock via the `metadata_lookup` callable.
"""

from onec_mcp_toolkit_proxy.error_enrichment import (
    MetadataSlice,
    enrich_platform_error,
    resolve_field_lookup_target,
)


def test_case_7_unknown_virtual_table_lists_real_ones():
    error_text = (
        '{ВнешняяОбработка.MCPToolkit.Форма.Форма.Форма(2930)}: '
        'Ошибка при вызове метода контекста (Выполнить): {(11, 2)}: '
        'Таблица не найдена "РегистрНакопления.ТоварыКПоступлению.Движения"\n'
        '<<?>>РегистрНакопления.ТоварыКПоступлению.Движения КАК ТКП'
    )

    enriched = enrich_platform_error(error_text)

    assert enriched.startswith(error_text)
    assert "Остатки" in enriched
    assert "Обороты" in enriched
    assert "ОстаткиИОбороты" in enriched
    assert "Движения" not in enriched.split("\n")[-1]


def test_case_9_unknown_resource_suggests_real_name():
    error_text = (
        '{ВнешняяОбработка.MCPToolkit.Форма.Форма.Форма(2930)}: '
        'Ошибка при вызове метода контекста (Выполнить): {(17, 7)}: '
        'Поле не найдено "Об.КОформлениюОрдеровРасходОборот"\n'
        'И Об.<<?>>КОформлениюОрдеровРасходОборот > 0'
    )
    source_text = (
        'ВЫБРАТЬ\n'
        '\tОб.Номенклатура,\n'
        '\tСУММА(Об.КОформлениюОрдеровРасходОборот)\n'
        'ИЗ\n'
        '\tРегистрНакопления.ТоварыКПоступлению.Обороты(,,,) КАК Об'
    )

    def metadata_lookup(full_name):
        assert full_name == "РегистрНакопления.ТоварыКПоступлению"
        return MetadataSlice(
            resources=["КОформлениюОрдеровРасход", "КОформлениюПоступленийПоРаспоряжению"],
            dimensions=["Номенклатура", "ДокументПоступления"],
        )

    enriched = enrich_platform_error(error_text, source_text, metadata_lookup)

    assert enriched.startswith(error_text)
    assert "КОформлениюОрдеровРасход" in enriched.split("\n")[-1]


def test_case_10_system_enum_used_as_metadata_object():
    error_text = (
        '{ВнешняяОбработка.MCPToolkit.Форма.Форма.Форма(2930)}: '
        'Ошибка при вызове метода контекста (Выполнить): {(2, 47)}: '
        'Неверные параметры "Перечисление.ВидыДвиженийНакопления.Приход"\n'
        'СУММА(ВЫБОР КОГДА ТКП.ВидДвижения = ЗНАЧЕНИЕ(<<?>>Перечисление.ВидыДвиженийНакопления.Приход) '
        'ТОГДА ТКП.КОформлениюПоступленийПоРаспоряжению ИНАЧЕ '
        '-ТКП.КОформлениюПоступленийПоРаспоряжению КОНЕЦ) КАК ОстатокПоРаспоряжению'
    )

    enriched = enrich_platform_error(error_text)

    assert enriched.startswith(error_text)
    hint = enriched.split("\n")[-1]
    assert "ВидДвиженияНакопления.Приход" in hint
    assert "без префикса" in hint


def test_no_fuzzy_match_does_not_degrade_error_text():
    error_text = 'Поле не найдено "Х.СовершенноНеизвестноеПоле"'

    def metadata_lookup(full_name):
        return MetadataSlice(resources=["Количество"], dimensions=["Номенклатура"])

    # No FROM/КАК clause in source_text to resolve alias "Х" -> no hint possible.
    enriched = enrich_platform_error(error_text, "", metadata_lookup)

    assert enriched == error_text


def test_unrecognized_error_pattern_passes_through_unchanged():
    error_text = "Недостаточно прав на выполнение операции"

    enriched = enrich_platform_error(error_text, "some query", lambda name: None)

    assert enriched == error_text


def test_empty_error_text_returned_as_is():
    assert enrich_platform_error("") == ""


def test_resolve_field_lookup_target_strips_virtual_table():
    error_text = 'Поле не найдено "Об.КОформлениюОрдеровРасходОборот"'
    source_text = (
        'ВЫБРАТЬ Об.Номенклатура ИЗ '
        'РегистрНакопления.ТоварыКПоступлению.Обороты(,,,) КАК Об'
    )

    target = resolve_field_lookup_target(error_text, source_text)

    assert target == "РегистрНакопления.ТоварыКПоступлению"


def test_resolve_field_lookup_target_none_when_alias_unresolvable():
    error_text = 'Поле не найдено "Об.НекотороеПоле"'
    assert resolve_field_lookup_target(error_text, "") is None


def test_resolve_field_lookup_target_none_for_other_error_kinds():
    error_text = 'Таблица не найдена "РегистрНакопления.X.Движения"'
    assert resolve_field_lookup_target(error_text, "any query КАК X") is None
