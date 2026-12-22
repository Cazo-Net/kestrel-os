"""What people think of apps: the mean of their stars, and how many gave some.

It comes from ODRS, the open ratings service that GNOME Software and KDE Discover use too. The
store fetches its one list of all apps, so the service cannot see which app you look at.
"""
import json
import os
import urllib.request

from . import catalog

LIST = "https://odrs.gnome.org/1.0/reviews/api/ratings"
LARGEST = 32 << 20
FEWEST = 10  # the opinion of three people says little


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        raise ValueError("The ratings have moved to another place")


def means(votes):
    """Turn the service's list into {app: [mean, count]}. It comes from outside, so nothing in it is taken for granted."""
    found = {}
    for name, v in votes.items() if isinstance(votes, dict) else ():
        stars = [v.get(f"star{n}") for n in range(1, 6)] if isinstance(v, dict) else [None]
        if all(type(s) is int and 0 <= s < 10 ** 9 for s in stars) and (count := sum(stars)) >= FEWEST:
            key = catalog.same(name)
            # An app can be there under an old name as well, partly with the same votes.
            if count > found.get(key, (0, 0))[1]:
                found[key] = [round(sum(n * s for n, s in enumerate(stars, 1)) / count, 2), count]
    return found


def refresh():
    request = urllib.request.Request(LIST, headers={"User-Agent": "Valcon-Store"})
    with urllib.request.build_opener(Stay).open(request, timeout=20) as answer:
        data = answer.read(LARGEST + 1)
    if len(data) > LARGEST:
        raise ValueError("The list of ratings is too large")
    found = means(json.loads(data))
    if found:
        catalog.CACHE.mkdir(parents=True, exist_ok=True)
        new = catalog.CACHE / f"ratings.{os.getpid()}"
        new.write_text(json.dumps(found))
        os.replace(new, catalog.CACHE / "ratings.json")


def read():
    try:
        return json.loads((catalog.CACHE / "ratings.json").read_text())
    except (OSError, ValueError):
        return {}
