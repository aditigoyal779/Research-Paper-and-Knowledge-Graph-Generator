from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship
from app.db.session import Base


class GraphNode(Base):
    __tablename__ = "graph_nodes"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "entity_type",
            "normalized_name",
            name="uq_graph_node_tenant_type_name",
        ),
    )

    id = Column(Integer, primary_key=True)
    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    entity_type = Column(String(40), nullable=False, index=True)
    canonical_name = Column(String(500), nullable=False)
    normalized_name = Column(String(500), nullable=False, index=True)
    properties = Column(JSON, nullable=False, default=dict)

    incoming_edges = relationship(
        "GraphEdge",
        foreign_keys="GraphEdge.target_id",
        back_populates="target",
        cascade="all, delete-orphan",
    )
    outgoing_edges = relationship(
        "GraphEdge",
        foreign_keys="GraphEdge.source_id",
        back_populates="source",
        cascade="all, delete-orphan",
    )
    evidences = relationship("GraphEvidence", back_populates="node", cascade="all, delete-orphan")
    aliases = relationship("GraphAlias", back_populates="node", cascade="all, delete-orphan")


class GraphAlias(Base):
    __tablename__ = "graph_aliases"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "entity_type",
            "normalized_alias",
            name="uq_graph_alias_tenant_type_name",
        ),
    )

    id = Column(Integer, primary_key=True)
    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    entity_type = Column(String(40), nullable=False, index=True)
    node_id = Column(Integer, ForeignKey("graph_nodes.id", ondelete="CASCADE"), nullable=False, index=True)
    alias = Column(String(500), nullable=False)
    normalized_alias = Column(String(500), nullable=False)

    node = relationship("GraphNode", back_populates="aliases")


class GraphEdge(Base):
    __tablename__ = "graph_edges"
    __table_args__ = (
        UniqueConstraint("source_id", "target_id", "relation_type", name="uq_graph_edge"),
    )

    id = Column(Integer, primary_key=True)
    source_id = Column(Integer, ForeignKey("graph_nodes.id", ondelete="CASCADE"), nullable=False, index=True)
    target_id = Column(Integer, ForeignKey("graph_nodes.id", ondelete="CASCADE"), nullable=False, index=True)
    relation_type = Column(String(80), nullable=False, index=True)
    properties = Column(JSON, nullable=False, default=dict)

    source = relationship("GraphNode", foreign_keys=[source_id], back_populates="outgoing_edges")
    target = relationship("GraphNode", foreign_keys=[target_id], back_populates="incoming_edges")
    evidences = relationship("GraphEvidence", back_populates="edge", cascade="all, delete-orphan")


class GraphEvidence(Base):
    __tablename__ = "graph_evidences"

    id = Column(Integer, primary_key=True)
    paper_id = Column(Integer, ForeignKey("papers.id", ondelete="CASCADE"), nullable=False, index=True)
    node_id = Column(Integer, ForeignKey("graph_nodes.id", ondelete="CASCADE"), nullable=True)
    edge_id = Column(Integer, ForeignKey("graph_edges.id", ondelete="CASCADE"), nullable=True)
    page = Column(Integer, nullable=False)
    text = Column(Text, nullable=False)

    node = relationship("GraphNode", back_populates="evidences")
    edge = relationship("GraphEdge", back_populates="evidences")


class GraphSyncOutbox(Base):
    __tablename__ = "graph_sync_outbox"

    id = Column(Integer, primary_key=True)
    paper_id = Column(Integer, ForeignKey("papers.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    payload = Column(JSON, nullable=False)
    status = Column(String(20), nullable=False, default="pending", index=True)
    attempts = Column(Integer, nullable=False, default=0)
    last_error = Column(Text, nullable=True)
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
