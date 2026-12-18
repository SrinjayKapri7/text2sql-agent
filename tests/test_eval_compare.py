"""The eval's result comparison (no DB, no LLM)."""
import datetime as dt
from decimal import Decimal

from eval.run_eval import results_match


def test_number_rounding_matches():
    assert results_match([(Decimal("4.0864"),)], [(4.09,)], ordered=False)


def test_int_and_decimal_match():
    assert results_match([(3095,)], [(Decimal("3095"),)], ordered=False)


def test_column_names_and_order_do_not_matter():
    assert results_match([("SP", 1849)], [(1849, "SP")], ordered=True)


def test_row_order_ignored_when_not_ordered():
    assert results_match([("a", 1), ("b", 2)], [("b", 2), ("a", 1)], ordered=False)


def test_row_order_matters_when_ordered():
    assert not results_match([("a", 2), ("b", 1)], [("b", 1), ("a", 2)], ordered=True)


def test_different_value_fails():
    assert not results_match([(625,)], [(626,)], ordered=False)


def test_extra_row_fails():
    assert not results_match([("SP", 1)], [("SP", 1), ("RJ", 1)], ordered=False)


def test_extra_column_fails():
    assert not results_match([("SP", 1)], [("SP", 1, 99)], ordered=False)


def test_dates_match():
    d = dt.datetime(2017, 11, 1)
    assert results_match([(d, 7544)], [(d, 7544)], ordered=True)