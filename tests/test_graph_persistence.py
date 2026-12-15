"""Owner-scoped graph artifact persistence tests."""

import unittest
from uuid import uuid4

from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from engineering_intelligence.domain.repositories import Repository, Revision
from engineering_intelligence.graph.imports import (
    CodeGraph,
    FileNode,
    ImportEdge,
    ModuleNode,
)
from engineering_intelligence.parsing.python_ast import ParsedSymbol
from engineering_intelligence.persistence.catalog import (
    create_repository,
    create_revision,
    get_repository,
)
from engineering_intelligence.persistence.database import Base
from engineering_intelligence.persistence.graphs import (
    GRAPH_SCHEMA_VERSION,
    UnsupportedGraphSchema,
    get_code_graph,
    save_code_graph,
)
from engineering_intelligence.persistence.models import GraphIndexRow


class GraphPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite+pysqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.session_factory = sessionmaker(
            bind=self.engine,
            autoflush=False,
            expire_on_commit=False,
        )
        self.owner_id = uuid4()
        self.other_owner_id = uuid4()
        self.repository = Repository.create("graph-persistence", owner_id=self.owner_id)
        self.revision = Revision(
            repository_id=self.repository.id,
            commit_sha="f" * 40,
        )
        with self.session_factory() as session:
            create_repository(session, self.repository)
            created = create_revision(session, self.revision, owner_id=self.owner_id)
        self.assertIsNotNone(created)
        self.graph = self._graph(snapshot_sha="a" * 64)

    def tearDown(self):
        self.engine.dispose()

    def _graph(self, *, snapshot_sha: str) -> CodeGraph:
        return CodeGraph(
            repository_id=self.repository.id,
            commit_sha=self.revision.commit_sha,
            snapshot_sha256=snapshot_sha,
            modules=(
                ModuleNode(
                    path="app.py",
                    module_name="app",
                    start_line=1,
                    end_line=2,
                    symbols=(
                        ParsedSymbol(
                            kind="function",
                            name="serve",
                            qualified_name="serve",
                            start_line=1,
                            end_line=2,
                            ast_sha256="b" * 64,
                        ),
                    ),
                    source_sha256="c" * 64,
                ),
            ),
            import_edges=(
                ImportEdge(
                    edge_type="imports",
                    source_path="app.py",
                    source_module="app",
                    source_line=1,
                    source_scope=None,
                    import_module=None,
                    relative_level=0,
                    requested_module="helpers",
                    target_path="helpers.py",
                    resolution_status="resolved",
                    imported_names=(("helpers", None),),
                ),
            ),
            diagnostics=(),
            file_manifest_complete=True,
            files=(
                FileNode("app.py", 10, "c" * 64),
                FileNode("docs/guide.md", 20, "d" * 64),
            ),
        )

    def test_graph_round_trips_with_repository_and_revision_provenance(self):
        with self.session_factory() as session:
            saved = save_code_graph(session, self.graph, owner_id=self.owner_id)
            loaded = get_code_graph(
                session,
                self.repository.id,
                self.revision.commit_sha,
                owner_id=self.owner_id,
            )

        self.assertTrue(saved)
        self.assertEqual(loaded, self.graph)

    def test_legacy_graph_without_call_metadata_loads_empty_call_facts(self):
        with self.session_factory() as session:
            self.assertTrue(save_code_graph(session, self.graph, owner_id=self.owner_id))
            row = session.get(
                GraphIndexRow,
                (self.repository.id, self.revision.commit_sha),
            )
            legacy_data = dict(row.graph_data)
            legacy_modules = [dict(module) for module in legacy_data["modules"]]
            legacy_modules[0].pop("test_calls", None)
            legacy_modules[0].pop("imported_calls", None)
            legacy_modules[0].pop("routes", None)
            legacy_data["modules"] = legacy_modules
            legacy_data.pop("documentation_references", None)
            legacy_data.pop("file_manifest_complete", None)
            legacy_data.pop("files", None)
            row.graph_data = legacy_data
            session.commit()
            loaded = get_code_graph(
                session,
                self.repository.id,
                self.revision.commit_sha,
                owner_id=self.owner_id,
            )

        self.assertEqual(loaded.modules[0].test_calls, ())
        self.assertEqual(loaded.modules[0].imported_calls, ())
        self.assertEqual(loaded.modules[0].routes, ())
        self.assertEqual(loaded.documentation_references, ())
        self.assertEqual(loaded.files, ())

    def test_graph_write_and_read_are_scoped_to_repository_owner(self):
        with self.session_factory() as session:
            unauthorized_save = save_code_graph(
                session,
                self.graph,
                owner_id=self.other_owner_id,
            )
            unauthorized_read = get_code_graph(
                session,
                self.repository.id,
                self.revision.commit_sha,
                owner_id=self.other_owner_id,
            )
            count = session.scalar(
                select(func.count()).select_from(GraphIndexRow)
            )

        self.assertFalse(unauthorized_save)
        self.assertIsNone(unauthorized_read)
        self.assertEqual(count, 0)

    def test_reindex_replaces_the_revision_artifact_idempotently(self):
        replacement = self._graph(snapshot_sha="d" * 64)
        with self.session_factory() as session:
            self.assertTrue(save_code_graph(session, self.graph, owner_id=self.owner_id))
            self.assertTrue(save_code_graph(session, replacement, owner_id=self.owner_id))
            count = session.scalar(
                select(func.count()).select_from(GraphIndexRow)
            )
            loaded = get_code_graph(
                session,
                self.repository.id,
                self.revision.commit_sha,
                owner_id=self.owner_id,
            )

        self.assertEqual(count, 1)
        self.assertEqual(loaded, replacement)

    def test_graph_artifact_records_schema_version_and_rejects_unknown_versions(self):
        with self.session_factory() as session:
            self.assertTrue(save_code_graph(session, self.graph, owner_id=self.owner_id))
            row = session.get(
                GraphIndexRow,
                (self.repository.id, self.revision.commit_sha),
            )
            self.assertEqual(row.graph_data["schema_version"], GRAPH_SCHEMA_VERSION)
            future = dict(row.graph_data)
            future["schema_version"] = GRAPH_SCHEMA_VERSION + 1
            row.graph_data = future
            session.commit()
            with self.assertRaises(UnsupportedGraphSchema):
                get_code_graph(
                    session,
                    self.repository.id,
                    self.revision.commit_sha,
                    owner_id=self.owner_id,
                )

    def test_sqlite_enforces_the_revision_foreign_key(self):
        with self.session_factory() as session:
            session.add(
                GraphIndexRow(
                    repository_id=self.repository.id,
                    commit_sha="e" * 40,
                    snapshot_sha256="a" * 64,
                    graph_data={},
                )
            )
            with self.assertRaises(IntegrityError):
                session.commit()

    def test_repository_lookup_requires_an_owner(self):
        with self.session_factory() as session:
            with self.assertRaises(TypeError):
                get_repository(session, self.repository.id)  # type: ignore[call-arg]
            self.assertIsNone(
                get_repository(session, self.repository.id, owner_id=self.other_owner_id)
            )


if __name__ == "__main__":
    unittest.main()
