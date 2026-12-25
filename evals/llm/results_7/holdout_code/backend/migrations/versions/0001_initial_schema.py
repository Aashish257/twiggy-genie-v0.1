"""initial schema

Revision ID: 0001
Revises: 
Create Date: 2026-12-23 11:41:43.969140
"""

import sqlalchemy as sa
from alembic import op

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('restaurants',
    sa.Column('id', sa.Text(), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('city', sa.Text(), nullable=False),
    sa.Column('cuisine', sa.Text(), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('lat', sa.Double(), nullable=False),
    sa.Column('lng', sa.Double(), nullable=False),
    sa.Column('rating', sa.Numeric(precision=2, scale=1), nullable=False),
    sa.Column('open_hours', sa.Text(), nullable=False),
    sa.Column('is_open', sa.Boolean(), nullable=False),
    sa.Column('price_band', sa.Integer(), nullable=False),
    sa.CheckConstraint("city IN ('Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune')", name=op.f('ck_restaurants_city')),
    sa.CheckConstraint('lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180', name=op.f('ck_restaurants_coordinates')),
    sa.CheckConstraint('price_band BETWEEN 1 AND 4', name=op.f('ck_restaurants_price_band')),
    sa.CheckConstraint('rating BETWEEN 0 AND 5', name=op.f('ck_restaurants_rating')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_restaurants'))
    )
    op.create_index(op.f('ix_restaurants_city_cuisine'), 'restaurants', ['city', 'cuisine'], unique=False)
    op.create_table('users',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('email', sa.Text(), nullable=False),
    sa.Column('password_hash', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('email = lower(email)', name=op.f('ck_users_email_lowercase')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_users')),
    sa.UniqueConstraint('email', name=op.f('uq_users_email'))
    )
    op.create_table('carts',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('version', sa.Integer(), server_default='1', nullable=False),
    sa.Column('request_diet', sa.Text(), nullable=True),
    sa.Column('request_allergens', sa.ARRAY(sa.Text()), server_default='{}', nullable=False),
    sa.Column('request_max_total', sa.Integer(), nullable=True),
    sa.CheckConstraint("request_allergens <@ ARRAY['dairy', 'egg', 'gluten', 'peanut', 'shellfish', 'soy', 'tree_nut']::text[]", name=op.f('ck_carts_request_allergens')),
    sa.CheckConstraint("request_diet IN ('veg', 'jain', 'eggetarian', 'nonveg')", name=op.f('ck_carts_request_diet')),
    sa.CheckConstraint('request_max_total > 0', name=op.f('ck_carts_request_max_total')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_carts_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_carts')),
    sa.UniqueConstraint('id', 'user_id', name=op.f('uq_carts_id_user_id')),
    sa.UniqueConstraint('user_id', name=op.f('uq_carts_user_id'))
    )
    op.create_table('dishes',
    sa.Column('id', sa.Text(), nullable=False),
    sa.Column('restaurant_id', sa.Text(), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('veg_type', sa.Text(), nullable=False),
    sa.Column('jain_friendly', sa.Boolean(), nullable=False),
    sa.Column('spice_level', sa.Integer(), nullable=False),
    sa.Column('allergens', sa.ARRAY(sa.Text()), nullable=False),
    sa.Column('price', sa.Integer(), nullable=False),
    sa.Column('prep_minutes', sa.Integer(), nullable=False),
    sa.Column('rating', sa.Numeric(precision=2, scale=1), nullable=False),
    sa.CheckConstraint("NOT jain_friendly OR veg_type = 'veg'", name=op.f('ck_dishes_jain_is_veg')),
    sa.CheckConstraint("allergens <@ ARRAY['dairy', 'egg', 'gluten', 'peanut', 'shellfish', 'soy', 'tree_nut']::text[]", name=op.f('ck_dishes_allergens')),
    sa.CheckConstraint("veg_type IN ('veg', 'egg', 'nonveg')", name=op.f('ck_dishes_veg_type')),
    sa.CheckConstraint('prep_minutes > 0', name=op.f('ck_dishes_prep_minutes')),
    sa.CheckConstraint('price > 0', name=op.f('ck_dishes_price')),
    sa.CheckConstraint('rating BETWEEN 0 AND 5', name=op.f('ck_dishes_rating')),
    sa.CheckConstraint('spice_level BETWEEN 0 AND 5', name=op.f('ck_dishes_spice_level')),
    sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id'], name=op.f('fk_dishes_restaurant_id_restaurants')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_dishes'))
    )
    op.create_index(op.f('ix_dishes_restaurant_id'), 'dishes', ['restaurant_id'], unique=False)
    op.create_table('profiles',
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('address', sa.Text(), nullable=True),
    sa.Column('city', sa.Text(), nullable=False),
    sa.Column('lat', sa.Double(), nullable=True),
    sa.Column('lng', sa.Double(), nullable=True),
    sa.Column('diet', sa.Text(), nullable=False),
    sa.Column('allergens', sa.ARRAY(sa.Text()), server_default='{}', nullable=False),
    sa.Column('default_budget', sa.Integer(), nullable=True),
    sa.Column('version', sa.Integer(), server_default='1', nullable=False),
    sa.CheckConstraint("allergens <@ ARRAY['dairy', 'egg', 'gluten', 'peanut', 'shellfish', 'soy', 'tree_nut']::text[]", name=op.f('ck_profiles_allergens')),
    sa.CheckConstraint("city IN ('Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune')", name=op.f('ck_profiles_city')),
    sa.CheckConstraint("diet IN ('veg', 'jain', 'eggetarian', 'nonveg')", name=op.f('ck_profiles_diet')),
    sa.CheckConstraint('(lat IS NULL) = (lng IS NULL)', name=op.f('ck_profiles_coordinates_paired')),
    sa.CheckConstraint('default_budget > 0', name=op.f('ck_profiles_default_budget')),
    sa.CheckConstraint('lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180', name=op.f('ck_profiles_coordinates')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_profiles_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', name=op.f('pk_profiles'))
    )
    op.create_table('cart_items',
    sa.Column('cart_id', sa.Uuid(), nullable=False),
    sa.Column('dish_id', sa.Text(), nullable=False),
    sa.Column('quantity', sa.Integer(), nullable=False),
    sa.CheckConstraint('quantity > 0', name=op.f('ck_cart_items_quantity')),
    sa.ForeignKeyConstraint(['cart_id'], ['carts.id'], name=op.f('fk_cart_items_cart_id_carts'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['dish_id'], ['dishes.id'], name=op.f('fk_cart_items_dish_id_dishes')),
    sa.PrimaryKeyConstraint('cart_id', 'dish_id', name=op.f('pk_cart_items'))
    )
    op.create_table('confirmations',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('token_hash', sa.Text(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('cart_id', sa.Uuid(), nullable=False),
    sa.Column('cart_version', sa.Integer(), nullable=False),
    sa.Column('profile_version', sa.Integer(), nullable=False),
    sa.Column('content_digest', sa.Text(), nullable=False),
    sa.Column('total', sa.Integer(), nullable=False),
    sa.Column('needs_budget_acknowledgement', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('consumed_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('total > 0', name=op.f('ck_confirmations_total')),
    sa.ForeignKeyConstraint(['cart_id', 'user_id'], ['carts.id', 'carts.user_id'], name=op.f('fk_confirmations_cart_id_user_id_carts'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_confirmations')),
    sa.UniqueConstraint('id', 'user_id', name=op.f('uq_confirmations_id_user_id')),
    sa.UniqueConstraint('token_hash', name=op.f('uq_confirmations_token_hash'))
    )
    op.create_index(op.f('ix_confirmations_cart_id'), 'confirmations', ['cart_id'], unique=False)
    op.create_table('orders',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('confirmation_id', sa.Uuid(), nullable=False),
    sa.Column('restaurant_id', sa.Text(), nullable=False),
    sa.Column('status', sa.Text(), server_default='PLACED', nullable=False),
    sa.Column('total', sa.Integer(), nullable=False),
    sa.Column('address', sa.Text(), nullable=True),
    sa.Column('city', sa.Text(), nullable=False),
    sa.Column('lat', sa.Double(), nullable=True),
    sa.Column('lng', sa.Double(), nullable=True),
    sa.Column('placed_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')", name=op.f('ck_orders_status')),
    sa.CheckConstraint('total > 0', name=op.f('ck_orders_total')),
    sa.ForeignKeyConstraint(['confirmation_id', 'user_id'], ['confirmations.id', 'confirmations.user_id'], name=op.f('fk_orders_confirmation_id_user_id_confirmations')),
    sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id'], name=op.f('fk_orders_restaurant_id_restaurants')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_orders_user_id_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_orders')),
    sa.UniqueConstraint('confirmation_id', name=op.f('uq_orders_confirmation_id'))
    )
    op.create_index(op.f('ix_orders_user_id'), 'orders', ['user_id'], unique=False)
    op.create_table('order_events',
    sa.Column('order_id', sa.Uuid(), nullable=False),
    sa.Column('status', sa.Text(), nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')", name=op.f('ck_order_events_status')),
    sa.ForeignKeyConstraint(['order_id'], ['orders.id'], name=op.f('fk_order_events_order_id_orders'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('order_id', 'status', name=op.f('pk_order_events'))
    )
    op.create_table('order_items',
    sa.Column('order_id', sa.Uuid(), nullable=False),
    sa.Column('dish_id', sa.Text(), nullable=False),
    sa.Column('dish_name', sa.Text(), nullable=False),
    sa.Column('unit_price', sa.Integer(), nullable=False),
    sa.Column('quantity', sa.Integer(), nullable=False),
    sa.CheckConstraint('quantity > 0', name=op.f('ck_order_items_quantity')),
    sa.CheckConstraint('unit_price > 0', name=op.f('ck_order_items_unit_price')),
    sa.ForeignKeyConstraint(['dish_id'], ['dishes.id'], name=op.f('fk_order_items_dish_id_dishes')),
    sa.ForeignKeyConstraint(['order_id'], ['orders.id'], name=op.f('fk_order_items_order_id_orders'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('order_id', 'dish_id', name=op.f('pk_order_items'))
    )


def downgrade() -> None:
    op.drop_table('order_items')
    op.drop_table('order_events')
    op.drop_index(op.f('ix_orders_user_id'), table_name='orders')
    op.drop_table('orders')
    op.drop_index(op.f('ix_confirmations_cart_id'), table_name='confirmations')
    op.drop_table('confirmations')
    op.drop_table('cart_items')
    op.drop_table('profiles')
    op.drop_index(op.f('ix_dishes_restaurant_id'), table_name='dishes')
    op.drop_table('dishes')
    op.drop_table('carts')
    op.drop_table('users')
    op.drop_index(op.f('ix_restaurants_city_cuisine'), table_name='restaurants')
    op.drop_table('restaurants')
