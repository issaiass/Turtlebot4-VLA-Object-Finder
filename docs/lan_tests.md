# Phone and second-PC tests on the LAN (plan epics 3 and 9)

Gateway: `https://192.168.1.185:8443`. Second PC: 192.168.1.200 (reachable by ping, 2 ms; no SSH, so nothing can be run on it from here).
**Status 2026-12-08:** `lan_check.py` passed on the second PC (see `docs/validation.md`). The browser steps on that PC, the CA install and the whole phone test were still open.
**Update 2026-12-14:** the owner ran the phone steps below with the stack up and reported that everything worked, including the replay and handoff of the Mission tab and the English and Spanish voice steps. **Not recorded**: the phone model, the browser, whether the certificate warned, the transcripts and the time they took. A second-PC browser check and the second PC's CA install were not part of that report.

## Second PC (about 5 minutes)

1. Copy `scripts/dev/lan_check.py` to it and run `python3 lan_check.py https://192.168.1.185:8443 <operator PIN>`.
   Expected: page 200 within 1 s, status without login 401, wrong PIN 401, login 200, `role=operator`, 10 status calls well under 0.5 s, plain http port refused.
2. Open the address in a browser. Note whether it warns about the certificate (the local CA from mkcert must be installed on that PC: see the README on the CA).
3. Sign in, open the Mission tab: camera image updates, map draws, and the chat accepts a sentence (do not press Run).
4. Optional, with approval: from the page, run "find the orange cone" and watch the map follow the robot.

## Phone

1. Same Wi-Fi as the robot PC. Open the address, install the CA on the phone if the browser warns.
2. Sign in, check the layout at phone width: tabs reachable, Stop button visible, map pans by finger, *Drive by hand* works with a held finger and stops when released or the screen locks.
3. Voice: allow the microphone, say "find the red chair" in English and Spanish; the sentence appears in the chat (browser capture, task 3).

## Record

Add a dated section to `docs/validation.md`: device, browser, what worked, what did not, and the numbers `lan_check.py` printed.
