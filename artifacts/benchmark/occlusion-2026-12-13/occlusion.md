## Real labelled frames (26: 11 with a red chair, 15 without)

| Partly-hidden threshold | TP | FP | FN | TN | Precision | Recall |
|---|---|---|---|---|---|---|
| 0.05 | 6 | 0 | 5 | 15 | 1.0 | 0.55 |
| 0.15 | 6 | 0 | 5 | 15 | 1.0 | 0.55 |
| 0.3 | 6 | 0 | 5 | 15 | 1.0 | 0.55 |
| 0.6 | 6 | 0 | 5 | 15 | 1.0 | 0.55 |
| 1.01 | 6 | 0 | 5 | 15 | 1.0 | 0.55 |

## Synthetic frames (560, simulator truth; right = within 0.5 m of the chair)

| Partly-hidden threshold | Accepted right | Accepted wrong | Refused as hidden | Not reached |
|---|---|---|---|---|
| 0.05 | 110 | 1 | 28 | 421 |
| 0.15 | 110 | 1 | 28 | 421 |
| 0.3 | 110 | 6 | 23 | 421 |
| 0.6 | 110 | 13 | 15 | 422 |
| 1.01 | 110 | 26 | 0 | 424 |

Where the synthetic frames stop (detect, then identity check), by share of the chair visible:

| Visible share | Frames | Not found | Not confirmed as a chair | Reached the depth step |
|---|---|---|---|---|
| 0.0 to 0.05 | 85 | 78 | 7 | 0 |
| 0.05 to 0.25 | 81 | 29 | 52 | 0 |
| 0.25 to 0.5 | 141 | 43 | 77 | 20 |
| 0.5 to 0.75 | 96 | 1 | 44 | 51 |
| 0.75 to 0.95 | 146 | 6 | 71 | 69 |
| 0.95 to 1.01 | 11 | 0 | 0 | 11 |
