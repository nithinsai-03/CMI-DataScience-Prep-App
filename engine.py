"""Durable learning, practice, exams, revision and planner actions."""
from collections import defaultdict
from datetime import datetime, date, timedelta
from fractions import Fraction
import json
import math
import re
import secrets
import time
from zoneinfo import ZoneInfo

from store import cfg, settings, setcfg
from content import SUBJECT_GUIDES
import documents

jd=json.dumps
jl=json.loads

def now(): return int(time.time())

def day(db, ts=None):
    return datetime.fromtimestamp(now() if ts is None else ts,ZoneInfo(settings(db)["timezone"])).date()

def iso(value):
    return date.fromisoformat(str(value)[:10]).isoformat()

def event(db,kind,topic=None,label="",seconds=0,ts=None):
    timestamp=now() if ts is None else ts
    db.execute("INSERT INTO events(kind,topic,day,ts,seconds,label) VALUES(?,?,?,?,?,?)",
               (kind,topic,day(db,timestamp).isoformat(),timestamp,seconds,label))

def topics(db):
    return [jl(r[0]) for r in db.execute("SELECT body FROM topics ORDER BY rowid")]

def bank(db):
    original=[jl(r[0]) for r in db.execute("SELECT body FROM practice ORDER BY rowid")]
    imported=[dict(q,source="PYQ") for q in documents.questions(db)]
    return {q["id"]:q for q in original+imported}

def public(q):
    hidden={"answer","solution","rubric","option_feedback","accepted_answers","answer_notes","solution_url","grading_notes","hint"}
    return {k:v for k,v in q.items() if k not in hidden}

def session(row):
    return dict(id=row["id"],kind=row["kind"],title=row["title"],topic=row["topic"],
                ids=jl(row["ids"]),answers=jl(row["answers"]),flags=jl(row["flags"]),index=row["idx"],
                start=row["start"],deadline=row["deadline"],finish=row["finish"],status=row["status"],report=jl(row["report"]))

def attempt(db,sid):
    row=db.execute("SELECT * FROM attempts WHERE id=?",(sid,)).fetchone()
    if row is None: raise ValueError("This study session was not found.")
    return row

def is_blank(answer):
    return answer is None or answer==[] or answer=={} or isinstance(answer,str) and not answer.strip()

def normalized(value):
    raw=str(value).replace("−","-").strip().casefold()
    try:
        if raw.endswith("%"): return Fraction(raw[:-1])/100
        return Fraction(raw)
    except (ValueError,ZeroDivisionError,OverflowError):
        return " ".join(raw.split())

def equal(left,right):
    if isinstance(right,dict):
        if isinstance(left,str):
            left=dict(pair.split(":",1) for pair in left.split(",") if ":" in pair)
        return isinstance(left,dict) and {normalized(k):normalized(v) for k,v in left.items()}=={normalized(k):normalized(v) for k,v in right.items()}
    if isinstance(right,list):
        if not isinstance(left,list): left=[left]
        return {normalized(x) for x in left}=={normalized(x) for x in right}
    if isinstance(left,list) and len(left)==1: left=left[0]
    return normalized(left)==normalized(right)

def grade(q,answer):
    key=q.get("answer")
    correct=None
    if q.get("status")!="withdrawn" and not is_blank(answer) and q.get("grading")!="rubric" and key is not None:
        correct=any(equal(answer,k) for k in (q.get("accepted_answers") or [key]))
    return dict(correct=correct,answer=key,solution=q.get("solution"),rubric=q.get("rubric"),
                option_feedback=q.get("option_feedback"),solution_url=q.get("solution_url"),
                concept=q.get("concept"),status=q.get("status"),accepted_answers=q.get("accepted_answers"))

def add_revision(db,qid=None,topic=None,label="",kind="question"):
    ref=str(qid or f"{kind}:{topic}:{label}")
    db.execute("""INSERT OR IGNORE INTO revisions(ref,qid,topic,label,due,stage,kind)
                  VALUES(?,?,?,?,?,0,?)""",(ref,qid,topic,label,
                  (day(db)+timedelta(days=settings(db)["intervals"][0])).isoformat(),kind))

def study_time(db,sid,qid,ts):
    key=f"item:{sid}"
    timer=cfg(db,key,{})
    if timer and timer["qid"]==qid:
        return min(max(0,ts-timer["ts"])+timer.get("elapsed",0),10800)
    return cfg(db,f"time:{sid}:{qid}",0)

def record(db,row,q,answer,graded,ts,seconds=None):
    qid=q["id"]
    if seconds is None: seconds=study_time(db,row["id"],qid,ts)
    result=db.execute("""INSERT OR IGNORE INTO responses VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        (row["id"],qid,jd(answer),graded["correct"],seconds,day(db,ts).isoformat(),q.get("topic"),q.get("subject"),q.get("difficulty"),q.get("type"),ts))
    if result.rowcount and graded["correct"] is False: add_revision(db,qid,q.get("topic"),f'Retry {q.get("number", "") or qid}',"mistake")
    return result.rowcount

def marks(q):
    for val in (q.get("marks"),1):
        try:
            number=float(val)
            if 0<number<=100: return number
        except (TypeError,ValueError): pass
    return 1

def finalize(db,row,force_ts=None):
    if row["status"]!="active": return session(row)
    ts=min(now(),row["deadline"]) if row["deadline"] else now()
    if force_ts is not None: ts=force_ts
    snapshot, answers=jl(row["snapshot"]),jl(row["answers"])
    graded={}
    for result in db.execute("SELECT qid,correct FROM responses WHERE sid=?",(row["id"],)):
        graded[result["qid"]]=None if result["correct"] is None else bool(result["correct"])
    counts=dict(total=0,correct=0,incorrect=0,unattempted=0,pending=0,score=0,max_score=0)
    group=lambda:dict(total=0,correct=0,incorrect=0,pending=0,unattempted=0,score=0,max_score=0)
    by_subject,by_topic,by_section=defaultdict(group),defaultdict(group),defaultdict(group)
    feedback={}
    for q in snapshot:
        qid=q["id"]
        answer=answers.get(qid)
        result=grade(q,answer)
        if qid in graded: result["correct"]=graded[qid]
        feedback[qid]=result
        if q.get("status")=="withdrawn": continue
        point=marks(q)
        result_name="unattempted" if is_blank(answer) else "correct" if result["correct"] is True else "incorrect" if result["correct"] is False else "pending"
        for bucket in (counts,by_subject[q.get("subject") or "Unclassified"],by_topic[q.get("topic") or "unclassified"],by_section[q.get("section") or "Practice"]):
            bucket["total"]+=1
            bucket[result_name]+=1
            bucket["max_score"]+=point
            if result_name=="correct": bucket["score"]+=point
        if result_name!="unattempted" and qid not in graded:
            record(db,row,q,answer,result,ts,study_time(db,row["id"],qid,ts))
    evaluated=counts["correct"]+counts["incorrect"]
    report=dict(counts,seconds=max(0,ts-row["start"]),accuracy=round(100*counts["correct"]/evaluated,1) if evaluated else None,
                by_subject=dict(by_subject),by_topic=dict(by_topic),by_section=dict(by_section),feedback=feedback,provisional=bool(counts["pending"]),
                score_basis="Original marks" if all(q.get("marks") for q in snapshot if q.get("status")!="withdrawn") else "Practice scoring units")
    db.execute("UPDATE attempts SET status='submitted',finish=?,report=? WHERE id=?",(ts,jd(report),row["id"]))
    topic=row["topic"]
    if row["kind"]=="test" and topic and not counts["pending"] and counts["total"]>=3 and counts["correct"]/counts["total"]>=.8:
        level_count=db.execute("SELECT count(*) FROM lessons WHERE topic=?",(topic,)).fetchone()[0]
        did_practice=db.execute("SELECT 1 FROM responses r JOIN attempts a ON a.id=r.sid WHERE r.topic=? AND a.kind='practice' LIMIT 1",(topic,)).fetchone()
        if level_count==3 and did_practice:
            db.execute("INSERT OR IGNORE INTO mastery VALUES(?,?)",(topic,row["id"]))
    if row["finish"] is None and (row["kind"]!="practice" or any(not is_blank(v) for v in answers.values())):
        event(db,row["kind"],topic,row["title"],ts=ts)
    return session(attempt(db,row["id"]))

def refresh_expired(db):
    for row in db.execute("SELECT * FROM attempts WHERE status='active' AND deadline<=?",(now(),)).fetchall():
        finalize(db,row)

def practice_answer(db,row,qid,answer):
    if row["kind"]!="practice": raise ValueError("Submit the exam to see solutions.")
    if is_blank(answer): raise ValueError("Enter an answer to check it.")
    q=next((q for q in jl(row["snapshot"]) if q["id"]==qid),None)
    if not q: raise ValueError("Question is outside this session.")
    saved=db.execute("SELECT answer,correct FROM responses WHERE sid=? AND qid=?",(row["id"],qid)).fetchone()
    if saved:
        result=grade(q,jl(saved["answer"]))
        result["correct"]=None if saved["correct"] is None else bool(saved["correct"])
        return dict(feedback=result)
    ts=now()
    result=grade(q,answer)
    if q.get("status")=="withdrawn": raise ValueError("This question was withdrawn.")
    record(db,row,q,answer,result,ts)
    answers=jl(row["answers"])
    answers[qid]=answer
    db.execute("UPDATE attempts SET answers=? WHERE id=?",(jd(answers),row["id"]))
    event(db,"practice",q.get("topic"),"Checked a practice question")
    return dict(feedback=result)

def session_view(db,row):
    view=session(row)
    if row["kind"]=="practice" and row["status"]=="active":
        snapshot={q["id"]:q for q in jl(row["snapshot"])}
        view["checked"]={}
        for response in db.execute("SELECT qid,answer,correct FROM responses WHERE sid=?",(row["id"],)):
            qid=response["qid"]
            result=grade(snapshot[qid],jl(response["answer"]))
            result["correct"]=None if response["correct"] is None else bool(response["correct"])
            view["checked"][qid]=result
    return view

def state(db,user):
    refresh_expired(db)
    all_questions=bank(db)
    progress={t["id"]:dict(levels=[],mastered=False) for t in topics(db)}
    for row in db.execute("SELECT topic,level FROM lessons ORDER BY level"):
        progress[row["topic"]]["levels"].append(row["level"])
    for row in db.execute("SELECT topic FROM mastery"):
        progress[row["topic"]]["mastered"]=True
    study={r["day"]:r["seconds"] for r in db.execute("SELECT day,seconds FROM study_minutes")}
    activity={r["day"]:r["count"] for r in db.execute("SELECT day,count(*) AS count FROM events GROUP BY day")}
    totals=[]
    for r in db.execute("SELECT * FROM events ORDER BY ts DESC,id DESC LIMIT 1000"):
        totals.append(dict(r))
    return dict(user=user,settings=settings(db),today=day(db).isoformat(),topics=topics(db),subject_guides=SUBJECT_GUIDES,questions=[public(q) for q in all_questions.values()],
                documents=documents.list_docs(db),progress=progress,last_topic=cfg(db,"last_topic"),
                events=totals,study_time=study,activity=activity, responses=[dict(r) for r in db.execute("SELECT qid,correct,seconds,day,topic,subject,difficulty,type FROM responses ORDER BY ts DESC")],
                sessions=[session_view(db,r) for r in db.execute("SELECT * FROM attempts ORDER BY start DESC,rowid DESC LIMIT 60")],
                revisions=[dict(r) for r in db.execute("SELECT id,qid,topic,label,due,stage,kind FROM revisions ORDER BY due,id")],
                plan=[dict(r) for r in db.execute("SELECT * FROM plan ORDER BY day,id")],
                bookmarks=[r[0] for r in db.execute("SELECT qid FROM bookmarks")])

def set_settings(db,values):
    allowed=settings(db)
    for key in ("exam_date","target_date"):
        if key in values: allowed[key]=iso(values[key])
    if allowed["target_date"]>allowed["exam_date"]: raise ValueError("The syllabus deadline must be on or before the exam.")
    if "timezone" in values:
        try: allowed["timezone"]=ZoneInfo(values["timezone"]).key
        except (KeyError,ValueError): raise ValueError("Choose a valid timezone such as Asia/Kolkata.")
    for key,lo,hi,coerce in (("hours",.25,16,float),("weekly_hours",1,112,float),("daily_questions",1,500,int),("daily_topics",1,20,int)):
        if key in values:
            val=coerce(values[key])
            if not lo<=val<=hi: raise ValueError(f"{key.replace('_',' ').title()} needs a value from {lo} to {hi}.")
            allowed[key]=val
    if "intervals" in values:
        intervals=[int(i) for i in values["intervals"]]
        if not 1<=len(intervals)<=12 or intervals!=sorted(set(intervals)) or any(not 1<=i<=365 for i in intervals):
            raise ValueError("Enter increasing revision intervals from 1 to 365 days.")
        allowed["intervals"]=intervals
    if values.get("theme") in ("dark","light","system"): allowed["theme"]=values["theme"]
    if isinstance(values.get("reminder"),bool): allowed["reminder"]=values["reminder"]
    setcfg(db,"settings",allowed)
    return {"settings":allowed}

def generate_plan(db):
    prefs=settings(db)
    today=day(db)
    target=date.fromisoformat(prefs["target_date"])
    exam=date.fromisoformat(prefs["exam_date"])
    if target<today or exam<today: raise ValueError("Set a future study deadline in Settings.")
    span=(target-today).days+1
    if span>730: raise ValueError("Choose a syllabus deadline within the next two years.")
    pending=[t for t in topics(db) if not db.execute("SELECT 1 FROM mastery WHERE topic=?",(t["id"],)).fetchone()]
    db.execute("DELETE FROM plan WHERE done=0 AND manual=0 AND day>=?",(today.isoformat(),))
    active_days=max(1,min(7,math.ceil(prefs["weekly_hours"]/prefs["hours"])))
    days=[today+timedelta(days=i) for i in range(span) if i%7<active_days]
    if pending:
        block=max(1,math.floor(prefs["hours"]/.75))
        for i,t in enumerate(pending):
            index=min(len(days)-1,max(i//block,math.floor(i*len(days)/len(pending))))
            db.execute("INSERT INTO plan(day,topic,label) VALUES(?,?,?)",(days[index].isoformat(),t["id"],t["title"]))
    for r in db.execute("SELECT topic,label,due FROM revisions WHERE stage>=0 AND due<=?",(exam.isoformat(),)).fetchall():
        db.execute("INSERT INTO plan(day,topic,label) VALUES(?,?,?)",(max(today.isoformat(),r["due"]),r["topic"],"Revision · "+r["label"]))
    if exam>today:
        slot=max(today,min(exam-timedelta(days=1),target+timedelta(days=7)))
        db.execute("INSERT INTO plan(day,label) VALUES(?,?)",(slot.isoformat(),"Full timed mock and review"))
    return {"remaining_topics":len(pending),"available_days":len(days),"estimated_hours":round(len(pending)*.75,1)}

def check_topic(db,topic):
    if not isinstance(topic,str) or not db.execute("SELECT 1 FROM topics WHERE id=?",(topic,)).fetchone(): raise ValueError("Select a syllabus topic.")
    return topic

def start(db,a):
    kind=a.get("kind")
    if kind not in ("practice","paper","mock","test"): raise ValueError("Choose a study mode.")
    ids=a.get("ids")
    if not isinstance(ids,list) or not 1<=len(ids)<=160 or any(not isinstance(qid,str) for qid in ids) or len(set(ids))!=len(ids): raise ValueError("Choose distinct questions.")
    available=bank(db)
    if any(qid not in available for qid in ids): raise ValueError("A selected question is unavailable.")
    qs=[available[i] for i in ids]
    if kind=="paper":
        years={q.get("year") for q in qs}
        doc_ids={q.get("document_id") for q in qs}
        if len(years)!=1 or None in years or len(doc_ids)!=1 or None in doc_ids or any(q["source"]!="PYQ" for q in qs): raise ValueError("Select questions from a single past paper.")
        qs=[q for q in available.values() if q.get("document_id") in doc_ids and q["source"]=="PYQ"]
        ids=[q["id"] for q in qs]
    topic=check_topic(db,a["topic"]) if a.get("topic") else None
    if kind=="test" and (not topic or len(qs)<3 or any(q.get("topic")!=topic or q.get("source")!="Practice" or q.get("purpose")!="assessment" for q in qs) or not any(q.get("difficulty")=="Hard" for q in qs)):
        raise ValueError("Choose the topic’s three assessment questions, including its Hard question.")
    minutes=a.get("minutes")
    if kind=="paper":
        document=next((d for d in documents.list_docs(db) if str(d["id"])==str(qs[0].get("document_id"))),None)
        if document and document.get("duration"): minutes=document["duration"]
    if minutes:
        minutes=int(minutes)
        if not 1<=minutes<=720: raise ValueError("Duration must be from 1 to 720 minutes.")
    elif kind=="mock": raise ValueError("Set a mock duration.")
    ts=now()
    sid=secrets.token_hex(12)
    db.execute("INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (sid,kind,str(a.get("title") or kind.title())[:120],topic,jd(ids),jd(qs),"{}","[]",0,ts,ts+minutes*60 if minutes else None,None,"active","null"))
    setcfg(db,f"item:{sid}",dict(qid=ids[0],ts=ts))
    return dict(session=session_view(db,attempt(db,sid)))

def update_attempt(db,row,a):
    sid=row["id"]
    ids=jl(row["ids"])
    ans,flags=jl(row["answers"]),jl(row["flags"])
    qid=a.get("qid")
    if qid is not None and qid not in ids: raise ValueError("Question is outside this session.")
    if qid and "answer" in a:
        checked=db.execute("SELECT 1 FROM responses WHERE sid=? AND qid=?",(sid,qid)).fetchone()
        if not checked: ans[qid]=a["answer"]
    if qid and "flag" in a:
        flags=[x for x in flags if x!=qid]
        if a["flag"]: flags.append(qid)
    idx=int(a.get("index",row["idx"]))
    if not 0<=idx<len(ids): raise ValueError("Question index is outside this session.")
    if idx!=row["idx"]:
        qprev=ids[row["idx"]]
        ts=now()
        setcfg(db,f"time:{sid}:{qprev}",study_time(db,sid,qprev,ts))
        setcfg(db,f"item:{sid}",dict(qid=ids[idx],ts=ts,elapsed=cfg(db,f"time:{sid}:{ids[idx]}",0)))
    db.execute("UPDATE attempts SET answers=?,flags=?,idx=? WHERE id=?",(jd(ans),jd(flags),idx,sid))
    return dict(session=session_view(db,attempt(db,sid)))

def action(db,a):
    op=a.get("action")
    refresh_expired(db)
    if op=="settings": return set_settings(db,a["values"])
    if op in ("lesson","resume"):
        topic=check_topic(db,a.get("topic"))
        setcfg(db,"last_topic",topic)
        if op=="lesson":
            level=int(a["level"])
            if not 0<=level<=2: raise ValueError("Choose one of the three lesson levels.")
            row=db.execute("INSERT OR IGNORE INTO lessons VALUES(?,?,?)",(topic,level,now()))
            if row.rowcount: event(db,"lesson",topic,"Completed a lesson")
        return {}
    if op=="heartbeat":
        ts=now()
        prev=cfg(db,"last_heartbeat",0)
        if ts-prev>=15:
            setcfg(db,"last_heartbeat",ts)
            gap=ts-prev
            if prev and 15<=gap<=75:
                db.execute("INSERT INTO study_minutes VALUES(?,?) ON CONFLICT(day) DO UPDATE SET seconds=seconds+excluded.seconds",(day(db).isoformat(),min(gap,45)))
        return {}
    if op=="start": return start(db,a)
    if op in ("save","answer","submit","review_grade"):
        row=attempt(db,a["sid"])
        if op=="review_grade":
            if row["status"]!="submitted": raise ValueError("Submit before recording self-assessment.")
            qid=a["qid"]
            if not isinstance(a.get("correct"),bool): raise ValueError("Choose correct or incorrect.")
            q=next((q for q in jl(row["snapshot"]) if q["id"]==qid),None)
            if not q or q.get("status")=="withdrawn" or grade(q,jl(row["answers"]).get(qid))["correct"] is not None:
                raise ValueError("Only answered, manually assessed questions can be reviewed.")
            cursor=db.execute("UPDATE responses SET correct=? WHERE sid=? AND qid=? AND correct IS NULL",(a["correct"],row["id"],qid))
            if not cursor.rowcount: raise ValueError("There is no pending answer to grade.")
            if not a["correct"]: add_revision(db,qid,q.get("topic"),f'Retry {q.get("number") or qid}',"mistake")
            db.execute("UPDATE attempts SET status='active' WHERE id=?",(row["id"],))
            return dict(session=finalize(db,attempt(db,row["id"]),row["finish"]))
        if row["status"]!="active": return dict(session=session(row))
        if op=="submit": return dict(session=finalize(db,row))
        if op=="answer": return practice_answer(db,row,a["qid"],a.get("answer"))
        return update_attempt(db,row,a)
    if op in ("bookmark","revise_save"):
        qid=a.get("qid")
        q=bank(db).get(qid) if qid else None
        if qid and not q: raise ValueError("Question not found.")
        if op=="bookmark":
            if not q: raise ValueError("Select a question.")
            if db.execute("DELETE FROM bookmarks WHERE qid=?",(qid,)).rowcount: return {"bookmarked":False}
            db.execute("INSERT INTO bookmarks VALUES(?)",(qid,))
        topic=q.get("topic") if q else check_topic(db,a.get("topic"))
        label=str(a.get("label") or (q and q["prompt"][:90]) or "Review concept")[:160]
        add_revision(db,qid,topic,label,str(a.get("kind","question"))[:25])
        return {"bookmarked":op=="bookmark"}
    if op=="revise_done":
        row=db.execute("SELECT * FROM revisions WHERE id=?",(int(a["id"]),)).fetchone()
        if not row or row["stage"]<0: raise ValueError("This revision is complete or unavailable.")
        if row["due"]>day(db).isoformat(): raise ValueError("This revision is not due yet.")
        stage=row["stage"]+1
        intervals=settings(db)["intervals"]
        due=(day(db)+timedelta(days=intervals[stage])).isoformat() if stage<len(intervals) else row["due"]
        db.execute("UPDATE revisions SET due=?,stage=? WHERE id=?",(due,stage if stage<len(intervals) else -1,row["id"]))
        event(db,"revision",row["topic"],row["label"])
        return {}
    if op=="generate_plan": return generate_plan(db)
    if op=="plan_edit":
        row=db.execute("SELECT * FROM plan WHERE id=?",(int(a["id"]),)).fetchone() if a.get("id") else None
        if row and a.get("delete"):
            db.execute("DELETE FROM plan WHERE id=?",(row["id"],))
            return {}
        values=(iso(a.get("day",row["day"] if row else day(db))),a.get("topic",row["topic"] if row else None),
                str(a.get("label",row["label"] if row else "")).strip()[:160],bool(a.get("done",row["done"] if row else False)))
        if not values[2]: raise ValueError("Name the study task.")
        if values[1]: check_topic(db,values[1])
        if row: db.execute("UPDATE plan SET day=?,topic=?,label=?,done=?,manual=1 WHERE id=?",(*values,row["id"]))
        else: db.execute("INSERT INTO plan(day,topic,label,done,manual) VALUES(?,?,?,?,1)",values)
        return {}
    if op=="admin_edit":
        return dict(question=documents.correct_question(db,a["qid"],a["changes"]))
    raise ValueError("Unknown study action.")
