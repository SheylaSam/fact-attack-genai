"""Agent settings: defaults, environment overrides and the tool-mode validation."""
import contextlib
import importlib
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import config

SETTINGS = "src.agent.settings"
AGENT_ENV = ("AGENT_TOOL_MODE", "AGENT_TOOL_TRANSPORT", "AGENT_INDEX_DIR", "AGENT_TRACE_DIR")


@contextlib.contextmanager
def settings_with_env(**env):
    """Reload the settings module under a controlled AGENT_* environment, then restore it for later tests."""
    cleaned = {k: v for k, v in os.environ.items() if k not in AGENT_ENV}
    try:
        with patch.dict(os.environ, {**cleaned, **env}, clear=True):
            if SETTINGS in sys.modules:
                yield importlib.reload(sys.modules[SETTINGS])
            else:
                yield importlib.import_module(SETTINGS)
    finally:
        if SETTINGS in sys.modules:
            importlib.reload(sys.modules[SETTINGS])


class AgentSettingsTests(unittest.TestCase):
    def test_check_limits(self):
        with settings_with_env() as s:
            self.assertEqual(s.MAX_CHECKS, 2)
            self.assertEqual(s.MAX_RESEARCH_STEPS, 1)

    def test_defaults(self):
        with settings_with_env() as s:
            self.assertEqual(s.MAX_STEPS, 5)
            self.assertEqual(s.MAX_REQUESTS, 12)
            self.assertEqual(s.MAX_PASSAGES, 10)
            self.assertEqual(s.MAX_CLAIM_CHARS, 1000)
            self.assertEqual(s.LLM_TIMEOUT_S, 180.0)
            self.assertEqual(s.LLM_MAX_TOKENS, 1024)
            self.assertEqual(s.LANGUAGES, ("de", "fr", "it"))
            self.assertEqual((s.GUARD_SCORE_MARGIN, s.GUARD_MIN_HITS_RATIO, s.GUARD_NONE_BELOW), (0.01, 0.0, None))
            self.assertEqual(s.TOOL_MODE, "json")
            self.assertEqual(s.INDEX_DIR, config.REPO_ROOT / ".rag-index" / "agent-sources")
            self.assertEqual(s.TRACE_DIR, config.REPO_ROOT / ".agent-traces")

    def test_default_tool_mode_is_the_decision_of_the_recorded_smokes(self):
        results = Path(__file__).resolve().parents[1] / "results" / "genai"
        for name, cap in (("agent_tool_smoke.json", 6), ("agent_native_smoke.json", 4)):
            with self.subTest(smoke=name):
                smoke = json.loads((results / name).read_text(encoding="utf-8"))
                self.assertTrue(smoke["complete"])
                self.assertLessEqual(smoke["requests_used"], cap)
                with settings_with_env() as s:
                    self.assertEqual(s.TOOL_MODE, smoke["recommended_tool_mode"])

    def test_directories_and_native_mode_from_environment(self):
        with settings_with_env(AGENT_TOOL_MODE="native", AGENT_INDEX_DIR="/tmp/idx", AGENT_TRACE_DIR="/tmp/trc") as s:
            self.assertEqual(s.TOOL_MODE, "native")
            self.assertEqual(s.INDEX_DIR, Path("/tmp/idx"))
            self.assertEqual(s.TRACE_DIR, Path("/tmp/trc"))

    def test_invalid_tool_mode(self):
        with self.assertRaises(ValueError):
            with settings_with_env(AGENT_TOOL_MODE="xml"):
                pass  # the reload inside the helper raises
        with settings_with_env() as s:  # the helper restored the environment: defaults are back for later tests
            self.assertEqual(s.TOOL_MODE, "json")

    def test_tool_transport_default_and_validation(self):
        with settings_with_env() as s:
            self.assertEqual(s.TOOL_TRANSPORT, "lokal")
            self.assertEqual((s.MCP_START_TIMEOUT_S, s.MCP_CALL_TIMEOUT_S), (120.0, 120.0))
        with settings_with_env(AGENT_TOOL_TRANSPORT="mcp") as s:
            self.assertEqual(s.TOOL_TRANSPORT, "mcp")
        with self.assertRaises(ValueError):
            with settings_with_env(AGENT_TOOL_TRANSPORT="xml"):
                pass  # the reload inside the helper raises
        with settings_with_env() as s:
            self.assertEqual(s.TOOL_TRANSPORT, "lokal")


if __name__ == "__main__":
    unittest.main()
