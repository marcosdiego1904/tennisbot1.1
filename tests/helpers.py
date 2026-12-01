"""Ayudas para construir libros y patas en los tests."""
from parlaypro.models import BookLevel, FeeModel, RouteLeg, SideBook

FEE_SPEC = FeeModel(taker=0.07, maker=0.0175)
FEE_TOTALS_REAL = FeeModel(taker=0.07, maker=0.0)


def book(bid, ask, size=1000.0, levels=(), ticker="T", side="no"):
    return SideBook(ticker, side, bid, ask, size, tuple(BookLevel(p, q) for p, q in levels))


def leg(bid, ask, fees=FEE_SPEC, size=1000.0, levels=(), ticker="T", side="no", label="x"):
    return RouteLeg(ticker, side, label, book(bid, ask, size, levels, ticker, side), fees)
