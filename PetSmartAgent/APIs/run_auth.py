import os

import uvicorn
from dotenv import load_dotenv

load_dotenv()

# Serves app.main:auth_app — POST /auth/login, /auth/signup, GET /auth/me and
# nothing else. Its own process so it can be placed on its own network: the
# agent must have no host it can address that answers /auth/login at all.
#
# Excluding auth.router from the agent-facing app was not sufficient on its
# own. Push dispatch (APIs POSTs a turn to the agent) forces api and agent
# onto a shared Docker network, and Docker networks are bidirectional — so
# the agent could still address the human-facing listener by name. Verified
# before this split: 404 on :4001, 200 on :4000, from inside the agent.
if __name__ == "__main__":
    uvicorn.run("app.main:auth_app", host="0.0.0.0", port=int(os.getenv("AUTH_API_PORT", "4009")))
