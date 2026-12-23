"""UK Warehouse Radar. Python 3.11+, standard library only."""
import copy
import concurrent.futures as cf
import dataclasses as dc
import datetime as dt
import hashlib
import html
import json
import os
import pathlib
import re
import sys
import time
import urllib.parse as url
import urllib.request as http
import xml.etree.ElementTree as ET
from base64 import b64encode
from zoneinfo import ZoneInfo

PLACES = "Leicester|Leicestershire|Glenfield|Enderby|Braunstone|Fosse Park|Coalville|Bardon|Kegworth|Castle Donington|East Midlands Airport|Hinckley|Burbage|Lutterworth|Magna Park|Coventry|Rugby|Nuneaton|Atherstone|Bedworth|Narborough|Daventry|Crick|DIRFT|Wigston|Desford|Loughborough|Measham|Dordon|Long Eaton|Market Harborough|Coleshill|Hinckley Park|Syston"
ROLES = r"loaders?|unloaders?|loading role|assembly operatives?|stores operatives?|goods out|despatch operatives?|dispatch operatives?|parcel processors?|warehouse|warehousing|picker|pickers|packer|packers|packing|picking|sorters?|sortation|parcel handler|mail processing|fulfil+ment associate|stock replenishment|stock assistant|production operatives?|loading operatives?|distribution operatives?|goods in|parcel sorters?|handlers?|sorting operatives?"
EXCLUDE = r"manager|supervisor|leader|driver|courier|engineer|analyst|data|admin|administrator|technician|trainer|coordinator|apprentice|sales|software|developer|planner|director|amazon"
BOARDS = {"Frasers Group":"FrasersGroup", "DPD":"DPDGroupUK1", "Culina":"CulinaGroup1", "Sysco":"SyscoGB"}
MAPS = {
    "Angard":[],
    "Accept Recruitment":["https://www.acceptrec.co.uk/sitemap.xml"],
    "Essential Recruitment":["https://www.essentialrecruitment.co.uk/vacancies-sitemap.xml"],
    "GXO":["https://jobs.gxo.com/sitemap.xml"],
    "Royal Mail":["https://careers.royalmailgroup.com/gb/en/sitemap%d.xml" % i for i in (1,2)],
    "Lidl":["https://careers.lidl.co.uk/sitemap-jobs.xml"],
    "Asda":["https://www.asda.jobs/sitemap.xml"],
}
ROOT = pathlib.Path("state.json")
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN","").strip()
CHAT = os.getenv("TELEGRAM_CHAT_ID","").strip()
NOW = lambda: dt.datetime.now(ZoneInfo("Europe/London")).strftime("%d %b %Y %H:%M %Z")
API = "https://api.smartrecruiters.com/v1/companies/"
UK = ZoneInfo("Europe/London")

def utcnow():
    return dt.datetime.now(dt.timezone.utc)

def publication(raw):
    """Keep day precision separate from an absolute time."""
    raw = str(raw or "").strip()
    if re.fullmatch(r"\d{4}/\d{1,2}/\d{1,2}",raw):
        try:return dt.datetime.strptime(raw,"%Y/%m/%d").date()
        except ValueError:return None
    try:
        if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", raw):
            return dt.datetime.strptime(raw, "%d/%m/%Y").date()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
            return dt.date.fromisoformat(raw)
        stamp = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return stamp.astimezone(dt.timezone.utc) if stamp.tzinfo else stamp.date()
    except (ValueError, OverflowError):
        return None

def freshness(j, now):
    """Return sort key, display text and eligibility. Never use discovery as publication."""
    stamp = publication(j.posted)
    if stamp is None:
        return (3, 0), "Posting time unknown", False
    if isinstance(stamp, dt.datetime):
        seconds = (now - stamp).total_seconds()
        if seconds < 0:
            return (3, 1), "Future timestamp · verify", False
        for unit, length in (("day",86400), ("hour",3600), ("minute",60), ("second",1)):
            if seconds >= length or length == 1:
                n = int(seconds // length)
                break
        recent = seconds < 86400
        display = f"Posted {n} {unit}{'' if n == 1 else 's'} ago"
        return (0 if recent else 2, seconds), display, recent
    days = (now.astimezone(UK).date() - stamp).days
    if days < 0:
        return (3,1), "Future date · verify", False
    if days == 0:
        return (1,0), "Posted today · time unknown", True
    return (2, days*86400), f"Posted {stamp} · time unknown", False

def published_on_page(raw):
    for match in re.finditer(r'"datePosted"\s*:\s*"([^"]{1,45})"', raw, re.I):
        if publication(match[1]) is not None:
            return match[1]
    meta=re.search(r'itemprop="datePosted"[^>]*content="([^"]+)"',raw,re.I)
    if meta:
        try:return dt.datetime.strptime(meta[1],"%a %b %d %H:%M:%S UTC %Y").date().isoformat()
        except ValueError:pass
    return ""

def clean(x):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", str(x or ""))).split())

def local(place):
    return bool(re.search(r"\b(?:"+PLACES+r"|LE(?:[1-9]|1[0-9]|6[57])|CV(?:[1-9]|1[012]|2[1234])|DE74)\b",place,re.I))

def matches(title,place):
    return (local(place) and re.search(r"\b(?:"+ROLES+r")\b",title,re.I)
            and not re.search(r"\b(?:"+EXCLUDE+r")\b",title,re.I))

def get(u, headers=None):
    for attempt in range(2):
        try:
            req=http.Request(u,headers={"User-Agent":"WarehouseRadar/1.0 job notifications",**(headers or {})})
            with http.urlopen(req,timeout=14) as r:
                raw=r.read(8_000_001)
                if len(raw)>8_000_000: raise ValueError("response too large")
                return raw.decode("utf-8-sig","replace")
        except (TimeoutError,OSError) as e:
            if attempt or getattr(e,"code",500)<500: raise
            time.sleep(1)

def tell(message):
    if not TOKEN or not CHAT: raise RuntimeError("Telegram secrets missing")
    data=url.urlencode(dict(chat_id=CHAT,text=message,disable_web_page_preview="true")).encode()
    for attempt in range(2):
        try:
            with http.urlopen("https://api.telegram.org/bot"+TOKEN+"/sendMessage",data,timeout=12) as r:
                if not json.load(r)["ok"]: raise RuntimeError("Telegram rejected message")
                return
        except http.HTTPError as e:
            if e.code!=429 or attempt: raise
            delay=json.load(e)["parameters"]["retry_after"]
            if delay>30: raise
            time.sleep(delay+1)

@dc.dataclass
class Job:
    key:str
    title:str
    place:str
    link:str
    kind:str=""
    pay:str=""
    hours:str=""
    posted:str=""
    detail:str=""
    revision:str=""
    def enrich(self,raw):
        text=clean(raw)
        rates=list(dict.fromkeys(re.findall(r"£\s?\d{1,3}(?:\.\d{1,2})?(?:\s*(?:-|–|to)\s*£?\d{1,3}(?:\.\d{1,2})?)?\s*(?:per\s*hour|p/?hr?\b|/\s*h(?:our|r)?\b|an hour|hourly)",text,re.I)))
        if rates: self.pay=" / ".join(rates[:3])+" · check premiums"
        elif not self.pay:
            annual=re.search(r"£\d{2},\d{3}(?:\.\d{2})?",text)
            if annual:self.pay=annual[0]+" · check period"
        h=re.search(r"\b(?:\d{1,2}(?:\.\d+)?\s*(?:or|–|to|-)\s*)?\d{1,2}(?:\.\d+)?\s*(?:hours?|hrs?)\s*(?:per|a|each|/)\s*week",text,re.I)
        shifts=re.findall(r"\b\d{1,2}:\d\d\s*(?:-|–|to)\s*\d{1,2}:\d\d\b",text)
        self.hours=" · ".join(([h[0]] if h else [])+list(dict.fromkeys(shifts))[:3])
        if not self.kind:
            self.kind=" / ".join(t for t in ["Part-time","Full-time"] if re.search(t.replace("-",r"[ -]?"),text,re.I))
        return self
    def message(self,source,event):
        return "\n".join(filter(None,[f"{event} • {source}",self.title[:140],self.place[:100],
            self.kind or "Hours type unknown",self.hours,self.pay or "Pay unconfirmed",
            freshness(self,utcnow())[1],
            "Detected "+NOW(),self.link]))

def board(name):
    base=API+BOARDS[name]+"/postings"
    found={}; offset=0
    while True:
        data=json.loads(get(base+f"?limit=100&offset={offset}"))
        rows=data["content"]
        if data["offset"]!=offset or not rows: raise ValueError("missing page")
        for item in rows:
            ident=item["id"]
            title=clean(item["name"])
            loc=item.get("location",{})
            place=loc.get("city","")
            if loc.get("country","gb").lower() not in ("gb","uk") or not matches(title,place):continue
            link="https://jobs.smartrecruiters.com/"+BOARDS[name]+"/"+ident
            found[ident]=Job(ident,title,place,link,(item.get("typeOfEmployment") or {}).get("label",""),
                posted=item.get("releasedDate",""),detail=base+"/"+ident,revision=item.get("jobAdId",""))
        offset+=len(rows)
        if offset>=data["totalFound"]:break
        if offset>=1500:raise ValueError("pagination cap")
    return list(found.values())

def sitemap(name):
    jobs={}
    roots=MAPS[name]
    if name=="Angard":
        index=ET.fromstring(get("https://www.angardstaffing.co.uk/sitemap.xml"))
        roots=[n.text for n in index.findall(".//{*}loc")
               if re.fullmatch(r"https://www\.angardstaffing\.co\.uk/sitemaps-\d+-section-jobs-\d+-sitemap(?:-p\d+)?\.xml",n.text or "")]
        if not roots:raise ValueError("missing Angard jobs sitemap")
    entries=0
    for root in roots:
        locs=ET.fromstring(get(root)).findall(".//{*}loc")
        entries+=len(locs)
        for node in locs:
            u=url.urljoin(root,node.text)
            parts=url.urlsplit(u)
            if parts.scheme!="https" or parts.netloc!=url.urlsplit(root).netloc:continue
            path=parts.path
            if not re.search("/(?:jobs?|vacancies)/",path):continue
            slug=max(path.strip("/").split("/"),key=lambda p:p.count("-"))
            title=re.sub(r"[-_]+"," ",url.unquote(slug))
            if matches(title,title):
                place=re.search(r"\b(?:"+PLACES+r")\b",title,re.I)
                key=hashlib.sha256(u.encode()).hexdigest()[:18]
                jobs[key]=Job(key,title,(place[0] if place else "Check postcode")+" · listing to verify",u,detail=u)
    if not entries:raise ValueError("empty map")
    return list(jobs.values())

AGENCIES = {
    "The Best Connection": "https://thebestconnection.co.uk/jobs/?location={city}",
    "Pertemps": "https://www.pertemps.co.uk/jobs/warehouse-operative-jobs-in-{lower}/",
    "Blue Arrow": "https://www.bluearrow.co.uk/jobs/warehouse-operative/",
    "Siamo": "https://jobs.siamogroup.com/",
}
LOCATIONS = ["Leicester","Coventry","Rugby","Hinckley"]
class Leads(list):
    """A source may have valid matches even when one city page fails."""
    errors=0

def city_pages(name, template, cities):
    pages=Leads()
    for city in cities:
        try:
            raw=get(template.format(city=city,lower=city.lower()))
            pages.append((city,raw))
        except Exception:
            pages.errors+=1
            print(f"{name}: could not load {city} search",flush=True)
    if not pages:raise ValueError("no search pages")
    return pages

def agency_cards(name,city,raw):
    if name=="The Best Connection":
        for card in raw.split('class="card job-card')[1:]:
            link=re.search(r'href="(https://thebestconnection\.co\.uk/jobs/[^"?#]+/)"',card)
            title=re.search(r'<h3[^>]*>(.*?)</h3>',card,re.S)
            town=re.search(r'fa-location-dot[^>]*></i>(.*?)</p>',card,re.S)
            if title and town and link:
                yield clean(title[1]),clean(town[1]),link[1],""
    elif name=="Siamo":
        for card in raw.split('<li class="job_listing ')[1:]:
            link=re.search(r'href="(https://jobs\.siamogroup\.com/jobs/[^"?#]+/)"',card)
            title=re.search(r'<h3[^>]*>(.*?)</h3>',card,re.S)
            town=re.search(r'Location:</span>([^<]+)',card)
            date=re.search(r'<time datetime="([0-9-]+)"',card)
            if link and town and title:
                yield clean(title[1]),clean(town[1]),link[1],date[1] if date else ""
    elif name=="Pertemps":
        for path in re.findall(r'href="(/job/[\w-]+/[^"?#]+)"',raw):
            title,sep,town=path.rsplit("/",1)[-1].partition("-in-")
            if sep:
                yield title.replace("-"," ").removesuffix(" job"),town.replace("-"," "),"https://www.pertemps.co.uk"+path,""
    elif name=="Blue Arrow":
        for card in raw.split('class="xs-heading">')[1:]:
            link=re.search(r'<a href="(/job/[^"?#]+/)"[^>]*>([^<]+)</a>',card)
            if link:
                address=clean(card.split("</ul>")[0])
                town=re.search(r"\b(?:"+PLACES+r")\b",address,re.I)
                yield clean(link[2]),town[0] if town else city+" search · verify worksite","https://www.bluearrow.co.uk"+link[1],""

def agency(name):
    pages=city_pages(name,AGENCIES[name],["UK"] if name in ("Siamo","Blue Arrow") else LOCATIONS)
    found={}
    parsed=0
    for city,raw in pages:
        cards=list(agency_cards(name,city,raw))
        if not cards and not re.search(r"no (?:matching )?(jobs|results|vacancies)|0 jobs found",clean(raw),re.I):
            pages.errors+=1
            continue
        parsed+=1
        for title,place,u,stamp in cards:
            if matches(title,place):
                key=hashlib.sha256(u.encode()).hexdigest()[:18]
                found[key]=Job(key,title,place,u,detail=u,posted=stamp)
    if not parsed:raise ValueError("job cards not recognised")
    rows=Leads(found.values())
    rows.errors=pages.errors
    return rows

def staffline(name):
    jobs={}
    pages=city_pages(name,"https://www.staffline.co.uk/jobs?location={city}",
                     LOCATIONS+["Coalville","Lutterworth","Nuneaton","Daventry"])
    for city,raw in pages:
        cards=re.split(r'href="/job/(\d+)">',raw)
        if len(cards)<3 and "No jobs" not in raw and "0 jobs" not in raw:
            pages.errors+=1
            continue
        for key,card in zip(cards[1::2],cards[2::2]):
            title=clean(card.split("</a>")[0])
            body=clean(card.split('href="/job/'+key+'/apply')[0])[:1200]

            if matches(title,city):
                u="https://www.staffline.co.uk/job/"+key
                jobs.setdefault(key,Job(key,title,city+" search · verify worksite",u,detail=u).enrich(body))
    rows=Leads(jobs.values())
    rows.errors=pages.errors
    return rows

def broker(name):
    jobs={}
    for place in ["Leicester","Coventry"]:
        for term in ["warehouse","parcel sorter","picker packer","mail sorter"]:
            if name=="Reed":
                auth=b64encode((os.environ["REED_API_KEY"]+":").encode()).decode()
                path="https://www.reed.co.uk/api/1.0/search?"+url.urlencode(dict(keywords=term,locationName=place,distanceFromLocation=18,resultsToTake=100))
                rows=json.loads(get(path,{"Authorization":"Basic "+auth}))["results"]
            else:
                path="https://api.adzuna.com/v1/api/jobs/gb/search/1?"+url.urlencode(dict(app_id=os.environ["ADZUNA_APP_ID"],app_key=os.environ["ADZUNA_APP_KEY"],what=term,where=place,distance=29,results_per_page=50,sort_by="date"))
                rows=json.loads(get(path))["results"]
            for r in rows:
                if name=="Reed":
                    key,title,location,link,company,desc,posted=[r.get(k) for k in ("jobId","jobTitle","locationName","jobUrl","employerName","jobDescription","date")]
                else:
                    key,title,location,link,company,desc,posted=r["id"],r["title"],r["location"]["display_name"],r["redirect_url"],r["company"]["display_name"],r["description"],r["created"]
                if not link or not link.startswith("https://") or not matches(clean(title),location or ""):continue
                if "amazon" in (str(company)+" "+str(desc)).lower():continue
                if closed(desc) or expired(r.get("expirationDate"),utcnow()):continue
                jobs[str(key)]=Job(str(key),clean(title)+" · "+clean(company),location,link,posted=posted or "").enrich(desc)
    return list(jobs.values())

def sources():
    src={**dict.fromkeys(AGENCIES,agency),**dict.fromkeys(BOARDS,board),**dict.fromkeys(MAPS,sitemap),"Staffline":staffline}
    if os.getenv("REED_API_KEY"):src["Reed"]=broker
    if os.getenv("ADZUNA_APP_ID") and os.getenv("ADZUNA_APP_KEY"):src["Adzuna"]=broker
    return src

def within_week(raw, now):
    stamp = publication(raw)
    if isinstance(stamp, dt.datetime):
        return dt.timedelta() <= now - stamp <= dt.timedelta(days=7)
    return stamp is not None and 0 <= (now.astimezone(UK).date() - stamp).days <= 7

def expired(raw, now):
    stamp = publication(raw)
    if isinstance(stamp, dt.datetime):
        return stamp <= now
    return stamp is not None and stamp < now.astimezone(UK).date()

def closed(text):
    text=re.sub(r"\b(?:until|once|when|if) (?:the |this )?(?:role|job|position|vacancy) is filled\b","",clean(text),flags=re.I)
    return bool(re.search(
        r"\b(?:(?:job|role|vacancy|opening|position|posting|advert|listing|applications?) "
        r"(?:(?:is|are|was|has|have) )?(?:(?:now|already|been) )*"
        r"(?:closed|filled|removed|withdrawn|expired|no longer (?:available|open|active))"
        r"|no longer (?:accepting|taking) applications|applications? (?:are )?no longer (?:being )?accepted"
        r"|all (?:positions|vacancies|shifts) (?:are|have been) filled)\b", clean(text), re.I))


def detail(name,j):
    if not j.detail:return j,0
    try:
        raw=get(j.detail)
        if name in BOARDS:
            payload=json.loads(raw)
            if (str(payload.get("status","")).lower() in {"closed","filled","expired","withdrawn","inactive"}
                    or payload.get("active") is False or expired(payload.get("validThrough"),utcnow())):
                return None,0
            sections=payload["jobAd"]["sections"]
            raw=" ".join((sections.get(k) or {}).get("text","") for k in ("jobDescription","companyDescription","additionalInformation"))
        else:
            # Directory redirects must not inherit the timestamp of a different job.
            if name in AGENCIES and not re.search(r'"@type"\s*:\s*"JobPosting"',raw,re.I):
                return None,1
            j.posted=published_on_page(raw) or j.posted
            if name in AGENCIES:
                town=re.search(r'"addressLocality"\s*:\s*"([^"]+)"',raw)
                if "search ·" in j.place and (not town or not local(town[1])):return None,1
                if town and local(town[1]):j.place=clean(town[1])
            expiry=re.search(r'"validThrough"\s*:\s*"([^"]{1,45})',raw)
            if expiry and expired(expiry[1],utcnow()):
                return None,0
            raw=re.sub(r"(?is)<(style|script).*?</\1>"," ",raw)
            raw=re.split("similar jobs|related jobs|recommended jobs",raw,flags=re.I)[0]
            body=clean(raw)
            if name=="Staffline":
                j.pay=""
                if "free transport" in body.lower() and "transport" not in j.title.lower():
                    j.title+=" · free transport mentioned"
        if closed(raw):return None,0
        j.enrich(raw)
        return j,0
    except http.HTTPError as exc:
        return None,0 if exc.code in (404,410) else 1
    except Exception:
        return None,1

def scan(name,fn):
    jobs=fn(name)
    with cf.ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda j: detail(name,j),jobs))
    now=utcnow()
    kept=Leads(j for j,_ in results if j and within_week(j.posted,now))
    kept.errors=getattr(jobs,"errors",0)
    kept.raw=len(jobs)
    kept.undated=sum(bool(j and not publication(j.posted)) for j,_ in results)
    kept.filtered=sum(bool(j and publication(j.posted) and not within_week(j.posted,now)) for j,_ in results)
    kept.closed=sum(j is None and not e for j,e in results)
    return kept,sum(e for _,e in results)

def digest(j):
    return hashlib.sha256(json.dumps([j.title,j.place,j.kind,j.pay,j.hours,j.revision],ensure_ascii=False).encode()).hexdigest()[:20]

def update(history,jobs,notify,complete=True,track_absence=True):
    # A failed source never calls this function. Only full feeds infer absence.
    active={j.key for j in jobs}
    sent=0
    for j in jobs:
        old=history.get(j.key)
        event=None
        if not old:event="NEW"
        elif old["miss"]>=2:event="BACK IN RESULTS"
        elif old["hash"]!=digest(j) and complete:event="UPDATED"
        if event:
            notify(j,event)
            sent+=1
        if complete or not old:history[j.key]={"hash":digest(j),"miss":0}
        else:old["miss"]=0
    if complete and track_absence:
        for k,v in history.items():
            if k not in active:v["miss"]=min(2,v["miss"]+1)
    return sent

def main(mode):
    if mode=="test":
        tell("UK Warehouse Radar • Telegram test passed on "+NOW())
        return 0
    if mode not in ("preview","monitor"):raise ValueError("Invalid mode")
    live=mode=="monitor"
    if live and not (CHAT and TOKEN):
        print("Set TELEGRAM_CHAT_ID and TELEGRAM_BOT_TOKEN in Actions secrets.")
        return 1
    state=json.loads(ROOT.read_text()) if ROOT.exists() else {}
    stats=[]; report=[]; pending=[]; failures=0
    for opt in ("Reed","Adzuna"):
        if opt not in sources():stats.append(opt+" — disabled, credentials missing")
    def save():
        if live:
            tmp=ROOT.with_suffix(".tmp")
            tmp.write_text(json.dumps(state,sort_keys=True,indent=2)+"\n")
            tmp.replace(ROOT)
    src=sources()
    with cf.ThreadPoolExecutor(max_workers=8) as pool:
        tasks={pool.submit(scan,n,f):n for n,f in src.items()}
        for future in cf.as_completed(tasks):
            name=tasks[future]
            cache=state.setdefault(name,{"errors":0,"jobs":{}})
            try:
                jobs,errs=future.result()
            except Exception as exc:
                msg=f"{name} failed ({type(exc).__name__} {getattr(exc,'code','')}). History preserved."
                print(msg,flush=True); stats.append(msg);failures+=1
                if live:
                    if cache["errors"]==2:tell("⚠ "+msg+" Three consecutive failures.")
                    cache["errors"]=min(3,cache["errors"]+1)
                    save()
                continue
            if live and cache["errors"]>=3:tell("Recovered • "+name)
            cache["errors"]=0
            planned=copy.deepcopy(cache["jobs"])
            events=[]
            update(planned,jobs,lambda j,e:events.append((j,e)),not errs,name in BOARDS)
            # Do not acknowledge queued notifications until Telegram accepts them.
            before=len(pending)
            for j,event in events:
                if not freshness(j,utcnow())[2]:
                    planned.pop(j.key,None)
                    continue
                pending.append((name,j,event,planned.pop(j.key)))
            for j,_ in events:
                if j.key in cache["jobs"]:
                    planned[j.key]=cache["jobs"][j.key]
            cache["jobs"]=planned
            report.extend((name,j) for j in jobs)
            fresh=sum(freshness(j,utcnow())[2] for j in jobs)
            stats.append(f"{name} — {jobs.raw} candidates · {len(jobs)} this week · {fresh} fresh · {len(pending)-before} queued · {jobs.filtered} outside week · {jobs.undated} undated · {jobs.closed} closed · {errs} incomplete details · {jobs.errors} search errors")
            print(stats[-1],flush=True)
    clock=utcnow()
    def rank(row):
        return freshness(row[1],clock)[0],row[0],row[1].key
    count=0
    try:
        for name,j,event,record in sorted(pending,key=rank):
            if not freshness(j,utcnow())[2]:
                continue
            if live:
                tell(j.message(name,event))
            state[name]["jobs"][j.key]=record
            count+=1
            print(j.message(name,event),flush=True)
            if live:time.sleep(1.05)
    finally:
        save()
    stats.append(f"{count} alerts "+("sent" if live else "eligible in preview"))
    def cell(t):return html.escape(str(t)).replace("|","/").replace("\n"," ").replace("[","(").replace("]",")")
    rows=["# UK Warehouse Radar","",NOW()+" · "+mode,"","## Feed checks",""]+["- "+x for x in sorted(stats)]
    rows+=["","## Matching leads from the past week","", "| Posted | Source | Vacancy | Location | Contract and hours | Pay evidence |","|---|---|---|---|---|---|"]
    for name,j in sorted(report,key=rank):
        link=url.quote(j.link,safe=":/?&%=-._~")
        rows.append(f"| {freshness(j,clock)[1]} | {name} | [{cell(j.title)}]({link}) | {cell(j.place)} | {cell((j.kind+' '+j.hours).strip()) or 'Check listing'} | {cell(j.pay) or 'Check listing'} |")
    rows+=["","Confirm availability and any premium conditions on the employer page. City searches can include transport to other towns."]
    pathlib.Path("results.md").write_text("\n".join(rows)+"\n")
    return int(failures==len(src))

if __name__=="__main__":
    try:sys.exit(main(sys.argv[1] if len(sys.argv)>1 else "preview"))
    except Exception as e:
        print("Stopped:",type(e).__name__,getattr(e,"code",""),"Check secrets, network and saved history.")
        sys.exit(1)
