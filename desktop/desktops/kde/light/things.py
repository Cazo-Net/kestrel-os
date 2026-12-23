"""What the other pictures of light show: a radar, a globe, a vault and more, each drawn in space with threads of light."""
import numpy as np

DENSITY = 2500          # points of light on one length of a thread
UP = np.array([0., 0, 1])


def unit(vector):
    vector = np.asarray(vector, float)
    return vector / np.linalg.norm(vector)


class Draft:
    """Collects threads and points of light."""

    def __init__(self, seed):
        self.random = np.random.default_rng(seed)
        self.points, self.lights = [], []

    def dots(self, points, light):
        points = np.atleast_2d(np.asarray(points, float))
        self.points.append(points)
        self.lights.append(np.broadcast_to(light, len(points)).astype(float))

    def thread(self, corners, light, fine=1.):
        """A line through these corners. Its light is one value, or one for each corner."""
        corners = np.asarray(corners, float)
        way = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(corners, axis=0), axis=1))])
        at = np.linspace(0, way[-1], max(2, int(way[-1] * DENSITY * fine)))
        values = np.interp(at, way, light) if np.ndim(light) else light
        self.dots(np.column_stack([np.interp(at, way, corners[:, k]) for k in range(3)]), values)

    def circle(self, at, radius, light, across=(1, 0, 0), up=(0, 1, 0), start=0., end=2 * np.pi):
        angle = np.linspace(start, end, max(8, int(abs(end - start) * 40)))[:, None]
        self.thread(np.asarray(at) + radius * (np.cos(angle) * across + np.sin(angle) * up), light)

    def star(self, at, size, light):
        """A small bright ball."""
        self.dots(np.asarray(at) + self.random.normal(0, size / 2.4, (260, 3)), light)

    def arc(self, a, b, height, light):
        """A thread from a to b that rises between them."""
        way = np.linspace(0, 1, 60)[:, None]
        self.thread(np.asarray(a) * (1 - way) + np.asarray(b) * way + UP * height * 4 * way * (1 - way), light)


def radar(d):
    """Finds what is in a network: a beam goes round and lights up what it meets."""
    middle = np.array([.12, .1, 0])
    for radius, light in ((1.5, .10), (1.12, .16), (.74, .2), (.37, .2)):
        d.circle(middle, radius, light)
    for k in range(96):
        angle = k * np.pi / 48
        way = np.array([np.cos(angle), np.sin(angle), 0])
        d.thread([middle + way * 1.12, middle + way * (1.2 if k % 8 == 0 else 1.155)], .22)
    beam = np.linspace(0, 1, 150)
    for part in beam:
        angle = 2.5 + part * 1.15
        d.thread([middle, middle + np.array([np.cos(angle), np.sin(angle), 0]) * 1.5], [.012 * (1 - part) ** 1.5, .075 * (1 - part) ** 1.5], .8)
    d.thread([middle, middle + np.array([np.cos(2.5), np.sin(2.5), 0]) * 1.5], [.2, .5])
    for height in (.28, .56, .78):      # a dome of thin lines
        d.circle(middle + UP * height, np.sqrt(max(0, .81 ** 2 - height ** 2)), .05)
    for k in range(9):
        side = np.array([np.cos(k * np.pi / 9), np.sin(k * np.pi / 9), 0])
        d.circle(middle, .81, .035, side, UP, 0, np.pi)
    found = [(.62, 2.2, .34), (1.0, 2.75, .2), (.5, 3.5, .5), (.95, 4.1, .26), (.72, 5.0, .42), (1.05, 5.6, .3), (.5, .4, .3), (.95, 1.2, .46), (.18, 4.6, .74)]
    places = [middle + np.array([r * np.cos(a), r * np.sin(a), z]) for r, a, z in found]
    for place in places:
        foot = place * (1, 1, 0)
        d.thread([foot, place], [.04, .22])
        d.circle(foot, .045, .16)
        d.star(place, .03, .8)
        d.circle(place, .06, .16)
    for a, b in ((8, 0), (8, 2), (8, 4), (8, 6), (8, 7), (0, 1), (2, 3), (4, 5)):
        d.arc(places[a], places[b], .08, .13)


def globe(d):
    """Everything that a company shows to the internet."""
    middle, size = np.array([.2, 0, .54]), .47
    n = np.arange(5200)
    z = 1 - 2 * (n + .5) / len(n)
    turn = n * np.pi * (3 - np.sqrt(5))
    ground = np.column_stack([np.sqrt(1 - z * z) * np.cos(turn), np.sqrt(1 - z * z) * np.sin(turn), z])
    waves = np.sin(3.1 * ground[:, 0] + 1.3) + np.sin(4.3 * ground[:, 2] + 2.2 * ground[:, 1]) + np.sin(5.2 * ground[:, 1] - .6)
    front = np.clip(.5 - ground[:, 1] * .75, .10, 1)
    d.dots(np.repeat(middle + ground * size, 5, 0) + d.random.normal(0, .0016, (len(n) * 5, 3)), np.repeat(np.where(waves > .35, .75, .09) * front, 5))
    for k in range(12):
        side = np.array([np.cos(k * np.pi / 12 + .1), np.sin(k * np.pi / 12 + .1), 0])
        d.circle(middle, size, .03, side, UP)
    for k in range(-4, 5):
        d.circle(middle + UP * size * np.sin(k * .32), size * np.cos(k * .32), .034)
    rim = unit([1, 0, 0]), unit([0, .29, .96])
    d.circle(middle, size * 1.005, .17, *rim)
    spots = [unit(v) for v in ((-.5, -.75, .45), (.3, -.9, .3), (.75, -.55, -.1), (-.1, -.85, -.45), (-.8, -.5, -.05), (.45, -.55, .75), (-.35, -.5, .85), (.6, -.6, -.6))]
    for spot in spots:
        d.star(middle + spot * size, .02, .75)
        d.circle(middle + spot * size * 1.01, .045, .2, unit(np.cross(spot, UP)), unit(np.cross(spot, np.cross(spot, UP))))
    way = np.linspace(0, 1, 60)[:, None]
    for a, b in ((0, 1), (1, 2), (0, 4), (3, 2), (5, 0), (6, 1), (3, 4), (7, 1), (5, 2), (6, 4)):
        path = spots[a] * (1 - way) + spots[b] * way
        path = path / np.linalg.norm(path, axis=1)[:, None] * (1 + .34 * way * (1 - way) * 4 * .8)
        d.thread(middle + path * size, .22)
    for radius, tilt, light in ((.66, .32, .15), (.80, -.2, .10)):
        d.circle(middle, radius, light, (1, 0, 0), (0, np.cos(tilt), np.sin(tilt)))
    for radius, light in ((1.5, .06), (1.05, .09), (.6, .12)):
        d.circle((.2, 0, 0), radius, light)


def vault(d):
    """A round door that nobody opens without the key."""
    middle, facing = np.array([.2, 0, .55]), unit([-.42, -.9, .06])
    across = unit(np.cross(facing, UP))
    up = np.cross(across, facing)

    def ring(radius, light, depth=0., **how):
        d.circle(middle + facing * depth, radius, light, across, up, **how)

    def spot(radius, angle, depth=0.):
        return middle + facing * depth + radius * (np.cos(angle) * across + np.sin(angle) * up)
    for depth, light in ((-.17, .08), (-.12, .13), (-.06, .13), (0, .3)):
        ring(.5, light, depth)
    for k in range(72):
        angle = k * np.pi / 36
        d.thread([spot(.5, angle), spot(.5, angle, -.17)], [.12, .02])
        d.thread([spot(.44, angle), spot(.47 if k % 6 else .485, angle)], .26)
    for radius, light in ((.43, .24), (.415, .08), (.27, .2), (.255, .08), (.10, .3), (.07, .12)):
        ring(radius, light, .01)
    for k in range(12):
        angle = k * np.pi / 6 + .13
        d.circle(spot(.345, angle, .015), .032, .22, across, up)
        d.circle(spot(.345, angle, .015), .016, .12, across, up)
    for depth, light in ((.03, .12), (.10, .34)):       # the wheel in front of it
        ring(.2, light, depth)
    for k in range(5):
        angle = k * 2 * np.pi / 5 + .5
        side = np.array([-np.sin(angle), np.cos(angle)]) * .013
        for sign in (-1, 1):
            shift = (across * side[0] + up * side[1]) * sign
            d.thread([spot(.06, angle, .10) + shift, spot(.27, angle, .10) + shift], [.4, .26])
        d.star(spot(.28, angle, .10), .024, .6)
    ring(.06, .5, .10)
    d.star(middle + facing * .1, .03, .6)
    for start, end, radius, light in ((.3, 1.5, .56, .3), (2.0, 2.5, .56, .22), (3.2, 5.0, .56, .24), (.8, 2.9, .62, .12), (3.9, 6.0, .62, .10)):
        ring(radius, light, -.05, start=start, end=end)
    for radius, light in ((1.5, .06), (1.02, .1), (.6, .13)):
        d.circle((.2, 0, 0), radius, light)


def stack(d):
    """Copies, one on the other, and more of them on their way."""
    middle, size = np.array([.24, 0, 0]), .42
    for level, light in ((.14, .9), (.43, 1), (.72, 1.1)):
        top, low = middle + UP * (level + .16), middle + UP * level
        d.circle(top, size, .3 * light)
        d.circle(low, size, .17 * light)
        for radius, part in ((.36, .10), (.28, .07), (.19, .09), (.08, .16)):
            d.circle(top, radius, part * light)
        for k in range(120):
            side = np.array([np.cos(k * np.pi / 60), np.sin(k * np.pi / 60), 0]) * size
            d.thread([top + side, low + side], [.10 * light, .02 * light] if side[1] < .1 else .015)
        for k in range(4):      # small lamps at the front
            angle = -2.05 + k * .13
            lamp = low + np.array([np.cos(angle), np.sin(angle), 0]) * size * 1.005 + UP * .08
            d.star(lamp, .018, .8 if k < 3 else .3)
    for k in range(34):
        level = (.14, .43, .72)[k % 3] + d.random.uniform(.03, .13)
        end = middle + np.array([-size * .97, d.random.uniform(-.14, .14), level])
        start = np.array([-1.9, d.random.uniform(-.7, .7), level + d.random.uniform(-.5, .5)])
        way = np.linspace(0, 1, 50)[:, None]
        soft = way * way * (3 - 2 * way)
        path = np.column_stack([start[0] + (end[0] - start[0]) * way[:, 0], (start + (end - start) * soft)[:, 1:]])
        d.thread(path, .02 + .12 * way[:, 0] ** 2)
        for at in d.random.random(2):
            d.star(path[int(at * 49)], .011, .3 * at + .08)
    for radius, light in ((1.5, .06), (1.05, .1), (.66, .14)):
        d.circle(middle, radius, light)


def shield(d):
    """What keeps others out."""
    middle, yaw = np.array([.22, 0, .56]), -.42
    across, near = np.array([np.cos(yaw), np.sin(yaw), 0]), np.array([np.sin(yaw), -np.cos(yaw), 0])
    half = [(0, .44), (.12, .40), (.24, .355), (.36, .345), (.375, .12), (.34, -.08), (.25, -.26), (.12, -.41), (0, -.5)]
    side = np.array(half)
    way = np.linspace(0, len(side) - 1, 160)
    flat = np.column_stack([np.interp(way, range(len(side)), side[:, k]) for k in (0, 1)])
    kernel = np.ones(13) / 13
    for k in (0, 1):
        flat[6:-6, k] = np.convolve(flat[:, k], kernel, "valid")
    whole = np.vstack([flat, flat[::-1] * (-1, 1)])

    def layer(scale, depth, light):
        d.thread(middle + whole[:, :1] * scale * across + whole[:, 1:] * scale * UP + near * depth, light)
    layer(1.06, -.02, .16)
    layer(1, .0, .42)
    for k in range(1, 22):
        scale = 1 - k * .043
        layer(scale, .2 * (1 - scale ** 2), .10 if k % 5 else .2)
    for k in range(0, len(whole), 8):
        point = whole[k]
        line = [middle + point[0] * s * across + point[1] * s * UP + near * .2 * (1 - s * s) for s in np.linspace(1, .1, 14)]
        d.thread(line, .035)
    tick = [(-.13, .02), (-.035, -.085), (.16, .13)]
    for lift in np.linspace(-.012, .012, 5):
        d.thread([middle + x * across + (z + lift) * UP + near * .225 for x, z in tick], .5)
    for radius, light in ((1.5, .06), (1.02, .1), (.62, .15), (.3, .12)):
        d.circle((.22, 0, 0), radius, light)


def chip(d):
    """The part of a computer that draws its pictures."""
    middle, turn, lean = np.array([.24, .05, .40]), .66, .34
    across = np.array([np.cos(turn), np.sin(turn) * np.cos(lean), np.sin(turn) * np.sin(lean)])
    away = np.array([-np.sin(turn), np.cos(turn) * np.cos(lean), np.cos(turn) * np.sin(lean)])
    up = np.cross(across, away)

    def at(x, y, z=0.):
        return middle + across * x + away * y + up * z

    def square(size, light, z=0., notch=0.):
        c = notch
        d.thread([at(*p, z) for p in ((-size, -size), (size - c, -size), (size, -size + c), (size, size), (-size, size), (-size, -size))], light)
    for size, light, z in ((.36, .24, 0), (.36, .12, -.05), (.345, .08, 0), (.24, .2, .02), (.19, .5, .05), (.182, .14, .05)):
        square(size, light, z, .06 if size > .3 else 0)
    for corner in ((-.36, -.36), (.36, .36), (-.36, .36), (.36, -.30)):
        d.thread([at(*corner), at(*corner, -.05)], .16)
    for k in np.linspace(-.182, .182, 12)[1:-1]:
        d.thread([at(k, -.182, .05), at(k, .182, .05)], .10)
        d.thread([at(-.182, k, .05), at(.182, k, .05)], .10)
    for _ in range(26):
        x, y = d.random.integers(0, 11, 2) * .0331 - .1655
        d.star(at(x, y, .05), .02, d.random.uniform(.1, .7))
    for side in range(4):
        cos, sin = ((1, 0), (0, 1), (-1, 0), (0, -1))[side]
        for k in range(15):
            along = (k - 7) * .045
            bend, far = .05 + abs(k - 7) * .022, .55 + d.random.uniform(0, .5)
            spread = along + np.sign(along) * bend * 1.4
            path = [(.25, along), (.36, along), (.42 + bend * .3, along), (.42 + bend * 1.7, spread), (far + bend, spread)]
            corners = [at(x * cos - y * sin, x * sin + y * cos, 0 if x < .3 else -.05) for x, y in path]
            d.thread(corners, [.06, .2, .17, .12, .02])
            if k % 3 == 0:
                d.star(corners[-1], .016, .3)
    for radius, light in ((1.6, .05), (1.1, .08), (.7, .10)):
        d.circle((.24, .05, 0), radius, light)


def pad(d):
    """For games."""
    middle, yaw, lean = np.array([.22, 0, .52]), .36, .52
    across = np.array([np.cos(yaw), np.sin(yaw), 0])
    back = np.array([-np.sin(yaw), np.cos(yaw), 0])
    up = np.cos(lean) * UP + np.sin(lean) * back
    out = -np.cross(across, up) if np.cross(across, up)[1] > 0 else np.cross(across, up)
    half = np.array([(0, .185), (.10, .185), (.19, .215), (.30, .225), (.40, .18), (.47, .05), (.525, -.11), (.545, -.24), (.50, -.325), (.425, -.315),
                     (.35, -.21), (.275, -.125), (.17, -.105), (0, -.105)])
    way = np.linspace(0, len(half) - 1, 260)
    flat = np.column_stack([np.interp(way, range(len(half)), half[:, k]) for k in (0, 1)])
    kernel = np.ones(25) / 25
    for k in (0, 1):
        flat[12:-12, k] = np.convolve(flat[:, k], kernel, "valid")
    whole = np.vstack([flat, flat[::-1] * (-1, 1)])

    def at(x, z, depth=0.):
        return middle + across * x + up * z + out * depth

    def layer(scale, depth, light):
        centre = np.array([0, .03])
        shape = centre + (whole - centre) * scale
        d.thread([at(x, z, depth) for x, z in shape], light)
    for scale, depth, light in ((1, -.07, .10), (1.03, -.035, .10), (1.04, 0, .2), (1.02, .035, .2), (.975, .06, .4), (.93, .066, .12), (.86, .07, .07), (.77, .072, .05)):
        layer(scale, depth, light)
    for k in range(0, len(whole), 9):
        x, z = whole[k]
        d.thread([at(x, z, -.07), at(x * 1.04, .03 + (z - .03) * 1.04, 0), at(x * .975, .03 + (z - .03) * .975, .06)], .05)

    def round_part(x, z, sizes, depth=.075):
        for radius, light in sizes:
            d.circle(at(x, z, depth), radius, light, across, up)
    for x, z in ((-.285, .085), (.145, -.02)):
        round_part(x, z, ((.082, .2), (.076, .08)))
        round_part(x, z, ((.056, .42), (.048, .14), (.02, .12)), .12)
    cross = [(-.022, .07), (.022, .07), (.022, .022), (.07, .022), (.07, -.022), (.022, -.022), (.022, -.07), (-.022, -.07), (-.022, -.022), (-.07, -.022), (-.07, .022), (-.022, .022), (-.022, .07)]
    d.thread([at(-.145 + x, -.02 + z, .085) for x, z in cross], .36)
    round_part(-.145, -.02, ((.095, .09),))
    for x, z in ((0, .052), (.052, 0), (0, -.052), (-.052, 0)):
        round_part(.285 + x, .085 + z, ((.024, .42), (.012, .3)), .085)
    round_part(.285, .085, ((.098, .09),))
    round_part(0, .10, ((.03, .4), (.014, .4)))
    for k in range(60):
        start = at(*d.random.normal(0, .3, 2), d.random.uniform(-.3, .3))
        d.star(start, .008, d.random.random() ** 3 * .4)
    for radius, light in ((1.5, .06), (1.05, .1), (.66, .13)):
        d.circle((.22, 0, 0), radius, light)


def mind(d):
    """Thoughts that run in circles until they have an answer."""
    middle = np.array([.22, 0, .56])
    way = np.linspace(0, 2 * np.pi, 900)
    lean = 1.02
    for k in range(34):
        part = (k - 16.5) / 16.5
        wide, thick = .31 + part * .035, .135 + part * .012
        turn = part * .20
        x = (wide + thick * np.cos(3 * way + turn)) * np.cos(2 * way)
        y = (wide + thick * np.cos(3 * way + turn)) * np.sin(2 * way)
        z = thick * 1.25 * np.sin(3 * way + turn)
        curve = np.column_stack([x, y * np.cos(lean) - z * np.sin(lean), y * np.sin(lean) + z * np.cos(lean)])
        light = (.035 + .05 * (1 - abs(part)) + .05 * (abs(part) > .93)) * np.clip(.75 - curve[:, 1] * 1.6, .25, 1.5)
        d.thread(middle + curve, light)
    for k in range(70):
        t = d.random.uniform(0, 2 * np.pi)
        place = np.array([(.31 + .135 * np.cos(3 * t)) * np.cos(2 * t), (.31 + .135 * np.cos(3 * t)) * np.sin(2 * t), .169 * np.sin(3 * t)])
        place = np.array([place[0], place[1] * np.cos(lean) - place[2] * np.sin(lean), place[1] * np.sin(lean) + place[2] * np.cos(lean)])
        d.star(middle + place * d.random.uniform(.97, 1.04), .012, d.random.random() ** 2 * .7)
    d.dots(middle + d.random.normal(0, .3, (500, 3)), d.random.random(500) ** 4 * 5)
    for radius, light in ((1.5, .06), (1.05, .1), (.62, .14), (.3, .1)):
        d.circle((.22, 0, 0), radius, light)


def hunt(d):
    """A bug in the cross hairs, for bug bounties."""
    middle, facing = np.array([.2, 0, .56]), unit([-.34, -.92, .14])
    across = unit(np.cross(facing, UP))
    up = np.cross(across, facing)

    def at(x, z, depth=0.):
        return middle + across * x + up * z + facing * depth

    def ring(radius, light, depth=0., **how):
        d.circle(middle + facing * depth, radius, light, across, up, **how)
    for radius, light in ((.47, .34), (.455, .10), (.36, .16), (.25, .08)):
        ring(radius, light)
    ring(.47, .12, -.08)
    for k in range(120):
        angle, long = k * np.pi / 60, .028 if k % 10 == 0 else .013
        side = np.cos(angle), np.sin(angle)
        d.thread([at(side[0] * .47, side[1] * .47), at(side[0] * (.47 + long), side[1] * (.47 + long))], .3)
    for x, z in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        d.thread([at(x * .30, z * .30), at(x * .56, z * .56)], [.5, .16])
        d.star(at(x * .30, z * .30), .018, .6)
    for start, end, radius, light in ((.35, 1.25, .54, .34), (1.92, 2.8, .54, .34), (3.5, 4.35, .54, .34), (5.05, 5.95, .54, .34), (.9, 2.4, .61, .10), (4.0, 5.6, .61, .10)):
        ring(radius, light, start=start, end=end)
    turn = np.linspace(0, 2 * np.pi, 120)
    lean = .5       # the way the bug looks

    def bug(x, z, depth=0.):
        return at((np.cos(lean) * x - np.sin(lean) * z) * 1.22, (np.sin(lean) * x + np.cos(lean) * z) * 1.22, depth)
    for part, light in ((1, .5), (.86, .10), (.72, .10), (.56, .08), (.4, .08)):     # its back, higher towards the middle
        d.thread([bug(.105 * part * np.cos(a), -.035 + .145 * part * np.sin(a), .06 * (1 - part ** 2)) for a in turn], light)
        d.thread([bug(.055 * part * np.cos(a), .135 + .042 * part * np.sin(a), .04 * (1 - part ** 2)) for a in turn], light * .8)
    d.thread([bug(0, .105, .03), bug(0, -.02, .062), bug(0, -.18, 0)], .4)
    for side in (-1, 1):
        for z, reach, bend in ((.05, .19, .12), (-.03, .22, -.02), (-.10, .19, -.15)):
            d.thread([bug(side * .09, z), bug(side * (reach - .05), z + bend * .4, .05), bug(side * reach, z + bend), bug(side * (reach + .035), z + bend * 1.35)], [.42, .4, .3, .16])
        d.thread([bug(side * .025, .172), bug(side * .055, .22, .02), bug(side * .115, .262)], [.4, .34, .2])
        d.star(bug(side * .115, .262), .012, .5)
        for x, z in ((.045, -.09), (.055, .005)):
            d.star(bug(side * x, z, .045), .018, .4)
    for radius, light in ((1.5, .06), (1.05, .1), (.62, .14)):
        d.circle((.2, 0, 0), radius, light)


def cube(d):
    """A sealed room of glass. What is inside stays inside."""
    middle, turn, size = np.array([.22, .05, .50]), .62, .33
    across, away = np.array([np.cos(turn), np.sin(turn), 0]), np.array([-np.sin(turn), np.cos(turn), 0])

    def at(x, y, z):
        return middle + across * x + away * y + UP * z

    def box(size, light, height=None):
        high = height or size
        for a, b in ((-1, -1), (-1, 1), (1, -1), (1, 1)):
            near = 1.5 if (a, b) == (-1, -1) else .55 if (a, b) == (1, 1) else 1
            for line in (((a * size, b * size, -high), (a * size, b * size, high)), ((-size, a * size, b * high), (size, a * size, b * high)),
                         ((a * size, -size, b * high), (a * size, size, b * high))):
                d.thread([at(*line[0]), at(*line[1])], light * near)
    box(size, .30)
    box(size * .965, .07)
    for k in np.linspace(-1, 1, 13)[1:-1]:      # its panes
        for a, b in (((k * size, -size, -size), (k * size, -size, size)), ((-size, -size, k * size), (size, -size, k * size)),
                     ((-size, k * size, -size), (-size, k * size, size)), ((-size, -size, k * size), (-size, size, k * size)),
                     ((k * size, -size, size), (k * size, size, size)), ((-size, k * size, size), (size, k * size, size))):
            d.thread([at(*a), at(*b)], .04)
    for x, y, z in ((a, b, c) for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)):
        d.star(at(x * size, y * size, z * size), .016, .5 if (x, y) != (1, 1) else .15)
    for k, depth in enumerate((.09, 0, -.09)):       # sheets of paper in it
        corners = [(-.12, depth, -.16), (.12, depth, -.16), (.12, depth, .10), (.06, depth, .16), (-.12, depth, .16), (-.12, depth, -.16)]
        d.thread([at(x + depth * .6, y, z + depth * .3) for x, y, z in corners], (.14, .22, .5)[k])
    for k in range(6):
        d.thread([at(-.08 - .054, -.09, .08 - k * .038 - .027), at(-.08 - .054 + (.15, .12, .16, .09, .14, .06)[k], -.09, .08 - k * .038 - .027)], .3)
    d.circle(at(0, 0, 0), .52, .16, across, away)
    d.circle(at(0, 0, 0), .52, .28, across, away, 2.6, 4.1)
    d.star(at(-.52, 0, 0), .022, .6)
    for radius, light in ((1.5, .06), (1.05, .1), (.66, .14)):
        d.circle((.22, .05, 0), radius, light)


def stick(d):
    """A USB stick that keeps the files, locked."""
    middle, along = np.array([.2, 0, .50]), unit([.86, .28, .38])
    across = unit(np.cross(along, [.1, -1, .3]))
    up = np.cross(across, along)
    up = up if up[1] < 0 else -up        # its face looks this way

    def at(x, y, z=0.):
        return middle + along * x + across * y + up * z

    def plate(low, high, half, depth, light, round_off=.03):
        c = round_off
        corners = [(low + c, -half), (high - c, -half), (high, -half + c), (high, half - c), (high - c, half), (low + c, half), (low, half - c), (low, -half + c), (low + c, -half)]
        d.thread([at(x, y, depth) for x, y in corners], light)
        return corners
    for depth, light in ((-.045, .12), (0, .12), (.045, .42)):
        corners = plate(-.40, .30, .145, depth, light)
    for x, y in corners[:-1]:
        d.thread([at(x, y, -.045), at(x, y, .045)], .2)
    for k in np.linspace(-.38, .28, 34):
        d.thread([at(k, -.145, .045), at(k, .145, .045)], .028)
    plate(-.37, .27, .118, .047, .14)
    for depth, light in ((-.026, .14), (.026, .42)):        # the end that goes into the computer
        plate(.30, .52, .092, depth, light, .004)
    for y in (-.092, .092):
        d.thread([at(.52, y, -.026), at(.52, y, .026)], .3)
    for y in (-.045, .045):
        d.thread([at(x, y + z, .027) for x, z in ((.39, -.02), (.43, -.02), (.43, .02), (.39, .02), (.39, -.02))], .4)
    for y in (-.05, -.017, .017, .05):
        d.thread([at(.33, y, -.026), at(.51, y, -.026)], .12)

    def lock(x, y):
        return at(-.05 + y, -x, .06)
    body = [(-.058, -.075), (.058, -.075), (.058, .012), (-.058, .012), (-.058, -.075)]
    d.thread([lock(*p) for p in body], .6)
    d.thread([lock(*p) for p in [(x * .8, -.031 + (y + .031) * .75) for x, y in body]], .16)
    d.thread([lock(-.038, .012), lock(-.038, .045), *(lock(-.038 * np.cos(a), .045 + .038 * np.sin(a)) for a in np.linspace(0, np.pi, 20)), lock(.038, .012)], .5)
    d.star(lock(0, -.03), .014, .8)
    for k in range(26):         # files on their way into it
        end = at(.54, d.random.uniform(-.07, .07), d.random.uniform(-.02, .02))
        start = end + np.array([d.random.uniform(.7, 1.1), d.random.uniform(-.5, .5), d.random.uniform(-.35, .5)])
        way = np.linspace(0, 1, 50)[:, None]
        path = start + (end - start) * (1 - (1 - way) ** 1.8)
        path[:, 2] += .12 * np.sin(np.pi * way[:, 0]) * d.random.uniform(-1, 1)
        d.thread(path, .02 + .16 * way[:, 0] ** 2)
        d.star(path[d.random.integers(5, 46)], .011, d.random.uniform(.1, .5))
    for radius, light in ((1.5, .06), (1.05, .1), (.66, .14)):
        d.circle((.2, 0, 0), radius, light)


def paper(d):
    """A file under a beam that reads it."""
    middle, facing = np.array([.2, 0, .57]), unit([-.40, -.88, .24])
    across = unit(np.cross(facing, UP))
    up = np.cross(across, facing)

    def at(x, z, depth=0.):
        return middle + across * x + up * z + facing * depth
    for depth, light in ((-.10, .10), (-.05, .14), (0, .42)):
        d.thread([at(x + depth * .5, z - depth * .3, depth) for x, z in ((-.30, -.42), (.30, -.42), (.30, .28), (.16, .42), (-.30, .42), (-.30, -.42))], light)
    d.thread([at(.16, .42), at(.16, .28), at(.30, .28)], .34)
    beam = -.055
    for k in range(17):
        z = .33 - k * .043
        words, x = [], -.24
        while x < (.10 if z > .26 else .22):
            wide = d.random.uniform(.02, .085)
            words.append((x, min(x + wide, .24)))
            x += wide + .016
        if k % 5 == 4:
            words = words[:max(1, len(words) // 2)]
        for a, b in words:
            near = max(0, 1 - abs(z - beam) / .16)
            d.thread([at(a, z), at(b, z)], .10 + .5 * near ** 2 + (.14 if z > beam else 0))
    d.thread([at(-.46, beam, .05), at(.46, beam, .05)], [.25, .9])
    d.thread([at(-.46, beam, .05), at(.46, beam, .05)], .5)
    for k in range(60):         # the light it throws on the page
        fall = k / 60
        d.thread([at(-.42, beam + fall * .17, .05 * (1 - fall)), at(.42, beam + fall * .17, .05 * (1 - fall))], .055 * (1 - fall) ** 2)
    for side in (-1, 1):
        d.star(at(side * .46, beam, .05), .026, .7)
        d.circle(at(side * .46, beam, .05), .05, .22, across, up)
    for x, z in ((-.13, .115), (.08, .244)):          # what it has found
        d.circle(at(x, z), .05, .5, across, up)
        d.circle(at(x, z), .066, .14, across, up)
        d.thread([at(x + .036, z - .036), at(x + .075, z - .075)], .5)
    for k in range(46):
        d.star(at(d.random.uniform(-.42, .42), beam + d.random.uniform(0, .5), .05 + d.random.uniform(0, .22)), .008, d.random.random() ** 2 * .5)
    for radius, light in ((1.5, .06), (1.05, .1), (.66, .14)):
        d.circle((.2, 0, 0), radius, light)


def tunnel(d):
    """A way through the network that nobody else can look into."""
    way = np.linspace(0, 1, 40)

    def centre(t):
        return np.array([-.28 + .95 * t + .10 * np.sin(t * 3.0), -.30 + 1.75 * t, .56 + .07 * np.sin(t * 4.2)])
    for k, t in enumerate(way):
        at, along = centre(t), unit(centre(t + .01) - centre(t))
        side = unit(np.cross(along, UP))
        up = np.cross(side, along)
        size = .40 + .02 * np.sin(t * 9)
        light = (.30 if k % 5 == 0 else .035) * (1 - .72 * t)
        d.circle(at, size, light, side, up)
        if k % 5 == 0:
            d.circle(at, size * .965, light * .3, side, up)
            start = k * .7
            d.circle(at, size * 1.06, light * .9, side, up, start, start + 1.1)
            d.circle(at, size * 1.06, light * .9, side, up, start + 3.1, start + 4.0)
    fine = np.linspace(0, 1, 90)
    for k in range(24):
        angle, path = k * np.pi / 12, []
        for t in fine:
            at, along = centre(t), unit(centre(t + .01) - centre(t))
            side = unit(np.cross(along, UP))
            path.append(at + (np.cos(angle) * side + np.sin(angle) * np.cross(side, along)) * (.40 + .02 * np.sin(t * 9)))
        d.thread(path, .022 * (1 - .75 * fine))
    for k in range(9):          # what travels through it
        angle, reach, path = d.random.uniform(0, 2 * np.pi), d.random.uniform(.02, .20), []
        for t in fine:
            at, along = centre(t), unit(centre(t + .01) - centre(t))
            side = unit(np.cross(along, UP))
            path.append(at + (np.cos(angle + t * 2) * side + np.sin(angle + t * 2) * np.cross(side, along)) * reach)
        d.thread(path, .13 - .07 * fine)
        for at in d.random.integers(4, 70, 3):
            d.star(path[at], .016, d.random.uniform(.2, .6))
    d.star(centre(1), .05, .5)
    for radius, light in ((1.5, .05), (1.05, .07), (.66, .08)):
        d.circle((.2, 0, 0), radius, light)


THINGS = {"radar": radar, "globe": globe, "vault": vault, "stack": stack, "shield": shield, "chip": chip, "pad": pad, "mind": mind, "hunt": hunt, "cube": cube,
          "stick": stick, "paper": paper, "tunnel": tunnel}


def thing(name):
    """The points of a drawing and the light of each."""
    d = Draft(sum(map(ord, name)))
    THINGS[name](d)
    return np.vstack(d.points), np.concatenate(d.lights)
