Run: 2026-12-12T21:54:27 UTC

| Case (transform tree only) | Check | Reason code | First problem | Floor height (m) | Floor pitch / roll (deg) | Depth layer on | In the run index |
|---|---|---|---|---|---|---|---|
| no fault | passed | - | - | 0.0047 | -0.214 / -0.021 | yes | True |
| mount 1.5 cm too high (inside the tolerance) | passed | - | - | 0.0197 | -0.214 / -0.021 | yes | True |
| mount 5 cm too high | refused | CAMERA_EXTRINSICS_MISMATCH | mount z 0.0495 (tolerance 0.02 m off) | 0.0547 | -0.214 / -0.021 | no | True |
| mount 5 cm too far forward | refused | CAMERA_EXTRINSICS_MISMATCH | mount x 0.0504 (tolerance 0.02 m off) | 0.0048 | -0.214 / -0.021 | no | True |
| mount tilted 3 degrees (pitch) | refused | CAMERA_EXTRINSICS_MISMATCH | mount rotation 3.0 (tolerance 1.0 deg off) | 0.0011 | -3.113 / -0.016 | no | True |
| mount tilted 3 degrees (roll) | refused | CAMERA_EXTRINSICS_MISMATCH | mount rotation 3.0 (tolerance 1.0 deg off) | 0.0043 | -0.215 / 2.979 | no | True |
