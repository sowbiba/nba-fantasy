from datetime import date

from engine.group.race import check_x2, month_x2_status


def test_check_x2_ok():
    assert check_x2(1997, 2093, 48, True) is True


def test_check_x2_desaccord():
    assert check_x2(1997, 2045, 48, True) is False


def test_check_x2_simple():
    assert check_x2(1941, 1976, 35, False) is True


def test_status_releve_prime_sur_declare():
    assert month_x2_status("unused", [date(2026, 12, 20)]) == ("used", "read", [])


def test_deux_x2_avertit():
    status, source, warnings = month_x2_status("used", [date(2026, 12, 16), date(2026, 12, 22)])
    assert (status, source) == ("used", "read")
    assert any("deux x2" in w for w in warnings)


def test_declare_sans_releve():
    assert month_x2_status("probable", []) == ("probable", "declared", [])


def test_ni_declare_ni_releve():
    assert month_x2_status(None, []) == ("unused", "read", [])
