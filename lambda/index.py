import os
import json
import base64
import urllib.request
import urllib.error
from typing import Any, Dict, List, Tuple, Optional

DATAFORSEO_BASE = os.environ.get("DATAFORSEO_BASE", "https://sandbox.dataforseo.com")

def _cors_headers() -> Dict[str, str]:
    return {
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "Content-Type,Authorization",
        "Access-Control-Allow-Methods": "OPTIONS,POST,GET",
    }

def _http_method(event: Dict[str, Any]) -> str:
    method = event.get("httpMethod")
    if not method:
        method = (event.get("requestContext", {}).get("http", {}) or {}).get("method")
    return (method or "GET").upper()

def _auth_header(event: Dict[str, Any]) -> Optional[str]:
    headers = event.get("headers") or {}
    # API GW may lowercase header names
    for k in ("Authorization", "authorization"):
        if k in headers and headers[k]:
            return headers[k]
    return None

def _validate_basic(auth_value: str) -> Tuple[bool, str]:
    """
    Expect 'Basic <base64(login:password)>'.
    We only sanity-check format and base64 decodability to give friendly errors.
    """
    if not auth_value.lower().startswith("basic "):
        return False, "Authorization header must start with 'Basic '."
    token = auth_value.split(" ", 1)[1].strip()
    if not token:
        return False, "Authorization header is missing the base64 token after 'Basic '."
    try:
        decoded = base64.b64decode(token).decode("utf-8")
        if ":" not in decoded:
            return False, "Decoded Basic token must be in the form 'login:password'."
    except Exception:
        return False, "Authorization token is not valid base64."
    return True, ""

def _parse_json_body(event: Dict[str, Any]) -> Dict[str, Any]:
    body = event.get("body")
    if body is None:
        return {}
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body).decode("utf-8")
    try:
        return json.loads(body) if body else {}
    except Exception:
        raise ValueError("Invalid JSON in request body.")

def _validate_post(payload: Dict[str, Any]) -> Tuple[bool, List[str]]:
    errors: List[str] = []
    kws = payload.get("keywords")
    if not isinstance(kws, list) or not kws or not all(isinstance(k, str) and k.strip() for k in kws):
        errors.append("`keywords` must be a non-empty array of non-empty strings.")
    if not isinstance(payload.get("location_code"), int):
        errors.append("`location_code` must be an integer (e.g., 2840 for United States).")
    lang = payload.get("language_code")
    if not isinstance(lang, str) or not lang.strip():
        errors.append("`language_code` must be a non-empty string (e.g., 'en').")
    for dkey in ("date_from", "date_to"):
        if dkey in payload and not (isinstance(payload[dkey], str) and len(payload[dkey]) == 10):
            errors.append(f"`{dkey}` must be 'YYYY-MM-DD' if provided.")
    if "search_partners" in payload and not isinstance(payload["search_partners"], bool):
        errors.append("`search_partners` must be boolean if provided.")
    return (len(errors) == 0, errors)

def _dfseo_post(tasks: List[Dict[str, Any]], auth_header: str) -> Tuple[int, Dict[str, Any]]:
    url = f"{DATAFORSEO_BASE}/v3/keywords_data/google_ads/search_volume/task_post"
    headers = {
        "Authorization": auth_header,
        "Content-Type": "application/json; charset=utf-8",
        "Accept": "application/json",
    }
    req_obj = urllib.request.Request(url, data=json.dumps(tasks).encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req_obj, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return 200, data
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "ignore")
        return e.code, {"error": "dataforseo_http_error", "status": e.code, "message": detail}
    except Exception as e:
        return 502, {"error": "lambda_upstream_error", "message": str(e)}

def _dfseo_get(task_id: str, auth_header: str) -> Tuple[int, Dict[str, Any]]:
    url = f"{DATAFORSEO_BASE}/v3/keywords_data/google_ads/search_volume/task_get/{task_id}"
    headers = {
        "Authorization": auth_header,
        "Accept": "application/json",
    }
    req_obj = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req_obj, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return 200, data
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "ignore")
        return e.code, {"error": "dataforseo_http_error", "status": e.code, "message": detail}
    except Exception as e:
        return 502, {"error": "lambda_upstream_error", "message": str(e)}

def handler(event, context):
    method = _http_method(event)

    # OPTIONS handled by API GW MOCK, but this is fine too
    if method == "OPTIONS":
        return {"statusCode": 200, "headers": _cors_headers(), "body": ""}

    # Read & validate Authorization
    auth = _auth_header(event)
    if not auth:
        return {
            "statusCode": 401,
            "headers": {**_cors_headers(), "Content-Type": "application/json"},
            "body": json.dumps({"error": "unauthorized", "message": "Provide Authorization: Basic <base64(login:password)>."}),
        }
    ok, err = _validate_basic(auth)
    if not ok:
        return {
            "statusCode": 401,
            "headers": {**_cors_headers(), "Content-Type": "application/json"},
            "body": json.dumps({"error": "unauthorized", "message": err}),
        }

    if method == "POST":
        # Create task
        try:
            payload = _parse_json_body(event)
        except ValueError as e:
            return {"statusCode": 400, "headers": {**_cors_headers(), "Content-Type": "application/json"},
                    "body": json.dumps({"error": "bad_request", "message": str(e)})}
        ok, errors = _validate_post(payload)
        if not ok:
            return {"statusCode": 400, "headers": {**_cors_headers(), "Content-Type": "application/json"},
                    "body": json.dumps({"error": "validation_failed", "messages": errors})}
        tasks = [{
            "keywords": payload["keywords"],
            "location_code": payload["location_code"],
            "language_code": payload["language_code"],
            **({"search_partners": payload["search_partners"]} if "search_partners" in payload else {}),
            **({"date_from": payload["date_from"]} if "date_from" in payload else {}),
            **({"date_to": payload["date_to"]} if "date_to" in payload else {}),
        }]
        status, data = _dfseo_post(tasks, auth)
        return {"statusCode": status, "headers": {**_cors_headers(), "Content-Type": "application/json"}, "body": json.dumps(data)}

    if method == "GET":
        # Get task by id
        path_params: Dict[str, Any] = event.get("pathParameters") or {}
        task_id: Optional[str] = path_params.get("id")
        if not task_id or not isinstance(task_id, str) or not task_id.strip():
            return {"statusCode": 400, "headers": {**_cors_headers(), "Content-Type": "application/json"},
                    "body": json.dumps({"error": "validation_failed", "messages": ["`id` path parameter is required."]})}
        status, data = _dfseo_get(task_id.strip(), auth)
        return {"statusCode": status, "headers": {**_cors_headers(), "Content-Type": "application/json"}, "body": json.dumps(data)}

    return {"statusCode": 405, "headers": _cors_headers(), "body": ""}
