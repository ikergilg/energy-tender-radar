"""
Tests de la regla de duplicados entre PLACSP y TED. Es una funcion pura:
recibe filas y devuelve los ids de PLACSP que sobran. Sin red ni base de datos.
"""
from radar.processing.dedupe import superseded_notices, ted_duplicates, ted_twins

UUID = "3087d549-becd-4d8d-8282-ab0c6b2e8a0a"
LONG_TITLE = "Servicio de mantenimiento integral del alumbrado público y de las instalaciones eléctricas"


def placsp(id="PLACSP-1", title=LONG_TITLE, deadline="2026-12-21", procedure_id=""):
    return {"id": id, "title": title, "deadline": deadline, "procedure_id": procedure_id,
            "country": "Spain", "source": "PLACSP"}


def ted(id="806741-2026", title="Spain – Electricity – " + LONG_TITLE, deadline="2026-12-21",
        procedure_id="", country="Spain"):
    return {"id": id, "title": title, "deadline": deadline, "procedure_id": procedure_id,
            "country": country, "source": "TED-Europa"}


def test_same_ted_procedure_is_a_duplicate_whatever_the_title_says():
    rows = [placsp(title="Suministro de Biometano", procedure_id=UUID)]
    assert ted_duplicates(rows, [ted(title="Spain – Natural gas – Otro texto", deadline="2027-01-01",
                                     procedure_id=UUID)]) == ["PLACSP-1"]


def test_a_tender_sent_to_ted_that_we_do_not_have_from_ted_is_kept():
    """Visto en datos reales: TED la tiene, pero nuestra consulta de TED no la trae."""
    rows = [placsp(title="Electrificación del servicio de transporte del aeropuerto", procedure_id=UUID)]
    assert ted_duplicates(rows, [ted(procedure_id="otro-procedimiento", title="Spain – x – Otra obra")]) == []
    assert ted_duplicates(rows, []) == []


def test_same_title_and_deadline_is_a_duplicate_when_there_is_no_procedure_id():
    """Las plataformas autonomicas no envian el identificador de TED."""
    assert ted_duplicates([placsp()], [ted()]) == ["PLACSP-1"]


def test_title_match_ignores_case_accents_spaces_and_punctuation():
    row = placsp(title="  SERVICIO DE MANTENIMIENTO INTEGRAL DEL ALUMBRADO PUBLICO, y de las instalaciones electricas. ")
    assert ted_duplicates([row], [ted()]) == ["PLACSP-1"]


def test_a_title_cut_short_in_one_source_still_matches():
    assert ted_duplicates([placsp(title=LONG_TITLE + " de las dependencias municipales")], [ted()]) == ["PLACSP-1"]
    assert ted_duplicates([placsp()], [ted(title="Spain – Electricity – " + LONG_TITLE + " de Sant Joan")]) == ["PLACSP-1"]


def test_same_title_with_another_deadline_is_not_a_duplicate():
    assert ted_duplicates([placsp(deadline="2026-12-22")], [ted()]) == []
    assert ted_duplicates([placsp(deadline="")], [ted(deadline="")]) == []


def test_a_short_title_is_never_matched_by_title():
    """'Suministro de gasoleo' lo publican muchos organismos: en la duda, la fila se ensena."""
    rows = [placsp(title="Suministro de gasóleo")]
    assert ted_duplicates(rows, [ted(title="Spain – Gas oils – Suministro de gasóleo")]) == []


def test_title_match_only_looks_at_spanish_ted_rows():
    assert ted_duplicates([placsp()], [ted(country="Portugal")]) == []


def test_ted_title_without_the_three_parts_is_compared_whole():
    assert ted_duplicates([placsp()], [ted(title=LONG_TITLE)]) == ["PLACSP-1"]


def test_each_duplicate_is_reported_once_and_in_order():
    rows = [placsp("PLACSP-2", procedure_id=UUID), placsp("PLACSP-1"), placsp("PLACSP-3", title="Otra obra distinta de todo lo demas, bien larga")]
    assert ted_duplicates(rows, [ted(procedure_id=UUID)]) == ["PLACSP-1", "PLACSP-2"]


def test_each_duplicate_comes_with_the_id_of_its_ted_row():
    # La fila de TED recibe el pliego de su gemela de PLACSP: hace falta saber cual es
    rows = [placsp("PLACSP-1", procedure_id=UUID), placsp("PLACSP-2", title=LONG_TITLE + " de Sant Joan"),
            placsp("PLACSP-3", title="Otra licitacion distinta de todas las de TED")]
    teds = [ted("111-2026", procedure_id=UUID, title="Spain – Gas – Otra cosa"), ted("222-2026")]
    assert ted_twins(rows, teds) == {"PLACSP-1": "111-2026", "PLACSP-2": "222-2026"}
    assert ted_duplicates(rows, teds) == ["PLACSP-1", "PLACSP-2"]


def test_the_twin_is_the_newest_ted_notice_of_the_procedure():
    # 99999 es menor que 100001 como numero, aunque no como texto
    teds = [ted("100001-2026", procedure_id=UUID), ted("99999-2026", procedure_id=UUID)]
    assert ted_twins([placsp(procedure_id=UUID)], teds) == {"PLACSP-1": "100001-2026"}
    assert ted_twins([placsp()], [ted("100001-2026"), ted("99999-2026")]) == {"PLACSP-1": "100001-2026"}


def notice(id, corrects="", title="Spain – Electricity – Suministro", procedure_id=UUID):
    return {"id": id, "title": title, "procedure_id": procedure_id, "corrects": corrects}


def test_a_corrected_notice_replaces_the_older_ones_of_its_procedure():
    rows = [notice("99999-2026"), notice("100500-2026", corrects="99999-2026"),
            notice("10-2027", corrects="100500-2026")]
    # La mas nueva manda, tambien sobre la correccion anterior y al cambiar de ano
    assert superseded_notices(rows) == {"99999-2026": "10-2027", "100500-2026": "10-2027"}


def test_two_notices_without_the_correction_mark_are_both_shown():
    # Moron de la Frontera, 27/11/2026: dos anuncios, dos plazos y ninguna marca. En la duda, los dos
    assert superseded_notices([notice("824847-2026"), notice("826861-2026")]) == {}


def test_another_title_or_another_procedure_is_not_a_correction_of_the_same_notice():
    assert superseded_notices([notice("1-2026"), notice("2-2026", "1-2026", title="Otro lote")]) == {}
    assert superseded_notices([notice("1-2026"), notice("2-2026", "1-2026", procedure_id="otro")]) == {}
    assert superseded_notices([notice("1-2026", procedure_id=""), notice("2-2026", "1-2026", procedure_id="")]) == {}


def test_between_two_ted_notices_the_twin_is_the_one_with_the_same_deadline():
    # Moron de la Frontera: TED tiene dos anuncios sin marca y PLACSP da el plazo del primero
    teds = [ted("824847-2026", procedure_id=UUID, deadline="2027-01-04"),
            ted("826861-2026", procedure_id=UUID, deadline="2026-12-29")]
    assert ted_twins([placsp(procedure_id=UUID, deadline="2027-01-04")], teds) == {"PLACSP-1": "824847-2026"}
    assert ted_twins([placsp(procedure_id=UUID, deadline="2027-02-01")], teds) == {"PLACSP-1": "826861-2026"}
