import os
import re
import json
import shutil
from collections import Counter
from datetime import date
from html import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")
PUBLIC_FILE = os.path.join(ROOT, "data", "public.json")
OPTOUT_FILE = os.path.join(ROOT, "optout.txt")

SITE = "https://tunsopheak.github.io/backend-devs-directory/"
MIN_PEOPLE = 10
TOP = 20

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <meta name="description" content="{description}">
  <link rel="canonical" href="{url}">
  <link rel="icon" href="{home}favicon.svg">
  <link rel="stylesheet" href="{home}style.css">
</head>
<body>
  <header>
    <div class="wrap">
      <p><a href="{home}">Backend Devs Directory</a></p>
      <h1>{title}</h1>
    </div>
  </header>

  <main class="wrap">
    <p>{intro}</p>
    <table class="top">
      <thead><tr><th>#</th><th>Developer</th><th>Languages</th><th>Score</th></tr></thead>
      <tbody>
{rows}
      </tbody>
    </table>
    <p><a href="{home}">Search and filter everyone on the dashboard</a></p>
    <nav class="browse" aria-label="Other lists">
{links}
    </nav>
  </main>

  <footer>
    <div class="wrap">
      <p>Data is public GitHub activity. Scores are not a judgement of skill.</p>
      <p><a href="https://github.com/TunSopheak/backend-devs-directory/issues/new?template=remove-me.yml">Remove me from the list</a></p>
    </div>
  </footer>
</body>
</html>
"""


def slug(name):
    name = name.lower().replace("#", "sharp")
    return re.sub(r"[^a-z0-9]+", "-", name).strip("-")


def load_people():
    with open(OPTOUT_FILE, encoding="utf-8-sig") as f:
        optout = {line.strip().lower() for line in f if line.strip()}
    with open(PUBLIC_FILE, encoding="utf-8") as f:
        people = json.load(f)
    # same people as the default dashboard view, already sorted by score
    return [p for p in people
            if p["backend"] == "high" and p["country"] and p["login"].lower() not in optout]


# one entry per page, a list with too few people gets no page
def plan_pages(people):
    pages = []

    def add(path, label, title, group):
        if len(group) >= MIN_PEOPLE:
            pages.append({"path": path, "label": label, "title": title, "people": group})

    for country, _ in Counter(p["country"] for p in people).most_common():
        base = slug(country) + "/"
        local = [p for p in people if p["country"] == country]
        add(base, country, f"Top backend developers in {country}", local)

        for city, _ in Counter(p["city"] for p in local if p["city"]).most_common():
            add(base + slug(city) + "/", city, f"Top backend developers in {city}, {country}",
                [p for p in local if p["city"] == city])

        for language, _ in Counter(x for p in local for x in p["backend_languages"]).most_common():
            add(base + slug(language) + "/", language, f"Top {language} backend developers in {country}",
                [p for p in local if language in p["backend_languages"]])
    return pages


def page_links(pages, home, current=None):
    return "\n".join(f'      <a href="{home}{p["path"]}">{escape(p["label"])}</a>'
                     for p in pages if p is not current)


def build_page(page, pages):
    home = "../" * page["path"].count("/")
    top = page["people"][:TOP]
    where = page["title"].removeprefix("Top ")
    rows = "\n".join(
        f'        <tr><td>{i}</td><td><a href="https://github.com/{escape(p["login"])}">{escape(p["login"])}</a></td>'
        f'<td>{escape(", ".join(p["backend_languages"]))}</td><td>{p["score"]:.1f}</td></tr>'
        for i, p in enumerate(top, 1))
    return PAGE.format(
        title=escape(page["title"]),
        description=escape(f"The top {len(top)} {where}, ranked by public GitHub activity, with languages and scores."),
        intro=escape(f"The top {len(top)} of {len(page['people']):,} {where}, ranked by public GitHub activity."),
        url=SITE + page["path"], home=home, rows=rows, links=page_links(pages, home, page))


# fill the parts of the main page between the "generated" marks
def update_main_page(pages):
    file = os.path.join(DOCS, "index.html")
    with open(file, encoding="utf-8") as f:
        html = f.read()

    data = {"@context": "https://schema.org", "@graph": [
        {"@type": "WebSite", "name": "Backend Devs Directory", "url": SITE},
        {"@type": "ItemList", "name": "Backend developer lists", "itemListElement": [
            {"@type": "ListItem", "position": i, "name": p["title"], "url": SITE + p["path"]}
            for i, p in enumerate(pages, 1)]},
    ]}
    blocks = {
        "json-ld": '  <script type="application/ld+json">\n' + json.dumps(data, indent=2) + "\n  </script>",
        "links": page_links(pages, ""),
    }
    for name, block in blocks.items():
        pattern = rf"(<!-- generated: {name} -->\n).*?([ ]*<!-- end -->)"
        html, found = re.subn(pattern, lambda m: m[1] + block + "\n" + m[2], html, flags=re.S)
        if found != 1:
            raise SystemExit(f"docs/index.html has no place for {name}")
    with open(file, "w", encoding="utf-8") as f:
        f.write(html)


def read(path):
    if not os.path.exists(path):
        return ""
    with open(path, encoding="utf-8") as f:
        return f.read()


def main():
    pages = plan_pages(load_people())
    sitemap_file = os.path.join(DOCS, "sitemap.xml")
    old_dates = dict(re.findall(r"<loc>(.*?)</loc><lastmod>(.*?)</lastmod>", read(sitemap_file)))
    today = date.today().isoformat()

    new = {p["path"]: build_page(p, pages) for p in pages}
    same = {path for path, html in new.items() if html == read(os.path.join(DOCS, path, "index.html"))}

    # remove old pages first, so a list that got too small does not stay online
    for name in os.listdir(DOCS):
        if os.path.exists(os.path.join(DOCS, name, "index.html")):
            shutil.rmtree(os.path.join(DOCS, name))
    for path, html in new.items():
        os.makedirs(os.path.join(DOCS, path), exist_ok=True)
        with open(os.path.join(DOCS, path, "index.html"), "w", encoding="utf-8") as f:
            f.write(html)

    update_main_page(pages)

    # lastmod only moves when the page really changed, the main page follows the lists
    dates = {path: old_dates.get(SITE + path, today) if path in same else today for path in new}
    dates = {"": max(dates.values(), default=today), **dates}
    urls = "\n".join(f"  <url><loc>{SITE}{path}</loc><lastmod>{day}</lastmod></url>" for path, day in dates.items())
    with open(sitemap_file, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n'
                f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}\n</urlset>\n')
    with open(os.path.join(DOCS, "robots.txt"), "w", encoding="utf-8") as f:
        f.write(f"User-agent: *\nAllow: /\n\nSitemap: {SITE}sitemap.xml\n")
    print("seo pages:", len(pages))


if __name__ == "__main__":
    main()
