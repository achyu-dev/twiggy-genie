"""Turns the words people use for allergens into the labels on the menu."""

import re
from typing import TYPE_CHECKING

from app.enums import Allergen

if TYPE_CHECKING:
    from collections.abc import Iterable

# Other names for each label. Plurals are handled in code.
ALIASES: dict[Allergen, set[str]] = {
    Allergen.DAIRY: {"milk", "lactose", "cheese", "paneer", "butter", "ghee", "curd", "yogurt", "yoghurt", "cream"},
    Allergen.EGG: set(),
    Allergen.GLUTEN: {"wheat", "maida"},
    Allergen.PEANUT: {"groundnut", "ground nut", "pea nut"},
    Allergen.SHELLFISH: {"shell fish", "prawn", "shrimp", "crab", "lobster", "crustacean"},
    Allergen.SOY: {"soya", "soybean", "soy bean", "soyabean", "soya bean", "tofu"},
    Allergen.TREE_NUT: {"treenut", "almond", "cashew", "walnut", "pistachio", "hazelnut", "pecan"},
}

LABELS: dict[str, set[Allergen]] = {
    # People who say only "nuts" may mean either kind, so avoid both
    "nut": {Allergen.PEANUT, Allergen.TREE_NUT},
    **{allergen.value.replace("_", " "): {allergen} for allergen in Allergen},
    **{alias: {allergen} for allergen, aliases in ALIASES.items() for alias in aliases},
}


class UnknownAllergenError(ValueError):
    """An allergen the menu has no label for, so nothing could be checked against it."""

    def __init__(self, name: str) -> None:
        """Name the allergen, and list the ones that would work."""
        known = ", ".join(allergen.value for allergen in Allergen)
        super().__init__(
            f"Menus have no label for the allergen {name!r}, so it cannot be avoided. Use any of: {known}."
        )


def normalise_allergens(names: Iterable[str]) -> list[Allergen]:
    """Match each name to menu labels, ignoring case, plurals, hyphens and underscores.

    Returns:
        The labels, sorted and without repeats.

    Raises:
        UnknownAllergenError: If a name matches no label. It is never skipped, because the user would
            then believe they are protected when they are not.
    """
    found: set[Allergen] = set()
    for name in names:
        words = re.sub(r"[\s_-]+", " ", name).strip().lower()
        labels = LABELS.get(words) or LABELS.get(words.removesuffix("s"))
        if not labels:
            raise UnknownAllergenError(name)
        found |= labels
    return sorted(found)
