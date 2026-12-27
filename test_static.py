import ast
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "main.py").read_text(encoding="utf-8")


class ProjectStaticTests(unittest.TestCase):
    def test_main_parses(self):
        ast.parse(SOURCE)

    def test_all_eleven_games_have_launch_branches(self):
        catalog = SOURCE[SOURCE.index("GAMES = {"):SOURCE.index("QUICK_QUESTIONS")]
        keys = re.findall(r'^    "([a-z_]+)": \(', catalog, re.M)
        launch = SOURCE[SOURCE.index("async def launch_game"):SOURCE.index("def vote_keyboard")]
        self.assertEqual(len(keys), 11)
        for key in keys:
            self.assertIn(f'key == "{key}"', launch)

    def test_postgrest_relative_path_keeps_rest_v1_prefix(self):
        self.assertIn('base_url=f"{SUPABASE_URL}/rest/v1/"', SOURCE)
        self.assertIn('self.client.request(method, table', SOURCE)

    def test_render_webhook_service_has_health_route(self):
        render = (ROOT / "render.yaml").read_text(encoding="utf-8")
        self.assertIn("type: web", render)
        self.assertIn("plan: free", render)
        self.assertIn("healthCheckPath: /health", render)
        self.assertIn('app.router.add_get("/health", health)', SOURCE)

    def test_private_roles_require_private_start_before_join(self):
        self.assertIn('private_started=True if message.chat.type == ChatType.PRIVATE else None', SOURCE)
        self.assertIn('Avval botning shaxsiy chatida /start bosing.', SOURCE)


if __name__ == "__main__":
    unittest.main()
