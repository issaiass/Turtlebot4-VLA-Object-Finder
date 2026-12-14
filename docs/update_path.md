# Updating the stack and undoing an update (plan task 27-U.1)

Status: written and exercised on 2026-12-08 on this machine (gateway rolled back and forward). Image signing (27-U.2) was added the same day: see the signing section below.

## What there is to update

Three images are built here and tagged `:local`: `vlm-workshop-ros` (simulation, application, gateway), `vlm-workshop-search`,
`vlm-workshop-audio`. The Ollama image is pulled at a pinned version. Mission data lives in Docker volumes
(`vlm-workshop-missions`, `vlm-workshop-agent-photos`, the Ollama models) and is not touched by an image update.

Building writes into the same `:local` tag, so **the previous image is lost unless it is tagged first**. That is the whole reason for
`scripts/runtime/update_images.sh`.

## Update

1. Gates on the source: `scripts/dev/lint.sh`, then the tests (`PYTHONPATH=src/vlm_nav python -m pytest -q src/vlm_nav/test`).
2. Keep what runs now: `scripts/runtime/update_images.sh snapshot` (prints the stamp, for example `20261208-123622`).
3. Build the service you changed: `docker compose -f compose.yaml -f compose.gpu.yaml --profile simulation --profile search build gateway`
   (the gateway, application and simulation share one image; the other two build from their own Dockerfiles).
4. Recreate only that service: `... up -d --no-deps gateway`. Static files and templates are inside the image, so a page change needs the
   build too.
5. Check: the service becomes `healthy` (`docker compose ps`), the page loads, and `GET /api/status` answers.

What a recreate costs, by service:

| Service | Effect of recreating it |
|---|---|
| gateway | Sessions end (log in again); a running mission is cancelled by the process ending; about 30 to 60 s until it answers |
| application | The robot's start position becomes unconfirmed (confirm it on the page); the navigation stack restarts (about 1 to 2 minutes) |
| simulation | The simulated world restarts, the robot goes back to its start pose; the application should be restarted after it |
| inference | The model reloads into the GPU (minutes) |

Do not update while a mission runs.

**Update the gateway and the application together when the envelope or another message between them changes.** On 2026-12-08 a new `acceleration` section in
`envelope.yaml` was served by the new application to the old gateway, which refused the unknown key ("The agent cannot give its operating envelope") until the gateway
was recreated from the same image. The page showed no mission and a notice about the sentence, not the cause; the gateway log or the 503 body had it.

## Undo

`scripts/runtime/update_images.sh rollback <stamp> <service>...` puts the snapshot back as `:local` and recreates the named services
without building. Example: `rollback 20261208-123622 gateway`. `list` shows the snapshots.
Roll forward again by building and recreating as in the update steps. Snapshots are tags, not copies: delete old ones with
`docker rmi vlm-workshop-ros:prev-<stamp>` when they are not needed.

The rollback was tried: after a gateway build that added `GET /api/config/changes`, `rollback` brought the previous image and that route
answered 404; a rebuild and recreate brought the route back. Data was not affected. One thing to know: a rollback retags *all* snapshot
images in the stamp, so services you did not name keep running the image they have until they are recreated.

## What is not covered

- Data format changes: no migration exists. A new version that changes the mission files would need its own note.
- The image build is not reproducible bit for bit (apt and pip fetch at build time); a snapshot is the way back, not a rebuild.
- Nothing here updates the host (Docker, the NVIDIA driver) or the `.env` file. `.env` changes are logged at the next gateway start
  (`config.jsonl`, `GET /api/config/changes`).

## Signed images (task 27-U.2, 2026-12-08)

**Decision and why.** The images are built and kept only in the local Docker store; nothing is pushed to a registry, so registry signing tools (cosign
with a registry, Docker Content Trust) have nothing to sign into. What is signed is a manifest of the image IDs, with the OpenSSH `ssh-keygen -Y sign`
(ed25519): nothing to install, one small public file to check against, and the same tool already on the machine. This protects against an image replaced or rebuilt
by anything other than a build you then sign.

- Key: `~/.config/vlm-release/id_ed25519` (private, outside the repository, mode 600; **set a passphrase**: `ssh-keygen -p -f`, see the README section "Image signing key"). The public
  half is `release/allowed_signers`, which is kept in the repository together with `release/images.manifest` and `.sig`.
- After a build you trust: `PYTHONPATH=src/vlm_nav python3 -m vlm_nav.image_signing sign --key ~/.config/vlm-release/id_ed25519`.
- Start with a check: `scripts/runtime/start_verified.sh` (exit 3 when an image was rebuilt after signing, 2 for a bad or missing signature, 4 for a missing image).
- Tested: valid, rebuilt image, missing image, edited manifest (matching IDs do not help), another key, no signature, wrong namespace (13 tests), and live on the three images.

**Not covered.** Plain `docker compose up` does not run the check; only the wrapper does. A person with the private key can sign anything. The manifest does not prove
the source code is safe, only that these image IDs are the ones you signed. The key is not backed up and a lost passphrase cannot be recovered: losing it means signing again with a new key and replacing `allowed_signers`.
