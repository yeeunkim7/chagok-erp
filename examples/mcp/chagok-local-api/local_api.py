"""Local HTTP adapter copied from the Hermes example; keep parity tests in sync."""
import json
import re
from datetime import date
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler
from uuid import UUID


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def reply(status, **fields):
    return json.dumps({"status": status, **fields}, ensure_ascii=False)


def lookup(args, **kwargs):
    requested = args.get("as_of") if isinstance(args, dict) else None
    try:
        valid = isinstance(requested, str) and date.fromisoformat(requested).isoformat() == requested
    except ValueError:
        valid = False
    if not valid:
        return reply("INVALID_DATE")
    try:
        session = json.loads((Path.home() / ".config/chagok-lab/session.json").read_text())
        tenant = str(UUID(session["tenant_id"]))
        token = session["access_token"]
        if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            return reply("LOCAL_SESSION_INVALID")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return reply("LOCAL_SESSION_INVALID")

    path = f"/api/v1/tenants/{tenant}/receivables/summary?" + urlencode({"asOf": requested})
    request = Request("http://127.0.0.1:8080" + path,
                      headers={"Authorization": "Bearer " + token, "Accept": "application/json"},
                      method="GET")
    try:
        opener = build_opener(ProxyHandler({}), NoRedirect())
        with opener.open(request, timeout=10) as response:
            raw = response.read(65537)
        if len(raw) > 65536:
            return reply("UPSTREAM_INVALID_RESPONSE")
        result = json.loads(raw)
    except HTTPError as error:
        return reply({401: "AUTH_REQUIRED", 403: "ACCESS_DENIED"}.get(error.code, "UPSTREAM_HTTP_ERROR"))
    except (URLError, OSError):
        return reply("UPSTREAM_UNAVAILABLE")
    except ValueError:
        return reply("UPSTREAM_INVALID_RESPONSE")

    money = ("invoiceAmount", "allocatedAmount", "outstandingAmount", "overdueAmount", "paymentAmount", "unallocatedAmount")
    counts = ("invoiceCount", "paymentCount", "activeAllocationLineCount")
    if not isinstance(result, dict) or result.get("tenantId") != tenant or result.get("asOf") != requested:
        return reply("UPSTREAM_INVALID_RESPONSE")
    if result.get("allocationState") != "CURRENT":
        return reply("UPSTREAM_INVALID_RESPONSE")
    if any(not isinstance(result.get(k), str) or not re.fullmatch(r"[0-9]+", result[k]) for k in money):
        return reply("UPSTREAM_INVALID_RESPONSE")
    if any(type(result.get(k)) is not int or result[k] < 0 for k in counts):
        return reply("UPSTREAM_INVALID_RESPONSE")
    status = "NO_DATA" if result["invoiceCount"] == result["paymentCount"] == 0 else "DATA"
    safe = {k: result[k] for k in ("tenantId", "asOf", "allocationState", *counts, *money)}
    return reply(status, source="LOCAL_JAVA_API", scope="CURRENT_LEDGER", evidence=path, summary=safe)

