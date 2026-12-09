import importlib.util
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.dataflow_traffic import DataflowTraffic
from app.storage.database import Database


def _load_dashboard_modules():
    if "app.dashboard" not in sys.modules:
        pkg = types.ModuleType("app.dashboard")
        pkg.__path__ = [str(Path(__file__).resolve().parents[1] / "app" / "dashboard")]
        sys.modules["app.dashboard"] = pkg

    dash_dir = Path(__file__).resolve().parents[1] / "app" / "dashboard"
    spec_tf = importlib.util.spec_from_file_location(
        "app.dashboard.dashboard_transform", dash_dir / "dashboard_transform.py"
    )
    mod_tf = importlib.util.module_from_spec(spec_tf)
    sys.modules["app.dashboard.dashboard_transform"] = mod_tf
    spec_tf.loader.exec_module(mod_tf)

    spec_cmd = importlib.util.spec_from_file_location(
        "app.dashboard.dashboard_command", dash_dir / "dashboard_command.py"
    )
    mod_cmd = importlib.util.module_from_spec(spec_cmd)
    sys.modules["app.dashboard.dashboard_command"] = mod_cmd
    spec_cmd.loader.exec_module(mod_cmd)
    return mod_tf, mod_cmd


class TestNodeRegistryPersistence(unittest.TestCase):
    def test_dashboard_ignores_events_from_unregistered_nodes(self):
        mod_tf, _ = _load_dashboard_modules()
        from app.dashboard.dashboard_cuc import Dashboard_CUC

        health = MagicMock()
        health.expected_nodes = ["outdoor-01", "grain-01"]
        transformer = mod_tf.DashboardTransform()
        dashboard = Dashboard_CUC.__new__(Dashboard_CUC)
        dashboard._health_monitor = health
        dashboard.transformer = transformer
        dashboard.server = MagicMock()

        dashboard.on_ai_evaluated({"result": {"node_id": "grain-02"}})
        dashboard.on_node_status_changed(
            {"node": {"node_id": "grain-02", "online": True}}
        )

        self.assertNotIn("grain-02", transformer._zones)
        dashboard.server.broadcast_threadsafe.assert_not_called()

    def test_register_visibility_and_unregister_persist_in_sqlite(self):
        mod_tf, mod_cmd = _load_dashboard_modules()

        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "test_granary.db"
            db = Database()
            db.db_path = db_path
            db.db_dir = db_path.parent
            self.assertTrue(db.connect())
            self.assertTrue(db.initialize())

            health = MagicMock()
            tf = mod_tf.DashboardTransform()
            cmd = mod_cmd.DashboardCommand(
                command_manager=MagicMock(),
                dataflow_traffic=DataflowTraffic(),
                transformer=tf,
                health_monitor=health,
                database=db,
            )

            # 1. Register grain-01 & grain-02
            res1 = cmd.register_node("grain-01")
            res2 = cmd.register_node("grain-02")
            self.assertTrue(res1["ok"])
            self.assertTrue(res2["ok"])
            self.assertTrue(res1["zone"]["visible"])

            # 2. Hide grain-01
            vis_res = cmd.set_node_visibility("grain-01", False)
            self.assertTrue(vis_res["ok"])
            self.assertFalse(vis_res["zone"]["visible"])

            # 3. Reopen DB (simulating power loss / restart)
            db.close()
            db2 = Database()
            db2.db_path = db_path
            db2.db_dir = db_path.parent
            self.assertTrue(db2.connect())
            self.assertTrue(db2.initialize())
            nodes = db2.list_registered_nodes("grain")
            self.assertEqual(
                nodes,
                [
                    {"node_id": "grain-01", "node_type": "grain", "is_visible": False},
                    {"node_id": "grain-02", "node_type": "grain", "is_visible": True},
                ],
            )

            # 4. Show grain-01 again & remove grain-02
            cmd2 = mod_cmd.DashboardCommand(
                command_manager=MagicMock(),
                dataflow_traffic=DataflowTraffic(),
                transformer=mod_tf.DashboardTransform(),
                health_monitor=health,
                database=db2,
            )
            cmd2._transformer.register_known_node("grain-01", visible=False)
            cmd2._transformer.register_known_node("grain-02", visible=True)

            self.assertTrue(cmd2.set_node_visibility("grain-01", True)["zone"]["visible"])
            self.assertTrue(cmd2.remove_node("grain-02")["ok"])

            nodes_after = db2.list_registered_nodes("grain")
            self.assertEqual(
                nodes_after,
                [{"node_id": "grain-01", "node_type": "grain", "is_visible": True}],
            )
            db2.close()


if __name__ == "__main__":
    unittest.main()
