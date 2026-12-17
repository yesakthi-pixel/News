import os, re, hashlib, logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from urllib.parse import quote
import requests, feedparser
from supabase import create_client

IST = ZoneInfo("Asia/Kolkata")
NSE_HOME = "https://www.nseindia.com"
NSE_API = NSE_HOME + "/api"
SUPABASE_URL = os.environ["SUPABASE_URL"]
SUPABASE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
DB = create_client(SUPABASE_URL, SUPABASE_KEY)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

POS = ["order win","bagging","received order","new order","contract","agreement","partnership","approval","commissioned","expansion","profit rises","revenue rises","dividend","bonus","buyback","upgrade","debt reduced","commercial production"]
NEG = ["default","fraud","penalty","fine","show cause","insolvency","bankruptcy","loss widens","profit falls","revenue falls","downgrade","shutdown","suspension","investigation","raid","litigation","cancelled","rating downgrade","accident","regulatory action"]
CATS = {
 "Bulk / Block Deals":["bulk deal","block deal"], "Order / Contract Wins":["order","contract","work order","letter of award","bagging"],
 "Customer / Partnership":["customer","client","agreement","partnership","mou"], "Bonus / Dividend / Split":["bonus","dividend","split"],
 "Results / Financial Performance":["results","profit","revenue","ebitda","loss"], "Expansion / CAPEX":["capex","expansion","capacity","commissioned","new plant"],
 "Regulatory / Legal":["sebi","rbi","penalty","fine","fraud","court","investigation","default"], "Market / Macro":["crude oil","rupee","inflation","tariff","federal reserve"]}

def nse_session():
 s=requests.Session(); s.headers.update({"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36","Accept":"application/json,text/plain,*/*","Referer":NSE_HOME+"/","Accept-Language":"en-US,en;q=0.9"}); s.get(NSE_HOME,timeout=20); return s

def nse_json(path, params):
 s=nse_session(); r=s.get(NSE_API+"/"+path,params=params,timeout=30); r.raise_for_status(); return r.json()

def payload_list(p):
 if isinstance(p,list): return p
 if isinstance(p,dict):
  for k in ("data","records","rows","result"):
   if isinstance(p.get(k),list): return p[k]
 return []

def dt(v):
 if not v: return datetime.now(IST)
 try:
  x=datetime.fromisoformat(str(v).replace("Z","+00:00"))
  return x.replace(tzinfo=IST) if x.tzinfo is None else x.astimezone(IST)
 except Exception:
  for f in ("%d-%b-%Y %H:%M:%S","%d-%m-%Y %H:%M:%S","%d-%b-%Y","%Y-%m-%d"):
   try: return datetime.strptime(str(v),f).replace(tzinfo=IST)
   except Exception: pass
 return datetime.now(IST)

def classify(head, desc, source):
 t=(head+" "+desc).lower()
 category=next((k for k,terms in CATS.items() if any(w in t for w in terms)),"General Corporate News")
 sentiment="Positive" if any(w in t for w in POS) else "Negative" if any(w in t for w in NEG) else "Neutral"
 score=25
 if sentiment!="Neutral": score+=20
 if any(w in t for w in ["100 crore","500 crore","1000 crore","multi-year","multi year","mega","large order"]): score+=25
 if any(w in t for w in ["bonus","dividend","buyback","fraud","default","insolvency","sebi","rbi","block deal"]): score+=20
 score=min(score,100)
 priority="P1" if score>=75 else "P2" if score>=55 else "P3" if score>=30 else "P4"
 return category,sentiment,score,priority

def order_value(t):
 m=re.search(r"(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d+)?)\s*(crore|cr|lakh|million|billion)?",t.lower())
 if not m: return None
 n=float(m.group(1).replace(",","")); unit=m.group(2) or "crore"
 return str(round(n/100 if unit=="lakh" else n*100 if unit=="billion" else n/10 if unit=="million" else n,2))

def row(head, desc, symbol="MARKET", company="", published=None, source="", url=""):
 head=str(head or "").strip(); desc=re.sub(r"<[^>]+>"," ",str(desc or "")).strip()
 if not head: return None
 published=dt(published)
 cat,sen,score,priority=classify(head,desc,source)
 nid=hashlib.sha256("|".join([symbol,str(published),head,source]).encode()).hexdigest()
 age=(datetime.now(IST)-published).total_seconds()/3600
 freshness="Fresh (<6h)" if age<6 else "Recent (6–24h)" if age<24 else "Older (>24h)"
 return {"news_id":nid,"published_at":published.isoformat(),"first_seen":datetime.now(IST).isoformat(),"symbol":symbol,"company":company,"headline":head,"description":desc[:2000],"category":cat,"sentiment":sen,"impact":"High" if score>=55 else "Medium" if score>=30 else "Low","priority":priority,"source":source,"source_url":url,"sector_impact":"Verify company / sector exposure","order_value":order_value(head+" "+desc),"impact_score":score,"freshness":freshness}

def fetch_all():
 today=datetime.now(IST).date(); start=today-timedelta(days=2); rows=[]; errors=[]
 try:
  p=nse_json("corporate-announcements",{"index":"equities","from_date":start.strftime("%d-%m-%Y"),"to_date":today.strftime("%d-%m-%Y")})
  for x in payload_list(p):
   r=row(x.get("desc") or x.get("subject") or x.get("announcement"),x.get("attchmntText") or x.get("details") or x.get("summary"),str(x.get("symbol") or "").upper(),x.get("sm_name") or x.get("companyName") or "",x.get("an_dt") or x.get("broadcastDateTime") or x.get("date"),"NSE Corporate Filing",x.get("attchmntFile") or x.get("url") or "")
   if r: rows.append(r)
 except Exception as e: errors.append("NSE announcements: "+str(e))
 try:
  p=nse_json("corporates-corporateActions",{"index":"equities","from_date":start.strftime("%d-%m-%Y"),"to_date":today.strftime("%d-%m-%Y")})
  for x in payload_list(p):
   r=row(x.get("subject") or x.get("purpose") or "Corporate Action",x.get("purpose") or x.get("details"),str(x.get("symbol") or "").upper(),x.get("companyName") or x.get("company") or "",x.get("exDate") or x.get("date"),"NSE Corporate Action","")
   if r: rows.append(r)
 except Exception as e: errors.append("NSE actions: "+str(e))
 try:
  s=nse_session()
  for kind in ("bulk_deals","block_deals"):
   q={"optionType":kind,"from":start.strftime("%d-%m-%Y"),"to":today.strftime("%d-%m-%Y"),"csv":"true"}
   resp=s.get(NSE_API+"/historicalOR/bulk-block-short-deals",params=q,timeout=30); resp.raise_for_status()
   import csv,io
   for x in csv.DictReader(io.StringIO(resp.text)):
    sym=x.get("Symbol") or x.get("symbol") or ""
    detail=" | ".join(f"{k}: {v}" for k,v in x.items() if v)
    r=row(kind.replace("_"," ").title()+" – "+sym,detail,sym,x.get("Company") or x.get("company") or "",x.get("Date") or x.get("date"),"NSE "+kind.replace("_"," ").title(),"")
    if r: rows.append(r)
 except Exception as e: errors.append("NSE deals: "+str(e))
 queries=["India stock market RBI policy SEBI government regulation","India stock market trade tariff import export duty","India crude oil rupee inflation interest rate market impact","India sector stocks government order policy news"]
 for q in queries:
  try:
   feed=feedparser.parse(f"https://news.google.com/rss/search?q={quote(q)}&hl=en-IN&gl=IN&ceid=IN:en")
   for e in feed.entries:
    pub=dt(e.get("published"))
    if pub.date()<start: continue
    r=row(e.get("title"),e.get("summary"),"MARKET","India / Global Market",pub,"Google News RSS",e.get("link",""))
    if r: rows.append(r)
  except Exception as e: errors.append("RSS: "+str(e))
 # Stable unique IDs; upsert protects against duplicates across worker runs.
 unique={r["news_id"]:r for r in rows}
 data=list(unique.values())
 if data:
  for i in range(0,len(data),400): DB.table("news_history").upsert(data[i:i+400],on_conflict="news_id").execute()
 # Store heartbeat even if no news arrives.
 DB.table("fetch_status").upsert({"id":1,"last_attempt":datetime.now(IST).isoformat(),"last_success":datetime.now(IST).isoformat() if not errors else None,"rows_seen":len(data),"new_source_errors":errors,"worker":"github-actions"},on_conflict="id").execute()
 logging.info("Rows seen=%s; source errors=%s",len(data),errors)
 if errors: logging.warning("Some sources failed: %s",errors)

if __name__=="__main__": fetch_all()
