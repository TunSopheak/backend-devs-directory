import os
import re
import sys
import json
import time
from datetime import date, timedelta

import requests
from dotenv import load_dotenv

# the token lives in .env at the project root
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(ROOT, ".env"))

TOKEN = os.getenv("GITHUB_TOKEN")
if not TOKEN:
    sys.exit("GITHUB_TOKEN is missing, add it to the .env file")

URL = "https://api.github.com/graphql"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")

# places people write in their profile location
LOCATIONS = ["Cambodia", "Phnom Penh", "Siem Reap", "Battambang", "Kampot", "Sihanoukville"]

# only the light fields here, activity and repos are fetched in score.py
QUERY = """
query($q: String!, $after: String) {
  search(query: $q, type: USER, first: 100, after: $after) {
    userCount
    pageInfo { hasNextPage endCursor }
    nodes {
      ... on User {
        login name bio location url
      }
    }
  }
}
"""


# send one query, try up to 3 times because GitHub often times out
def run_query(query, variables, tries=3):
    for attempt in range(1, tries + 1):
        try:
            res = requests.post(URL, headers=HEADERS, json={"query": query, "variables": variables}, timeout=30)
        except requests.RequestException as e:
            print("request failed:", e)
        else:
            try:
                data = res.json()
            except ValueError:
                print("not JSON, HTTP", res.status_code, res.text[:200])
            else:
                # a deleted or renamed user is not a reason to retry
                errors = data.get("errors", [])
                if res.ok and data.get("data") and all(e.get("type") == "NOT_FOUND" for e in errors):
                    return data["data"]
                print("API error, HTTP", res.status_code, data.get("errors") or data.get("message"))
                # out of points for this hour, wait until GitHub resets them
                if any(e.get("type") == "RATE_LIMITED" for e in errors):
                    reset = int(res.headers.get("x-ratelimit-reset", 0))
                    time.sleep(max(reset - time.time(), 60))
            if res.status_code == 401:
                sys.exit("bad token, check the .env file")
            if res.status_code in (403, 429):
                time.sleep(60)  # rate limit, give GitHub a break
        if attempt < tries:
            time.sleep(5 * attempt)
    raise RuntimeError("request failed")


# search gives max 1000 users, so split the signup dates until each range fits
def fetch(location, start, end, people, failed):
    q = f'location:"{location}" type:user created:{start}..{end}'
    try:
        result = run_query(QUERY, {"q": q, "after": None})["search"]
        count = result["userCount"]
        print(f"{location}  {start}..{end}  userCount {count}")

        if count > 1000 and start < end:
            middle = start + (end - start) // 2
            fetch(location, start, middle, people, failed)
            fetch(location, middle + timedelta(days=1), end, people, failed)
            return
        if count > 1000:
            print("warning: over 1000 users in one day, some are left out")

        while True:
            for u in result["nodes"]:
                if u:
                    people[u["login"]] = clean(u)  # same login = same person, so no duplicates
            if not result["pageInfo"]["hasNextPage"]:
                break
            time.sleep(1)
            result = run_query(QUERY, {"q": q, "after": result["pageInfo"]["endCursor"]})["search"]
    except RuntimeError:
        print(f"FAILED  {location}  {start}..{end}, will retry later")
        failed.append((location, start, end))


def clean(u):
    return {
        "login": u["login"],
        "name": u["name"],
        # some people type their email in the bio, we don't keep it
        "bio": EMAIL.sub("", u["bio"] or "").strip() or None,
        "location": u["location"],
        "url": u["url"],
    }


def main():
    people = {}
    failed = []
    for place in LOCATIONS:
        fetch(place, date(2008, 1, 1), date.today(), people, failed)

    # one more round for the ranges that failed
    if failed:
        print("retrying", len(failed), "failed ranges")
        time.sleep(60)
        retry, failed = failed, []
        for place, start, end in retry:
            fetch(place, start, end, people, failed)

    if failed:
        for place, start, end in failed:
            print("still missing:", place, f"{start}..{end}")
        sys.exit("some ranges are missing, nothing was saved")

    os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)
    with open(os.path.join(ROOT, "data", "developers.json"), "w", encoding="utf-8") as f:
        json.dump(list(people.values()), f, ensure_ascii=False, indent=2)

    print("total users:", len(people))


if __name__ == "__main__":
    main()
