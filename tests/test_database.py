import uuid
from datetime import UTC, datetime, timedelta

import pytest
from alembic import command
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.dataset import load_dataset
from app.models import Cart, CartItem, Confirmation, Dish, Order, Profile, Restaurant, User
from app.seed import SeedError, seed


@pytest.fixture(scope="module")
def dataset():
    return load_dataset()


def add_user(session) -> User:
    user = User(email=f"{uuid.uuid4()}@example.test")
    session.add(user)
    session.flush()
    return user


def test_models_match_migrations(engine, alembic_config):
    command.check(alembic_config)


def test_migrations_can_be_reversed_and_reapplied(engine, alembic_config):
    command.downgrade(alembic_config, "base")
    with engine.connect() as connection:
        tables = connection.scalars(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        ).all()
    assert tables == ["alembic_version"]
    command.upgrade(alembic_config, "head")


def test_seeding_twice_creates_no_duplicates(session, dataset):
    first = seed(session, dataset)
    second = seed(session, dataset)

    assert (first.inserted, first.updated, first.unchanged) == (3120, 0, 0)
    assert (second.inserted, second.updated, second.unchanged) == (0, 0, 3120)
    assert session.scalar(select(func.count()).select_from(Restaurant)) == 120
    assert session.scalar(select(func.count()).select_from(Dish)) == 3000


def test_seeded_records_keep_official_ids_and_values(session, dataset):
    seed(session, dataset)

    restaurant = session.get(Restaurant, "R001")
    dish = session.get(Dish, "D0001")
    assert (restaurant.name, restaurant.city, restaurant.is_open) == ("Chaat Hub 1", "Bengaluru", True)
    assert (dish.name, dish.restaurant_id, dish.price, dish.allergens) == (
        "Mysore Masala Dosa", "R001", 343, [],
    )
    assert session.get(Dish, "D0003").allergens == ["gluten", "tree_nut"]


def test_reseeding_repairs_a_changed_record(session, dataset):
    seed(session, dataset)
    session.execute(text("UPDATE dishes SET price = 1 WHERE id = 'D0001'"))

    result = seed(session, dataset)

    assert (result.inserted, result.updated, result.unchanged) == (0, 1, 3119)
    assert session.scalar(select(Dish.price).where(Dish.id == "D0001")) == 343


def test_seeding_fails_if_the_database_has_unofficial_records(session, dataset):
    seed(session, dataset)
    session.execute(text("INSERT INTO dishes SELECT 'D9999', restaurant_id, name, veg_type, "
                         "jain_friendly, spice_level, allergens, price, prep_minutes, rating "
                         "FROM dishes WHERE id = 'D0001'"))

    with pytest.raises(SeedError, match="D9999"):
        seed(session, dataset)


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE dishes SET restaurant_id = 'R999' WHERE id = 'D0001'",
        "UPDATE dishes SET allergens = '{sesame}' WHERE id = 'D0001'",
        "UPDATE dishes SET price = 0 WHERE id = 'D0001'",
        "UPDATE dishes SET spice_level = 6 WHERE id = 'D0001'",
        "UPDATE dishes SET jain_friendly = true WHERE id = 'D0002'",  # a chicken dish
        "UPDATE restaurants SET lat = 91 WHERE id = 'R001'",
    ],
)
def test_database_rejects_invalid_catalog_rows(session, dataset, statement):
    seed(session, dataset)
    with pytest.raises(IntegrityError):
        session.execute(text(statement))


@pytest.mark.parametrize(
    "values",
    [{"diet": "keto"}, {"allergens": ["sesame"]}, {"default_budget": 0}, {"lat": 12.9}],
)
def test_database_rejects_invalid_profiles(session, values):
    user = add_user(session)
    session.add(Profile(**({"user_id": user.id, "city": "Mumbai", "diet": "veg"} | values)))
    with pytest.raises(IntegrityError):
        session.flush()


def test_a_user_has_only_one_cart(session):
    user = add_user(session)
    session.add_all([Cart(user_id=user.id), Cart(user_id=user.id)])
    with pytest.raises(IntegrityError):
        session.flush()


def test_cart_quantity_must_be_positive(session, dataset):
    seed(session, dataset)
    cart = Cart(user_id=add_user(session).id)
    session.add(cart)
    session.flush()
    session.add(CartItem(cart_id=cart.id, dish_id="D0001", quantity=0))
    with pytest.raises(IntegrityError):
        session.flush()


def make_confirmed_order(session) -> Order:
    user = add_user(session)
    cart = Cart(user_id=user.id)
    session.add(cart)
    session.flush()
    confirmation = Confirmation(
        token_hash=uuid.uuid4().hex, user_id=user.id, cart_id=cart.id, cart_version=1,
        profile_version=1, content_digest="digest", total=343,
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )
    session.add(confirmation)
    session.flush()
    order = Order(user_id=user.id, confirmation_id=confirmation.id, restaurant_id="R001",
                  total=343, city="Bengaluru")
    session.add(order)
    session.flush()
    return order


def test_one_confirmation_cannot_create_two_orders(session, dataset):
    seed(session, dataset)
    order = make_confirmed_order(session)
    assert order.status == "PLACED"

    session.add(Order(user_id=order.user_id, confirmation_id=order.confirmation_id,
                      restaurant_id="R001", total=343, city="Bengaluru"))
    with pytest.raises(IntegrityError):
        session.flush()


def test_an_order_cannot_use_another_users_confirmation(session, dataset):
    seed(session, dataset)
    order = make_confirmed_order(session)
    session.execute(text("DELETE FROM orders"))

    session.add(Order(user_id=add_user(session).id, confirmation_id=order.confirmation_id,
                      restaurant_id="R001", total=343, city="Bengaluru"))
    with pytest.raises(IntegrityError):
        session.flush()
