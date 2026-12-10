# Showcase posts: DRAFTS, not published. Nothing is posted without your approval.

Targets (owner's choice 2026-12-08: prepare both, publish neither): Open Robotics Discourse, and LinkedIn. Review these points before saying yes.

## Approval checklist (tick or strike each)
- [ ] Your name and any employer name appear only as you choose (the draft has none).
- [ ] No PIN, token, address inside the LAN, or `.env` content in screenshots or video (the page shows 192.168.1.x in the address bar: crop it).
- [ ] Faces: the simulator has none; do not film real people near a real robot.
- [ ] Claims are limited to what `docs/validation.md` measured; the safety statement (`docs/safety.md`) is linked and says simulation only.
- [ ] Licence: the repository licence and the NOTICE file are in the repository the post links to.
- [ ] Where it is posted (Discourse, LinkedIn, both) and when.

## Text (about 200 words)

**A TurtleBot 4 that finds things you name in plain language (simulation)**

I built a ROS 2 Jazzy simulation in which you type or say "find the red chair" (English or Spanish). A vision-language model running locally on Ollama looks through the
robot's camera and chooses one bounded action at a time (look, turn, go to a zone, finish); Nav2 does the driving, and a safety monitor and an operating envelope
(speed, acceleration, area, time) limit what the agent may do. The operator sees a map, the camera, and a report with photos, and can take over by hand with a deadman.

What I measured, not what I hope: [numbers from docs/validation.md and the benchmark table, to be filled in with your approval].
What it is not: it is a simulation, not safety-certified, and not tested on a real robot yet.

Code, docs and the safety statement: [repository link]. Feedback welcome, especially on the safety envelope.

## Needed before posting
A 90-second video (task 26-F.5 would give the Foxglove view too), the benchmark table pasted from the repository, and the repository link.


## LinkedIn version (about 120 words, less technical)

I built a TurtleBot 4 simulation that finds things you ask for in plain English or Spanish: "find the red chair." A vision-language model running locally looks through the
robot's camera and picks one small, bounded action at a time; Nav2 handles the driving, and a safety envelope limits speed, acceleration, area and time. A person can approve
each move, take over by hand, and read a report with photos afterwards. Faces in photos are blurred, and every change is logged.

It is a simulation, it is not safety-certified, and I measured its limits instead of guessing them (the write-ups are in the repository).

Code and docs: [repository link]. I would value feedback from people who work with real robots.

#ROS2 #Robotics #Nav2 #AIAgents

LinkedIn extras to decide: your name and role line, the video (up to 90 s, vertical crop for phones), whether to tag your employer (the draft does not), and whether the repository is public by then.

## Publication steps (when you approve)
1. Make the repository public or confirm that it is; check `LICENSE` and `NOTICE`.
2. Fill the numbers and the link; record the video; crop out the LAN address and any PIN.
3. You post it (I do not post for you).
