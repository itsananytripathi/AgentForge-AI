# tests/test_persistence.py

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from memory import SCHEMA_VERSION, MemoryManager, SQLiteRepository, StorageError
from tracking import WorkflowTracker


class TestPersistentMemory(unittest.TestCase):
    """Tests for SQLite persistent storage, recovery, user isolation, and failure handling."""

    def test_schema_version_and_restart_recovery(self):
        """Conversations, tasks, agent contexts, and workflows must survive restart."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "agentforge_test.db")

            mm1 = MemoryManager(db_path=db_path, owner_id="user-1")
            wt1 = WorkflowTracker(db_path=db_path, owner_id="user-1")

            self.assertEqual(mm1.repository.get_schema_version(), SCHEMA_VERSION)

            mm1.initialize_agent("planner", {"mode": "strict"})
            mm1.record_agent_execution("planner", success=True)
            task_id = mm1.create_task("Build REST API", "coding")
            mm1.add_task_result(task_id, "planner", "Step 1: Define endpoints")
            mm1.update_task_status(task_id, "completed")
            mm1.add_conversation_message(
                "system",
                "Token sk-proj-secret1234567890123 should not be saved",
                "Planner Agent",
            )

            wf_id = wt1.start_workflow("Coding Task", "Build REST API")
            wt1.add_agent_execution(
                wf_id, "Planner Agent", {"task": "API"}, "plan-out", success=True
            )
            wt1.end_workflow(wf_id, "completed")

            mm1.repository.close()
            wt1.repository.close()

            # Re-open from disk simulating application restart
            mm2 = MemoryManager(db_path=db_path, owner_id="user-1")
            wt2 = WorkflowTracker(db_path=db_path, owner_id="user-1")

            restored_task = mm2.get_task(task_id)
            self.assertIsNotNone(restored_task)
            assert restored_task is not None
            self.assertEqual(restored_task["status"], "completed")
            self.assertEqual(
                restored_task["results"]["planner"], "Step 1: Define endpoints"
            )

            stats = mm2.get_agent_stats("planner")
            self.assertIsNotNone(stats)
            assert stats is not None
            self.assertEqual(stats["execution_count"], 1)

            history = mm2.get_conversation_history()
            self.assertIn("[REDACTED]", history)
            self.assertNotIn("sk-proj-secret1234567890123", history)

            restored_wf = wt2.get_workflow(wf_id)
            self.assertIsNotNone(restored_wf)
            assert restored_wf is not None
            self.assertEqual(restored_wf["status"], "completed")
            self.assertEqual(len(restored_wf["execution_traces"]), 1)

            mm2.repository.close()
            wt2.repository.close()

    def test_user_data_isolation_and_deletion(self):
        """Users must not see or delete another user's persisted tasks, messages, or workflows."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "isolated.db")
            repo = SQLiteRepository(db_path=db_path)

            mm_a = MemoryManager(repository=repo, owner_id="alice")
            mm_b = MemoryManager(repository=repo, owner_id="bob")
            wt_a = WorkflowTracker(repository=repo, owner_id="alice")
            wt_b = WorkflowTracker(repository=repo, owner_id="bob")

            task_a = mm_a.create_task("Alice private task", "research")
            mm_a.add_conversation_message("user", "Alice secret note", "ResearchAgent")
            wf_a = wt_a.start_workflow("Research Task", "Alice workflow")
            wt_a.end_workflow(wf_a, "completed")

            self.assertIsNone(mm_b.get_task(task_a))
            self.assertEqual(mm_b.get_conversation_history(), "")
            self.assertIsNone(wt_b.get_workflow(wf_a))
            self.assertEqual(len(wt_b.get_all_workflows()), 0)

            # Deleting Bob's data leaves Alice's data intact
            mm_b.create_task("Bob task", "coding")
            mm_b.delete_owner_data()
            self.assertEqual(len(mm_b.task_memory.get_all_tasks()), 0)
            self.assertIsNotNone(mm_a.get_task(task_a))

            repo.close()

    def test_database_error_handling_raises_storage_error(self):
        """Invalid SQLite path (e.g. directory) must raise StorageError safely."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with self.assertRaises(StorageError):
                SQLiteRepository(db_path=tmpdir)
