import os
import json

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUBLIC_FILE = os.path.join(ROOT, "data", "public.json")
README_FILE = os.path.join(ROOT, "README.md")

DASHBOARD = "https://tunsopheak.github.io/backend-devs-directory/"
OPTOUT = "https://github.com/TunSopheak/backend-devs-directory/issues/new?template=remove-me.yml"

INTRO = f"""# Backend Devs Directory

Find backend developers by country, ranked by public GitHub activity.
A directory of backend developers in Cambodia: Java, Spring Boot, PHP, Laravel, Python and more.

អ្នកអភិវឌ្ឍន៍ Backend នៅកម្ពុជា

It starts with Cambodia, more countries will follow.

**[Open the dashboard]({DASHBOARD})** to filter by city, language, framework
and activity in the last 90 days.
"""

OUTRO = f"""## How the score works

- Commits and pull requests from the last year. Issues count less.
- Days with activity in the last year, and again for the last 90 days.
- Merged pull requests and stars on own repos.
- Many contributions on very few days lower the score.

Only people with a backend language and clear backend work (a framework, API or
server repos, or "backend" in the bio) are in the tables above. The score shows
public activity, it does not judge skill.

## Remove me from the list

[Open this form]({OPTOUT}) and give your GitHub login.

## Run it yourself

Put `GITHUB_TOKEN=...` in a `.env` file, then:

```
pip install -r requirements.txt
python scripts/update.py
```
"""


def top_table(people):
    lines = ["| # | Developer | City | Languages | Frameworks | Score |", "|---|---|---|---|---|---|"]
    for i, p in enumerate(people, 1):
        link = f"[{p['login']}](https://github.com/{p['login']})"
        languages = ", ".join(p["backend_languages"])
        frameworks = ", ".join(p["frameworks"])
        lines.append(f"| {i} | {link} | {p['city'] or ''} | {languages} | {frameworks} | {p['score']:.1f} |")
    return "\n".join(lines) + "\n"


def main():
    with open(PUBLIC_FILE, encoding="utf-8") as f:
        people = [p for p in json.load(f) if p["backend"] == "high" and p["country"]]

    # public.json is already sorted by score
    sections = [INTRO]
    for country in sorted({p["country"] for p in people}):
        top = [p for p in people if p["country"] == country][:10]
        sections.append(f"## Top 10 in {country}\n\n{top_table(top)}")
    sections.append(OUTRO)

    with open(README_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(sections))
    print("README.md written")


if __name__ == "__main__":
    main()
