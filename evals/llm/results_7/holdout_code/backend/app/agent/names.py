"""The names of all dishes and restaurants of the catalog, to recognise them in a message.

"Fish fry" is a dish and no fish allergy, and "Masala Kitchen 17" is a place and not seventeen
of something. The model never sees this list: it only helps the app to read the user's words.
"""

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.food_words import normalized
from app.models import Dish, Restaurant
from app.services.catalog import matches_words, search_words


def _plain(text: str) -> str:
    return " ".join(search_words(normalized(text)))


@dataclass(frozen=True)
class Names:
    dishes: tuple[str, ...] = ()  # without sizes, longest first
    places: tuple[tuple[str, str], ...] = ()  # name and ID

    def dishes_in(self, message: str) -> list[str]:
        """The dishes that the message names in full, in the order of the message."""
        text, found = f" {_plain(message)} ", {}
        for name in self.dishes:
            words = f" {_plain(name)} "
            if (at := text.find(words)) >= 0:
                found[name] = at
                text = text.replace(words, " " + "_" * (len(words) - 2) + " ")
        return sorted(found, key=found.__getitem__)

    def places_in(self, message: str) -> list[tuple[str, str]]:
        text = f" {_plain(message)} "
        return [(name, key) for name, key in self.places if f" {_plain(name)} " in text]

    def without_dishes(self, message: str) -> str:
        text = f" {_plain(message)} "
        for name in self.dishes:
            text = text.replace(f" {_plain(name)} ", " ")
        return text.strip()

    def is_dish_word(self, query: str) -> bool:
        words = search_words(query)
        return bool(words) and any(matches_words(words, name) for name in self.dishes)


_known: Names | None = None


def read(session: Session) -> Names:
    """The catalog does not change while the server runs, so it is read once."""
    global _known
    if _known is None:
        full = session.scalars(select(Dish.name).distinct())
        short = {re.sub(r"\s*\(.*\)$", "", name) for name in full}
        places = session.execute(select(Restaurant.name, Restaurant.id).order_by(Restaurant.id))
        names = Names(tuple(sorted(short, key=lambda name: (-len(name), name))), tuple((n, i) for n, i in places))
        if not names.dishes:
            return names  # Not seeded yet
        _known = names
    return _known
