import os

import uvicorn
from dotenv import load_dotenv

load_dotenv()

# Serves app.main:agent_app — every route except auth.router. This is the
# listener MCP's tool calls actually go through (see
# src/config/settings.py::mcp_api_base_url and src/mcp_client/client.py) —
# not run.py's app, which still carries POST /auth/login for the frontend
# and cli.py. Two separate uvicorn processes because a single process can't
# bind two ports for two different ASGI apps; see APIs/app/main.py for why
# these are two apps in the first place.
if __name__ == "__main__":
    uvicorn.run("app.main:agent_app", host="0.0.0.0", port=int(os.getenv("AGENT_API_PORT", "4001")))
