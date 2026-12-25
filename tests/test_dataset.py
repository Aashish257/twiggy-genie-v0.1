import json
import shutil
from collections import Counter

import pytest

from app.dataset import DATASET_DIR, DatasetError, load_dataset


@pytest.fixture(scope="module")
def dataset():
    return load_dataset()


def test_official_record_counts(dataset):
    assert len(dataset.restaurants) == 120
    assert len(dataset.dishes) == 3000
    assert len(dataset.intents) == 40


def test_official_distributions(dataset):
    assert set(Counter(r.city for r in dataset.restaurants).values()) == {20}
    assert sum(not r.is_open for r in dataset.restaurants) == 9
    assert Counter(d.veg_type for d in dataset.dishes) == {"veg": 2032, "nonveg": 775, "egg": 193}
    assert set(Counter(d.restaurant_id for d in dataset.dishes).values()) == {25}
    # The dataset README says 1 to 5, but the supplied records also use 0.
    assert Counter(d.spice_level for d in dataset.dishes)[0] == 430


@pytest.mark.parametrize(
    ("filename", "change", "message"),
    [
        ("dishes.json", lambda rows: rows[0].update(restaurant_id="R999"), "D0001.*R999"),
        ("dishes.json", lambda rows: rows[1].update(id="D0001"), "duplicate id.*D0001"),
        ("dishes.json", lambda rows: rows[0].update(allergens=["sesame"]), "D0001.*allergens"),
        ("dishes.json", lambda rows: rows[0].update(price=-1), "D0001.*price"),
        ("dishes.json", lambda rows: rows[0].update(price="343"), "D0001.*price"),
        ("dishes.json", lambda rows: rows[0].update(prep_minutes=0), "D0001.*prep_minutes"),
        ("dishes.json", lambda rows: rows[0].update(veg_type="vegan"), "D0001.*veg_type"),
        ("dishes.json", lambda rows: rows[1].update(jain_friendly=True), "D0002.*jain_friendly"),
        ("dishes.json", lambda rows: rows[0].pop("allergens"), "D0001.*allergens"),
        ("dishes.json", lambda rows: rows.pop(), "expected 3000.*found 2999"),
        ("restaurants.json", lambda rows: rows[0].update(lat=91.0), "R001.*lat"),
        ("restaurants.json", lambda rows: rows[0].update(city="Atlantis"), "R001.*city"),
        ("intents.json", lambda rows: rows[0]["profile"].update(diet="keto"), "1.*diet"),
    ],
)
def test_invalid_data_is_rejected_with_the_record_named(tmp_path, filename, change, message):
    broken = tmp_path / "dataset"
    shutil.copytree(DATASET_DIR, broken)
    rows = json.loads((broken / filename).read_text(encoding="utf-8"))
    change(rows)
    (broken / filename).write_text(json.dumps(rows), encoding="utf-8")

    with pytest.raises(DatasetError, match=message):
        load_dataset(broken)


def test_missing_file_is_reported(tmp_path):
    with pytest.raises(DatasetError, match="restaurants.json"):
        load_dataset(tmp_path)
