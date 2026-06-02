from __future__ import annotations

import math

import pytest

from object_detector.transforms import Transform, rotation_angle_deg


def test_transform_inverse_composes_to_identity():
    transform = Transform.from_quaternion_translation(
        (0.0, 0.0, math.sqrt(0.5), math.sqrt(0.5)),
        (1.0, 2.0, 3.0),
    )

    identity = transform.compose(transform.inverse())

    assert identity.translation == pytest.approx((0.0, 0.0, 0.0), abs=1e-9)
    assert rotation_angle_deg(Transform.identity(), identity) == pytest.approx(0.0, abs=1e-6)


def test_transform_from_matrix4_round_trips_yaml_fields():
    transform = Transform.from_matrix4(
        [
            [1.0, 0.0, 0.0, 0.1],
            [0.0, 1.0, 0.0, -0.2],
            [0.0, 0.0, 1.0, 0.3],
            [0.0, 0.0, 0.0, 1.0],
        ]
    )

    fields = transform.as_yaml_fields()

    assert fields["translation_m"] == pytest.approx([0.1, -0.2, 0.3])
    assert fields["rotation_xyzw"] == pytest.approx([0.0, 0.0, 0.0, 1.0])
