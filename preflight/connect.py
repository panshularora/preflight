"""Is everything connected? This only asks. It changes nothing and posts nothing.

    python -m preflight.connect

It says whether Produck takes your key, which services the agent can use, and whose GitHub account would post the issue.
"""
import sys

from .produck import Need, Problem, Produck, name_of
from .sources import NEEDS

DASHBOARD = "https://agentic.tryproduck.com/dashboard"
FOR = {"osv": "knows the security holes", "firecrawl": "reads public web pages", "exa": "an AI with ideas for test chats", "github": "reads projects, and posts the issue after your yes"}
WHO = {"me": Need("get the authenticated user", "github", "GET", "/user")}


def connected(produck):
    """Which services can do their jobs, and the name of the GitHub account or None."""
    routes = produck.find({**NEEDS, **WHO})
    ready = {service: all(name in routes and routes[name].ready for name, need in {**NEEDS, **WHO}.items() if need.service == service) for service in FOR}
    if not ready["github"]: return ready, None
    me, = produck.call(routes["me"], [{}], "b => b.login", "Ask whose account this is")
    if not me.ok: raise Problem(f"GitHub is connected in Produck, but it said {me.status or 'nothing'}. Disconnect it there, connect it again and run this once more.")
    return ready, me.value


def main():
    try: ready, account = connected(Produck())
    except Problem as e: sys.exit(str(e))
    print("Produck takes your key.\n")
    for service, what in FOR.items():
        state = "not connected" if not ready[service] else f"connected as {account}" if service == "github" else "ready"
        print(f"  {name_of(service):<11}{state:<30}{what}")
    if account: print(f"\nAll set. {account} posts the issue, but only after you say yes on the page. Start it with: python -m preflight.app")
    elif all(ok for service, ok in ready.items() if service != "github"):
        sys.exit(f"\nOnly GitHub is missing. Open {DASHBOARD}, go to Connections, find GitHub and connect it.\nFirst read step 4 in CONNECT.md: it says what this login can do. Then run this again.")
    else: sys.exit("\nProduck can't offer every service right now. Try again in a few minutes.")


if __name__ == "__main__": main()
