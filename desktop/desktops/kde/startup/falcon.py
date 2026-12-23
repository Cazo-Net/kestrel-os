"""A falcon made of light: points along the lines of a 3D bird, for any moment of its wing beat.

The bird flies along x, with its left wing along y and z up. Half its wingspan is 1.16.
"""
import numpy as np


def curve(points, count):
    """Evenly spaced points on a smooth curve through the given ones."""
    p = np.asarray(points, float)
    t = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
    slope = np.gradient(p, t, axis=0)
    s = np.linspace(0, t[-1], count)
    i = np.clip(np.searchsorted(t, s, side="right") - 1, 0, len(t) - 2)
    length = (t[i + 1] - t[i])[:, None]
    u = (s - t[i])[:, None] / length
    return ((1 + 2 * u) * (1 - u) ** 2 * p[i] + u * (1 - u) ** 2 * length * slope[i]
            + u * u * (3 - 2 * u) * p[i + 1] + u * u * (u - 1) * length * slope[i + 1])


def wing(random, fine):
    """The spread wing as rows of x, y and brightness."""
    line, points = 200 * fine, 2600 * fine * fine
    front = curve([(.17, .05), (.235, .20), (.30, .36), (.315, .48), (.25, .68), (.08, .92), (-.17, 1.16)], line)
    back = curve([(-.17, .05), (-.15, .20), (-.12, .36), (-.115, .50), (-.13, .66), (-.16, .90), (-.19, 1.16)], line)
    rows = [np.column_stack([front, np.linspace(1.5, 1, line)])]
    for k in (1, 2, 3):  # The front edge is thick.
        rows.append(np.column_stack([front[:, 0] - .008 * k, front[:, 1], np.linspace(.9, .4, line)]))
    u = np.linspace(0, 1, 90 * fine)
    for a in np.linspace(.03, .97, 24):  # Feathers, reaching outwards near the tip.
        root = front[int(a * (line - 1))]
        end = back[int(min(1, a + .1 * max(0, a - .35)) * (line - 1))]
        feather = root + (end - root) * u[:, None]
        feather[:, 1] += .035 * np.sin(np.pi * u) * (a - .2)
        rows.append(np.column_stack([feather, .3 + .5 * u ** 3]))
    rows.append(np.column_stack([back, np.linspace(.45, .7, line)]))
    rows.append(np.column_stack([front + (back - front) * .33, np.full(line, .4)]))
    i, depth = random.integers(0, line, points), random.random(points)[:, None] ** .8  # A faint surface.
    rows.append(np.column_stack([front[i] + (back[i] - front[i]) * depth, np.full(points, .16)]))
    return np.concatenate(rows)


def body(fine):
    """The body with head and tail as rows of x, y, z and brightness."""
    along = -np.array([.47, .455, .43, .40, .36, .31, .25, .17, .08, -.02, -.12, -.21, -.29])
    radius = [0, .010, .020, .040, .050, .046, .056, .076, .084, .078, .060, .040, .026]
    height = [-.018, -.006, .004, .008, .012, .010, .004, 0, -.004, -.004, 0, .004, .006]
    rows = []
    x = np.linspace(.47, -.29, 170 * fine)
    r, z = np.interp(-x, along, radius), np.interp(-x, along, height)
    for a in np.linspace(0, 2 * np.pi, 14, endpoint=False):
        rows.append(np.column_stack([x, r * np.cos(a), r * np.sin(a) + z, np.full(170 * fine, .42)]))
    a = np.linspace(0, 2 * np.pi, 60 * fine)
    for x in np.linspace(.42, -.27, 15):
        r, z = np.interp(-x, along, radius), np.interp(-x, along, height)
        rows.append(np.column_stack([np.full(60 * fine, x), r * np.cos(a), r * np.sin(a) + z, np.full(60 * fine, .3)]))
    rows.append(np.array([[.385, .04, .024, 27], [.385, -.04, .024, 27]]))  # Eyes.
    u = np.linspace(0, 1, 70 * fine)
    for a in np.linspace(-.24, .24, 11):  # The tail.
        rows.append(np.column_stack([-.27 - .36 * u * np.cos(a), .36 * u * np.sin(a), np.full(70 * fine, .008), .35 + .5 * u ** 3]))
    a = np.linspace(-.24, .24, 60 * fine)
    rows.append(np.column_stack([-.27 - .36 * np.cos(a), .36 * np.sin(a), np.full(60 * fine, .008), np.full(60 * fine, .6)]))
    return np.concatenate(rows)


def build(fine=1):
    """Make the bird, with fine times as many points for a larger picture."""
    global WING, BODY, TIPS
    WING, BODY = wing(np.random.default_rng(7), fine), body(fine)
    TIPS = [200 * fine - 1, len(WING) + 200 * fine - 1]  # Rows of falcon() with the wing tips.


build()


def falcon(beat, strength):
    """Rows of x, y, z and brightness. beat counts wing beats, strength is their height."""
    phase = 2 * np.pi * beat
    x, y, light = WING.T
    s = np.linspace(0, 1.3, 260)  # Along the wing, which bends at the wrist and follows with its tip.
    angle = (.10 + strength * .62 * np.sin(phase)
             + (strength * .55 * np.sin(phase - 1.15) - .02) / (1 + np.exp(-(s - .47) / .05)))
    out = np.concatenate([[0], np.cumsum(np.cos(angle))[:-1]]) * s[1]
    up = np.concatenate([[0], np.cumsum(np.sin(angle))[:-1]]) * s[1]
    fold = .16 * strength * max(0, np.sin(phase - .9))
    x = x - fold * np.maximum(y - .47, 0) + .05 * strength * np.cos(phase) * y
    left = np.column_stack([x, np.interp(y, s, out) + .015, np.interp(y, s, up) + .02, light])
    points = np.concatenate([left, left * [1, -1, 1, 1], BODY])
    points[:, 2] -= .035 * strength * np.sin(phase)
    return points


def turned(points, yaw, pitch, roll):
    (cy, cp, cr), (sy, sp, sr) = np.cos([yaw, pitch, roll]), np.sin([yaw, pitch, roll])
    turn = (np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1]]) @ np.array([[cp, 0, -sp], [0, 1, 0], [sp, 0, cp]])
            @ np.array([[1, 0, 0], [0, cr, -sr], [0, sr, cr]]))
    return points @ turn.T
