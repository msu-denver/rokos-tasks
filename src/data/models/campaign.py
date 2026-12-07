"""
File: campaign.py
Description: SQLAlchemy models for campaigns and their stages, with the
    status and source values and the content hash they store.
Author(s): Tyler Black, Steph Rivera, Richard Hall
"""

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.data.database import Base

# A campaign that passed validation and may be played.
VALIDATED_STATUS = "validated"
# Campaigns the generation pipeline wrote (US11), as opposed to "seed".
GENERATED_SOURCE = "generated"


def campaign_hash(data: dict[str, Any]) -> str:
    """Return the SHA-256 of a campaign, whatever order its keys are in.

    It is what ``content_hash`` stores and what a generated campaign's slug
    ends with, so the same campaign always gets the same hash.
    """
    canonical_json = json.dumps(data, sort_keys=True)
    return hashlib.sha256(canonical_json.encode()).hexdigest()


class Campaign(Base):
    """Campaign representing a multi-stage programming challenge."""

    __tablename__ = "campaigns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    difficulty: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=VALIDATED_STATUS
    )
    source: Mapped[str] = mapped_column(
        String(64), nullable=False, default="seed"
    )
    slug: Mapped[str] = mapped_column(
        String(255), unique=True, nullable=False, index=True
    )
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    )

    stages: Mapped[list["Stage"]] = relationship(
        "Stage",
        back_populates="campaign",
        cascade="all, delete-orphan",
        order_by="Stage.number",
    )


class Stage(Base):
    """Individual stage within a campaign."""

    __tablename__ = "stages"
    __table_args__ = (
        UniqueConstraint(
            "campaign_id", "number", name="uq_stages_campaign_id_number"
        ),
        CheckConstraint(
            "input_style IN ('none', 'lines', 'keys')",
            name="ck_stages_input_style",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    campaign_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("campaigns.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    input_style: Mapped[str] = mapped_column(String(16), nullable=False)
    reference_program: Mapped[str] = mapped_column(Text, nullable=False)
    # Plays the player's program to grade it: the only grading data.
    check_script: Mapped[str] = mapped_column(Text, nullable=False)

    campaign: Mapped["Campaign"] = relationship(
        "Campaign", back_populates="stages"
    )
