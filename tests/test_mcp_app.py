import asyncio
import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from pydantic import SecretStr

from backend.settings import Settings
from mcp_app.server import APP_URI, create_travel_mcp


class McpAppTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        root = Path(self.temp_dir.name)
        self.html_path = root / "app.html"
        self.html_path.write_text("<!doctype html><html><body>Travel</body></html>", encoding="utf-8")
        self.data_dir = root / "data"
        self.settings = Settings(
            _env_file=None,
            app_env="test",
            serpapi_api_key=SecretStr("test-serpapi"),
        )
        self.mcp = create_travel_mcp(
            data_dir=self.data_dir,
            html_path=self.html_path,
            settings=self.settings,
        )

    def test_resource_and_tool_metadata(self):
        async def inspect_server():
            tools = await self.mcp.list_tools()
            resources = await self.mcp.list_resources()
            return tools, resources

        tools, resources = asyncio.run(inspect_server())
        self.assertEqual(len(resources), 1)
        self.assertEqual(str(resources[0].uri), APP_URI)
        self.assertEqual(resources[0].mimeType, "text/html;profile=mcp-app")
        self.assertEqual(resources[0].meta, {"ui": {"prefersBorder": False}})

        by_name = {tool.name: tool for tool in tools}
        self.assertEqual(
            by_name["open_travel_studio"].meta,
            {
                "ui": {"resourceUri": APP_URI},
                "com.google.antigravity/ui": {
                    "entrypoints": [
                        {"type": "aux_pane", "title": "Travel Studio"},
                        {"type": "global", "title": "Travel Studio"},
                    ]
                },
            },
        )
        self.assertEqual(by_name["search_trip"].meta, {"ui": {"resourceUri": APP_URI}})
        self.assertEqual(by_name["app_save_trip"].meta, {"ui": {"visibility": ["app"]}})
        self.assertEqual(by_name["app_search_trip"].meta, {"ui": {"visibility": ["app"]}})

    def test_entrypoint_accepts_empty_arguments_and_save_persists(self):
        async def run():
            opened = await self.mcp.call_tool("open_travel_studio", {})
            saved = await self.mcp.call_tool(
                "app_save_trip",
                {
                    "title": "SFO to JFK",
                    "params": {
                        "origin": "San Francisco",
                        "destination": "New York",
                        "departure_date": (date.today() + timedelta(days=10)).isoformat(),
                        "return_date": (date.today() + timedelta(days=14)).isoformat(),
                        "adults": 1,
                        "children": 0,
                        "rooms": 1,
                        "currency": "USD",
                    },
                },
            )
            listed = await self.mcp.call_tool("app_list_trips", {})
            return opened, saved, listed

        opened, saved, listed = asyncio.run(run())
        self.assertEqual(opened.structuredContent["view"], "studio")
        self.assertEqual(len(saved.structuredContent["saved_trips"]), 1)
        self.assertEqual(listed.structuredContent["saved_trips"][0]["title"], "SFO to JFK")
        self.assertTrue((self.data_dir / "trips.json").exists())

    def test_search_trip_normalizes_and_computes_budget(self):
        dep = (date.today() + timedelta(days=10)).isoformat()
        ret = (date.today() + timedelta(days=12)).isoformat()

        def fake_serpapi(params):
            if params["engine"] == "google_flights":
                return {
                    "best_flights": [
                        {
                            "price": 320,
                            "total_duration": 310,
                            "flights": [
                                {
                                    "airline": "Delta",
                                    "flight_number": "DL 101",
                                    "departure_airport": {"id": "SFO", "time": f"{dep} 08:00"},
                                    "arrival_airport": {"id": "JFK", "time": f"{dep} 16:10"},
                                    "duration": 310,
                                }
                            ],
                        }
                    ]
                }
            return {
                "properties": [
                    {
                        "name": "Harbor Hotel",
                        "overall_rating": 4.5,
                        "reviews": 120,
                        "rate_per_night": {"extracted_lowest": 180},
                        "total_rate": {"extracted_lowest": 360},
                    }
                ]
            }

        async def run():
            return await self.mcp.call_tool(
                "search_trip",
                {
                    "origin": "San Francisco",
                    "destination": "New York",
                    "origin_airport": "SFO",
                    "destination_airport": "JFK",
                    "departure_date": dep,
                    "return_date": ret,
                    "currency": "USD",
                },
            )

        with patch("agents.tools.flights_finder.search_serpapi", side_effect=fake_serpapi), patch(
            "agents.tools.hotels_finder.search_serpapi", side_effect=fake_serpapi
        ):
            result = asyncio.run(run())
        structured = result.structuredContent

        self.assertEqual(structured["flight_status"], "available")
        self.assertEqual(structured["hotel_status"], "available")
        self.assertEqual(len(structured["flights"]), 1)
        self.assertEqual(len(structured["hotels"]), 1)
        self.assertEqual(structured["budget"]["known_subtotal"], "680")
        raw_json = json.dumps(structured)
        self.assertIn("Harbor Hotel", raw_json)
