"""Colors and the size of a drawn screen, shared by the theme and startup generators."""
WIDTH, HEIGHT = 3840, 2160


def rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def mix(a, b, amount):
    """Color a with the given share of color b."""
    return "#" + "".join(f"{round(x + (y - x) * amount):02X}" for x, y in zip(rgb(a), rgb(b)))


def falcon_color(theme):
    """The falcon has the accent color, except where a theme names one for it."""
    return theme["ui"].get("mark", theme["ui"]["accent"])


def svg(body, width=WIDTH, height=HEIGHT):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" '
            f'width="{width}" height="{height}">\n{body}</svg>\n')
