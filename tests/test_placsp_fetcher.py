"""
Tests del conector de PLACSP (Plataforma de Contratacion del Sector Publico).

No llaman a la red. Los ficheros de tests/fixtures/placsp son entradas reales
del 2026-11-29 al 2026-12-01, recortadas: se han quitado los pliegos, los
criterios y los datos de contacto, que el conector no lee.
"""
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from radar.ingestion.placsp_fetcher import FEEDS, Feed, PlacspFetcher, next_in_head, parse_feed

FIXTURES = Path(__file__).parent / "fixtures" / "placsp"


def parsed(name: str, prefix: str = "PLACSP-"):
    return parse_feed((FIXTURES / name).read_bytes(), prefix)


def by_id(items: list[dict]) -> dict[str, dict]:
    return {item["id"]: item for item in items}


# --- Lectura de un fichero real ---

def test_open_tender_below_threshold_becomes_a_raw_row():
    item = by_id(parsed("perfiles_head.atom").items)["PLACSP-21017774"]
    assert item["state"] == "open"
    tender = item["tender"]
    assert tender["id"] == "PLACSP-21017774"
    assert tender["title"].startswith("Contrato de obras de sustitución de energía renovable")
    assert tender["source"] == "PLACSP"
    assert tender["country"] == "ESP"
    assert tender["form_type"] == "competition"
    assert tender["contract_nature"] == "works"
    assert tender["deadline"] == "2026-12-14"
    assert tender["publication_date"] == "2026-11-27"
    assert (tender["budget"], tender["currency"]) == (78512.39, "EUR")
    assert tender["authority"]
    assert tender["link"].startswith(
        "https://contrataciondelestado.es/wps/poc?uri=deeplink:detalle_licitacion")
    assert any(code.startswith(("09", "45315", "71314")) for code in tender["cpv_codes"])
    assert tender["fetched_at"]


def test_cpv_codes_of_the_lots_are_not_repeated():
    """PLACSP repite el CPV en cada lote, como TED."""
    codes = by_id(parsed("perfiles_head.atom").items)["PLACSP-21017774"]["tender"]["cpv_codes"]
    assert len(codes) == len(set(codes))


def test_only_energy_entries_are_kept_but_all_are_counted():
    feed = parsed("perfiles_head.atom")
    assert feed.total == 7
    # 6 entradas de energia y 1 entrada borrada; la que no es de energia no sale
    assert len(feed.items) == 7
    assert sum(1 for item in feed.items if item["state"] == "deleted") == 1


def test_tender_sent_to_ted_is_a_row_that_carries_the_ted_procedure_id():
    """
    La marca UUID schemeName="TED" es el identificador del procedimiento en TED
    (su campo procedure-identifier). El conector no decide si es un duplicado:
    eso depende de si TED nos ha dado esa licitacion (radar/processing/dedupe.py).
    """
    items = by_id(parsed("perfiles_head.atom").items)
    assert items["PLACSP-21025344"]["state"] == "open"
    assert items["PLACSP-21025344"]["tender"]["procedure_id"] == "7a15a5f0-defd-41bf-a8c9-17d252f75ab7"
    assert items["PLACSP-20863999"]["tender"]["procedure_id"] == "3087d549-becd-4d8d-8282-ab0c6b2e8a0a"
    older = by_id(parsed("perfiles_older.atom").items)
    assert older["PLACSP-21025341"]["tender"]["procedure_id"] == "65c431d2-9b56-4f3f-b204-3641b6f4984b"


def test_tender_never_sent_to_ted_has_an_empty_procedure_id():
    items = by_id(parsed("perfiles_head.atom").items)
    assert items["PLACSP-21017774"]["tender"]["procedure_id"] == ""
    # Sobre el umbral europeo, pero la plataforma autonomica no envia la marca de TED
    regional = by_id(parsed("agregadas_head.atom", "PLACSP-AG-").items)
    assert regional["PLACSP-AG-20963185"]["tender"]["procedure_id"] == ""


def test_contract_derived_from_a_framework_agreement_is_not_a_row():
    """Solo pueden presentarse las empresas que ya estan en el acuerdo marco."""
    assert by_id(parsed("perfiles_head.atom").items)["PLACSP-21026938"]["state"] == "restricted"


def test_tender_that_is_no_longer_open_is_closed():
    states = [item["state"] for item in parsed("perfiles_head.atom").items]
    assert states.count("closed") == 1
    assert [item["state"] for item in parsed("perfiles_older.atom").items].count("closed") == 1


def test_deleted_entry_keeps_its_id_and_date():
    item = next(i for i in parsed("perfiles_head.atom").items if i["state"] == "deleted")
    assert item["id"].startswith("PLACSP-") and item["id"][7:].isdigit()
    assert item["updated"].tzinfo is not None


def test_feed_dates_and_next_link():
    feed = parsed("perfiles_head.atom")
    assert feed.next_url.endswith("licitacionesPerfilesContratanteCompleto3_20261130_201526.atom")
    assert feed.oldest <= feed.newest
    assert feed.newest.isoformat() == "2026-11-30T20:01:22.984000+01:00"
    assert parsed("perfiles_older.atom").next_url is None


def test_aggregated_feed_uses_its_own_prefix_and_the_regional_link():
    tender = by_id(parsed("agregadas_head.atom", "PLACSP-AG-").items)["PLACSP-AG-21038393"]["tender"]
    assert tender["title"] == "Instal·lació solar fotovoltaica"
    assert tender["contract_nature"] == "supplies"
    assert tender["link"].startswith("https://contractaciopublica.cat/")
    assert tender["budget"] == 36831.68


def test_lot_names_go_to_the_description():
    """PLACSP no trae descripcion: los nombres de los lotes son el unico texto de mas."""
    xml = feed_xml([entry_xml(1, "2026-12-01T10:00:00+01:00",
                              lots=("Lote 1: gasóleo A", "Lote 2: gasolina 95"))])
    tender = parse_feed(xml, "PLACSP-").items[0]["tender"]
    assert tender["description"] == "Lotes: Lote 1: gasóleo A; Lote 2: gasolina 95"


def test_estimated_value_wins_over_base_budget():
    """TED da el valor estimado del procedimiento: se usa el mismo importe."""
    xml = feed_xml([entry_xml(1, "2026-12-01T10:00:00+01:00", estimated="150000", base="100000")])
    assert parse_feed(xml, "PLACSP-").items[0]["tender"]["budget"] == 150000.0
    xml = feed_xml([entry_xml(1, "2026-12-01T10:00:00+01:00", estimated=None, base="100000")])
    assert parse_feed(xml, "PLACSP-").items[0]["tender"]["budget"] == 100000.0


def test_entry_without_deadline_or_amount_does_not_break():
    xml = feed_xml([entry_xml(1, "2026-12-01T10:00:00+01:00", deadline=None, estimated=None, base=None)])
    tender = parse_feed(xml, "PLACSP-").items[0]["tender"]
    assert tender["deadline"] == "" and tender["budget"] is None
    # Sin anuncio con fecha, la fecha de publicacion es la de la entrada
    assert tender["publication_date"] == "2026-12-01"


def test_file_that_is_not_xml_raises():
    with pytest.raises(ValueError):
        parse_feed(b"<html>Mantenimiento</html", "PLACSP-")


# --- Ficheros sinteticos para probar el recorrido ---

ATOM_HEAD = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<feed xmlns="http://www.w3.org/2005/Atom" '
    'xmlns:cbc="urn:dgpe:names:draft:codice:schema:xsd:CommonBasicComponents-2" '
    'xmlns:cac="urn:dgpe:names:draft:codice:schema:xsd:CommonAggregateComponents-2" '
    'xmlns:cac-place-ext="urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonAggregateComponents-2" '
    'xmlns:cbc-place-ext="urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonBasicComponents-2" '
    'xmlns:at="http://purl.org/atompub/tombstones/1.0">'
)
BASE = "https://example.test/sindicacion/s1/"


def entry_xml(number, updated, status="PUB", cpv="09310000", deadline="2026-12-30",
              estimated="50000", base="40000", lots=(), ted=False):
    amounts = ""
    if estimated:
        amounts += f'<cbc:EstimatedOverallContractAmount currencyID="EUR">{estimated}</cbc:EstimatedOverallContractAmount>'
    if base:
        amounts += f'<cbc:TaxExclusiveAmount currencyID="EUR">{base}</cbc:TaxExclusiveAmount>'
    lot_xml = "".join(
        f'<cac:ProcurementProjectLot><cbc:ID>{i}</cbc:ID><cac:ProcurementProject><cbc:Name>{name}</cbc:Name>'
        f'<cac:RequiredCommodityClassification><cbc:ItemClassificationCode>{cpv}</cbc:ItemClassificationCode>'
        '</cac:RequiredCommodityClassification></cac:ProcurementProject></cac:ProcurementProjectLot>'
        for i, name in enumerate(lots, 1)
    )
    deadline_xml = (f'<cac:TenderSubmissionDeadlinePeriod><cbc:EndDate>{deadline}</cbc:EndDate>'
                    '</cac:TenderSubmissionDeadlinePeriod>') if deadline else ""
    ted_xml = '<cbc:UUID schemeName="TED">11111111-2222-3333-4444-555555555555</cbc:UUID>' if ted else ""
    return (
        f'<entry><id>https://example.test/sindicacion/licitacionesPerfilContratante/{number}</id>'
        f'<link href="https://example.test/detalle/{number}"/>'
        f'<title>Licitacion {number}</title><updated>{updated}</updated>'
        '<cac-place-ext:ContractFolderStatus>'
        f'<cbc:ContractFolderID>EXP-{number}</cbc:ContractFolderID>'
        f'<cbc-place-ext:ContractFolderStatusCode>{status}</cbc-place-ext:ContractFolderStatusCode>{ted_xml}'
        '<cac-place-ext:LocatedContractingParty><cac:Party><cac:PartyName><cbc:Name>Ayuntamiento de Prueba</cbc:Name>'
        '</cac:PartyName></cac:Party></cac-place-ext:LocatedContractingParty>'
        f'<cac:ProcurementProject><cbc:Name>Licitacion {number}</cbc:Name><cbc:TypeCode>3</cbc:TypeCode>'
        f'<cac:BudgetAmount>{amounts}</cac:BudgetAmount>'
        f'<cac:RequiredCommodityClassification><cbc:ItemClassificationCode>{cpv}</cbc:ItemClassificationCode>'
        '</cac:RequiredCommodityClassification></cac:ProcurementProject>'
        f'{lot_xml}'
        '<cac:TenderingProcess><cbc:ProcedureCode>1</cbc:ProcedureCode>'
        f'<cbc:OverThresholdIndicator>false</cbc:OverThresholdIndicator>{deadline_xml}</cac:TenderingProcess>'
        '</cac-place-ext:ContractFolderStatus></entry>'
    )


def deleted_xml(number, when):
    return (f'<at:deleted-entry ref="https://example.test/sindicacion/licitacionesPerfilContratante/{number}" '
            f'when="{when}"/>')


def feed_xml(entries, next_name=None, deleted=()):
    link = f'<link href="{BASE}{next_name}" rel="next"/>' if next_name else ""
    return (ATOM_HEAD + link + "".join(deleted) + "".join(entries) + "</feed>").encode("utf-8")


NOW = datetime(2026, 12, 2, 6, 0, tzinfo=timezone.utc)
FEED = Feed("prueba", BASE + "head.atom", "PLACSP-")


def fetcher_for(files: dict[str, bytes | None], peek: bool = False, **kwargs):
    """
    Conector que lee de un diccionario en vez de la red. Anota lo que pide.

    peek=False: el principio de un fichero no se puede leer, asi que el
    recorrido va fichero a fichero. peek=True: se puede, como en el servidor real.
    """
    fetcher = PlacspFetcher(feeds=(FEED,), now=lambda: NOW, **kwargs)
    fetcher.requested, fetcher.peeked = [], []

    def fake_get(url, max_bytes):
        fetcher.requested.append(url)
        return files.get(url.rsplit("/", 1)[-1])

    def fake_head(url, size):
        fetcher.peeked.append(url)
        data = files.get(url.rsplit("/", 1)[-1]) if peek else None
        return data[:size] if data is not None else None

    fetcher.get_bytes = fake_get
    fetcher.get_head = fake_head
    return fetcher


def names(urls: list[str]) -> list[str]:
    return [url.rsplit("/", 1)[-1] for url in urls]


def test_fetch_follows_next_links_until_it_reaches_the_window_start():
    files = {
        "head.atom": feed_xml([entry_xml(3, "2026-12-01T12:00:00+01:00")], "b.atom"),
        "b.atom": feed_xml([entry_xml(2, "2026-11-20T12:00:00+01:00")], "c.atom"),
        # Este fichero ya tiene una entrada anterior al inicio de la ventana: es el ultimo
        "c.atom": feed_xml([entry_xml(1, "2026-11-25T12:00:00+01:00"),
                            entry_xml(9, "2026-10-01T12:00:00+01:00")], "d.atom"),
        "d.atom": feed_xml([entry_xml(8, "2026-09-01T12:00:00+01:00")]),
    }
    fetcher = fetcher_for(files, window_days=30)
    rows = fetcher.fetch()
    assert [url.rsplit("/", 1)[-1] for url in fetcher.requested] == ["head.atom", "b.atom", "c.atom"]
    assert {row["id"] for row in rows} == {"PLACSP-3", "PLACSP-2", "PLACSP-1", "PLACSP-9"}
    assert fetcher.errors == []
    assert fetcher.watermarks == {"prueba": "2026-12-01T12:00:00+01:00"}


def test_fetch_starts_at_the_saved_watermark_when_it_is_inside_the_window():
    files = {
        "head.atom": feed_xml([entry_xml(3, "2026-12-01T12:00:00+01:00")], "b.atom"),
        "b.atom": feed_xml([entry_xml(2, "2026-11-30T12:00:00+01:00")], "c.atom"),
        "c.atom": feed_xml([entry_xml(1, "2026-11-25T12:00:00+01:00")]),
    }
    fetcher = fetcher_for(files, window_days=30)
    fetcher.fetch(since={"prueba": "2026-11-30T18:00:00+01:00"})
    assert [url.rsplit("/", 1)[-1] for url in fetcher.requested] == ["head.atom", "b.atom"]


def test_an_old_watermark_does_not_widen_the_window():
    """Con una marca de hace meses, el recorrido se queda en la ventana."""
    files = {
        "head.atom": feed_xml([entry_xml(3, "2026-12-01T12:00:00+01:00")], "b.atom"),
        "b.atom": feed_xml([entry_xml(2, "2026-10-15T12:00:00+01:00")], "c.atom"),
        "c.atom": feed_xml([entry_xml(1, "2026-09-25T12:00:00+01:00")]),
    }
    fetcher = fetcher_for(files, window_days=30)
    fetcher.fetch(since={"prueba": "2026-01-01T00:00:00+01:00"})
    assert [url.rsplit("/", 1)[-1] for url in fetcher.requested] == ["head.atom", "b.atom"]


def test_the_newest_version_of_a_tender_wins():
    files = {
        "head.atom": feed_xml([entry_xml(1, "2026-12-01T12:00:00+01:00", status="EV"),
                               entry_xml(2, "2026-12-01T11:00:00+01:00", deadline="2027-01-15")], "b.atom"),
        "b.atom": feed_xml([entry_xml(1, "2026-11-28T12:00:00+01:00"),
                            entry_xml(2, "2026-11-28T11:00:00+01:00", status="PRE", deadline="2026-12-20")]),
    }
    fetcher = fetcher_for(files)
    rows = fetcher.fetch()
    assert [(row["id"], row["deadline"]) for row in rows] == [("PLACSP-2", "2027-01-15")]
    assert fetcher.closed_ids == ["PLACSP-1"]


def test_a_deleted_entry_closes_the_tender():
    files = {
        "head.atom": feed_xml([], "b.atom", deleted=[deleted_xml(1, "2026-12-01T12:00:00+01:00")]),
        "b.atom": feed_xml([entry_xml(1, "2026-11-28T12:00:00+01:00")]),
    }
    fetcher = fetcher_for(files)
    assert fetcher.fetch() == []
    assert fetcher.closed_ids == ["PLACSP-1"]


def test_a_tender_that_gets_its_ted_mark_later_keeps_being_a_row():
    """Primero llega sin marca de TED; despues llega con ella. Sigue en plazo: es una fila."""
    files = {
        "head.atom": feed_xml([entry_xml(1, "2026-12-01T12:00:00+01:00", ted=True)], "b.atom"),
        "b.atom": feed_xml([entry_xml(1, "2026-11-28T12:00:00+01:00")]),
    }
    fetcher = fetcher_for(files)
    rows = fetcher.fetch()
    assert [(row["id"], row["procedure_id"]) for row in rows] == [
        ("PLACSP-1", "11111111-2222-3333-4444-555555555555")]
    assert fetcher.closed_ids == []


def test_a_failed_download_keeps_the_rows_and_does_not_move_the_watermark():
    files = {
        "head.atom": feed_xml([entry_xml(3, "2026-12-01T12:00:00+01:00")], "b.atom"),
        "b.atom": None,   # sin respuesta tras los reintentos
    }
    fetcher = fetcher_for(files)
    rows = fetcher.fetch()
    assert [row["id"] for row in rows] == ["PLACSP-3"]
    assert fetcher.watermarks == {}
    assert len(fetcher.errors) == 1 and "b.atom" in fetcher.errors[0]


def test_a_broken_file_is_an_error_and_not_an_exception():
    fetcher = fetcher_for({"head.atom": b"<html>Mantenimiento</html"})
    assert fetcher.fetch() == []
    assert fetcher.watermarks == {} and len(fetcher.errors) == 1


def test_the_file_limit_stops_the_walk_and_reports_it():
    files = {f"f{i}.atom": feed_xml([entry_xml(i, "2026-12-01T12:00:00+01:00")], f"f{i + 1}.atom")
             for i in range(1, 10)}
    files["head.atom"] = feed_xml([entry_xml(100, "2026-12-01T13:00:00+01:00")], "f1.atom")
    fetcher = fetcher_for(files, max_files=3)
    rows = fetcher.fetch()
    assert len(fetcher.requested) == 3 and len(rows) == 3
    assert fetcher.watermarks == {}
    assert "limite" in fetcher.errors[0]


def test_next_link_cannot_leave_the_folder_of_the_feed():
    """El enlace 'next' viene dentro del fichero: solo se usa su nombre de archivo."""
    head = feed_xml([entry_xml(3, "2026-12-01T12:00:00+01:00")]).replace(
        b"</feed>", b'<link href="https://otro-servidor.test/x/y/b.atom" rel="next"/></feed>')
    files = {"head.atom": head, "b.atom": feed_xml([entry_xml(2, "2026-09-01T12:00:00+01:00")])}
    fetcher = fetcher_for(files)
    fetcher.fetch()
    assert fetcher.requested == [BASE + "head.atom", BASE + "b.atom"]


def test_window_of_zero_days_downloads_nothing():
    fetcher = fetcher_for({}, window_days=0)
    assert fetcher.fetch() == [] and fetcher.requested == [] and fetcher.errors == []


def test_stats_count_what_was_read():
    files = {"head.atom": feed_xml([
        entry_xml(1, "2026-12-01T12:00:00+01:00"),
        entry_xml(2, "2026-12-01T11:00:00+01:00", ted=True),
        entry_xml(3, "2026-12-01T10:00:00+01:00", cpv="45000000"),
        entry_xml(4, "2026-12-01T09:00:00+01:00", status="RES"),
    ])}
    fetcher = fetcher_for(files)
    fetcher.fetch()
    assert fetcher.stats == {"files": 1, "entries": 4, "energy": 3, "open": 2}


def test_default_feeds_are_the_two_official_files():
    assert sorted(feed.key for feed in FEEDS) == ["agregadas", "perfiles"]
    for feed in FEEDS:
        assert feed.url.startswith("https://contrataciondelsectorpublico.gob.es/sindicacion/")
    assert len({feed.id_prefix for feed in FEEDS}) == 2


def test_default_window_and_source_name():
    fetcher = PlacspFetcher()
    assert fetcher.source_name == "PLACSP"
    assert fetcher.window_days == 30
    assert timedelta(days=fetcher.window_days) > timedelta(0)


def test_texts_are_cleaned_of_html_entities_and_extra_spaces():
    """Visto en datos reales: nombres de lote como 'Pinilla, Riosequillo,&nbsp;'."""
    xml = feed_xml([entry_xml(1, "2026-12-01T10:00:00+01:00",
                              lots=("Pinilla,   Riosequillo,&amp;nbsp;", "Atazar &amp;amp; Torrelaguna"))])
    tender = parse_feed(xml, "PLACSP-").items[0]["tender"]
    assert tender["description"] == "Lotes: Pinilla, Riosequillo,; Atazar & Torrelaguna"


def test_a_saved_date_without_time_zone_is_ignored():
    """Una fecha guardada rara no rompe la descarga: se recorre la ventana."""
    files = {"head.atom": feed_xml([entry_xml(3, "2026-12-01T12:00:00+01:00")])}
    fetcher = fetcher_for(files)
    rows = fetcher.fetch(since={"prueba": "2026-11-30T18:00:00"})
    assert [row["id"] for row in rows] == ["PLACSP-3"] and fetcher.errors == []


def test_deleted_entries_are_not_counted_as_energy_tenders():
    """Una entrada borrada no dice su CPV: cierra la fila si existe, pero no cuenta."""
    files = {"head.atom": feed_xml([entry_xml(1, "2026-12-01T12:00:00+01:00")],
                                   deleted=[deleted_xml(50, "2026-12-01T13:00:00+01:00"),
                                            deleted_xml(51, "2026-12-01T13:30:00+01:00")])}
    fetcher = fetcher_for(files)
    fetcher.fetch()
    assert fetcher.stats["energy"] == 1 and fetcher.stats["open"] == 1
    assert fetcher.closed_ids == ["PLACSP-50", "PLACSP-51"]


# --- Varios ficheros a la vez ---
# El servidor real limita cada conexion a unos 200 kB/s. Con el principio de un
# fichero se sabe cual viene despues, y se pide sin esperar a que acabe el anterior.

def chain(count: int, last_is_old: bool = True) -> dict[str, bytes]:
    """head -> f1 -> f2 ... Cada fichero es un dia mas antiguo. El ultimo ya esta fuera de la ventana."""
    files = {}
    for i in range(count):
        name = "head.atom" if i == 0 else f"f{i}.atom"
        when = NOW - timedelta(days=i + 1)
        if i == count - 1 and last_is_old:
            when = NOW - timedelta(days=90)
        next_name = f"f{i + 1}.atom" if i < count - 1 else None
        files[name] = feed_xml([entry_xml(100 + i, when.isoformat())], next_name)
    return files


def test_next_in_head_reads_the_link_from_the_first_bytes():
    whole = feed_xml([entry_xml(1, "2026-12-01T12:00:00+01:00")], "b.atom")
    # El fichero cortado en mitad de la primera licitacion: ya no es XML valido
    head = whole[:whole.index(b"<entry") + 40]
    assert next_in_head(head) == BASE + "b.atom"


def test_next_in_head_gives_nothing_without_a_link():
    assert next_in_head(feed_xml([entry_xml(1, "2026-12-01T12:00:00+01:00")])) is None
    assert next_in_head(b"") is None
    assert next_in_head(b"<html>Mantenimiento</html>") is None


def test_next_in_head_ignores_a_link_written_inside_an_entry():
    """Solo vale el enlace de la cabecera del fichero, no un texto dentro de una licitacion."""
    data = feed_xml([entry_xml(1, "2026-12-01T12:00:00+01:00")]).replace(
        b"</entry>", b'<link href="https://example.test/x.atom" rel="next"/></entry>')
    assert next_in_head(data) is None


def test_the_next_file_is_asked_for_while_the_current_one_downloads():
    files = chain(6)
    fetcher = fetcher_for(files, peek=True, window_days=30)
    second_started, seen = threading.Event(), []
    plain_get = fetcher.get_bytes

    def slow_get(url, max_bytes):
        if url.endswith("f2.atom"):
            second_started.set()
        data = plain_get(url, max_bytes)
        if url.endswith("f1.atom"):
            # f1 espera a que f2 este pedido. Fichero a fichero, eso no pasa mientras f1 baja
            seen.append(second_started.wait(timeout=1))
        return data

    fetcher.get_bytes = slow_get
    fetcher.fetch()
    assert seen == [True]


def test_several_files_at_once_give_the_same_rows_as_one_by_one():
    files = chain(8)
    one_by_one = fetcher_for(files, window_days=30)
    at_once = fetcher_for(files, peek=True, window_days=30)
    expected = [row["id"] for row in one_by_one.fetch()]
    assert [row["id"] for row in at_once.fetch()] == expected and len(expected) == 8
    assert at_once.watermarks == one_by_one.watermarks != {}
    assert at_once.errors == [] and at_once.stats == one_by_one.stats


def test_no_more_than_the_parallel_limit_is_in_flight():
    files = chain(12)
    fetcher = fetcher_for(files, peek=True, window_days=30, parallel=3)
    lock, state = threading.Lock(), {"now": 0, "max": 0}
    plain_get = fetcher.get_bytes

    def counted_get(url, max_bytes):
        with lock:
            state["now"] += 1
            state["max"] = max(state["max"], state["now"])
        try:
            threading.Event().wait(0.02)
            return plain_get(url, max_bytes)
        finally:
            with lock:
                state["now"] -= 1

    fetcher.get_bytes = counted_get
    assert len(fetcher.fetch()) == 12
    assert 2 <= state["max"] <= 3


def test_a_daily_run_that_ends_in_the_first_file_asks_for_nothing_else():
    """El dia normal: la fecha guardada esta en el primer fichero. Ni una peticion de mas."""
    files = chain(5)
    fetcher = fetcher_for(files, peek=True, window_days=30)
    fetcher.fetch(since={"prueba": (NOW - timedelta(hours=12)).isoformat()})
    assert names(fetcher.requested) == ["head.atom"] and fetcher.peeked == []


def test_files_asked_ahead_are_few_and_do_not_change_the_result():
    """Al llegar al final sobran, como mucho, los ficheros pedidos por adelantado."""
    files = chain(4, last_is_old=False)
    files["f3.atom"] = feed_xml([entry_xml(1, (NOW - timedelta(days=90)).isoformat())], "f4.atom")
    for i in range(4, 12):
        files[f"f{i}.atom"] = feed_xml([entry_xml(900 + i, (NOW - timedelta(days=100 + i)).isoformat())],
                                       f"f{i + 1}.atom")
    fetcher = fetcher_for(files, peek=True, window_days=30, parallel=4)
    rows = fetcher.fetch()
    assert {row["id"] for row in rows} == {"PLACSP-100", "PLACSP-101", "PLACSP-102", "PLACSP-1"}
    assert set(names(fetcher.requested)) >= {"head.atom", "f1.atom", "f2.atom", "f3.atom"}
    assert len(fetcher.requested) <= 4 + 3
    assert fetcher.stats["files"] == 4


def test_a_first_look_that_names_another_file_does_not_win_over_the_file_itself():
    """Lo que manda es el fichero entero. Si el principio dijo otra cosa, se sigue al fichero."""
    files = chain(4)
    files["x.atom"] = feed_xml([entry_xml(777, (NOW - timedelta(days=2)).isoformat())])
    fetcher = fetcher_for(files, peek=True, window_days=30)
    plain_head = fetcher.get_head

    def lying_head(url, size):
        plain_head(url, size)
        return feed_xml([], "x.atom") if url.endswith("f1.atom") else plain_head(url, size)

    fetcher.get_head = lying_head
    ids = {row["id"] for row in fetcher.fetch()}
    assert ids == {"PLACSP-100", "PLACSP-101", "PLACSP-102", "PLACSP-103"}
    assert fetcher.errors == [] and fetcher.watermarks != {}


def test_the_file_limit_also_counts_the_files_asked_ahead():
    files = chain(10, last_is_old=False)
    fetcher = fetcher_for(files, peek=True, window_days=30, max_files=5)
    rows = fetcher.fetch()
    assert len(fetcher.requested) == 5 and len(rows) == 5
    assert fetcher.watermarks == {} and "limite" in fetcher.errors[0]


# --- Tope de tiempo ---

def ticking_clock(step: float):
    """Reloj falso: cada vez que se mira, han pasado step segundos."""
    state = {"now": -step}

    def clock():
        state["now"] += step
        return state["now"]

    return clock


def test_the_time_budget_stops_the_walk_and_keeps_what_was_read():
    """Un dia lento no deja la ejecucion sin acabar: se queda con lo mas reciente y avisa."""
    files = chain(6, last_is_old=False)
    # El reloj se mira al empezar (0 s) y despues de cada fichero (60, 120...)
    fetcher = fetcher_for(files, window_days=30, budget_seconds=100, clock=ticking_clock(60))
    rows = fetcher.fetch()
    assert [row["id"] for row in rows] == ["PLACSP-100", "PLACSP-101"]
    assert names(fetcher.requested) == ["head.atom", "f1.atom"]
    # Falta una parte: la fecha no se guarda y la descarga siguiente lo intenta otra vez
    assert fetcher.watermarks == {}
    assert len(fetcher.errors) == 1 and "tiempo" in fetcher.errors[0]


def test_a_walk_that_ends_inside_the_budget_reports_nothing():
    files = chain(3)
    fetcher = fetcher_for(files, window_days=30, budget_seconds=1000, clock=ticking_clock(60))
    assert len(fetcher.fetch()) == 3
    assert fetcher.errors == [] and fetcher.watermarks != {}


def test_after_the_budget_each_feed_still_reads_its_newest_file():
    """Con el tiempo agotado en el primer fichero oficial, del segundo se lee al menos lo ultimo."""
    other = Feed("otra", "https://example.test/sindicacion/s2/head2.atom", "PLACSP-AG-")
    files = chain(4, last_is_old=False)
    files["head2.atom"] = feed_xml([entry_xml(500, "2026-12-01T12:00:00+01:00")], "g1.atom")
    files["g1.atom"] = feed_xml([entry_xml(501, "2026-11-30T12:00:00+01:00")])
    fetcher = fetcher_for(files, window_days=30, budget_seconds=100, clock=ticking_clock(60))
    fetcher.feeds = (FEED, other)
    ids = {row["id"] for row in fetcher.fetch()}
    assert ids == {"PLACSP-100", "PLACSP-101", "PLACSP-AG-500"}
    assert len(fetcher.errors) == 2 and fetcher.watermarks == {}


def test_default_download_settings():
    fetcher = PlacspFetcher()
    assert fetcher.parallel == 4
    # Medido el 04/12/2026 desde GitHub: la primera lectura de 30 dias necesita
    # unos 55 minutos. Con 45 no acababa nunca y la fecha no se guardaba
    assert fetcher.budget_seconds == 90 * 60


def test_the_small_official_file_is_read_first():
    """Si el tiempo se agota en el fichero grande, el pequeno ya esta entero y con su fecha."""
    assert [feed.key for feed in FEEDS] == ["agregadas", "perfiles"]
