import os
import re
import sys
import json
import math
import time
import random
import shutil
from collections import Counter
from datetime import date
from difflib import SequenceMatcher

from collect import ROOT, run_query

DATA_FILE = os.path.join(ROOT, "data", "developers.json")
CACHE_FILE = os.path.join(ROOT, "data", "details_cache.jsonl")
PUBLIC_FILE = os.path.join(ROOT, "data", "public.json")
DOCS_FILE = os.path.join(ROOT, "docs", "data", "public.json")
OPTOUT_FILE = os.path.join(ROOT, "optout.txt")
CACHE_DAYS = 14

# cheap check first, so we skip the heavy query for inactive people
ACTIVITY_FIELDS = """
  contributionsCollection {
    totalCommitContributions
    totalPullRequestContributions
    totalIssueContributions
  }
"""

USER_FIELDS = """
  contributionsCollection {
    totalCommitContributions
    totalPullRequestContributions
    totalIssueContributions
    contributionCalendar { weeks { contributionDays { date contributionCount } } }
  }
  pullRequests(states: MERGED) { totalCount }
  repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC,
               orderBy: {field: PUSHED_AT, direction: DESC}) {
    nodes {
      name stargazerCount
      primaryLanguage { name }
      repositoryTopics(first: 5) { nodes { topic { name } } }
    }
  }
"""

BACKEND_LANGUAGES = {"Java", "Go", "PHP", "Python", "C#", "Ruby", "Rust", "Kotlin"}

PUBLIC_FIELDS = ["login", "name", "url", "country", "city", "backend", "backend_languages",
                 "frameworks", "score", "score_parts", "contributions"]

FRAMEWORKS = {
    "spring": r"(?<!react-)spring",  # react-spring is a frontend library
    "laravel": r"laravel",
    "django": r"django",
    "fastapi": r"fastapi",
    "nestjs": r"nest\.?js",
    "express": r"\bexpress(\.?js)?\b",
    ".net": r"(?<![a-z0-9])\.net\b|asp\.?net|dotnet",
}
BACKEND_WORD = r"\bback[ -]?end\b"
KEYWORDS = r"\b(rest|web)?apis?\b|\bserver\b|" + BACKEND_WORD

CITIES = {
    "Phnom Penh": ["phnom penh", "phnompenh", "phnum penh", "pp", "ភ្នំពេញ"],
    "Siem Reap": ["siem reap", "siemreap", "សៀមរាប"],
    "Battambang": ["battambang", "batdambang", "បាត់ដំបង"],
    "Sihanoukville": ["sihanoukville", "preah sihanouk", "kampong som", "kompong som", "ព្រះសីហនុ"],
    "Kampot": ["kampot", "កំពត"],
    "Kampong Cham": ["kampong cham", "kompong cham", "កំពង់ចាម"],
    "Kampong Thom": ["kampong thom", "kompong thom", "កំពង់ធំ"],
    "Kampong Speu": ["kampong speu", "kompong speu", "កំពង់ស្ពឺ"],
    "Kampong Chhnang": ["kampong chhnang", "kompong chhnang", "កំពង់ឆ្នាំង"],
    "Kandal": ["kandal", "ta khmao", "takhmao", "កណ្ដាល", "កណ្តាល"],
    "Takeo": ["takeo", "តាកែវ"],
    "Prey Veng": ["prey veng", "ព្រៃវែង"],
    "Svay Rieng": ["svay rieng", "ស្វាយរៀង"],
    "Banteay Meanchey": ["banteay meanchey", "serei saophoan", "sisophon", "poipet", "បន្ទាយមានជ័យ"],
    "Pursat": ["pursat", "ពោធិ៍សាត់"],
    "Kratie": ["kratie", "ក្រចេះ"],
    "Koh Kong": ["koh kong", "កោះកុង"],
    "Kep": ["kep", "កែប"],
    "Mondulkiri": ["mondulkiri", "mondul kiri", "មណ្ឌលគិរី"],
    "Ratanakiri": ["ratanakiri", "ratanak kiri", "រតនគិរី"],
    "Oddar Meanchey": ["oddar meanchey", "otdar meanchey", "ឧត្តរមានជ័យ"],
    "Pailin": ["pailin", "ប៉ៃលិន"],
    "Preah Vihear": ["preah vihear", "ព្រះវិហារ"],
    "Stung Treng": ["stung treng", "steung treng", "ស្ទឹងត្រែង"],
    "Tboung Khmum": ["tboung khmum", "tbong khmum", "ត្បូងឃ្មុំ"],
}
COUNTRY = ["cambodia", "cambodge", "kampuchea", "kh", "កម្ពុជា"]


# ---------- details from GitHub, kept in a cache so we can resume ----------

def load_cache():
    cache = {}
    if os.path.exists(CACHE_FILE):
        with open(CACHE_FILE, encoding="utf-8") as f:
            for line in f:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue  # half written line from a stopped run
                cache[row["login"]] = row
    return cache


# keep only the newest row of people who are still on the list
def trim_cache(cache, logins):
    with open(CACHE_FILE + ".tmp", "w", encoding="utf-8") as f:
        for login in logins:
            f.write(json.dumps(cache[login], ensure_ascii=False) + "\n")
    os.replace(CACHE_FILE + ".tmp", CACHE_FILE)


def is_fresh(row):
    return (date.today() - date.fromisoformat(row["fetched"])).days <= CACHE_DAYS


def contributions(details):
    if not details:
        return 0  # deleted or renamed account
    c = details["contributionsCollection"]
    return c["totalCommitContributions"] + c["totalPullRequestContributions"] + c["totalIssueContributions"]


def fetch_batch(logins, fields, found, failed):
    parts = [f'u{i}: user(login: {json.dumps(login)}) {{ {fields} }}' for i, login in enumerate(logins)]
    try:
        data = run_query("query {" + " ".join(parts) + "}", {}, tries=1 if len(logins) > 1 else 3)
    except RuntimeError:
        # a batch that is too heavy often works in two halves
        if len(logins) > 1:
            half = len(logins) // 2
            fetch_batch(logins[:half], fields, found, failed)
            fetch_batch(logins[half:], fields, found, failed)
        else:
            print("FAILED ", logins[0], ", will retry later")
            failed.append(logins[0])
        return
    for i, login in enumerate(logins):
        found[login] = data[f"u{i}"]


def fetch_all(logins, fields, size, label, save):
    failed = []
    for start in range(0, len(logins), size):
        found = {}
        fetch_batch(logins[start:start + size], fields, found, failed)
        save(found)
        print(f"{label} {min(start + size, len(logins))}/{len(logins)}")
        time.sleep(1)

    if failed:
        print("retrying", len(failed), "failed users")
        time.sleep(60)
        retry, failed = failed, []
        for login in retry:
            found = {}
            fetch_batch([login], fields, found, failed)
            save(found)
    return failed


def fetch_details(logins):
    cache = load_cache()
    todo = [x for x in logins if x not in cache or not is_fresh(cache[x])]
    print(len(logins), "users,", len(logins) - len(todo), "already cached")

    def save(found):
        with open(CACHE_FILE, "a", encoding="utf-8") as f:
            for login, details in found.items():
                cache[login] = {"login": login, "fetched": date.today().isoformat(), "details": details}
                f.write("\n" + json.dumps(cache[login], ensure_ascii=False))

    # inactive people go straight to the cache, active ones need the full query
    active = []

    def split(found):
        active.extend(login for login, details in found.items() if contributions(details))
        save({login: details for login, details in found.items() if not contributions(details)})

    failed = fetch_all(todo, ACTIVITY_FIELDS, 20, "activity", split)
    failed += fetch_all(active, USER_FIELDS, 5, "details", save)

    # an old answer is better than none, but never publish with people missing
    missing = [login for login in failed if login not in cache]
    if missing:
        print("still missing:", ", ".join(missing))
        sys.exit("some users are missing, nothing was changed (run again to resume)")

    trim_cache(cache, logins)
    return {login: cache[login]["details"] for login in logins}


# ---------- backend detection ----------

def split_words(text):
    # TodoApi and my_server become "todo api" and "my server"
    return re.sub(r"([a-z])([A-Z])", r"\1 \2", text).replace("_", " ").lower()


def detect(person, repos):
    languages = Counter(r["primaryLanguage"]["name"] for r in repos if r["primaryLanguage"])
    backend_languages = [name for name, _ in languages.most_common() if name in BACKEND_LANGUAGES]

    # one text for the bio and one for each repo (name + topics)
    bio = person["bio"] or ""
    texts = [bio]
    for r in repos:
        topics = [t["topic"]["name"] for t in r["repositoryTopics"]["nodes"]]
        texts.append(" | ".join([r["name"]] + topics))

    everything = " | ".join(texts).lower()
    frameworks = [name for name, pattern in FRAMEWORKS.items() if re.search(pattern, everything)]
    # a repo counts once, even if its name and topics both say "api"
    keyword_hits = sum(bool(re.search(KEYWORDS, split_words(t))) for t in texts)
    says_backend = bool(re.search(BACKEND_WORD, split_words(bio)))

    strong = bool(frameworks) or keyword_hits >= 2 or says_backend
    if backend_languages == ["Python"] and not frameworks:
        strong = False  # often data or school work, not backend

    if backend_languages and strong:
        level = "high"
    elif backend_languages or frameworks or keyword_hits:
        level = "medium"
    else:
        level = "none"
    return level, backend_languages, frameworks


# ---------- score ----------

def score(details):
    c = details["contributionsCollection"]
    days = [d for w in c["contributionCalendar"]["weeks"] for d in w["contributionDays"]]
    days = sorted(days, key=lambda d: d["date"])[-365:]
    active_days = sum(d["contributionCount"] > 0 for d in days)
    recent_days = sum(d["contributionCount"] > 0 for d in days[-90:])
    merged = details["pullRequests"]["totalCount"]
    stars = sum(r["stargazerCount"] for r in details["repositories"]["nodes"])

    # issues count much less than commits and pull requests
    work = c["totalCommitContributions"] + c["totalPullRequestContributions"] + 0.3 * c["totalIssueContributions"]

    points = {
        "contributions": 4 * math.log1p(work),
        "active_days": 30 * active_days / 365,
        "merged_prs": 5 * math.log1p(merged),
        "stars": 3 * math.log1p(stars),
        "recent": 30 * recent_days / 90,
    }

    # very many contributions on very few days lowers the score
    per_day = work / max(active_days, 1)
    penalty = min(1.0, max(0.5, 20 / per_day)) if per_day else 1.0

    parts = {name: round(value, 2) for name, value in points.items()}
    parts.update(active_day_count=active_days, recent_day_count=recent_days,
                 merged_pr_count=merged, star_count=stars, burst_penalty=round(penalty, 2))
    return round(sum(points.values()) * penalty, 2), parts


# ---------- location ----------

def has_word(text, word):
    if word.isascii():
        return re.search(rf"\b{word}\b", text) is not None
    return word in text  # Khmer has no spaces between words


# find misspelled cities, for example "Pnhom Penh"
def fuzzy_city(text):
    words = [w for w in text.split() if w not in COUNTRY]
    best_city, best = None, 0.8
    for size in (1, 2, 3):
        for i in range(len(words) - size + 1):
            piece = "".join(words[i:i + size])
            for city, names in CITIES.items():
                for name in names:
                    if len(name) < 5:
                        continue  # too short to guess
                    ratio = SequenceMatcher(None, piece, name.replace(" ", "")).ratio()
                    if ratio > best or (ratio == best and not best_city):
                        best_city, best = city, ratio
    return best_city


def normalize(location, fuzzy=None):
    text = (location or "").lower().replace("p.p", "pp")
    text = re.sub(r"[\s\-_,.;:/|()•·]+", " ", text).strip()
    for city, names in CITIES.items():
        if any(has_word(text, n) for n in names):
            return "Cambodia", city
    city = fuzzy_city(text)
    if city:
        if fuzzy is not None:
            fuzzy[f"{location} -> {city}"] += 1
        return "Cambodia", city
    if any(has_word(text, n) for n in COUNTRY):
        return "Cambodia", None
    return None, None


def only_country(location):
    text = location.lower()
    for name in COUNTRY + ["kingdom of"]:
        text = text.replace(name, "")
    return not any(ch.isalnum() for ch in text)


def print_locations(title, people):
    counts = Counter(p["location"] for p in people)
    print(f"\n{title}: {len(counts)} different, {len(people)} users")
    for location, n in counts.most_common():
        print(f"  {n:3}  {location}")


# the file for the website: active backend people only, no bio
def write_public(people):
    public = [
        {field: p[field] for field in PUBLIC_FIELDS}
        for p in people
        if p["active"] and p["backend"] in ("high", "medium")
    ]
    with open(PUBLIC_FILE, "w", encoding="utf-8") as f:
        # one person per line, so the git diff stays readable
        f.write("[\n" + ",\n".join(json.dumps(p, ensure_ascii=False) for p in public) + "\n]\n")
    os.makedirs(os.path.dirname(DOCS_FILE), exist_ok=True)
    shutil.copy(PUBLIC_FILE, DOCS_FILE)  # GitHub Pages can only read docs/
    print("public.json:", len(public), "people")


def read_optout():
    with open(OPTOUT_FILE, encoding="utf-8-sig") as f:
        return {line.strip().lower() for line in f if line.strip()}


# long lists to check by hand, only with --review because CI logs are public
def print_review(people, high, fuzzy):
    print(f"\nfuzzy city matches: {len(fuzzy)} different, {sum(fuzzy.values())} users")
    for match, n in fuzzy.most_common():
        print(f"  {n:3}  {match}")
    print_locations("locations not matched", [p for p in people if not p["country"]])
    print_locations("Cambodia but city unknown", [
        p for p in people if p["country"] and not p["city"] and not only_country(p["location"])])

    print("\n20 random high, please check by hand")
    for p in random.sample(high, min(20, len(high))):
        bio = " ".join((p["bio"] or "-").split())
        print(f"  {p['login']}  {p['backend_languages']}  bio: {bio}")


def main():
    with open(DATA_FILE, encoding="utf-8") as f:
        people = json.load(f)

    # people who opted out are dropped before we fetch anything about them
    optout = read_optout()
    people = [p for p in people if p["login"].lower() not in optout]

    all_details = fetch_details([p["login"] for p in people])

    fuzzy = Counter()
    for p in people:
        details = all_details[p["login"]]
        p["contributions"] = contributions(details)
        p["active"] = p["contributions"] > 0
        p["country"], p["city"] = normalize(p["location"], fuzzy)
        if p["active"]:
            p["backend"], p["backend_languages"], p["frameworks"] = detect(p, details["repositories"]["nodes"])
            p["score"], p["score_parts"] = score(details)
        else:
            p["backend"], p["backend_languages"], p["frameworks"] = "none", [], []
            p["score"], p["score_parts"] = 0, {}

    people.sort(key=lambda p: p["score"], reverse=True)
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(people, f, ensure_ascii=False, indent=2)

    active = [p for p in people if p["active"]]
    levels = Counter(p["backend"] for p in active)
    print(f"active {len(active)}, inactive {len(people) - len(active)}")
    print("high", levels["high"], "medium", levels["medium"], "none", levels["none"])
    write_public(people)

    if "--review" in sys.argv:
        print_review(people, [p for p in active if p["backend"] == "high"], fuzzy)


if __name__ == "__main__":
    main()
