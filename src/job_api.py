# src/job_api.py
import os
import time
import json
from dotenv import load_dotenv

load_dotenv()

APIFY_TOKEN = (os.getenv("APIFY_TOKEN") or os.getenv("APIFY_API_TOKEN") or "").strip()
APIFY_LINKEDIN_ACTOR = os.getenv("APIFY_LINKEDIN_ACTOR", "BHzefUZlZRKWxkTck")
APIFY_NAUKRI_ACTOR = os.getenv("APIFY_NAUKRI_ACTOR", "alpcnRV9YI9lYVPWk")
SAMPLE_JOBS_PATH = os.getenv("SAMPLE_JOBS_PATH", "sample_jobs.json")

try:
    from apify_client import ApifyClient
    _HAS_APIFY = True
except Exception:
    ApifyClient = None
    _HAS_APIFY = False

_client = None
if _HAS_APIFY and APIFY_TOKEN:
    try:
        _client = ApifyClient(APIFY_TOKEN)
    except Exception:
        _client = None

# simple in-memory cache to avoid repeated actor calls during dev
_cached_results = {"linkedin": None, "naukri": None}


def _load_sample_jobs():
    try:
        with open(SAMPLE_JOBS_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"[job_api] Could not load sample jobs: {e}")
        return []


def _extract_items_from_dataset_response(dataset_client):
    """
    Try several ways to get list of items from a dataset client response:
    - dataset_client.list_items() -> dict with 'items' or ListPage-like object
    - dataset_client.iterate_items() -> iterator
    - dataset_client.get_items() or dataset_client.get() fallback
    Returns a list.
    """
    # Try list_items()
    try:
        resp = dataset_client.list_items()
        # If resp is dict-like with 'items'
        if isinstance(resp, dict) and "items" in resp:
            return resp.get("items", [])
        # If resp has 'items' attr (ListPage-like)
        if hasattr(resp, "items"):
            maybe = getattr(resp, "items")
            # if it's callable (method), call it (some clients)
            if callable(maybe):
                try:
                    return maybe()
                except Exception:
                    pass
            else:
                return list(maybe) if hasattr(maybe, "__iter__") else maybe
        # If resp is iterable
        try:
            return list(resp)
        except TypeError:
            pass
    except Exception:
        pass

    # Try iterate_items()
    try:
        if hasattr(dataset_client, "iterate_items"):
            items = list(dataset_client.iterate_items())
            return items
    except Exception:
        pass

    # Try get()
    try:
        if hasattr(dataset_client, "get"):
            resp = dataset_client.get()
            if isinstance(resp, dict) and "items" in resp:
                return resp.get("items", [])
    except Exception:
        pass

    # Last resort: return empty list
    return []


def _start_actor_and_fetch_items(actor_id: str, run_input: dict, timeout_seconds: int = 120, poll_interval: int = 2):
    """
    Start actor run, poll using client.runs.get(run_id) (with fallback attempts),
    then fetch dataset items robustly. Returns list of items.
    """
    if _client is None:
        raise RuntimeError("Apify client not configured.")

    try:
        run = _client.actor(actor_id).call(run_input=run_input)
    except Exception as e:
        raise RuntimeError(f"Failed to start actor {actor_id}: {e}")

    run_id = run.get("id")
    dataset_id = run.get("defaultDatasetId")

    # Poll run status using runs.get (preferred) with fallback attempts
    elapsed = 0
    while elapsed < timeout_seconds:
        try:
            run_info = _client.runs.get(run_id)
        except Exception:
            # fallback to actor(...).get_run(run_id)
            try:
                run_info = _client.actor(actor_id).get_run(run_id)
            except Exception:
                run_info = {}
        status = run_info.get("status")
        if status in ("SUCCEEDED", "FAILED", "ABORTED"):
            break
        time.sleep(poll_interval)
        elapsed += poll_interval

    # If dataset id is present, fetch items robustly
    items = []
    if dataset_id:
        try:
            dataset_client = _client.dataset(dataset_id)
            items = _extract_items_from_dataset_response(dataset_client)
        except Exception as e:
            print(f"[job_api] Error fetching dataset items: {e}")
            items = []
    return items


def _is_paid_actor_error(exc: Exception):
    text = str(exc).lower()
    return "rent a paid actor" in text or "paid actor" in text or "rent this actor" in text


def fetch_linkedin_jobs(keywords: str, location: str = "india", rows: int = 60):
    # return cached if present
    if _cached_results["linkedin"] is not None:
        return _cached_results["linkedin"]

    if _client is None:
        print("[job_api] Apify client unavailable; using sample jobs.")
        jobs = _load_sample_jobs()
        _cached_results["linkedin"] = jobs
        return jobs

    run_input = {
        "title": keywords,
        "location": location,
        "rows": rows,
        "proxy": {"useApifyProxy": True, "apifyProxyGroups": ["RESIDENTIAL"]},
    }

    try:
        items = _start_actor_and_fetch_items(APIFY_LINKEDIN_ACTOR, run_input)
        jobs = []
        for it in items:
            jobs.append({
                "title": it.get("title") or it.get("jobTitle") or "",
                "companyName": it.get("companyName") or it.get("company") or "",
                "location": it.get("location") or it.get("jobLocation") or "",
                "link": it.get("link") or it.get("url") or it.get("jobUrl") or "",
                "raw": it
            })
        if not jobs:
            jobs = _load_sample_jobs()
        _cached_results["linkedin"] = jobs
        return jobs
    except Exception as e:
        if _is_paid_actor_error(e):
            print(f"[job_api] LinkedIn actor requires payment/rental: {e}")
        else:
            print(f"[job_api] Error fetching LinkedIn jobs: {e}")
        jobs = _load_sample_jobs()
        _cached_results["linkedin"] = jobs
        return jobs


def fetch_naukri_jobs(keywords: str, location: str = "india", rows: int = 60):
    if _cached_results["naukri"] is not None:
        return _cached_results["naukri"]

    if _client is None:
        print("[job_api] Apify client unavailable; using sample jobs.")
        jobs = _load_sample_jobs()
        _cached_results["naukri"] = jobs
        return jobs

    run_input = {
        "keyword": keywords,
        "maxJobs": rows,
        "freshness": "all",
        "sortBy": "relevance",
        "experience": "all",
    }

    try:
        items = _start_actor_and_fetch_items(APIFY_NAUKRI_ACTOR, run_input)
        jobs = []
        for it in items:
            jobs.append({
                "title": it.get("title") or it.get("jobTitle") or "",
                "companyName": it.get("companyName") or it.get("company") or "",
                "location": it.get("location") or it.get("jobLocation") or "",
                "url": it.get("link") or it.get("url") or it.get("jobUrl") or "",
                "raw": it
            })
        if not jobs:
            jobs = _load_sample_jobs()
        _cached_results["naukri"] = jobs
        return jobs
    except Exception as e:
        print(f"[job_api] Error fetching Naukri jobs: {e}")
        jobs = _load_sample_jobs()
        _cached_results["naukri"] = jobs
        return jobs
