"""Known-answer tests for the classifier: one planted case per class, plus edge cases."""

import json
import math
import unittest

from samescience.classify import (BEYOND, BIT_IDENTICAL, STRUCTURAL, WITHIN, JsonFloat, compare,
                                  compare_runs, flatten, show_path, tolerance_for)

TIGHT = {"rtol": 1e-12, "atol": 0.0}
EXACT = {"rtol": 0.0, "atol": 0.0}


def parse(text):
    """Parse as the runner does: numbers and the NaN/Infinity tokens keep their text."""
    return json.loads(text, parse_float=JsonFloat, parse_constant=JsonFloat)


class Classes(unittest.TestCase):
    def test_bit_identical(self):
        data = {"l2": [0.007964280656552015, 1.5], "n": 3, "unit": "K"}
        self.assertEqual(compare(data, dict(data), TIGHT).cls, BIT_IDENTICAL)

    def test_one_ulp_is_within_a_tight_tolerance(self):
        a = 0.1 + 0.2
        comp = compare({"x": a}, {"x": math.nextafter(a, 1.0)}, TIGHT)
        self.assertEqual(comp.cls, WITHIN)
        self.assertEqual(len(comp.changes), 1)

    def test_one_ulp_is_beyond_an_exact_policy(self):
        a = 0.1 + 0.2
        self.assertEqual(compare({"x": a}, {"x": math.nextafter(a, 1.0)}, EXACT).cls, BEYOND)

    def test_trixi_like_change(self):
        base, head = {"l2": 0.007964280656552015}, {"l2": 0.00972948620499644}
        self.assertEqual(compare(base, head, {"rtol": 1.4901161193847656e-8}).cls, BEYOND)
        self.assertEqual(compare(base, head, {"rtol": 0.25}).cls, WITHIN)

    def test_string_change_is_beyond(self):
        base = {"times": ["2018-01-02T00:00:00", "2018-01-02T12:00:00"]}
        head = {"times": ["1970-01-18T12:47:00", "1970-01-18T12:48:00"]}
        comp = compare(base, head, TIGHT)
        self.assertEqual((comp.cls, len(comp.changes)), (BEYOND, 2))

    def test_list_length_change_is_structural(self):
        self.assertEqual(compare({"t": ["a", "b"]}, {"t": ["c"]}, TIGHT).cls, STRUCTURAL)

    def test_missing_key_is_structural(self):
        self.assertEqual(compare({"a": 1.0, "b": 2.0}, {"a": 1.0}, TIGHT).cls, STRUCTURAL)

    def test_kind_change_is_structural(self):
        self.assertEqual(compare({"a": 1.0}, {"a": "1.0"}, TIGHT).cls, STRUCTURAL)
        self.assertEqual(compare({"a": None}, {"a": 0}, TIGHT).cls, STRUCTURAL)

    def test_worst_class_wins(self):
        self.assertEqual(compare({"a": 1.0, "b": [1, 2]}, {"a": 1.0 + 1e-15, "b": [1, 2, 3]}, TIGHT).cls, STRUCTURAL)


class Integers(unittest.TestCase):
    def test_integers_compare_exactly_whatever_the_tolerance(self):
        self.assertEqual(compare({"n": 100}, {"n": 101}, {"rtol": 0.1}).cls, BEYOND)

    def test_integers_beyond_2_53(self):
        comp = compare({"n": 2**53}, {"n": 2**53 + 1}, EXACT)
        self.assertEqual(comp.cls, BEYOND)
        self.assertEqual(comp.changes[0].abs_diff, 1.0)

    def test_integers_beyond_the_double_range_do_not_crash(self):
        comp = compare({"n": 10**400}, {"n": 10**400 + 1}, {"rtol": 1.0})
        self.assertEqual(comp.cls, BEYOND)

    def test_int_to_equal_float_is_within(self):
        self.assertEqual(compare({"n": 2}, {"n": 2.0}, TIGHT).cls, WITHIN)

    def test_bool_is_not_a_number(self):
        self.assertEqual(compare({"ok": True}, {"ok": 1}, {"rtol": 1.0}).cls, STRUCTURAL)


class JsonNumbers(unittest.TestCase):
    def test_precision_beyond_double_is_seen(self):
        base, head = parse('{"x": 0.10000000000000000001}'), parse('{"x": 0.10000000000000000002}')
        self.assertEqual(compare(base, head, EXACT).cls, BEYOND)
        self.assertEqual(compare(base, head, {"rtol": 1e-15}).cls, WITHIN)

    def test_range_beyond_double_is_seen(self):
        self.assertEqual(compare(parse('{"x": 1e400}'), parse('{"x": 7e512}'), {"rtol": 1.0}).cls, BEYOND)
        self.assertEqual(compare(parse('{"x": 1e-400}'), parse('{"x": 3e-390}'), EXACT).cls, BEYOND)
        self.assertEqual(compare(parse('{"x": 1e400}'), parse('{"x": 1e400}'), EXACT).cls, BIT_IDENTICAL)

    def test_same_value_written_differently_is_within(self):
        self.assertEqual(compare(parse('{"x": 1.0}'), parse('{"x": 1.00}'), EXACT).cls, WITHIN)

    def test_same_double_printed_with_more_digits_is_within(self):
        self.assertEqual(compare(parse('{"x": 0.1}'), parse('{"x": 0.10000000000000001}'), EXACT).cls, WITHIN)

    def test_underflow_is_not_the_same_double(self):
        self.assertEqual(compare(parse('{"x": 1e-320}'), parse('{"x": 1.5e-320}'), EXACT).cls, BEYOND)

    def test_finite_beyond_range_against_infinity_is_beyond(self):
        self.assertEqual(compare(parse('{"x": 1e400}'), parse('{"x": Infinity}'), EXACT).cls, BEYOND)
        self.assertEqual(compare(parse('{"x": 1e400}'), {"x": math.inf}, EXACT).cls, BEYOND)  # one without text
        self.assertEqual(compare(parse('{"x": -1e400}'), parse('{"x": -Infinity}'), EXACT).cls, BEYOND)
        self.assertEqual(compare(parse('{"x": NaN}'), parse('{"x": NaN}'), EXACT).cls, BIT_IDENTICAL)

    def test_exponent_beyond_decimal_is_compared_as_text(self):
        base, head = parse('{"x": 1e1000000000000000000}'), parse('{"x": 7e1000000000000000000}')
        self.assertEqual(compare(base, head, {"rtol": 1.0}).cls, BEYOND)

    def test_decimal_underflow_and_overflow_never_pass(self):
        self.assertEqual(compare(parse('{"x": 0.0}'), parse('{"x": 3e-1500000000000000000}'), EXACT).cls, BEYOND)
        self.assertEqual(compare(parse('{"x": 1e-1500000000000000000}'), parse('{"x": 2e-1500000000000000000}'),
                                 {"rtol": 0.5}).cls, BEYOND)

    def test_rounding_at_the_precision_limit_never_passes(self):
        a = "1." + "0" * 998 + "6"     # 1 + 6e-999
        b = "2." + "0" * 997 + "13"    # a + (1 + 7e-999)
        self.assertEqual(compare(parse('{"x": %s}' % a), parse('{"x": %s}' % b), {"rtol": 1.0}).cls, BEYOND)

    def test_overflowing_difference_is_beyond_not_a_crash(self):
        comp = compare(parse('{"x": 9e999999999999999999}'), parse('{"x": -9e999999999999999999}'), {"rtol": 3.0})
        self.assertEqual(comp.cls, BEYOND)

    def test_integer_becoming_a_float_is_compared_by_exact_value(self):
        self.assertEqual(compare(parse('{"x": 2}'), parse('{"x": 2.0000000000000001}'), EXACT).cls, BEYOND)

    def test_integers_compare_by_value(self):
        self.assertEqual(compare(parse('{"n": -0}'), parse('{"n": 0}'), EXACT).cls, BIT_IDENTICAL)

    def test_integer_change_carries_no_tolerance(self):
        change = compare({"n": 6}, {"n": 7}, {"atol": 1.0}).changes[0]
        self.assertEqual((change.cls, change.tolerance), (BEYOND, None))

    def test_identical_text_is_bit_identical(self):
        self.assertEqual(compare(parse('{"x": 0.1}'), parse('{"x": 0.1}'), EXACT).cls, BIT_IDENTICAL)


class Paths(unittest.TestCase):
    def test_dotted_key_does_not_collide_with_nested_key(self):
        base = {"a.b": 1, "a": {"b": 2}}
        head = {"a.b": 1, "a": {"b": 999}}
        self.assertEqual(len(flatten(base)), 2)
        self.assertEqual(compare(base, head, EXACT).cls, BEYOND)

    def test_lookalike_structures_are_structural(self):
        for base, head in [({"a.b": 1.0}, {"a": {"b": 1.0}}), ({"a[0]": 1.0}, {"a": [1.0]}),
                           (5, {"$": 5}), ([1], {"[0]": 1}), ({"": {"x": 1}}, {"x": 1}), ({}, {"$": {}})]:
            with self.subTest(base=base, head=head):
                self.assertEqual(compare(base, head, EXACT).cls, STRUCTURAL)

    def test_show_path(self):
        self.assertEqual(show_path(("a", 0, "b")), "a[0].b")
        self.assertEqual(show_path(()), "$")
        self.assertEqual(show_path((3,)), "[3]")
        self.assertEqual(show_path(("", "energy")), ".energy")

    def test_rule_for_top_level_key_does_not_loosen_a_key_under_an_empty_key(self):
        policy = {"rtol": 0.0, "rules": [{"pattern": "energy", "atol": 1.0}]}
        base, head = {"": {"energy": 1.0}, "energy": 1.0}, {"": {"energy": 1.5}, "energy": 1.0}
        self.assertEqual(compare(base, head, policy).cls, BEYOND)

    def test_changes_are_in_natural_index_order(self):
        base = {"v": [float(i) for i in range(12)]}
        head = {"v": [float(i) + 1.0 for i in range(12)]}
        paths = [c.path for c in compare(base, head, EXACT).changes]
        self.assertEqual(paths[:3], ["v[0]", "v[1]", "v[2]"])
        self.assertEqual(paths[-1], "v[11]")


class Tolerances(unittest.TestCase):
    def test_atol_boundary_is_inclusive(self):
        self.assertEqual(compare({"x": 1.0}, {"x": 1.5}, {"atol": 0.5}).cls, WITHIN)
        self.assertEqual(compare({"x": 1.0}, {"x": 1.5000001}, {"atol": 0.5}).cls, BEYOND)

    def test_rules_merge_field_by_field(self):
        policy = {"atol": 0.0, "rules": [{"pattern": "x*", "atol": 1.0}, {"pattern": "x1", "rtol": 1e-3}]}
        tol = tolerance_for("x1", policy)
        self.assertEqual((tol.rtol, tol.atol), (1e-3, 1.0))

    def test_literal_pattern_matches_a_list_index(self):
        policy = {"rtol": 0.1, "rules": [{"pattern": "l2[0]", "rtol": 0.0}]}
        self.assertEqual(tolerance_for("l2[0]", policy).rtol, 0.0)
        self.assertEqual(compare({"l2": [1.0]}, {"l2": [1.05]}, policy).cls, BEYOND)

    def test_non_finite(self):
        self.assertEqual(compare({"x": math.nan}, {"x": math.nan}, TIGHT).cls, BIT_IDENTICAL)
        self.assertEqual(compare({"x": math.nan}, {"x": 1.0}, {"rtol": 1.0}).cls, BEYOND)
        self.assertEqual(compare({"m": 1.0000000000000002}, {"m": math.inf}, {"rtol": 1.0}).cls, BEYOND)

    def test_signed_zero_is_within(self):
        self.assertEqual(compare({"x": 0.0}, {"x": -0.0}, TIGHT).cls, WITHIN)

    def test_relative_difference_from_zero_is_infinite(self):
        comp = compare({"x": 0.0}, {"x": 1e-300}, {"atol": 1e-200})
        self.assertEqual(comp.cls, WITHIN)
        self.assertEqual(comp.changes[0].rel_diff, math.inf)


class Runs(unittest.TestCase):
    def test_error_only_in_head_is_structural(self):
        comp = compare_runs({"result": {"a": 1}}, {"error": "boom"}, TIGHT)
        self.assertEqual(comp.cls, STRUCTURAL)
        self.assertEqual(comp.errors, {"head": "boom"})

    def test_different_stdout_encodings_are_a_change(self):
        comp = compare_runs({"result": {"s": "x"}, "encoding": "utf-8"},
                            {"result": {"s": "x"}, "encoding": "cp1252"}, TIGHT)
        self.assertEqual(comp.cls, STRUCTURAL)

    def test_too_deep_nesting_is_structural_not_a_crash(self):
        deep = {}
        node = deep
        for _ in range(5000):
            node["a"] = {}
            node = node["a"]
        comp = compare_runs({"result": deep}, {"result": deep}, TIGHT)
        self.assertEqual(comp.cls, STRUCTURAL)

    def test_error_in_both_is_flagged(self):
        comp = compare_runs({"error": "boom"}, {"error": "boom"}, TIGHT)
        self.assertEqual(comp.cls, STRUCTURAL)
        self.assertEqual(set(comp.errors), {"base", "head"})


if __name__ == "__main__":
    unittest.main()
