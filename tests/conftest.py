"""Test setup that runs before any test module is imported."""

import os

# Tests never send traces to Logfire. The app sends when LOGFIRE_TOKEN is set, and load_dotenv()
# never overwrites a variable that already exists, so blanking it here keeps the token in .env
# out of every test run, locally and in CI.
os.environ["LOGFIRE_TOKEN"] = ""

# Tests check the app as it runs on Cloud Run, with the API docs off, even when a local .env
# turns them on.
os.environ["SHOW_API_DOCS"] = ""
