"""With the two-sighting setting on, the loop drives to get the second sighting from a place apart."""
from vlm_nav.agent_client import RemoteAgentExecutor
from vlm_nav.agent_loop import AgentLoop


class Robot:
    """One object at `thing`; the camera reports it from within 4 m."""

    confirm_sightings = second_views = True

    def __init__(self, thing=(1.5, 0.0), seen_from_second=True):
        self.thing, self.seen_from_second = thing, seen_from_second
        self.pose = (0.0, 0.0)
        self.drives, self.faced, self.avoided = [], [], []
        self.world = type("World", (), {"zones": {}})()

    def stop_requested(self):
        return False

    def look(self, label, attributes):
        if self.drives and not self.seen_from_second:
            return []
        return [{"label": label, "x": self.thing[0], "y": self.thing[1], "attributes": []}]

    def navigate(self, target):
        self.drives.append(target)
        self.pose = target
        return True

    def second_view(self, spot, avoid=()):
        self.avoided.append(list(avoid))
        return (spot[0], spot[1] + 1.6) if len(avoid) < 2 else (spot[0] + 1.6, spot[1])

    def face(self, spot):
        self.faced.append((self.pose, spot))
        return True


def test_the_gateway_executor_requires_two_sightings_only_when_asked():
    plain = RemoteAgentExecutor(base_url="http://127.0.0.1:9", token="token")
    assert (plain.confirm_sightings, plain.second_views) == (False, False)
    asked = RemoteAgentExecutor(base_url="http://127.0.0.1:9", token="token", two_sightings=True)
    assert (asked.confirm_sightings, asked.second_views) == (True, True)


def test_without_the_setting_the_loop_drives_to_no_second_view():
    robot = Robot()
    robot.second_views = False
    loop = AgentLoop(robot, ["red chair"])
    assert loop._look() == "no target in view"
    assert robot.drives == []


def test_one_sighting_is_not_stored_until_it_is_seen_from_a_second_place():
    robot = Robot()
    loop = AgentLoop(robot, ["red chair"])
    outcome = loop._look()
    assert robot.drives == [(1.5, 1.6)]
    assert robot.faced == [((1.5, 1.6), (1.5, 0.0))]  # turned toward the sighting before looking
    assert "red chair in view at (1.5, 0.0)" in outcome
    assert "red chair" in loop.pending


def test_a_sighting_not_seen_again_is_not_stored_and_is_not_driven_around_twice():
    robot = Robot(seen_from_second=False)
    loop = AgentLoop(robot, ["red chair"])
    assert loop._look().startswith("no target in view")
    assert not loop.pending
    assert robot.drives == [(1.5, 1.6), (3.1, 0.0)]  # two places tried, then the search goes on
    assert robot.avoided == [[(0.0, 0.0)], [(0.0, 0.0), (1.5, 1.6)]]  # never back to a place already looked from
    robot.drives, robot.pose = [], (0.0, 0.0)
    assert loop._look() == "no target in view"
    assert robot.drives == []


def test_a_second_place_that_does_not_confirm_is_followed_by_another():
    robot = Robot()
    robot.look = lambda label, attributes: (
        [] if robot.pose == (1.5, 1.6) else [{"label": label, "x": 1.5, "y": 0.0, "attributes": []}]
    )
    loop = AgentLoop(robot, ["red chair"])
    assert "red chair in view at (1.5, 0.0)" in loop._look()
    assert robot.drives == [(1.5, 1.6), (3.1, 0.0)]
