"""
Tests de la conversion a euros. No usan la red: la descarga del BCE se sustituye.
"""
from radar.processing import fx

ECB_SAMPLE = """<gesmes:Envelope><Cube><Cube time='2026-11-27'>
<Cube currency='USD' rate='1.0957'/><Cube currency='CZK' rate='24.435'/>
</Cube></Cube></gesmes:Envelope>"""


def test_parse_ecb_reads_rates():
    assert fx.parse_ecb(ECB_SAMPLE) == {"USD": 1.0957, "CZK": 24.435}


def test_load_rates_uses_the_ecb_and_adds_fixed_rates():
    rates = fx.load_rates(fetch=lambda url: ECB_SAMPLE)
    assert rates["CZK"] == 24.435 and rates["EUR"] == 1.0 and rates["BGN"] == 1.95583


def test_load_rates_falls_back_to_the_snapshot_when_the_ecb_fails():
    def broken(url):
        raise OSError("sin red")
    rates = fx.load_rates(fetch=broken)
    assert rates["EUR"] == 1.0 and rates["PLN"] > 0


def test_load_rates_falls_back_when_the_answer_is_not_the_ecb_format():
    assert fx.load_rates(fetch=lambda url: "<html>mantenimiento</html>")["PLN"] > 0


def test_to_eur_converts():
    assert fx.to_eur(24435.0, "CZK", {"CZK": 24.435}) == 1000.0


def test_to_eur_keeps_euros():
    assert fx.to_eur(1500.0, "EUR", {"EUR": 1.0}) == 1500.0


def test_to_eur_without_rate_amount_or_currency_is_none():
    assert fx.to_eur(100.0, "MDL", {"EUR": 1.0}) is None
    assert fx.to_eur(None, "EUR", {"EUR": 1.0}) is None
    assert fx.to_eur(100.0, None, {"EUR": 1.0}) is None
    assert fx.to_eur(100.0, "", {"EUR": 1.0}) is None
