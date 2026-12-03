"""Regenerate dark_mode.svg / light_mode.svg with live GitHub stats.

Runs daily via GitHub Actions. Stdlib only, no dependencies.
"""
import calendar
import hashlib
import html
import json
import os
import urllib.request
from datetime import date, datetime, timezone

USER = os.environ.get("GITHUB_REPOSITORY_OWNER", "CHANGE_ME")  # set automatically in Actions
BIRTHDAY = date(2004, 4, 5)
JOINED_YEAR = 2022  # account creation year, never changes
W = 56  # info column width in characters

ART = r"""
                                 . ..        .                .       .  .      
                                          .   .            .                .   
   .                    .                                    .                  
                         .                             .          . . .         
        .         ..                             .               .       .      
                         .                            .     . .                 
                    .   .                     .   .               .     .      .
.          .       .       .  .     ..-=-....          . .                 .    
                                .:=++*########+.                                
         .                   .:=*-+####%%%%%%%##*-        .        .     .      
    .         .            .+#%#%%%%%%%%%%%%@%%%%*=-   .                   . .  
     .         .  .  .    .#%%###%%%%%%%%%%#%#%@@%%#*.   .          .          .
     .            .       *#**%%%%%#*+==-----==*@@%###.      .             . .. 
                    .    +#@@@%*+==-----------===*%@%#-   .     .  .           .
       .     .           #@@@*+==---::::---------=#@@@-                       . 
 .                  .    -@@%+++**##*==--=+*%%#*++*@@%-               .         
           .              %@%+**+++*##*==+*#*+***++@@%. .  .                    
       .                  +%%%*+*##**+****++*###+*#%%=         .                
                    .     =+*=+==+++==*--+==++++==-*+.            .             
             .            :++==------+=-:-==----===*-                           
        ..           .     -=+==---===+=-==+=-----==.                           
                      .    :=*+===+===****+==+===++-       .           .        
                     .       =++=+*#*++==++*##*=++-                   .         
                              *++==========++=+++*   .  . .  . .           .  . 
                         ..   :**+=--=++*++=-=+**-  .          .        .    .  
            .      .           =#**=---====-=+***:         .       .            
                               .+#%*++=====+*##*==@@+    ..               . .   
       .                        =+*%%##***##%#+==-#@@%+.                .       
      ..      ..             .  -=++*#%%%%%*++===-=+%@%#=                     . 
   .                      ..   *#===++++++++===--===*@%%#%*-.              .    
    .      .                  -@%+===+++++=====---=+%%%%%%%%%##*=:              
                 .           =%%#++=========-----=+%%%%%%%%%%%#%%%%%%#=.     .  
    .                  .  +##%%%%+=+========----==%%%%%%%%%%%%%%%%%%####%*.     
    .     .           .*#%%%%%%%%*====-----------%%%%%%%%%%%%%%%%%%%%%%%%%##*.  
      .     .      :*#%%%%%#%%%%%%*----::::::::#%%%%@@%%%%%%%%%%%%%%%%%%%%%%%%: 
                 +#%%%%%%%%%%%%%%%%%*::::::::+%%%%@@@@@@@@@@%%%%%%%%%%%%%%%%%%%.
           .   =#%%%%%%%%%%%%%%%%%%%%%+:::::#@@@@@@@%%%%%%%%%%%%%%%%%%%%%@@%%%%*
              *%%%%%%%%%%%%%@@@@%%%%%%%%+:+@@@@@%%%%%%%%%%%%%%%%%%%%%%%%@@@%%%%%
             -%%%%%%%%%%%%@@%%%%@@@@@@@@%%@%%%%%%%%%%%%%%%%%%%%%%%%%%%%%@@@%%%%%
             %%%%%%%%%%%%%%%%%%%%%%%%%%%%##%%%%%%%%%%%%%%%%%%%%%%%@%%%%@@@@%%%%%
      .     :%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%@%%%%@@@@%%%%%
            =%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%@@@%@@@@@%%%%%
   .   . .  +%@%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%@@@@@@@@@%%%%%
            #%%@@%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%@@@@@@@@@%%%%%
"""

# two tokens by design: the Actions GITHUB_TOKEN yields the contribution-style
# commit count (public + private activity), while a PAT (ACCESS_TOKEN secret)
# sees private repos for the repo list and LOC walk. Either falls back to the other.
TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("ACCESS_TOKEN") or ""
PRIV_TOKEN = os.environ.get("ACCESS_TOKEN") or TOKEN


def gh(url, payload=None, token=None, method=None):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode() if payload else None,
        headers={"Authorization": f"Bearer {token or TOKEN}", "Accept": "application/vnd.github+json"},
        method=method,
    )
    with urllib.request.urlopen(req) as r:
        return r.status, json.loads(r.read() or "{}")


def graphql(query, variables=None, token=None):
    _, resp = gh("https://api.github.com/graphql", {"query": query, "variables": variables or {}}, token)
    if resp.get("errors"):
        raise RuntimeError(resp["errors"])
    return resp["data"]


def age(b, t):
    years = t.year - b.year - ((t.month, t.day) < (b.month, b.day))
    months = (t.month - b.month - (t.day < b.day)) % 12
    if t.day >= b.day:
        days = t.day - b.day
    else:
        pm_year, pm = (t.year, t.month - 1) if t.month > 1 else (t.year - 1, 12)
        days = calendar.monthrange(pm_year, pm)[1] - b.day + t.day
    return years, months, days


LEDGER = "stats.json"  # permanent record: repos we lose access to keep their last known numbers


def load_ledger():
    try:
        with open(LEDGER, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {"repos": {}, "commits": 0, "contributed": 0}


def ledger_key(n):
    # the repo is public: private repo / employer org names must never be written to it
    if not n["isPrivate"]:
        return n["nameWithOwner"]
    return "private:" + hashlib.sha256(n["nameWithOwner"].encode()).hexdigest()[:12]


def fetch_stats():
    yr_aliases = "\n".join(
        f'y{y}: contributionsCollection(from: "{y}-01-01T00:00:00Z", to: "{y + 1}-01-01T00:00:00Z")'
        " { totalCommitContributions restrictedContributionsCount }"
        for y in range(JOINED_YEAR, datetime.now(timezone.utc).year + 1)
    )
    contrib = graphql(f'query {{ user(login: "{USER}") {{ {yr_aliases} }} }}')["user"]
    commits = sum(v["totalCommitContributions"] + v["restrictedContributionsCount"] for v in contrib.values())
    # shortcut: first 100 repos only, upgrade by paginating if you pass 100
    u = graphql(f"""
    query {{
      user(login: "{USER}") {{
        id
        followers {{ totalCount }}
        repositories(first: 100, ownerAffiliations: [OWNER, COLLABORATOR, ORGANIZATION_MEMBER]) {{
          nodes {{ nameWithOwner stargazerCount isFork isPrivate owner {{ login }} }}
        }}
        repositoriesContributedTo(first: 1, contributionTypes: [COMMIT, PULL_REQUEST, REPOSITORY]) {{
          totalCount
        }}
      }}
    }}""", token=PRIV_TOKEN)["user"]
    old = load_ledger()
    repos = old["repos"]
    for n in u["repositories"]["nodes"]:
        key = ledger_key(n)
        prev = repos.get(key, {})
        entry = {"stars": n["stargazerCount"] if n["owner"]["login"] == USER else 0,
                 "add": prev.get("add", 0), "del": prev.get("del", 0)}
        if not n["isFork"]:
            try:
                entry["add"], entry["del"] = loc_repo(n["nameWithOwner"], u["id"])
            except Exception as e:
                print(f"loc failed, keeping previous numbers: {e}")
        repos[key] = entry
    # counts only ever grow: losing org access must not shrink them
    new = {"repos": dict(sorted(repos.items())), "commits": max(commits, old["commits"]),
           "contributed": max(u["repositoriesContributedTo"]["totalCount"], old["contributed"])}
    with open(LEDGER, "w", encoding="utf-8") as f:
        json.dump(new, f, indent=1)
    add = sum(r["add"] for r in repos.values())
    rem = sum(r["del"] for r in repos.values())
    return {"followers": u["followers"]["totalCount"], "repos": len(repos), "contributed": new["contributed"],
            "stars": sum(r["stars"] for r in repos.values()), "commits": new["commits"],
            "loc_add": add, "loc_del": rem, "loc": add - rem}


LOC_QUERY = """
query($owner: String!, $name: String!, $id: ID!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    defaultBranchRef { target { ... on Commit {
      history(first: 100, author: {id: $id}, after: $cursor) {
        pageInfo { hasNextPage endCursor }
        nodes { oid additions deletions }
      }
    } } }
  }
}"""


# generated / vendored files that shouldn't count as "my code"
SKIP_DIRS = ("node_modules/", ".next/", "dist/", "build/", "out/", ".vercel/", "coverage/", "vendor/")
SKIP_NAMES = ("package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb", "composer.lock", "poetry.lock", "Cargo.lock")
SKIP_EXT = (".min.js", ".min.css", ".map", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".woff", ".woff2", ".ttf", ".mp4", ".lock")
BIG_COMMIT = 300  # only commits this large are inspected per-file (keeps API calls low)


def skipped(path):
    return path.endswith(SKIP_EXT) or path.rsplit("/", 1)[-1] in SKIP_NAMES or any(f"/{d}" in f"/{path}" for d in SKIP_DIRS)


def generated_lines(nwo, oid):
    # shortcut: REST lists max 300 files per commit, upgrade by paginating if commits that big matter
    _, c = gh(f"https://api.github.com/repos/{nwo}/commits/{oid}", token=PRIV_TOKEN, method="GET")
    f = [x for x in c.get("files", []) if skipped(x["filename"])]
    return sum(x["additions"] for x in f), sum(x["deletions"] for x in f)


def loc_repo(nwo, user_id):
    owner, name = nwo.split("/")
    add = rem = 0
    cursor = None
    while True:
        ref = graphql(LOC_QUERY, {"owner": owner, "name": name, "id": user_id, "cursor": cursor}, token=PRIV_TOKEN)["repository"]["defaultBranchRef"]
        if ref is None:
            break  # empty repo
        h = ref["target"]["history"]
        for n in h["nodes"]:
            a, d = n["additions"], n["deletions"]
            if a + d > BIG_COMMIT:
                try:
                    ga, gd = generated_lines(nwo, n["oid"])
                    a, d = a - ga, d - gd
                except Exception as e:
                    print(f"files lookup failed: {e}")
            add += a
            rem += d
        if not h["pageInfo"]["hasNextPage"]:
            break
        cursor = h["pageInfo"]["endCursor"]
    return add, rem


PALETTES = {
    "dark": {"bg": "#0d1117", "border": "#30363d", "art": "#8b949e", "h": "#58a6ff",
             "k": "#ffa657", "v": "#c9d1d9", "d": "#484f58", "g": "#3fb950", "r": "#f85149"},
    "light": {"bg": "#ffffff", "border": "#d0d7de", "art": "#57606a", "h": "#0969da",
              "k": "#953800", "v": "#24292f", "d": "#afb8c1", "g": "#1a7f37", "r": "#cf222e"},
}


def kv(key, val, width=W):
    dots = "." * max(width - len(key) - len(str(val)) - 3, 1)
    return [(f"{key}: ", "k"), (dots + " ", "d"), (str(val), "v")]


def kv2(k1, v1, k2, v2):
    left = kv(k1, v1, 30)
    return left + [(" | ", "d")] + kv(k2, v2, 23)


def rule(title=""):
    label = f"─ {title} " if title else ""
    return [(label, "h"), ("─" * (W - len(label)), "d")]


def info_lines(s):
    y, m, d = age(BIRTHDAY, date.today())
    n = lambda x: f"{x:,}"
    return [
        [(f"{USER.lower()}@github ", "h"), ("─" * (W - len(USER) - 8), "d")],
        [],
        kv("OS", "Linux, Windows"),
        kv("Uptime", f"{y} years, {m} months, {d} days"),
        kv("Host", "Grupo Broda"),
        kv("Kernel", "Frontend Developer"),
        kv("IDE", "Claude Code, VS Code"),
        [],
        kv("Languages.Programming", "TypeScript, JavaScript"),
        kv("Languages.Real", "Spanish, English"),
        kv("Hobbies", "Videojuegos"),
        [],
        rule("Contact"),
        kv("Email", "juanigarciadev@gmail.com"),
        kv("LinkedIn", "in/juanigarciadev"),
        [],
        rule("GitHub Stats"),
        kv2("Repos", f"{s['repos']} {{Contributed: {s['contributed']}}}", "Stars", n(s["stars"])),
        kv2("Commits", n(s["commits"]), "Followers", n(s["followers"])),
        [("Lines of Code: ", "k"), (n(s["loc"]), "v"), (" ( ", "d"),
         (n(s["loc_add"]) + "++", "g"), (", ", "d"), (n(s["loc_del"]) + "--", "r"), (" )", "d")],
    ]


def render(mode, stats):
    p = PALETTES[mode]
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="500" viewBox="0 0 1000 500" '
        f'font-family="Consolas, Menlo, monospace" font-size="13px">',
        f'<rect x="0.5" y="0.5" width="999" height="499" rx="10" fill="{p["bg"]}" stroke="{p["border"]}"/>',
    ]
    for i, line in enumerate(ART.strip("\n").split("\n")):
        out.append(f'<text x="20" y="{28 + i * 10.4}" font-size="9px" fill="{p["art"]}" xml:space="preserve">{html.escape(line)}</text>')
    for i, segs in enumerate(info_lines(stats)):
        if not segs:
            continue
        spans = "".join(f'<tspan fill="{p[c]}">{html.escape(t)}</tspan>' for t, c in segs)
        out.append(f'<text x="520" y="{45 + i * 21}" xml:space="preserve">{spans}</text>')
    out.append("</svg>")
    return "\n".join(out)


def selfcheck():
    assert age(date(1989, 1, 15), date(2026, 7, 10)) == (37, 5, 25)
    assert age(date(2000, 3, 31), date(2026, 4, 1)) == (26, 0, 1)
    assert age(date(2000, 1, 1), date(2026, 1, 1)) == (26, 0, 0)
    assert skipped("web/package-lock.json") and skipped("app/.next/x.js") and skipped("a/logo.svg") and not skipped("src/app.ts")
    assert len("".join(t for t, _ in kv("OS", "Linux, Windows"))) == W


if __name__ == "__main__":
    selfcheck()
    stats = fetch_stats()
    print("stats:", stats)
    for mode in PALETTES:
        with open(f"{mode}_mode.svg", "w", encoding="utf-8") as f:
            f.write(render(mode, stats))
    print("wrote dark_mode.svg, light_mode.svg")
