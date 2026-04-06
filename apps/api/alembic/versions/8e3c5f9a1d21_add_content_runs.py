"""add content_runs

Revision ID: 8e3c5f9a1d21
Revises: 0c631b502638
Create Date: 2026-04-02 17:15:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "8e3c5f9a1d21"
down_revision: Union[str, None] = "0c631b502638"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "content_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("lane", sa.String(length=255), nullable=False),
        sa.Column("niche_id", sa.Integer(), nullable=True),
        sa.Column("niche_key", sa.String(length=255), nullable=True),
        sa.Column("account_id", sa.Integer(), nullable=True),
        sa.Column("topic_input", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=255), nullable=False, server_default="planned"),
        sa.Column("current_stage", sa.String(length=255), nullable=False, server_default="planned"),
        sa.Column("revision_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_revisions", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("prompt_package_json", sa.JSON(), nullable=True),
        sa.Column("review_report_json", sa.JSON(), nullable=True),
        sa.Column("video_asset_uri", sa.Text(), nullable=True),
        sa.Column("thumbnail_asset_uri", sa.Text(), nullable=True),
        sa.Column("transcript_text", sa.Text(), nullable=True),
        sa.Column("publish_target", sa.String(length=255), nullable=False, server_default="youtube"),
        sa.Column("publish_status", sa.String(length=255), nullable=True),
        sa.Column("publish_video_id", sa.String(length=255), nullable=True),
        sa.Column("publish_url", sa.Text(), nullable=True),
        sa.Column("error_code", sa.String(length=255), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"]),
        sa.ForeignKeyConstraint(["niche_id"], ["niches.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_content_runs_status", "content_runs", ["status"], unique=False)
    op.create_index("ix_content_runs_lane", "content_runs", ["lane"], unique=False)
    op.create_index("ix_content_runs_niche_key", "content_runs", ["niche_key"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_content_runs_niche_key", table_name="content_runs")
    op.drop_index("ix_content_runs_lane", table_name="content_runs")
    op.drop_index("ix_content_runs_status", table_name="content_runs")
    op.drop_table("content_runs")
