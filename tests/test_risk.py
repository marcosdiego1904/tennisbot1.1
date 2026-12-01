"""T6, T6.1, T7 (parte pura) de docs/TESTS.md (spec 7.8, 9.4, 9.6; ACL-17, ACL-19)."""
import pytest

from parlaypro.risk import RiskParams, kelly_fraction, low_volume, should_pause, size

PRM = RiskParams()


def test_chelsea_tope():
    st = size(0.724551, 67.387, PRM, bankroll_usd=2000)
    assert kelly_fraction(0.724551, 0.67387) == pytest.approx(0.1554, abs=1e-4)
    assert st.pct == pytest.approx(1.5) and st.usd == pytest.approx(30.0) and st.contracts == 44


def test_arsenal():
    st = size(0.54083, 51.75, PRM, bankroll_usd=2000)
    assert kelly_fraction(0.54083, 0.5175) == pytest.approx(0.0483, abs=1e-4)
    assert st.pct == pytest.approx(0.60, abs=0.01) and st.usd == pytest.approx(12.08, abs=0.01)
    assert st.contracts == 23


def test_dortmund_sin_confirmar_spec():
    st = size(0.674439, 64.403, PRM, bankroll_usd=2000, flags={"sin_confirmar"})
    assert st.pct == pytest.approx(0.53, abs=0.01) and st.contracts == 16


def test_dortmund_fee_real():
    st = size(0.674439, 64.0, PRM, bankroll_usd=2000, flags={"sin_confirmar"})
    assert st.pct == pytest.approx(0.60, abs=0.01) and st.usd == pytest.approx(11.96, abs=0.01)
    assert st.contracts == 18


def test_dos_flags_mitad_una_vez():
    a = size(0.674439, 64.0, PRM, bankroll_usd=2000, flags={"sin_confirmar", "fuente_no_sharp"})
    b = size(0.674439, 64.0, PRM, bankroll_usd=2000, flags={"sin_confirmar"})
    assert a.pct == b.pct


def test_stake_minimo():
    st = size(0.505, 50.0, PRM, bankroll_usd=2000)     # f/8 ≈ 0.125 %
    assert st.pct > 0
    st = size(0.502, 50.0, PRM, bankroll_usd=2000)     # ≈ 0.05 % < 0.1 %
    assert st.contracts == 0 and "stake_minimo" in st.blockers


def test_topes_sabado_9_4():
    """Cada candidato se apuesta antes de evaluar el siguiente."""
    def stake_for(pct_wanted, open_fix, open_day, legs):
        # p y c elegidos para que ⅛ Kelly dé pct_wanted sin tope: f = 8·pct
        c = 0.5
        f = 8 * pct_wanted / 100
        p = c + f * (1 - c)
        return size(p, 100 * c, PRM, bankroll_usd=2000, open_fixture_pct=open_fix, open_day_pct=open_day,
                    legs_in_fixture=legs)

    s1 = size(0.724551, 67.387, PRM, bankroll_usd=2000)
    assert s1.pct == pytest.approx(1.5)
    s2 = size(0.724551, 67.387, PRM, bankroll_usd=2000, open_fixture_pct=1.5, open_day_pct=1.5, legs_in_fixture=1)
    assert s2.pct == pytest.approx(1.5)
    s3 = stake_for(1.0, 3.0, 3.0, 2)
    assert s3.pct == 0 and {"max_piernas", "tope_partido"} & set(s3.blockers)
    s4 = stake_for(0.53, 0, 3.0, 0)
    assert s4.pct == pytest.approx(0.53, abs=1e-6)
    day = 3.53
    finals = []
    for _ in range(4):
        s = stake_for(1.2, 0, day, 0)
        finals.append(round(s.pct, 2))
        day += s.pct
    assert finals == [1.2, 1.2, 1.2, 0.87]
    s9 = stake_for(1.0, 0, 8.0, 0)
    assert s9.pct == 0 and "tope_diario" in s9.blockers


def test_pausa_y_sin_bankroll():
    assert "pausa" in size(0.724551, 67.387, PRM, bankroll_usd=2000, paused=True).blockers
    assert "sin_bankroll" in size(0.724551, 67.387, PRM, bankroll_usd=None).blockers
    assert should_pause(1840, 2300, 0.20)
    assert not should_pause(1841, 2300, 0.20)


def test_revision_100_multiplica_stake_final():
    st = size(0.724551, 67.387, PRM, bankroll_usd=2000, review_multiplier=0.5)
    assert st.pct == pytest.approx(0.75)


def test_poco_volumen_regla_7_3():
    assert not low_volume(15, 23, 0.5)
    assert low_volume(10, 23, 0.5)
