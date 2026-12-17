"""Números en formato español para los textos que lee la gente."""

from __future__ import annotations


def num(v: float, digits: int = 1) -> str:
    """1.234,5"""
    s = f"{v:,.{digits}f}".replace(",", " ").replace(".", ",").replace(" ", ".")
    return "0" if s in ("-0", "-0,0") else s.replace("-", "−")


def people(v: float) -> str:
    """Redondea, porque la población es una estimación modelada."""
    return num(round(v, -3) if v >= 10_000 else round(v, -2), 0)
