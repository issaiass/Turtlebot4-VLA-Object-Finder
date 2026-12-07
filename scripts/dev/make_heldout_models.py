#!/usr/bin/env python3
"""Write the held-out simulation objects (plan task 36-D.1) to src/vlm_nav_sim/worlds/heldout/.

Each object is made of boxes, cylinders and spheres, so there is no third-party model and no licence to check.
Every object has a decoy: a different thing with a similar colour or shape. None of them is in perception.CLASS_GROUPS
(the decoy of the tire is a drum and the decoy of the cable reel is a barrel, which are).

    python3 scripts/dev/make_heldout_models.py
"""

from pathlib import Path

OUT = Path(__file__).resolve().parents[2] / "src" / "vlm_nav_sim" / "worlds" / "heldout"
RED, DARK, BLUE = (0.8, 0.05, 0.05), (0.08, 0.08, 0.08), (0.1, 0.2, 0.8)
GREY, WOOD, YELLOW, WHITE = (0.6, 0.6, 0.62), (0.55, 0.36, 0.17), (0.9, 0.75, 0.05), (0.95, 0.95, 0.95)
FACE_X = 1.5708  # a cylinder turned about y: its round face looks along x, toward a robot that looks along +x


def part(name, shape, size, pose, colour):
    """One collision and one visual. `shape` is box (x, y, z), cylinder (radius, length) or sphere (radius)."""
    shapes = {"box": "<box><size>%s %s %s</size></box>",
              "cylinder": "<cylinder><radius>%s</radius><length>%s</length></cylinder>",
              "sphere": "<sphere><radius>%s</radius></sphere>"}
    geometry = shapes[shape] % tuple(size)
    place = "<pose>%s</pose>" % " ".join(str(v) for v in pose)
    rgb = " ".join(map(str, colour))
    paint = f"<material><ambient>{rgb} 1</ambient><diffuse>{rgb} 1</diffuse></material>"
    return (f'      <collision name="{name}">{place}<geometry>{geometry}</geometry></collision>\n'
            f'      <visual name="{name}">{place}<geometry>{geometry}</geometry>{paint}</visual>\n')


def model(name, parts):
    return ('<?xml version="1.0" encoding="utf-8"?>\n<sdf version="1.9">\n'
            f'  <model name="heldout_{name}">\n    <static>true</static>\n'
            f'    <link name="body">\n{"".join(parts)}    </link>\n  </model>\n</sdf>\n')


MODELS = {
    # a red toolbox: low box, dark handle, grey latch
    "toolbox": [part("body", "box", (0.5, 0.22, 0.22), (0, 0, 0.11, 0, 0, 0), RED),
                part("lid", "box", (0.52, 0.24, 0.04), (0, 0, 0.24, 0, 0, 0), RED),
                part("handle_bar", "box", (0.3, 0.03, 0.03), (0, 0, 0.36, 0, 0, 0), DARK),
                part("handle_l", "box", (0.03, 0.03, 0.12), (-0.15, 0, 0.3, 0, 0, 0), DARK),
                part("handle_r", "box", (0.03, 0.03, 0.12), (0.15, 0, 0.3, 0, 0, 0), DARK),
                part("latch", "box", (0.06, 0.02, 0.05), (0, 0.115, 0.2, 0, 0, 0), GREY)],
    # decoy: a plain red storage box of the same colour, no handle
    "red_storage_box": [part("body", "box", (0.5, 0.3, 0.3), (0, 0, 0.15, 0, 0, 0), RED)],
    # a step ladder: two leaning rails and four rungs
    "ladder": [part("rail_l", "box", (0.05, 0.05, 1.0), (-0.24, 0, 0.5, 0, 0.12, 0), GREY),
               part("rail_r", "box", (0.05, 0.05, 1.0), (0.24, 0, 0.5, 0, 0.12, 0), GREY)] + [
               part(f"rung_{i}", "box", (0.48, 0.04, 0.04), (0, 0, 0.2 + 0.2 * i, 0, 0, 0), GREY) for i in range(4)],
    # decoy: a yellow sawhorse (a beam on four legs), also tall and thin-legged
    "sawhorse": [part("beam", "box", (0.9, 0.08, 0.08), (0, 0, 0.6, 0, 0, 0), YELLOW)] + [
                 part(f"leg_{i}", "box", (0.05, 0.05, 0.6), (x, y, 0.3, 0, 0, 0), YELLOW)
                 for i, (x, y) in enumerate(((-0.4, -0.12), (-0.4, 0.12), (0.4, -0.12), (0.4, 0.12)))],
    # a blue backpack: body, front pocket, two straps
    "backpack": [part("body", "box", (0.32, 0.18, 0.45), (0, 0, 0.225, 0, 0, 0), BLUE),
                 part("pocket", "box", (0.26, 0.07, 0.2), (0, 0.12, 0.14, 0, 0, 0), (0.05, 0.12, 0.55)),
                 part("top", "sphere", (0.09,), (0, 0, 0.46, 0, 0, 0), BLUE),
                 part("strap_l", "box", (0.04, 0.02, 0.3), (-0.1, -0.1, 0.25, 0, 0, 0), DARK),
                 part("strap_r", "box", (0.04, 0.02, 0.3), (0.1, -0.1, 0.25, 0, 0, 0), DARK)],
    # decoy: a blue duffel bag lying down (same colour, a different shape)
    "blue_duffel": [part("bag", "cylinder", (0.14, 0.55), (0, 0, 0.14, 1.5708, 0, 0), BLUE)],
    # a red stop sign on a grey pole
    "stop_sign": [part("pole", "cylinder", (0.025, 1.0), (0, 0, 0.5, 0, 0, 0), GREY),
                  part("face", "cylinder", (0.22, 0.03), (0, 0, 0.85, 0, FACE_X, 0), RED),
                  part("band", "cylinder", (0.16, 0.035), (-0.035, 0, 0.85, 0, FACE_X, 0), WHITE),
                  part("base", "cylinder", (0.18, 0.04), (0, 0, 0.02, 0, 0, 0), DARK)],
    # decoy: the same shape in blue (a mandatory-direction sign)
    "blue_round_sign": [part("pole", "cylinder", (0.025, 1.0), (0, 0, 0.5, 0, 0, 0), GREY),
                        part("face", "cylinder", (0.22, 0.03), (0, 0, 0.85, 0, FACE_X, 0), BLUE),
                        part("base", "cylinder", (0.18, 0.04), (0, 0, 0.02, 0, 0, 0), DARK)],
    # a tire standing on its edge, with a grey hub
    "tire": [part("tread", "cylinder", (0.36, 0.22), (0, 0, 0.36, 0, FACE_X, 0), DARK),
             part("hub", "cylinder", (0.16, 0.24), (0, 0, 0.36, 0, FACE_X, 0), GREY)],
    # decoy: a black drum (the same colour, round, upright)
    "black_drum": [part("body", "cylinder", (0.25, 0.55), (0, 0, 0.275, 0, 0, 0), DARK)],
    # a wooden cable reel: two discs and a core, on its side
    "cable_reel": [part("disc_a", "cylinder", (0.4, 0.04), (-0.2, 0, 0.4, 0, FACE_X, 0), WOOD),
                   part("disc_b", "cylinder", (0.4, 0.04), (0.2, 0, 0.4, 0, FACE_X, 0), WOOD),
                   part("core", "cylinder", (0.15, 0.4), (0, 0, 0.4, 0, FACE_X, 0), (0.25, 0.2, 0.15))],
    # decoy: a brown barrel
    "brown_barrel": [part("body", "cylinder", (0.28, 0.8), (0, 0, 0.4, 0, 0, 0), WOOD)],
}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, parts in MODELS.items():
        (OUT / f"{name}.sdf").write_text(model(name, parts), encoding="utf-8")
    print(f"{len(MODELS)} models in {OUT}")


if __name__ == "__main__":
    main()
