"""The startup animation: a falcon of light comes out of the dark, lights the Valcon mark and
circles it, and the radar's sweep is its wake.

moving(t, shape) is what moves at t seconds, as brightness from 0 to 1, without what the shape of
the mark hides. The falcon arrives from -ARRIVAL to 0 and draws the radar on its way. At 0 it
passes the front and lights the mark, and for IGNITION seconds a wave of light runs outwards. From
then on it circles, and everything repeats after LOOP seconds. radar() and mark() are the parts
that stay.

The shutdown shows how it leaves: it passes the front once more at LEAVE, and after DEPARTURE nothing of it is left.
"""
import io
import subprocess

import numpy as np
from PIL import Image

from falcon import TIPS, falcon, turned

WIDTH, HEIGHT = 1200, 640      # of the picture; its middle is the middle of the screen
CENTRE_X, CENTRE_Y = 600, 352  # of the radar
RADIUS = 350                   # of the radar in pixels; the unit of all lengths below
MARK_Y, MARK_WIDTH = 246, 246
NAME_Y = 622                   # of the middle of the letters below it all
CAMERA_ANGLE, CAMERA_DISTANCE = .40, 3.6
FALCON = .46
ARRIVAL, IGNITION, LOOP, BEATS = 1.92, .8, 2.4, 5
TURN = 2 * np.pi / LOOP        # radians per second
ON_CIRCLE = .6                 # seconds before 0 when the falcon joins the circle
FRONT = -np.pi / 2
LEAVE, DEPARTURE = 2 * LOOP, 1.6  # the shutdown: when the falcon passes the front for the last time, and when its trail is gone
OFF_CIRCLE, FLIGHT = .35, 1.57    # seconds after LEAVE when it leaves the circle, and its flight from there

random = np.random.default_rng(3)
sin, cos = np.sin(CAMERA_ANGLE), np.cos(CAMERA_ANGLE)


def project(points):
    """Pixels and nearness of points in space."""
    x, y, z = points[:, :3].T
    near = CAMERA_DISTANCE / (CAMERA_DISTANCE + y * cos - z * sin)
    return CENTRE_X + x * near * RADIUS, CENTRE_Y - (z * cos + y * sin) * near * RADIUS, near


def nearness(points):
    return project(points)[2]


def on_radar(radius, angle):
    return np.column_stack(np.broadcast_arrays(radius * np.cos(angle), radius * np.sin(angle), 0.))


def plot(x, y, strength):
    """A picture of points of light, each spread over the four pixels around it."""
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    fx, fy = x - x0, y - y0
    light = np.zeros(WIDTH * HEIGHT)
    for dx, dy, share in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)), (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
        column, row = x0 + dx, y0 + dy
        seen = (column >= 0) & (column < WIDTH) & (row >= 0) & (row < HEIGHT)
        light += np.bincount((row * WIDTH + column)[seen], (strength * share)[seen], WIDTH * HEIGHT)
    return light.reshape(HEIGHT, WIDTH)


def blurred(a, radius):
    """Three box blurs, which come close to a Gaussian one."""
    size = 2 * radius + 1
    for axis in (0, 1) * 3:
        total = np.pad(a, [(radius + 1, radius) if k == axis else (0, 0) for k in (0, 1)]).cumsum(axis)
        count = a.shape[axis]
        a = (np.take(total, range(size, size + count), axis) - np.take(total, range(count), axis)) / size
    return a


def glow(light, scale, radius):
    small = light.reshape(HEIGHT // scale, scale, WIDTH // scale, scale).mean((1, 3))
    return np.asarray(Image.fromarray(blurred(small, radius).astype(np.float32)).resize((WIDTH, HEIGHT), Image.BILINEAR))


# Where the line of sight through each pixel meets the radar, as distance and angle.
_row, _column = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)
_across, _up = (_column - CENTRE_X) / RADIUS, (CENTRE_Y - _row) / RADIUS
_y = _up * CAMERA_DISTANCE / np.maximum(CAMERA_DISTANCE * sin - _up * cos, .05)
_x = _across * (CAMERA_DISTANCE + _y * cos) / CAMERA_DISTANCE
AWAY, ANGLE = np.hypot(_x, _y), np.arctan2(_y, _x)
DISC = np.clip((1 - AWAY) * 60, 0, 1) * (.35 + .65 * np.minimum(AWAY, 1) ** 1.5) * (.55 + .45 * np.clip((1 - _y) / 2, 0, 1))
EDGE = np.clip(np.minimum(np.minimum(_column, WIDTH - 1 - _column) / 150, np.minimum(_row, HEIGHT - 1 - _row) / 60), 0, 1)
EDGE = EDGE * EDGE * (3 - 2 * EDGE)  # Everything fades to black before the picture ends.


def radar_lines():
    """The rings and marks of the radar as rows of distance, angle and brightness."""
    rows = []
    for radius, light in ((1, .62), (.68, .26), (.36, .22)):
        angle = np.linspace(0, 2 * np.pi, int(3000 * radius))
        rows.append(np.column_stack(np.broadcast_arrays(radius, angle, light)))
    for k in range(120):
        end, light = (1.06, .8) if k % 10 == 0 else (1.035, .38)
        rows.append(np.column_stack(np.broadcast_arrays(np.linspace(1.015, end, int((end - 1) * 380)), k * np.pi / 60, light)))
    for k in range(4):
        rows.append(np.column_stack(np.broadcast_arrays(np.linspace(.36, 1, 220), (k + .5) * np.pi / 2, .12)))
    return np.concatenate(rows)


LINES = radar_lines()
CONTACTS = ((.62, 2.2, 1), (.83, 4.4, .8), (.48, 5.6, .7), (.78, .7, .9))  # distance, angle, brightness
CLOUD = random.normal(0, .0072, (160, 2))
SPARKS = 300
SPARK_BIRTH = random.random(SPARKS) * LOOP
SPARK_LIFE = .4 + random.random(SPARKS) * .8
SPARK_SPEED = random.normal(0, 1, (SPARKS, 3)) * [.16, .16, .10] + [0, 0, .10]
SPARK_PLACE = random.random((SPARKS, 1))
SPARK_LIGHT = .5 + random.random(SPARKS) * 1.6


def _arrival():
    """A curve from far away onto the circle, with the circle's speed at its end."""
    angle = FRONT - TURN * ON_CIRCLE
    join, heading = np.array([np.cos(angle), np.sin(angle), 0]), np.array([-np.sin(angle), np.cos(angle), 0])
    return np.array([[2.6, 11.5, -1.95], [-.2, 6.2, -.55], join - heading * TURN * (ARRIVAL - ON_CIRCLE) / 3 + [-.1, 0, .1], join])


COME = _arrival()


def _departure():
    """A curve from the circle up and away over the edge of the picture, with the circle's speed at its start."""
    angle = FRONT + TURN * OFF_CIRCLE
    leave, heading = np.array([np.cos(angle), np.sin(angle), 0]), np.array([-np.sin(angle), np.cos(angle), 0])
    return np.array([leave, leave + heading * TURN * FLIGHT / 3, [.6, 4.5, 1.3], [-1.6, 11.5, 5.2]])


GO = _departure()


def place(t):
    if t > LEAVE + OFF_CIRCLE:
        s = (t - LEAVE - OFF_CIRCLE) / FLIGHT
        return np.array([(1 - s) ** 3, 3 * s * (1 - s) ** 2, 3 * s * s * (1 - s), s ** 3]) @ GO + [0, 0, .02]
    if t >= -ON_CIRCLE:
        angle = FRONT + TURN * t
        return np.array([np.cos(angle), np.sin(angle), .02])
    s = (t + ARRIVAL) / (ARRIVAL - ON_CIRCLE)
    return np.array([(1 - s) ** 3, 3 * s * (1 - s) ** 2, 3 * s * s * (1 - s), s ** 3]) @ COME + [0, 0, .02]


def bird(t):
    here = place(t)
    x, y, z = place(t + .012) - here
    far = max(np.clip((-t - ON_CIRCLE) / (ARRIVAL - ON_CIRCLE), 0, 1),
              np.clip((t - LEAVE - OFF_CIRCLE) / FLIGHT, 0, 1))
    angle = FRONT + TURN * t
    points = falcon(t * BEATS / LOOP, .70 + .30 * np.sin(angle + .3) + .25 * far)
    roll = -(.70 - .12 * np.sin(angle)) * (1 - far) ** .7  # It leans into the turn, more in front.
    points[:, :3] = turned(points[:, :3], np.arctan2(y, x), np.arctan2(z, np.hypot(x, y)), roll) * FALCON + here
    return points


_ends = {}


def ends(t):
    """Both wing tips and the tail at a time, on steps of 1/96 s."""
    step = round(t * 96)
    if step not in _ends:
        points = bird(step / 96)[:, :3]
        _ends[step] = np.array([points[TIPS[0]], points[TIPS[1]], points[-30]])
    return _ends[step]


def spread(points):
    """Let points of light glow."""
    return points * .60 + glow(points, 2, 1) * .75 + glow(points, 4, 3) + glow(points, 8, 5) * .95


def finish(light):
    """Brightness from any amount of light. Everything fades to black before the picture ends."""
    return 1 - np.exp(-1.25 * EDGE * light)


def radar():
    x, y, _ = project(on_radar(LINES[:, 0], LINES[:, 1]))
    return finish(spread(plot(x, y, LINES[:, 2] * .45)) + .052 * DISC)


def mark(svg):
    """The shape of the Valcon mark, how bright it is before and after it is lit, and the glow around it."""
    png = subprocess.run(["rsvg-convert", "-w", str(MARK_WIDTH * 5), svg], check=True, capture_output=True).stdout
    mark = Image.open(io.BytesIO(png)).getchannel("A")
    mark = mark.crop(mark.getbbox())
    height = round(MARK_WIDTH * mark.height / mark.width)
    shape = Image.new("L", (WIDTH, HEIGHT))
    shape.paste(mark.resize((MARK_WIDTH, height), Image.LANCZOS), (CENTRE_X - MARK_WIDTH // 2, MARK_Y - height // 2))
    shape = np.asarray(shape, np.float32) / 255
    top = np.clip((MARK_Y + height / 2 - _row) / height, 0, 1)
    dark = shape * (.05 + .05 * top + .42 * (1 - blurred(shape, 2)))
    lit = np.minimum(shape * (.56 + .10 * top + .40 * (1 - blurred(shape, 5))), 1)
    return shape, dark, lit, (blurred(shape, 4) * .16 + blurred(shape, 11) * .22 + blurred(shape, 24) * .30) * (1 - shape)


def moving(t, shape, ignite=False):
    places, lights = [], []  # points in space and how bright they are

    def shine(place, light):
        places.append(place[:, :3])
        lights.append(np.broadcast_to(light, len(place)))

    angle = FRONT + TURN * t
    drawn = np.inf if t >= 0 else (t + ON_CIRCLE) * TURN  # How much of the radar the falcon has drawn yet.
    left = np.clip((LEAVE + DEPARTURE - .1 - t) / 1.1, 0, 1)   # The radar goes out while the falcon leaves.
    since = np.mod(angle - ANGLE, 2 * np.pi)
    sweep = left * (.50 * np.exp(-since / .48) + .12 * np.exp(-since / 1.1)) * DISC * np.clip((drawn - since) / .5, 0, 1)
    if drawn > 0:  # The lines light up behind the falcon.
        since = np.mod(angle - LINES[:, 1], 2 * np.pi)
        light = LINES[:, 2] * ((.45 if t < 0 else 0) + 1.6 * np.exp(-since / .5)) * (since < drawn) * left
        seen = light > .01
        shine(on_radar(LINES[seen, 0], LINES[seen, 1]), light[seen])
    for radius, where, strength in CONTACTS:
        since = np.mod(angle - where, 2 * np.pi)
        if since < min(drawn, 4.5):
            strength *= np.exp(-since / 1.3) * min(1, since * 6) * left
            shine(on_radar(radius, where) + np.pad(CLOUD, [(0, 0), (0, 1)]), strength * .8)
            shine(on_radar(radius, where) + on_radar(.03 + .10 * min(1, since / 1.6), np.linspace(0, 2 * np.pi, 220)), strength * .5)
    if ignite:
        for lag, strength in ((0, 1), (.07, .45)):
            age = t - lag
            if age > 0:
                radius = 2.1 * (1 - np.exp(-age / .34))
                shine(on_radar(radius, np.linspace(0, 2 * np.pi, 4400)), 1.5 * strength * np.exp(-age / .19))
                sweep += .52 * strength * np.exp(-age / .18) * np.exp(-((AWAY - radius) / .16) ** 2)
        sweep += .7 * np.exp(-t / .14) * np.exp(-(AWAY / .55) ** 2)

    # Trails of light behind the wing tips and the tail.
    ago = np.linspace(0, .75, 73)
    path = np.array([ends(t - a) for a in ago])
    fine = np.linspace(0, len(ago) - 1, 1500)
    for k, strength in enumerate((1, 1, .5)):
        trail = np.column_stack([np.interp(fine, range(len(ago)), path[:, k, axis]) for axis in range(3)])
        shine(trail, .6 * strength * nearness(trail) * (1 - fine / fine[-1]) ** 1.6)
    # Sparks from the wings.
    age = np.mod(t - SPARK_BIRTH, LOOP)
    alive = (age < SPARK_LIFE) & (t - age > -ARRIVAL)
    if alive.any():
        born = np.array([ends(t - a) for a in age[alive]])
        old, share = age[alive][:, None], SPARK_PLACE[alive]
        spark = born[:, 0] * share + born[:, 1] * (1 - share) + SPARK_SPEED[alive] * old * (1 - .3 * old)
        light = SPARK_LIGHT[alive] * (1 - age[alive] / SPARK_LIFE[alive]) ** 1.3 * nearness(spark) * .7
        for dx, dz in ((0, 0), (.002, 0), (0, .002), (.002, .002)):
            shine(spark + [dx, 0, dz], light)
    # The falcon, paler in the distance.
    body = bird(t)
    shine(body, body[:, 3] * .44 * np.clip((nearness(body) - .28) / .5, .25, 1.15))

    places, lights = np.concatenate(places), np.concatenate(lights)
    x, y, _ = project(places)
    far = places[:, 1] > 0
    behind, front = (spread(plot(x[k], y[k], lights[k])) for k in (far, ~far))
    return finish((behind + .95 * sweep) * (1 - shape) + front)
