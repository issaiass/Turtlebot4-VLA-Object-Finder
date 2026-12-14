# Showcase posts: DRAFTS, not published. Nothing is posted without your approval.

Targets (owner's choice 2026-12-08: prepare both, publish neither): Open Robotics Discourse, and LinkedIn. Review these points before saying yes. Updated 2026-12-14 with the measured numbers and the Foxglove GIF.

**Status 2026-12-14:** the owner approved the text, chose **both** Discourse and LinkedIn, set the date to **29 January 2027**, gave the repository link (filled in below), said the repository is public, and asked me to tick the checklist (done below, on the owner's word). **Not posted yet:** the owner posts it.

## Approval checklist (tick or strike each)
- [x] Your name and any employer name appear only as you choose (the draft has none).
- [x] No PIN, token, address inside the LAN, or `.env` content in screenshots or video (the page shows 192.168.1.x in the address bar: crop it).
- [x] Faces: the simulator has none; do not film real people near a real robot.
- [x] Claims are limited to what `docs/validation.md` measured; the safety statement (`docs/safety.md`) is linked and says simulation only.
- [x] Licence: the repository licence and the NOTICE file are in the repository the post links to.
- [x] Where it is posted (Discourse, LinkedIn, both) and when: both, on 29 January 2027.

## Text (about 260 words)

**A TurtleBot 4 that finds things you name in plain language (simulation)**

I built a ROS 2 Jazzy simulation in which you type or say "find the red chair" (English or Spanish). A vision-language model running locally on Ollama looks through the
robot's camera and chooses one bounded action at a time (look, turn, go to a zone, finish); Nav2 does the driving, and a safety monitor and an operating envelope
(speed, acceleration, area, time) limit what the agent may do. The operator sees a map, the camera, and a report with photos, and can take over by hand with a deadman.

What I measured, not what I hope (all in simulation, numbers from `docs/validation.md`):
- 18 of 18 benchmark missions found the object within 0.5 m (6 scenarios, 3 trials each, run of 2026-12-05). Three trials per scenario do not make a success rate.
- Spanish and English voice: language recognised 40 of 40, word error 0 to 5.4% on synthetic speech.
- Depth from the simulated camera: within 2 mm square-on up to 7 m, up to 155 mm at 30 degrees.
- The model gets "left or right" of two objects right 84% of the time and "nearer or farther" 77%; a geometry rule on colour and depth gets 97% (116 of 120).
- A negative result too: offering the model depth tools made one scenario worse (9 of 10 without, 3 of 10 with), so they stay off.
What it is not: it is a simulation, not safety-certified, and not tested on a real robot yet.

Code, docs and the safety statement: https://github.com/issaiass/Turtlebot4-VLA-Object-Finder. Feedback welcome, especially on the safety envelope.

## Needed before posting
Ready: a 90-second GIF of a recorded mission played in Foxglove (`docs/media/foxglove_mission_demo.gif`, 1.2 MB) and the rosbag replay GIF (`docs/media/rosbag_replay.gif`).
Still yours: a clip of the tabbed page if you want one (left out for now), the repository link, and the go-ahead.


## LinkedIn version (about 120 words, less technical)

I built a TurtleBot 4 simulation that finds things you ask for in plain English or Spanish: "find the red chair." A vision-language model running locally looks through the
robot's camera and picks one small, bounded action at a time; Nav2 handles the driving, and a safety envelope limits speed, acceleration, area and time. A person can approve
each move, take over by hand, and read a report with photos afterwards. Faces in photos are blurred, and every change is logged.

All 18 benchmark missions found the object (3 trials in each of 6 scenarios, in simulation), and I also measured what does not work: giving the model depth tools made one scenario worse, so they stay off. It is a simulation, it is not safety-certified, and the write-ups are in the repository.

Code and docs: https://github.com/issaiass/Turtlebot4-VLA-Object-Finder. I would value feedback from people who work with real robots.

#ROS2 #Robotics #Nav2 #AIAgents

LinkedIn extras to decide: your name and role line, the video (up to 90 s, vertical crop for phones), whether to tag your employer (the draft does not), and whether the repository is public by then.

## Publication steps (when you approve)
1. Make the repository public or confirm that it is; check `LICENSE` and `NOTICE`.
2. Fill the numbers and the link; record the video; crop out the LAN address and any PIN.
3. You post it (I do not post for you).
