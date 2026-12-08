# Privacy of camera data (plan tasks 27-P.1, 27-P.2, 27-P.3)

Status: built and tested 2026-12-08 with mock data and the simulator photos (which contain no people).

## Who can see photos

| Who | Photos on the Photos page and in a mission | Original (unblurred) photo | Reports (PDF) |
|---|---|---|---|
| Operator (PIN) | yes, faces blurred | yes, with `?faces=show` on the photo URL | yes, faces blurred in new reports |
| Reviewer (`REVIEWER_PIN_HASH`) | yes, faces blurred (read only) | no: the request is served blurred | yes, as the operator |
| Anyone without a session | no (401) | no | no |
| The robot PC's disk, Docker volumes | everything, unblurred | yes | yes |

The gateway is reachable only from the local network, with the PIN and TLS. The files on disk are never changed; the blur is
applied to the copy that is sent or put in a report. A person with access to the machine or the volumes sees the originals.

## Face blur (27-P.2)

- Detector: OpenCV's frontal-face Haar cascade (`vlm_nav/data/haarcascade_frontalface_default.xml`, Intel licence, see `NOTICE`),
  with 4 neighbours and a minimum face of 20 px. Each detected box is grown by 35 percent, pixelated and blurred.
- Where: every photo sent by `/api/photos/file/...` and every photo put into a new report. The report says how many faces were
  blurred and that the printed SHA-256 is of the original photo.
- Fail closed: a photo that cannot be read as an image is not sent. If the detector cannot load, the request fails; nothing is sent unblurred.
- Off switch: `BLUR_FACES=0` in `.env` (not recommended).
- **Limits.** A frontal cascade misses faces turned away, far away, small, or in poor light, and it also fires on non-faces. On
  the 67 simulator photos sampled (no people in the scene) it fired on 6 (9 percent) with the chosen setting, so some wall or
  shelf areas are blurred for nothing. Recall on real faces was not measured: there is no labelled set of real faces in the
  project. Treat the blur as a safeguard, not a guarantee. Reports made before 2026-12-08 still hold unblurred photos until
  retention removes them.
- The navigator page's live camera view and the agent's own model input are not blurred (the VLM must see the scene).

## Retention (27-P.1)

`RETENTION_DAYS` (default 30; 0 keeps everything). A job inside the gateway (mission store) and one inside the application
container (robot photos) deletes files older than that, judged by the file's modification time, every 6 hours.

| Where | What is deleted | What is kept |
|---|---|---|
| Mission store | `photos/*.png,json`, `reports/*.pdf`, `journal/*.jsonl`, `records/*.json`, `traces/*.jsonl` | `audit.jsonl`, `settings.json`, `runs.sqlite`, `benchmarks/` |
| Robot photos | `*.png,json` and `diagnostics/*.png,json,jsonl` | |

Only the listed folders and file kinds are looked at; links are never followed. The run index (`runs.sqlite`) may keep rows whose
photos are gone; the page shows them without an image. The audit log is kept because it holds no camera data (see section 27.1).
Manual run: `python3 -m vlm_nav.retention /data` shows what would go; add `--apply` to delete; `--robot` for the photo folder.

The first deployment found nothing older than 30 days, so nothing was deleted by it.
