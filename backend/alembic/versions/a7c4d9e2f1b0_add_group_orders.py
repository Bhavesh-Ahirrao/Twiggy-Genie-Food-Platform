"""add_group_orders

Revision ID: a7c4d9e2f1b0
Revises: 9c28cc06f92f
Create Date: 2026-12-23 21:56:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a7c4d9e2f1b0"
down_revision: Union[str, None] = "9c28cc06f92f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "group_orders",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("host_user_id", sa.String(length=36), nullable=False),
        sa.Column("restaurant_id", sa.String(length=16), nullable=False),
        sa.Column("order_id", sa.String(length=36), nullable=True),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("join_token_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("split_mode", sa.String(length=20), nullable=False),
        sa.Column("delivery_address_snapshot", sa.String(length=500), nullable=False),
        sa.Column("city_snapshot", sa.String(length=100), nullable=False),
        sa.Column("max_members", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('OPEN', 'LOCKED', 'CHECKED_OUT', 'CANCELLED', 'EXPIRED')",
            name=op.f("ck_group_orders_valid_status"),
        ),
        sa.CheckConstraint(
            "split_mode IN ('BY_ITEM', 'EQUAL')",
            name=op.f("ck_group_orders_valid_split_mode"),
        ),
        sa.CheckConstraint(
            "max_members >= 2 AND max_members <= 50",
            name=op.f("ck_group_orders_valid_max_members"),
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_group_orders_positive_version")),
        sa.ForeignKeyConstraint(
            ["host_user_id"],
            ["users.id"],
            name=op.f("fk_group_orders_host_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name=op.f("fk_group_orders_order_id_orders"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id"],
            ["restaurants.id"],
            name=op.f("fk_group_orders_restaurant_id_restaurants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_group_orders")),
        sa.UniqueConstraint("order_id", name=op.f("uq_group_orders_order_id")),
    )
    with op.batch_alter_table("group_orders", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_group_orders_host_user_id"), ["host_user_id"], unique=False)
        batch_op.create_index("ix_group_orders_host_status", ["host_user_id", "status"], unique=False)
        batch_op.create_index(batch_op.f("ix_group_orders_join_token_hash"), ["join_token_hash"], unique=True)
        batch_op.create_index(batch_op.f("ix_group_orders_restaurant_id"), ["restaurant_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_group_orders_status"), ["status"], unique=False)

    op.create_table(
        "group_order_members",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("group_order_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("diet_snapshot", sa.String(length=20), nullable=False),
        sa.Column("allergens_snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "role IN ('HOST', 'MEMBER')",
            name=op.f("ck_group_order_members_valid_role"),
        ),
        sa.CheckConstraint(
            "status IN ('JOINED', 'READY', 'LEFT')",
            name=op.f("ck_group_order_members_valid_status"),
        ),
        sa.ForeignKeyConstraint(
            ["group_order_id"],
            ["group_orders.id"],
            name=op.f("fk_group_order_members_group_order_id_group_orders"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_group_order_members_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_group_order_members")),
        sa.UniqueConstraint("group_order_id", "user_id", name="uq_group_members_group_user"),
    )
    with op.batch_alter_table("group_order_members", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_group_order_members_group_order_id"),
            ["group_order_id"],
            unique=False,
        )
        batch_op.create_index(batch_op.f("ix_group_order_members_user_id"), ["user_id"], unique=False)

    op.create_table(
        "group_order_items",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("group_order_id", sa.String(length=36), nullable=False),
        sa.Column("member_id", sa.String(length=36), nullable=False),
        sa.Column("dish_id", sa.String(length=16), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("special_instructions", sa.String(length=300), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_group_order_items_positive_quantity")),
        sa.ForeignKeyConstraint(
            ["dish_id"],
            ["dishes.id"],
            name=op.f("fk_group_order_items_dish_id_dishes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["group_order_id"],
            ["group_orders.id"],
            name=op.f("fk_group_order_items_group_order_id_group_orders"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["member_id"],
            ["group_order_members.id"],
            name=op.f("fk_group_order_items_member_id_group_order_members"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_group_order_items")),
        sa.UniqueConstraint(
            "group_order_id",
            "member_id",
            "dish_id",
            name="uq_group_items_group_member_dish",
        ),
    )
    with op.batch_alter_table("group_order_items", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_group_order_items_dish_id"), ["dish_id"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_group_order_items_group_order_id"),
            ["group_order_id"],
            unique=False,
        )
        batch_op.create_index(batch_op.f("ix_group_order_items_member_id"), ["member_id"], unique=False)

    # Allow Confirmation rows to belong to either a solo Cart or a GroupOrder
    with op.batch_alter_table("confirmations", schema=None) as batch_op:
        batch_op.alter_column("cart_id", existing_type=sa.String(length=36), nullable=True)
        batch_op.add_column(sa.Column("group_order_id", sa.String(length=36), nullable=True))
        batch_op.create_index(
            batch_op.f("ix_confirmations_group_order_id"),
            ["group_order_id"],
            unique=False,
        )
        batch_op.create_foreign_key(
            batch_op.f("fk_confirmations_group_order_id_group_orders"),
            "group_orders",
            ["group_order_id"],
            ["id"],
            ondelete="CASCADE",
        )


def downgrade() -> None:
    with op.batch_alter_table("confirmations", schema=None) as batch_op:
        batch_op.drop_constraint(
            batch_op.f("fk_confirmations_group_order_id_group_orders"),
            type_="foreignkey",
        )
        batch_op.drop_index(batch_op.f("ix_confirmations_group_order_id"))
        batch_op.drop_column("group_order_id")
        batch_op.alter_column("cart_id", existing_type=sa.String(length=36), nullable=False)

    op.drop_table("group_order_items")
    op.drop_table("group_order_members")
    op.drop_table("group_orders")
