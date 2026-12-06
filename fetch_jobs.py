"""Pulls remote jobs from public, ToS-friendly feeds into jobs.json.
Sources: Remotive, Arbeitnow, RemoteOK, Jobicy (all publish open APIs)."""
import json, re, sys, time, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import requests

UA = {"User-Agent": "OpenRemoteBoard/1.0 (+job aggregator; contact via repo)"}
MAX_AGE_DAYS = 30
COUNTRIES = ["United States","Canada","United Kingdom","Ireland","Germany","France","Spain","Portugal","Netherlands",
 "Poland","Australia","New Zealand","India","Nigeria","South Africa","Kenya","Ghana","Egypt","Brazil","Mexico",
 "Argentina","Singapore","Philippines","Canada","Sweden","Norway","Denmark","Italy","Romania","Ukraine"]
ALIASES = {"USA":"United States","US":"United States","UK":"United Kingdom","EU":"Europe","EMEA":"Europe"}
VISA_YES = re.compile(r"visa sponsorship|sponsor(?:s|ship)?\W+(?:a\W+)?visa|we sponsor|relocation (?:support|assistance|package)", re.I)
VISA_NO = re.compile(r"no visa|not (?:able|offer|provide)[^.]{0,30}(?:sponsor|visa)|unable to sponsor|without (?:visa )?sponsorship|cannot sponsor|do(?:es)? not sponsor", re.I)

def get(url, **kw):
    r = requests.get(url, headers=UA, timeout=30, **kw); r.raise_for_status(); return r.json()

def clean(html, n=280):
    t = re.sub(r"<[^>]+>", " ", html or ""); t = re.sub(r"\s+", " ", t).strip()
    return t[:n].rsplit(" ", 1)[0] + "…" if len(t) > n else t

def places(loc):
    loc = loc or ""
    if not loc.strip() or re.search(r"worldwide|anywhere|global|remote$", loc, re.I) and not any(c in loc for c in COUNTRIES):
        return ["Worldwide"]
    out = [c for c in COUNTRIES if c.lower() in loc.lower()]
    out += [ALIASES[a] for a in ALIASES if re.search(rf"\b{a}\b", loc)]
    return sorted(set(out)) or [loc.strip()[:40]]

def visa(text, flag=None):
    if flag is True: return "yes"
    if VISA_NO.search(text): return "no"
    return "yes" if VISA_YES.search(text) else "unknown"

def iso(v):
    try:
        if isinstance(v, (int, float)): return dt.datetime.fromtimestamp(v, dt.timezone.utc).isoformat()
        return dt.datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone(dt.timezone.utc).isoformat()
    except Exception: return None

def remotive():
    for j in get("https://remotive.com/api/remote-jobs")["jobs"]:
        d = j.get("description", "")
        yield dict(source="Remotive", id=f"remotive-{j['id']}", title=j["title"], company=j["company_name"], category=j.get("category",""),
          type=(j.get("job_type") or "").replace("_"," ").title(), level="", countries=places(j.get("candidate_required_location")),
          visa=visa(d), salary=j.get("salary",""), posted=iso(j.get("publication_date")), url=j["url"], summary=clean(d))

def arbeitnow():
    for p in range(1, 4):
        for j in get("https://www.arbeitnow.com/api/job-board-api", params={"page": p}).get("data", []):
            if not j.get("remote"): continue
            d = j.get("description", "")
            yield dict(source="Arbeitnow", id=f"arbeitnow-{j['slug']}", title=j["title"], company=j["company_name"], category=", ".join(j.get("tags", [])[:2]),
              type=", ".join(j.get("job_types", [])).title(), level="", countries=places(j.get("location")), visa=visa(d, j.get("visa_sponsorship") or None),
              salary="", posted=iso(j.get("created_at")), url=j["url"], summary=clean(d))

def remoteok():
    for j in get("https://remoteok.com/api")[1:]:
        d = j.get("description", "")
        s = f"${j['salary_min']:,}–${j['salary_max']:,}" if j.get("salary_min") and j.get("salary_max") else ""
        yield dict(source="Remote OK", id=f"remoteok-{j['id']}", title=j["position"], company=j["company"], category=", ".join(j.get("tags", [])[:2]),
          type="", level="", countries=places(j.get("location")), visa=visa(d), salary=s, posted=iso(j.get("date")), url=j["url"], summary=clean(d))

def jobicy():
    for j in get("https://jobicy.com/api/v2/remote-jobs", params={"count": 100}).get("jobs", []):
        d = j.get("jobDescription", "")
        yield dict(source="Jobicy", id=f"jobicy-{j['id']}", title=j["jobTitle"], company=j["companyName"], category=", ".join(j.get("jobIndustry", [])[:1]),
          type=", ".join(j.get("jobType", [])).title(), level=j.get("jobLevel",""), countries=places(", ".join(j["jobGeo"]) if isinstance(j.get("jobGeo"), list) else j.get("jobGeo")),
          visa=visa(d), salary="", posted=iso(j.get("pubDate")), url=j["url"], summary=clean(d))

def english(j):
    t = j["title"] + " " + j["summary"]
    return len(t) > 0 and sum(c.isascii() for c in t) / len(t) > 0.95

def alive(j):
    """Verified = https link that still resolves (not 404/410)."""
    try:
        r = requests.get(j["url"], headers=UA, timeout=15, allow_redirects=True, stream=True)
        ok = j["url"].startswith("https") and r.status_code not in (404, 410) and r.status_code < 500; r.close(); return ok
    except Exception: return False

def main():
    jobs, seen = [], set()
    for src in (remotive, arbeitnow, remoteok, jobicy):
        try:
            n = 0
            for j in src():
                key = (j["title"].lower(), j["company"].lower())
                if key in seen or not english(j): continue
                seen.add(key); jobs.append(j); n += 1
            print(f"{src.__name__}: {n} jobs")
        except Exception as e: print(f"{src.__name__} failed: {e}", file=sys.stderr)
    cutoff = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=MAX_AGE_DAYS)).isoformat()
    jobs = [j for j in jobs if (j["posted"] or "z") >= cutoff][:400]
    with ThreadPoolExecutor(16) as ex: flags = list(ex.map(alive, jobs))
    jobs = [dict(j, verified=True) for j, ok in zip(jobs, flags) if ok]
    jobs.sort(key=lambda j: j["posted"] or "", reverse=True)
    json.dump({"updated": dt.datetime.now(dt.timezone.utc).isoformat(), "jobs": jobs}, open("jobs.json", "w"), ensure_ascii=False)
    print(f"Wrote {len(jobs)} verified jobs")

if __name__ == "__main__": main()
