# Depth tools against known distances (simulation)

Robot at [-3.0, -1.0, 90.0], panel and low box (0.4 x 0.4 x 0.25 m) at the camera distances below. All 56 clearance answers matched whether the object is nearer than the asked length (a mismatch would be marked WRONG).

| Object | True distance (m) | measure_distance error (mm) | clearance 0.5 / 1 / 2 / 3 m |
|---|---|---|---|
| panel | 0.6 | -1.8 | free / blocked 0.54 / blocked 0.54 / blocked 0.54 |
| panel | 1 | -1.8 | free / blocked 0.94 / blocked 0.94 / blocked 0.94 |
| panel | 1.5 | -1.8 | free / free / blocked 1.44 / blocked 1.44 |
| panel | 2 | -1.7 | free / free / blocked 1.94 / blocked 1.94 |
| panel | 3 | -1.7 | free / free / free / blocked 2.94 |
| panel | 4 | -1.6 | free / free / free / free |
| panel | 6 | -1.4 | free / free / free / free |
| low box | 0.6 | -1.9 | free / blocked 0.54 / blocked 0.54 / blocked 0.54 |
| low box | 1 | -1.9 | free / blocked 0.94 / blocked 0.94 / blocked 0.94 |
| low box | 1.5 | -1.9 | free / free / blocked 1.44 / blocked 1.44 |
| low box | 2 | -1.9 | free / free / blocked 1.94 / blocked 1.94 |
| low box | 3 | -1.9 | free / free / free / blocked 2.94 |
| low box | 4 | -1.9 | free / free / free / free |
| low box | 6 | none (not seen above the floor line) | free / free / free / free |
