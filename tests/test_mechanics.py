"""Independent SI checks for the small mechanical numerical profile."""

from dataclasses import FrozenInstanceError
from fractions import Fraction
import itertools
import json
import math
from pathlib import Path
import random
import subprocess
import sys
import unittest

from noyau.mechanics import (
    BodyState, Force, Impulse, UniformAcceleration, StepResult, integrate,
    DEFAULT_MAX_STEP_SECONDS, MAX_STEP_SECONDS, MAX_SOURCES, MODEL,
)


class MechanicsTests(unittest.TestCase):
    def test_handwritten_conformance_vectors(self):
        fixture = json.loads((Path(__file__).parent / "fixtures/c04a-vectors.json").read_text())
        self.assertEqual(fixture["profile"], MODEL)
        for case in fixture["cases"]:
            inputs = {key: tuple(cls(**value) for value in case.get(key, ()))
                      for key, cls in (("forces", Force), ("impulses", Impulse),
                                       ("accelerations", UniformAcceleration))}
            with self.subTest(case=case["name"]):
                result = integrate(BodyState(**case["body"]), case["seconds"],
                                   max_step=case["seconds"], **inputs)
                self.assertEqual(result.model, MODEL)
                for key, values in case["expected"].items():
                    actual = result.after.velocity if key == "velocity" else getattr(result, key)
                    self.assertEqual(actual, tuple(values), key)

    def test_no_default_force_or_gravity(self):
        body = BodyState("object", 4)
        result = integrate(body, 1 / 120)
        self.assertIs(result.before, body)
        self.assertIs(result.after, body)
        self.assertEqual(result.delta, (0, 0, 0))
        self.assertEqual((result.forces, result.accelerations, result.impulses), ((), (), ()))

    def test_inertia_reuses_velocity_state_without_erasing_displacement(self):
        body = BodyState("object", 2, (3, -2, 1), "local")
        result = integrate(body, .125, max_step=.125)
        self.assertIs(result.after, body)
        self.assertEqual(result.delta, (.375, -.25, .125))
        self.assertFalse(hasattr(body, "position"))
        self.assertFalse(hasattr(body, "at"))

    def test_same_force_accelerates_inversely_to_mass(self):
        force = Force("push", (16, -8, 4))
        light = integrate(BodyState("light", 2), .125, forces=(force,), max_step=.125)
        heavy = integrate(BodyState("heavy", 8), .125, forces=(force,), max_step=.125)
        self.assertEqual(light.acceleration, tuple(4 * value for value in heavy.acceleration))
        self.assertEqual(light.delta, tuple(4 * value for value in heavy.delta))

    def test_uniform_gravity_is_independent_of_mass(self):
        gravity = UniformAcceleration("uniform-field", (0, 0, -9.81))
        velocities = [integrate(BodyState("object", mass), .01,
                                accelerations=(gravity,)).after.velocity
                      for mass in (.001, 1, 1_000_000)]
        self.assertEqual(velocities, [velocities[0]] * 3)
        self.assertEqual(velocities[0], (0, 0, -.0981))

    def test_balanced_explicit_inputs_reuse_state_but_keep_their_provenance(self):
        body = BodyState("object", 3, (1, 0, 0))
        force = Force("support-model", (0, 0, 24))
        gravity = UniformAcceleration("gravity", (0, 0, -8))
        result = integrate(body, .125, forces=(force,), accelerations=(gravity,), max_step=.125)
        self.assertIs(result.after, body)
        self.assertEqual(result.net_force, (0, 0, 24))
        self.assertEqual(result.acceleration, (0, 0, 0))
        self.assertIs(result.forces[0], force)
        self.assertIs(result.accelerations[0], gravity)

    def test_impulse_is_applied_at_start_and_is_not_persisted(self):
        body = BodyState("object", 2)
        impulse = Impulse("kick", (4, 0, 0))
        first = integrate(body, .25, impulses=(impulse,), max_step=.25)
        second = integrate(first.after, .25, max_step=.25)
        repeated = integrate(first.after, .25, impulses=(impulse,), max_step=.25)
        self.assertEqual(first.delta, (.5, 0, 0))
        self.assertEqual(second.delta, (.5, 0, 0))
        self.assertEqual(second.net_impulse, (0, 0, 0))
        self.assertEqual(repeated.after.velocity, (4, 0, 0))
        self.assertEqual(impulse.vector, (4, 0, 0))

    def test_two_explicit_opposite_impulses_preserve_pair_momentum(self):
        a = BodyState("a", 2, (1, 0, 0))
        b = BodyState("b", 4, (-.5, 0, 0))
        ra = integrate(a, .01, impulses=(Impulse("pair-transfer", (4, -2, 1)),))
        rb = integrate(b, .01, impulses=(Impulse("pair-transfer", (-4, 2, -1)),))
        before = tuple(a.mass * av + b.mass * bv for av, bv in zip(a.velocity, b.velocity))
        after = tuple(a.mass * av + b.mass * bv for av, bv in zip(ra.after.velocity, rb.after.velocity))
        self.assertEqual(before, after)

    def test_one_step_matches_independent_exact_rational_examples(self):
        rng = random.Random(40401)
        for case in range(80):
            mass = rng.randrange(1, 9)
            old = tuple(rng.randrange(-16, 17) / 4 for _ in range(3))
            force = tuple(rng.randrange(-32, 33) / 4 for _ in range(3))
            impulse = tuple(rng.randrange(-16, 17) / 8 for _ in range(3))
            imposed = tuple(rng.randrange(-16, 17) / 4 for _ in range(3))
            dt = Fraction(1, 16)
            expected = tuple(Fraction(v) + Fraction(j) / mass
                             + (Fraction(f) / mass + Fraction(g)) * dt
                             for v, j, f, g in zip(old, impulse, force, imposed))
            result = integrate(BodyState("body", mass, old), float(dt),
                               forces=(Force("force", force),),
                               impulses=(Impulse("impulse", impulse),),
                               accelerations=(UniformAcceleration("field", imposed),),
                               max_step=float(dt))
            with self.subTest(case=case):
                for actual, exact in zip(result.after.velocity, expected):
                    self.assertAlmostEqual(actual, float(exact), places=13)
                for actual, exact in zip(result.delta, expected):
                    self.assertAlmostEqual(actual, float(exact * dt), places=13)

    def test_constant_acceleration_global_error_halves_with_step_size(self):
        # Analytic point motion: z(T)=v0*T+a*T²/2. For semi-implicit Euler,
        # z_N-z(T)=a*T*h/2. These are external checks, not calls to the reducer.
        gravity = UniformAcceleration("test-field", (0, 0, -8))
        errors = []
        for steps in (16, 32, 64, 128):
            body, position = BodyState("body", 3, (0, 0, 2)), 0.0
            h = 1 / steps
            for _ in range(steps):
                result = integrate(body, h, accelerations=(gravity,), max_step=h)
                position += result.delta[2]
                body = result.after
            exact = 2 - 8 / 2
            self.assertEqual(body.velocity, (0, 0, -6))
            error = position - exact
            self.assertEqual(error, -4 * h)
            errors.append(abs(error))
        self.assertEqual(errors, [errors[0] / (2 ** index) for index in range(4)])

    def test_discrete_segment_differs_from_exact_parabolic_displacement(self):
        result = integrate(BodyState("body", 1), .25,
                           accelerations=(UniformAcceleration("field", (0, 0, -8)),),
                           max_step=.25)
        self.assertEqual(result.delta, (0, 0, -.5))
        self.assertNotEqual(result.delta[2], .5 * -8 * .25 ** 2)

    def test_same_direction_load_and_impulse_are_both_accounted_for(self):
        result = integrate(BodyState("body", 2, (1, 0, 0)), .5,
                           forces=(Force("external", (4, 0, 0)),),
                           impulses=(Impulse("external", (2, 0, 0)),), max_step=.5)
        self.assertEqual(result.after.velocity, (3, 0, 0))
        self.assertEqual(result.delta, (1.5, 0, 0))
        self.assertEqual(result.net_force, (4, 0, 0))
        self.assertEqual(result.net_impulse, (2, 0, 0))

    def test_order_is_canonical_and_cancellation_does_not_drop_small_force(self):
        inputs = (Force("a-large", (1e16, 0, 0)), Force("b-small", (1, 0, 0)),
                  Force("c-opposite", (-1e16, 0, 0)))
        results = [integrate(BodyState("body", 1), .01, forces=order)
                   for order in itertools.permutations(inputs)]
        self.assertTrue(all(result == results[0] for result in results))
        self.assertEqual(results[0].net_force, (1, 0, 0))
        self.assertEqual(tuple(value.source for value in results[0].forces),
                         ("a-large", "b-small", "c-opposite"))

    def test_all_input_families_are_canonical_and_detached_from_lists(self):
        forces = [Force("z", (1, 0, 0)), Force("a", (2, 0, 0))]
        impulses = [Impulse("z", (1, 0, 0)), Impulse("a", (2, 0, 0))]
        fields = [UniformAcceleration("z", (1, 0, 0)), UniformAcceleration("a", (2, 0, 0))]
        result = integrate(BodyState("body", 1), .01, forces=forces,
                           impulses=impulses, accelerations=fields)
        forces.clear()
        impulses.clear()
        fields.clear()
        for values in (result.forces, result.impulses, result.accelerations):
            self.assertEqual(tuple(value.source for value in values), ("a", "z"))

    def test_numeric_lists_become_immutable_float_vectors(self):
        source = [1, 2, 3]
        body = BodyState("body", 2, source)
        force = Force("push", source)
        impulse = Impulse("kick", source)
        field = UniformAcceleration("field", source)
        source[0] = 100
        self.assertEqual(body.velocity, (1.0, 2.0, 3.0))
        for value in (force, impulse, field):
            self.assertEqual(value.vector, (1.0, 2.0, 3.0))
            self.assertTrue(all(type(number) is float for number in value.vector))
        self.assertIs(type(body.mass), float)

    def test_state_inputs_and_results_are_frozen(self):
        body = BodyState("body", 2)
        force = Force("push", (1, 0, 0))
        impulse = Impulse("kick", (1, 0, 0))
        field = UniformAcceleration("field", (0, 0, -1))
        result = integrate(body, .01, forces=(force,), impulses=(impulse,),
                           accelerations=(field,))
        for value, name in ((body, "mass"), (force, "vector"), (impulse, "vector"),
                            (field, "vector"), (result, "after")):
            with self.subTest(type=type(value).__name__):
                with self.assertRaises(FrozenInstanceError):
                    setattr(value, name, None)
        self.assertEqual(body.velocity, (0, 0, 0))
        self.assertIsInstance(result, StepResult)

    def test_body_mass_must_be_positive_finite_not_static_infinity(self):
        for value in (0, -1, math.inf, -math.inf, math.nan, 10 ** 400):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    BodyState("body", value)
        for value in (True, False, "1", Fraction(1), None):
            with self.assertRaises(TypeError):
                BodyState("body", value)

    def test_input_vectors_reject_nonfinite_and_non_numeric_coordinates(self):
        constructors = (lambda values: BodyState("body", 1, values),
                        lambda values: Force("force", values),
                        lambda values: Impulse("impulse", values),
                        lambda values: UniformAcceleration("field", values))
        for constructor in constructors:
            for value in (math.inf, -math.inf, math.nan, 10 ** 400):
                with self.assertRaises(ValueError):
                    constructor((0, value, 0))
            for values in ((True, 0, 0), (0, "1", 0), (0, None, 0), (),
                           (1, 2), (1, 2, 3, 4), "123", iter((1, 2, 3))):
                with self.assertRaises(TypeError):
                    constructor(values)

    def test_opaque_ids_frames_and_sources_are_bounded(self):
        constructors = (lambda value: BodyState(value, 1),
                        lambda value: BodyState("body", 1, frame=value),
                        lambda value: Force(value, (0, 0, 0)),
                        lambda value: Impulse(value, (0, 0, 0)),
                        lambda value: UniformAcceleration(value, (0, 0, 0)))
        for constructor in constructors:
            for value in ("", " leading", "trailing ", "x\ny", "x" * 129):
                with self.assertRaises(ValueError):
                    constructor(value)
            for value in (True, 1, None):
                with self.assertRaises(TypeError):
                    constructor(value)
            constructor("x" * 128)

    def test_all_loads_require_the_body_frame(self):
        body = BodyState("body", 1, frame="room")
        for key, cls in (("forces", Force), ("impulses", Impulse),
                         ("accelerations", UniformAcceleration)):
            with self.subTest(key=key):
                with self.assertRaisesRegex(ValueError, "frame mismatch"):
                    integrate(body, .01, **{key: (cls("source", (0, 0, 0)),)})
                result = integrate(body, .01, **{key: (cls("source", (0, 0, 0), "room"),)})
                self.assertEqual(result.after.frame, "room")

    def test_step_and_maximum_are_positive_finite_and_explicit(self):
        body = BodyState("body", 1)
        for value in (0, -1, math.inf, -math.inf, math.nan, 10 ** 400):
            with self.assertRaises(ValueError):
                integrate(body, value)
            with self.assertRaises(ValueError):
                integrate(body, .01, max_step=value)
        for value in (True, "0.01", None, Fraction(1, 100)):
            with self.assertRaises(TypeError):
                integrate(body, value)
            with self.assertRaises(TypeError):
                integrate(body, .01, max_step=value)
        self.assertEqual(integrate(body, DEFAULT_MAX_STEP_SECONDS).seconds, DEFAULT_MAX_STEP_SECONDS)
        with self.assertRaisesRegex(ValueError, "exceed max_step"):
            integrate(body, math.nextafter(DEFAULT_MAX_STEP_SECONDS, math.inf))
        with self.assertRaises(ValueError):
            integrate(body, .01, max_step=math.nextafter(MAX_STEP_SECONDS, math.inf))
        self.assertEqual(integrate(body, 1, max_step=1).seconds, 1)
        self.assertEqual(integrate(body, 1 / 240, max_step=1 / 240).seconds, 1 / 240)

    def test_source_duplicates_rejected_within_each_family_even_if_equal(self):
        body = BodyState("body", 1)
        for key, cls in (("forces", Force), ("impulses", Impulse),
                         ("accelerations", UniformAcceleration)):
            same = cls("source", (0, 0, 0))
            with self.assertRaisesRegex(ValueError, "duplicate source"):
                integrate(body, .01, **{key: (same, same)})

    def test_source_limits_are_bounded_per_family_and_accept_exact_bound(self):
        body = BodyState("body", 1)
        for key, cls in (("forces", Force), ("impulses", Impulse),
                         ("accelerations", UniformAcceleration)):
            values = tuple(cls(f"s{i:03}", (0, 0, 0)) for i in range(MAX_SOURCES + 1))
            with self.assertRaisesRegex(ValueError, "at most"):
                integrate(body, .01, **{key: values})
            result = integrate(body, .01, **{key: values[:-1]})
            self.assertEqual(len(getattr(result, key)), MAX_SOURCES)

    def test_generator_mappings_wrong_families_and_subclasses_are_rejected(self):
        class DerivedBody(BodyState):
            pass

        class DerivedForce(Force):
            pass

        with self.assertRaises(TypeError):
            integrate(DerivedBody("body", 1), .01)
        with self.assertRaises(TypeError):
            integrate(object(), .01)
        body = BodyState("body", 1)
        for values in (iter(()), {}, None, {Force("a", (0, 0, 0))},
                       (Impulse("a", (0, 0, 0)),), (DerivedForce("a", (0, 0, 0)),)):
            with self.assertRaises(TypeError):
                integrate(body, .01, forces=values)

    def test_nonfinite_force_and_impulse_reductions_fail_without_state_change(self):
        body = BodyState("body", 1)
        for key, cls in (("forces", Force), ("impulses", Impulse)):
            values = (cls("a", (1e308, 0, 0)), cls("b", (1e308, 0, 0)))
            with self.assertRaisesRegex(ValueError, "overflows"):
                integrate(body, .01, **{key: values})
        self.assertEqual(body.velocity, (0, 0, 0))

    def test_division_overflow_is_rejected_for_force_and_impulse(self):
        body = BodyState("body", 1e-300)
        for key, cls in (("forces", Force), ("impulses", Impulse)):
            with self.assertRaisesRegex(ValueError, "not finite"):
                integrate(body, .01, **{key: (cls("source", (1e300, 0, 0)),)})
        self.assertEqual(body.mass, 1e-300)

    def test_acceleration_and_velocity_overflows_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "acceleration"):
            integrate(BodyState("body", 1), .01,
                      accelerations=(UniformAcceleration("a", (1e308, 0, 0)),
                                     UniformAcceleration("b", (1e308, 0, 0))))
        with self.assertRaisesRegex(ValueError, "velocity"):
            integrate(BodyState("body", 1, (1e308, 0, 0)), 1,
                      accelerations=(UniformAcceleration("a", (1e308, 0, 0)),), max_step=1)

    def test_tiny_rounded_increments_do_not_claim_exact_state_change(self):
        body = BodyState("body", 1, (1e20, 0, 0))
        result = integrate(body, .01, forces=(Force("small", (1, 0, 0)),))
        self.assertIs(result.after, body)
        self.assertEqual(result.acceleration, (1, 0, 0))
        self.assertEqual(result.delta, (1e18, 0, 0))

    def test_independent_steps_do_not_mutate_or_cache_contributions(self):
        body = BodyState("body", 4)
        force = Force("source", (8, 0, 0))
        first = integrate(body, .01, forces=(force,))
        repeated = integrate(body, .01, forces=(force,))
        removed = integrate(body, .01)
        self.assertEqual(first, repeated)
        self.assertEqual(first.after.velocity, (.02, 0, 0))
        self.assertIs(removed.after, body)
        self.assertEqual(removed.delta, (0, 0, 0))

    def test_mechanics_imports_no_other_noyau_modules_or_gui(self):
        code = (
            "import sys; import noyau.mechanics; "
            "assert {n for n in sys.modules if n.startswith('noyau.')} == {'noyau.mechanics'}; "
            "assert 'tkinter' not in sys.modules; "
            "assert 'numpy' not in sys.modules; "
            "assert 'pygame' not in sys.modules"
        )
        result = subprocess.run([sys.executable, "-S", "-c", code],
                                cwd=Path(__file__).resolve().parents[1],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
