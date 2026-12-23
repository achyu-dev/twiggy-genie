import pytest

from app.allergens import UnknownAllergenError, normalise_allergens
from app.enums import Allergen


@pytest.mark.parametrize("label", list(Allergen))
def test_menu_labels_match_themselves(label: Allergen) -> None:
    assert normalise_allergens([label.value]) == [label]


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Peanuts", "peanut"),
        ("  groundnuts ", "peanut"),
        ("tree nuts", "tree_nut"),
        ("Tree-Nut", "tree_nut"),
        ("cashews", "tree_nut"),
        ("eggs", "egg"),
        ("milk", "dairy"),
        ("soya", "soy"),
        ("Soy  Beans", "soy"),
        ("wheat", "gluten"),
        ("prawns", "shellfish"),
    ],
)
def test_common_names_match_a_label(name: str, expected: str) -> None:
    assert normalise_allergens([name]) == [expected]


def test_just_nuts_means_every_kind_of_nut() -> None:
    assert normalise_allergens(["nuts"]) == [Allergen.PEANUT, Allergen.TREE_NUT]


def test_result_is_sorted_without_repeats() -> None:
    assert normalise_allergens(["soy", "peanuts", "peanut", "dairy"]) == ["dairy", "peanut", "soy"]


@pytest.mark.parametrize("name", ["sesame", "fish", "", "s", "none"])
def test_unknown_names_are_refused_not_skipped(name: str) -> None:
    with pytest.raises(UnknownAllergenError, match="cannot be avoided"):
        normalise_allergens(["peanut", name])
