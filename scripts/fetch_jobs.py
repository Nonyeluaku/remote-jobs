"""Pulls remote jobs from open job feeds plus company career boards (Greenhouse, Lever, Ashby) into jobs.json."""
import json, re, sys, html, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import requests

UA = {"User-Agent": "OpenRemoteBoard/2.0 (job aggregator)"}
MAX_AGE_DAYS, MAX_JOBS = 30, 1500
AFRICA = ["Nigeria","Ghana","Kenya","South Africa","Egypt","Morocco","Tunisia","Rwanda","Uganda","Tanzania","Ethiopia","Senegal","Ivory Coast","Cameroon","Zambia","Zimbabwe","Botswana","Namibia","Mauritius","Algeria"]
EUROPE = ["United Kingdom","Ireland","Germany","France","Spain","Portugal","Netherlands","Belgium","Poland","Sweden","Norway","Denmark","Finland","Italy","Switzerland","Austria","Romania","Ukraine","Czechia","Greece","Estonia","Lithuania"]
MENA = ["United Arab Emirates","Saudi Arabia","Israel","Turkey","Qatar","Jordan"]
AMERICAS = ["United States","Canada","Mexico","Brazil","Argentina","Colombia","Chile","Peru"]
APAC = ["India","Singapore","Philippines","Australia","New Zealand","Japan","Indonesia","Pakistan","Bangladesh","Vietnam","Malaysia"]
REGION_OF = {c: r for r, l in (("Africa",AFRICA),("Europe",EUROPE),("Middle East",MENA),("Americas",AMERICAS),("Asia-Pacific",APAC)) for c in l}
COUNTRIES = list(REGION_OF)
GROUPS = [(r"\bAfrica\b", AFRICA), (r"\bEMEA\b", EUROPE+AFRICA+MENA), (r"\bEurope\b|\bEU\b", EUROPE), (r"LATAM|Latin America", ["Mexico","Brazil","Argentina","Colombia","Chile","Peru"]),
          (r"\bAPAC\b|Asia", APAC), (r"North America|\bAmericas\b", ["United States","Canada"]), (r"Middle East|MENA", MENA)]
ALIASES = {"USA":"United States","US":"United States","UK":"United Kingdom","UAE":"United Arab Emirates"}
# (platform, board token, sector). Wrong or closed boards are skipped automatically.
COMPANIES = [("greenhouse",t,s) for t,s in [("stripe","Fintech"),("coinbase","Fintech"),("robinhood","Fintech"),("brex","Fintech"),("mercury","Fintech"),("chime","Fintech"),("flutterwave","Fintech"),
 ("andela","Tech"),("gitlab","Tech"),("cloudflare","Tech"),("datadog","Tech"),("twilio","Tech"),("discord","Tech"),("figma","Tech"),("webflow","Tech"),("reddit","Tech"),
 ("instacart","E-commerce"),("faire","E-commerce"),("duolingo","EdTech"),("coursera","EdTech"),("grammarly","EdTech"),("hubspot","Marketing"),("sproutsocial","Marketing"),
 ("headspace","Health & Wellness"),("calm","Health & Wellness"),("hims","Health & Wellness"),("oscar","Health & Wellness")]] + \
 [("lever",t,s) for t,s in [("spotify","Tech"),("palantir","Tech"),("kraken","Fintech"),("outreach","Marketing"),("pleo","Fintech")]] + \
 [("ashby",t,s) for t,s in [("ramp","Fintech"),("deel","Tech"),("notion","Tech"),("linear","Tech"),("openai","Tech"),("mercor","Tech")]]
SECTORS = [("Fintech",r"fintech|payment|bank|finance|crypto|lending|insurance"),("E-commerce",r"e-?commerce|marketplace|retail|shopify|merchant"),
 ("Health & Wellness",r"health|wellness|medical|clinic|fitness|therapy|pharma"),("EdTech",r"edtech|education|learning|teaching|tutor|school"),
 ("Marketing",r"marketing|seo|content|social media|brand|advertis|copywrit|growth")]
VISA_YES = re.compile(r"visa sponsorship|sponsor(?:s|ship)?\W+(?:a\W+)?visa|we sponsor|relocation (?:support|assistance|package)", re.I)
VISA_NO = re.compile(r"no visa|not (?:able|offer|provide)[^.]{0,30}(?:sponsor|visa)|unable to sponsor|without (?:visa )?sponsorship|cannot sponsor|do(?:es)? not sponsor", re.I)

def get(url, **kw):
    r = requests.get(url, headers=UA, timeout=30, **kw); r.raise_for_status(); return r.json()
def clean(h, n=280):
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(h or ""))).strip()
    return t[:n].rsplit(" ", 1)[0] + "…" if len(t) > n else t
def sector(text):
    for name, rx in SECTORS:
        if re.search(rx, text, re.I): return name
    return "Tech"
def places(loc):
    loc = loc or ""
    out = set()
    for rx, lst in GROUPS:
        if re.search(rx, loc): out.update(lst)
    out.update(c for c in COUNTRIES if c.lower() in loc.lower())
    out.update(v for a, v in ALIASES.items() if re.search(rf"\b{a}\b", loc))
    if re.search(r"worldwide|anywhere|global", loc, re.I) or not re.sub(r"remote|[^a-z]", "", loc.lower()): return ["Worldwide"]
    return sorted(out) or [loc.strip()[:40]]
def visa(t, flag=None):
    if flag is True: return "yes"
    if VISA_NO.search(t): return "no"
    return "yes" if VISA_YES.search(t) else "unknown"
def iso(v):
    try:
        if isinstance(v, (int, float)): return dt.datetime.fromtimestamp(v / 1000 if v > 1e11 else v, dt.timezone.utc).isoformat()
        return dt.datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone(dt.timezone.utc).isoformat()
    except Exception: return None
def mk(source, id, title, company, cat, typ, loc, desc, posted, url, sec=None, salary="", flag=None):
    c = places(loc)
    return dict(source=source, id=f"{source}-{id}".lower().replace(" ", ""), title=title, company=company, category=cat or "", type=typ or "", level="",
      countries=c, regions=sorted({REGION_OF[x] for x in c if x in REGION_OF}), sector=sec or sector(f"{title} {cat} {company} {desc[:400]}"),
      visa=visa(desc, flag), salary=salary, posted=iso(posted), url=url, summary=clean(desc))

def remotive():
    for j in get("https://remotive.com/api/remote-jobs")["jobs"]:
        yield mk("Remotive", j["id"], j["title"], j["company_name"], j.get("category"), (j.get("job_type") or "").replace("_"," ").title(), j.get("candidate_required_location"), j.get("description",""), j.get("publication_date"), j["url"], salary=j.get("salary",""))
def arbeitnow():
    for p in range(1, 4):
        for j in get("https://www.arbeitnow.com/api/job-board-api", params={"page": p}).get("data", []):
            if j.get("remote"): yield mk("Arbeitnow", j["slug"], j["title"], j["company_name"], ", ".join(j.get("tags", [])[:2]), ", ".join(j.get("job_types", [])).title(), j.get("location"), j.get("description",""), j.get("created_at"), j["url"], flag=j.get("visa_sponsorship") or None)
def remoteok():
    for j in get("https://remoteok.com/api")[1:]:
        s = f"${j['salary_min']:,}–${j['salary_max']:,}" if j.get("salary_min") and j.get("salary_max") else ""
        yield mk("Remote OK", j["id"], j["position"], j["company"], ", ".join(j.get("tags", [])[:2]), "", j.get("location"), j.get("description",""), j.get("date"), j["url"], salary=s)
def jobicy():
    for j in get("https://jobicy.com/api/v2/remote-jobs", params={"count": 100}).get("jobs", []):
        g = j.get("jobGeo"); g = ", ".join(g) if isinstance(g, list) else g
        yield mk("Jobicy", j["id"], j["jobTitle"], j["companyName"], ", ".join(j.get("jobIndustry", [])[:1]), ", ".join(j.get("jobType", [])).title(), g, j.get("jobDescription",""), j.get("pubDate"), j["url"])

def board(spec):
    plat, tok, sec = spec
    out = []
    try:
        if plat == "greenhouse":
            for j in get(f"https://boards-api.greenhouse.io/v1/boards/{tok}/jobs", params={"content": "true"})["jobs"]:
                loc = (j.get("location") or {}).get("name", "")
                if re.search(r"remote|anywhere", loc, re.I): out.append(mk(f"{tok.title()} careers", j["id"], j["title"], tok.title(), (j.get("departments") or [{}])[0].get("name"), "", loc, j.get("content",""), j.get("updated_at"), j["absolute_url"], sec))
        elif plat == "lever":
            for j in get(f"https://api.lever.co/v0/postings/{tok}", params={"mode": "json"}):
                c = j.get("categories") or {}
                if j.get("workplaceType") == "remote" or re.search(r"remote", c.get("location") or "", re.I): out.append(mk(f"{tok.title()} careers", j["id"], j["text"], tok.title(), c.get("team"), c.get("commitment"), c.get("location"), j.get("descriptionPlain",""), j.get("createdAt"), j["hostedUrl"], sec))
        else:
            for j in get(f"https://api.ashbyhq.com/posting-api/job-board/{tok}")["jobs"]:
                if j.get("isRemote"): out.append(mk(f"{tok.title()} careers", j["id"], j["title"], tok.title(), j.get("department"), j.get("employmentType"), j.get("location"), j.get("descriptionPlain",""), j.get("publishedAt"), j["jobUrl"], sec))
    except Exception as e: print(f"skip {plat}/{tok}: {e}", file=sys.stderr)
    return out[:40]

def english(j):
    t = j["title"] + " " + j["summary"]
    return len(t) > 0 and sum(c.isascii() for c in t) / len(t) > 0.95
def alive(j):
    try:
        r = requests.get(j["url"], headers=UA, timeout=15, stream=True); ok = j["url"].startswith("https") and r.status_code not in (404, 410) and r.status_code < 500; r.close(); return ok
    except Exception: return False

def main():
    jobs, seen = [], set()
    def add(it, name):
        n = 0
        for j in it:
            k = (j["title"].lower(), j["company"].lower())
            if k in seen or not english(j): continue
            seen.add(k); jobs.append(j); n += 1
        print(f"{name}: {n}")
    for src in (remotive, arbeitnow, remoteok, jobicy):
        try: add(src(), src.__name__)
        except Exception as e: print(f"{src.__name__} failed: {e}", file=sys.stderr)
    with ThreadPoolExecutor(8) as ex: res = list(ex.map(board, COMPANIES))
    for spec, r in zip(COMPANIES, res): add(r, spec[1])
    cutoff = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=MAX_AGE_DAYS)).isoformat()
    jobs = sorted([j for j in jobs if (j["posted"] or "z") >= cutoff], key=lambda j: j["posted"] or "", reverse=True)[:MAX_JOBS]
    with ThreadPoolExecutor(24) as ex: flags = list(ex.map(alive, jobs))
    jobs = [dict(j, verified=True) for j, ok in zip(jobs, flags) if ok]
    json.dump({"updated": dt.datetime.now(dt.timezone.utc).isoformat(), "jobs": jobs}, open("jobs.json", "w"), ensure_ascii=False)
    print(f"Wrote {len(jobs)} verified jobs")
if __name__ == "__main__": main()
