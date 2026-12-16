"""CMI source library. Original PDFs are canonical for mathematical layout and figures."""
from __future__ import annotations

import hashlib
import gzip
import json
import re
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCES = ROOT / "sources"
SUBJECTS = {
    "School Level Mathematics": "integers progressions means_logs polynomials functions matrices calculus",
    "Discrete Mathematics": "sets_relations counting pigeonhole binomial induction logic",
    "Probability Theory": "probability conditional distributions moments data",
    "Programming": "pseudocode"
}
TOPIC_SUBJECT = {t: s for s, ts in SUBJECTS.items() for t in ts.split()}
TOPIC_CODES = dict(zip("i g l o f m c s k h b n x p y d e t a -".split(),
                        "integers progressions means_logs polynomials functions matrices calculus sets_relations counting pigeonhole binomial induction logic probability conditional distributions moments data pseudocode unclassified".split()))
# Primary teaching tags assigned to the supplied digest-identified specimens.
TAGS = {
    2018: ("m m m m d d d t t t t y k f c - a a x i", "f a m a f i k d e e t t t t - x m m - -"),
    2019: ("f p m m o f k s a t t x - k m m d d", "l d d p m c - c h i c b i - a t t t"),
    2020: ("a m a c t m t m p d d k k p c - g o x -", "a m t - m m t y k x p c s k c k a k f t"),
    2021: ("- o a t - a p - m m d f m t t - - m i -", "a t a - h - k p - m - t t d t o c c f -"),
    2022: ("d a - p m m m f k c f s s - i - i x - -", "p t e y y k d d - k - k s a a a - i m -"),
    2023: ("i f i g m c - g p t m p - a k f c a t k", "- p c f m c l k y i c e a a k - x t t k"),
    2024: ("i o - k f m c m o c f a a y f a y f - -", "e p - a a - p f x h x k - - o k - t t d"),
    2025: ("f a f m i - m c s k x c m l e a x a a a", "i c y p m o i x y a a - k c m c m t t t")
}
KEYS = {
    2018:"abc ac ac abc cd abcd ab a 1360 09:00 17:00 1/3 b bc 35 ac cd 11 abd ac",
    2019:"c 0.6 abd bc a b b a a ab b b c ! abc acd d ac",
    2020:"d abd a abcd c ac d abd bd bcd b d c b b abc d a bd ac",
    2021:"c b a d c d ab bcd d ac ab ad b bd abc bc acd d c b",
    2022:"ac d bd ac cd acd d bd c d c acd b c acd b bd c c ad",
    2023:"ac cd acd ad cd a a c bc bc abc cd d bcd bd bd ac c b abc",
    2024:"ac bd ac acd bd ab abc c bc c d d b c a d a c bc ab",
    2025:"cd acd c cd b ac ac b bd b d c ad ad bcd a c ! ! !"
}
# Exact sequence from each official Part A table or worked solution. '!' denotes withdrawn.
COMMON = re.compile(r"^\s*(?:Description for (?:the )?(?:(?:following|next) (\w+) questions?|following question)|The following description holds for the (\w+) problems|The following description is for questions (\d+) and (\d+)|(?:Instructions for )?Questions? (\d+)(?:[ ,–-]+(?:to |and )?)(\d+)(?:,? and (\d+))?.*(?:based|:))", re.I)
SECTION = re.compile(r"^\s*Part\s*\(?([AB])\)?\s*(?:[-–]\s*(.+))?\s*$", re.I)
NUM = re.compile(r"^\s*(\d{1,3})\.\s+\S")
WORDS = {"one":1,"two":2,"three":3,"four":4,"five":5}
KINDS = {"paper":"paper","pyq":"paper","question paper":"paper","syllabus":"syllabus","material":"material","notes":"material","reference":"material","study material":"material"}


def init_docs(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS documents(
      id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, year INTEGER,
      sha256 TEXT NOT NULL UNIQUE, pages INTEGER NOT NULL, status TEXT NOT NULL,
      builtin TEXT, original BLOB, metadata TEXT NOT NULL DEFAULT '{}',
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS document_pages(
      doc_id TEXT NOT NULL REFERENCES documents(id), page INTEGER NOT NULL,
      text TEXT NOT NULL, PRIMARY KEY(doc_id,page)
    );
    CREATE TABLE IF NOT EXISTS paper_questions(
      id TEXT PRIMARY KEY, doc_id TEXT NOT NULL REFERENCES documents(id),
      section TEXT NOT NULL, number INTEGER NOT NULL, page INTEGER NOT NULL,
      source_text TEXT NOT NULL, body TEXT NOT NULL,
      UNIQUE(doc_id,section,number)
    );
    CREATE INDEX IF NOT EXISTS paper_sections ON paper_questions(doc_id,section,number);
    CREATE TABLE IF NOT EXISTS paper_corrections(
      id INTEGER PRIMARY KEY, qid TEXT NOT NULL REFERENCES paper_questions(id),
      previous TEXT NOT NULL, changes TEXT NOT NULL, revised_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    """)


def _pages(path):
    if not (shutil.which("pdftotext") and shutil.which("pdfinfo")):
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise ValueError("PDF processing requires Poppler or the pypdf package.") from exc
        try:
            reader=PdfReader(str(path),strict=False)
            if not 1<=len(reader.pages)<=300:
                raise ValueError("Use a PDF with 1–300 pages.")
            pages=[]
            total=0
            for page in reader.pages:
                value=page.extract_text(extraction_mode="layout") or ""
                # pypdf sometimes joins a numbered item to its first word.
                value=re.sub(r"(?m)^(\s*\d{1,3}\.)(?=\S)",r"\1 ",value)
                total+=len(value.encode("utf-8"))
                if total>8*1024*1024:
                    raise ValueError("PDF text exceeds the ingestion limit.")
                pages.append(value)
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("Could not read this PDF. Check that it opens and is unlocked.") from exc
        if not any(p.strip() for p in pages):
            raise ValueError("This PDF needs OCR. Upload a searchable copy.")
        return pages
    def run(args, timeout=30):
        try:
            p = subprocess.run(args, capture_output=True, timeout=timeout, check=True)
            return p.stdout.decode("utf-8", errors="replace")
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError("Could not read this PDF. Check that it opens and is unlocked.") from exc
    info = run(["pdfinfo",str(path)])
    page_count = re.search(r"^Pages:\s+(\d+)",info,re.M)
    if not page_count or not 1 <= int(page_count[1]) <= 300:
        raise ValueError("Use a PDF with 1–300 pages.")
    with tempfile.TemporaryDirectory() as tmp:
        dest=Path(tmp)/"layout.txt"
        run(["pdftotext","-layout","-enc","UTF-8",str(path),str(dest)])
        if dest.stat().st_size > 8*1024*1024:
            raise ValueError("PDF text exceeds the ingestion limit.")
        pages=dest.read_text().split("\f")
        pages=pages[:int(page_count[1])]
        if not any(p.strip() for p in pages):
            tess=shutil.which("tesseract") and shutil.which("pdftoppm")
            if not tess:
                raise ValueError("This PDF needs OCR. Install Tesseract and Poppler or upload a searchable copy.")
            if len(pages)>40:
                raise ValueError("Split scanned PDFs into documents of at most 40 pages for OCR.")
            for i in range(len(pages)):
                prefix=Path(tmp)/"scan"
                run(["pdftoppm","-f",str(i+1),"-l",str(i+1),"-singlefile","-scale-to","1800","-png",str(path),str(prefix)])
                pages[i]=run(["tesseract",str(prefix)+".png","stdout","--psm","6"],20)
    if not any(p.strip() for p in pages):
        raise ValueError("No readable text was found. Upload a clearer scan.")
    return pages


def _clean(lines):
    return "\n".join(line for _,line in lines).strip()


def _parse(pages):
    """Find sequential numbered items within explicit section headings; preserve layout and shared stems."""
    section=None
    groups={"A":[],"B":[]}
    for pg,page in enumerate(pages,1):
        lines=page.splitlines()
        # Drop only the trailing printed page number; standalone equation numbers elsewhere are meaningful.
        while lines and not lines[-1].strip(): lines.pop()
        if lines and re.fullmatch(r"\s*\d+\s*",lines[-1]): lines.pop()
        for line in lines:
            h=SECTION.fullmatch(line)
            if h and (h[2] is None or re.search(r"questions",h[2],re.I)):
                # Cover-page score boxes can mention both Parts. A new heading resets such boilerplate.
                section=h[1].upper()
                continue
            if section: groups[section].append((pg,line))
    if not any(NUM.match(line) for lines in groups.values() for _,line in lines):
        groups={"Paper":[(pg,line) for pg,page in enumerate(pages,1) for line in page.splitlines()]}
    result=[]
    for sec,lines in groups.items():
        starts=[]
        for i,(_,line) in enumerate(lines):
            n=NUM.match(line)
            if n and int(n[1])==len(starts)+1: starts.append(i)
        contexts={}
        for n,i in enumerate(starts,1):
            lower=starts[n-2]+1 if n>1 else 0
            for j in range(lower,i):
                detected=COMMON.match(lines[j][1])
                if not detected: continue
                count=detected[1] or detected[2] or "one"
                count=WORDS.get(count.lower(),int(count) if count.isdigit() else 1)
                if detected[3]: count=int(detected[4])-int(detected[3])+1
                if detected[5]: count=int(detected[7] or detected[6])-int(detected[5])+1
                if not 1<=count<=20: continue
                for k in range(n,min(len(starts)+1,n+count)):
                    contexts[k]=(j,i)
                break
        for n,i in enumerate(starts,1):
            end=starts[n] if n<len(starts) else len(lines)
            next_ctx=contexts.get(n+1)
            if next_ctx and i<next_ctx[0]<end: end=next_ctx[0]
            body=lines[i:end]
            while body and not body[-1][1].strip(): body.pop()
            if not body: continue
            ctx=contexts.get(n)
            prompt=_clean(body)
            if ctx:
                prompt=_clean(lines[ctx[0]:ctx[1]])+"\n\n"+prompt
            result.append(dict(section=sec,number=n,page=lines[i][0],end_page=body[-1][0],
                               context_page=lines[ctx[0]][0] if ctx else lines[i][0],prompt=prompt))
    return result


def _year(pages):
    header=pages[0].strip().split("Enter your Admit")[0].split("IMPORTANT INSTRUCTIONS")[0]
    years=set(re.findall(r"\b(?:19|20)\d{2}\b", header[:450]))
    return int(years.pop()) if len(years)==1 else None


def syllabus_outline(pages):
    """Preserve the source's bullet headings and semicolon-separated phrases, with physical PDF pages."""
    items=[]
    for i,page in enumerate(pages,1):
        for part in re.split(r"(?m)^\s*[•●]\s+",page.split("Suggested textbooks")[0])[1:]:
            heading,_,body=part.strip().partition("\n")
            flat=re.sub(r"-\s*\n\s*","",body)
            flat=" ".join(flat.split())
            topics=[p.strip() for p in re.split(r";(?![^()]*\))",flat) if p.strip()]
            if heading.strip(): items.append(dict(subject=heading.strip(),topics=topics,page=i))
    return items


def _classification(topic):
    return TOPIC_SUBJECT.get(topic,"Unclassified")


def _question(row,doc_id,year,builtin):
    num=row["number"]
    sec=row["section"]
    qid=f"{doc_id}-{sec}{num}"
    topic,subtopic=_infer(row["prompt"])
    if builtin:
        topic=TOPIC_CODES[TAGS[year][sec=="B"].split()[num-1]]
        inferred,subtopic=_infer(row["prompt"],topic)
    has_options=sec=="A" and bool(re.search(r"\([a-d]\)",row["prompt"],re.I))
    key=None
    status="requires_review"
    accepted=None
    url=f"https://www.cmi.ac.in/admissions/sample-qp/mscds{year}-solutions.pdf" if builtin else None
    if url:
        solution_page=SOLUTION_PAGES[str(year)][sec][num-1]
        if solution_page: url+=f"#page={solution_page}"
    solution="Compare your reasoning with the official worked solution for this question." if url else "Awaiting a checked solution."
    if builtin and sec=="A":
        raw=KEYS[year].split()[num-1]
        if raw=="!":
            status="withdrawn"
            solution="CMI excluded this item from evaluation."
        else:
            key=list(raw) if re.fullmatch("[abcd]+",raw) else raw
            has_options=isinstance(key,list)
            status="verified_key"
            if year==2025 and num==14: accepted=[["a"],["d"],["a","d"]]
            if year==2018:
                if num==9: accepted=["1360","1360 minutes"]
                if num==10: accepted=["09:00","9:00","9 am","9:00 am","9:00 a.m."]
                if num==11: accepted=["17:00","5 pm","5:00 pm","5:00 p.m."]
    difficulty="Unclassified"
    if builtin:
        difficulty={"e":"Easy","m":"Medium","h":"Hard","-":"Unclassified"}[DIFFICULTIES[year][sec=="B"].replace(" ","")[num-1]]
    if year==2025 and sec=="A" and num==14 and builtin:
        solution="The logarithm with base 1 can be undefined. For valid bases the expression simplifies to 2. CMI accepted a alone, d alone, and both together."
    elif year==2021 and sec=="A" and num==1 and builtin:
        solution="The common subsequences have length 4 and there are two maximal choices. The requested value is 4 + 5 × 2 = 14, option c. The official answer table agrees; its worked paragraph includes a conflicting letter."
    elif year==2020 and sec=="A" and num in (3,16,18) and builtin:
        solution+=" CMI reports a typographical error in the examination version; use the corrected official solution when reviewing."
    elif url:
        solution=WORKED.get((year,sec,num),solution)
    if has_options:
        found=re.findall(r"\(([a-d])\)",row["prompt"],re.I)
        labels=[c for c in "abcd" if c in {x.lower() for x in found}]
        if len(labels)<2 or isinstance(key,list) and not set(key)<=set(labels):
            labels=list("abcd") if builtin else []
    else: labels=[]
    needs_source=bool(re.search(r"matrix|matrices|figure|chart|diagram|table|shown below|following plot|integral|\x01|[∫√]|\n {14,}\S",row["prompt"],re.I))
    return dict(row,id=qid,document_id=doc_id,year=year,source="PYQ",subject=_classification(topic),
                topic=topic,subtopic=subtopic,concept=subtopic or topic.replace("_"," "),difficulty=difficulty,
                difficulty_source="Editorial study estimate" if difficulty!="Unclassified" else None,needs_source=needs_source,
                source_pages=sorted(set(range(row["context_page"],row["end_page"]+1))|({10} if builtin and year==2025 and sec=="B" and num>=18 else set())),
                type="Multiple select" if has_options else "Numerical" if isinstance(key,str) and key.replace("/","").replace(".","").isdigit() else "Short answer",
                options=labels,answer=key,accepted_answers=accepted,
                solution=solution,solution_url=url,grading="exact" if key is not None else "rubric",
                minutes={"Easy":2,"Medium":4,"Hard":7}.get(difficulty),marks=None,status=status)


def _add(db,name,kind,year,raw,pages,builtin=None):
    checksum=hashlib.sha256(raw).hexdigest()
    prior=db.execute("SELECT id,kind,year FROM documents WHERE sha256=?",(checksum,)).fetchone()
    if prior:
        if prior["kind"]!=kind or kind=="paper" and year is not None and int(year)!=prior["year"]:
            raise ValueError("This exact PDF already exists under a different kind or year.")
        return next(d for d in list_docs(db) if d["id"]==prior["id"])
    ident=("paper-"+str(year) if kind=="paper" else "syllabus") if builtin else "doc-"+checksum[:20]
    meta={}
    status="indexed"
    rows=[]
    if kind=="paper":
        found_year=_year(pages)
        if year is not None and found_year and year!=found_year: raise ValueError("The examination year differs from the PDF heading.")
        year=found_year or year
        if not year: raise ValueError("Enter the examination year printed on the source.")
        rows=_parse(pages)
        if builtin:
            expected=len(KEYS[year].split())
            if len(rows)!=2*expected or any(q["number"]>expected for q in rows):
                raise ValueError(f"Numbering audit failed for {year}.")
        else:
            status="review required"
        m=re.search(r"Time allowed is (\d+) hours\. Total points: (\d+) = (\d+) for part A \+ (\d+) for part B",pages[0],re.I)
        if m:
            meta.update(duration=int(m[1])*60,total_marks=int(m[2]),section_marks={"A":int(m[3]),"B":int(m[4])})
    elif kind=="syllabus":
        meta["outline"]=syllabus_outline(pages)
        if not meta["outline"]: status="review required"
    db.execute("""INSERT INTO documents(id,name,kind,year,sha256,pages,status,builtin,original,metadata)
                  VALUES(?,?,?,?,?,?,?,?,?,?)""",(ident,name,kind,year,checksum,len(pages),status,builtin,None if builtin else raw,json.dumps(meta)))
    db.executemany("INSERT INTO document_pages VALUES(?,?,?)",[(ident,i,p) for i,p in enumerate(pages,1)])
    for row in rows:
        q=_question(row,ident,year,builtin)
        db.execute("INSERT INTO paper_questions VALUES(?,?,?,?,?,?,?)",(q["id"],ident,q["section"],q["number"],q["page"],q["prompt"],json.dumps(q,ensure_ascii=False)))
    return next(d for d in list_docs(db) if d["id"]==ident)


def seed_docs(db):
    for file in sorted(SOURCES.glob("*.pdf")):
        kind="syllabus" if file.name=="datascience-syllabus.pdf" else "paper"
        year=int(file.stem[-4:]) if kind=="paper" else None
        raw=file.read_bytes()
        digest=hashlib.sha256(raw).hexdigest()
        if db.execute("SELECT 1 FROM documents WHERE sha256=?",(digest,)).fetchone(): continue
        # Only the supplied specimens get curated tags and official keys.
        if digest!=SOURCE_SHA256.get(file.name): raise ValueError("Bundled source PDF checksum mismatch.")
        cached=_builtin_pages().get(file.name)
        if cached is None:
            pages=_pages(file)
        elif cached.get("sha256")==digest and isinstance(cached.get("pages"),list):
            pages=cached["pages"]
        else:
            raise ValueError("Bundled extraction cache checksum mismatch.")
        _add(db,file.name,kind,year,raw,pages,file.name)


@lru_cache(maxsize=1)
def _builtin_pages():
    path=SOURCES/"extracted_pages.json.gz"
    if not path.is_file(): return {}
    with gzip.open(path,"rt",encoding="utf-8") as stream:
        return json.load(stream)


def upload_doc(db,name,kind,year,raw):
    if not isinstance(name,str): raise ValueError("Document name is required.")
    name=Path(name.replace("\\","/")).name.strip()[:180]
    kind=KINDS.get(str(kind).strip().lower())
    if not kind or not name: raise ValueError("Choose a PDF name and document kind.")
    if not isinstance(raw,bytes) or not raw.startswith(b"%PDF-") or len(raw)>16*1024*1024: raise ValueError("Upload a PDF up to 16 MB.")
    year=int(year) if kind=="paper" and year not in ("",None) else None
    if year is not None and not 1900<=year<=2100: raise ValueError("Enter the four-digit examination year.")
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"source.pdf"
        path.write_bytes(raw)
        return _add(db,name,kind,year,raw,_pages(path))


def list_docs(db):
    rows=db.execute("""SELECT d.id,name,kind,year,pages,status,sha256,created_at,metadata,
       (SELECT COUNT(*) FROM paper_questions q WHERE q.doc_id=d.id) AS question_count
       FROM documents d ORDER BY kind DESC,year,name""")
    return [dict(dict(r),**json.loads(r["metadata"])) for r in rows]


def document_path(db,id):
    row=db.execute("SELECT builtin,original FROM documents WHERE id=?",(id,)).fetchone()
    if row is None: return None
    return SOURCES / row["builtin"] if row["builtin"] else bytes(row["original"])


def questions(db):
    return [json.loads(r[0]) for r in db.execute("""SELECT q.body FROM paper_questions q JOIN documents d ON q.doc_id=d.id
                         ORDER BY d.year,d.id,q.section,q.number""")]


def source_chunks(db):
    return [dict(id=r[0],name=r[1],page=r[2],text=r[3]) for r in db.execute("""SELECT d.id,d.name,p.page,p.text
          FROM documents d JOIN document_pages p ON p.doc_id=d.id WHERE trim(p.text)<>'' ORDER BY d.name,p.page""")]


def correct_question(db,id,changes):
    row=db.execute("SELECT body,doc_id FROM paper_questions WHERE id=?",(id,)).fetchone()
    if not row: raise ValueError("Question was not found.")
    if not isinstance(changes,dict): raise ValueError("Send question fields to revise.")
    allowed={"topic","subject","subtopic","prompt","difficulty","type","answer","solution","options","marks","minutes","page","status"}
    if changes.keys()-allowed: raise ValueError("Unsupported correction field.")
    q=json.loads(row[0])
    if "topic" in changes and changes["topic"] not in {*TOPIC_SUBJECT,"unclassified"}: raise ValueError("Choose a syllabus topic or unclassified.")
    if "page" in changes:
        pages=db.execute("SELECT pages FROM documents WHERE id=?",(row[1],)).fetchone()[0]
        if type(changes["page"]) is not int or not 1<=changes["page"]<=pages: raise ValueError("Page is outside this PDF.")
    if "difficulty" in changes and str(changes["difficulty"]).lower() not in {"easy","medium","hard","unclassified"}: raise ValueError("Unknown difficulty.")
    for field in {"marks","minutes"}&changes.keys():
        if changes[field] is not None and (isinstance(changes[field],bool) or not isinstance(changes[field],(int,float)) or not 0<=changes[field]<=10000): raise ValueError("Marks and minutes must be nonnegative numbers.")
    for field in {"type","solution","prompt","topic","subject","subtopic","difficulty","status"}&changes.keys():
        if not isinstance(changes[field],str) or not changes[field].strip() or len(changes[field])>50000: raise ValueError("Enter a valid "+field+".")
    if "options" in changes and (not isinstance(changes["options"],list) or any(not isinstance(s,str) for s in changes["options"])): raise ValueError("Options must be a list of strings.")
    if "status" in changes and changes["status"] not in {"requires_review","withdrawn","verified_key","reviewed"}: raise ValueError("Unsupported question status.")
    q.update(changes)
    if "topic" in changes: q["subject"]=_classification(q["topic"])
    if "subject" in changes and q["subject"]!=_classification(q["topic"]): raise ValueError("Subject must match the syllabus topic.")
    if "answer" in changes:
        q["grading"]="rubric" if q["answer"] is None or q["section"]=="B" else "exact"
        q["accepted_answers"]=None
        if q.get("status")!="withdrawn": q["status"]="reviewed"
    db.execute("INSERT INTO paper_corrections(qid,previous,changes) VALUES(?,?,?)",(id,row[0],json.dumps(changes)))
    db.execute("UPDATE paper_questions SET body=?,page=? WHERE id=?",(json.dumps(q,ensure_ascii=False),q["page"],id))
    return q

SOURCE_SHA256 = {
    "datascience-syllabus.pdf": "aca705d1581fe97604d098837aef8e77548d03b9f5688b694b7d072832d0108e",
    "mscds2018.pdf": "2278b9d0a595f5e0be526d4e199b0706a0a6552655321d46f9d2b368c2005acc",
    "mscds2019.pdf": "6e0c736c7e9b8965c6df0fd67d758381d640b8c36e94944ac8a6c2c3719ee87c",
    "mscds2020.pdf": "3d150c9173027f5e41cb343c3fab09cc4a1c0b0d03cd95fa7ecda7fffca0f615",
    "mscds2021.pdf": "0b4605f9c7dec09dd198f4f4b5cd7590252c84d5d882d05a4b7b0b56247ef9a1",
    "mscds2022.pdf": "b94a4b3c0db51ae08f1fbb1d0782b05b8715b70a23efae259c82c0ac01860488",
    "mscds2023.pdf": "71789ef6718d2eb6b83e327d00cd4203bc65206244135ce849e8da826fd89392",
    "mscds2024.pdf": "70dd0f74231b8ad72969b39fb818e46cd34968c4ffdc2a0b1ba3becb463cea15",
    "mscds2025.pdf": "3341ff532ed4f0455cbbc2aeae01504d151cbddbc9bc4164d54b10f078d78bad",
}

# Editorial practice estimates, in paper order. Never used as source marks or official ratings.
DIFFICULTIES = {
    2018: ("meme mmme eemm eemm mmme","hmmh mhmm emee emmm mmhh"),
    2019: ("emeemeem memmmm emmm", "hmem mhmm mhhm emme mm"),
    2020: ("memm meme mmem memm meme","mmem mmem hmmm mhhm mhhm"),
    2021: ("mmmm mme mmm mmmm mhhm hm","mmmm hmmm mmhm mhhm hmhh"),
    2022: ("emmm mmmm mmee mhhm mmmm","mmmm mmmm mmhm mmmm mmhh"),
    2023: ("mmmh mhhh mmmm mmmm mmmm","mmmm mmmm mmmm mmmm mmmm"),
    2024: ("emhm emmm mmmm meme mmee","emmm mhhm emmh mhhm mmee"),
    2025: ("emem emmm memm mhmm m---","emhh mh em mmmm hmmh meme")
}

# Only classify concepts for which the wording gives a direct signal.
RULES = {
    "integers": [("GCD and LCM",r"\b(?:gcd|lcm|greatest common|least common|relatively prime)"),("Modular arithmetic",r"remainder|modulo|\bmod\b|congruen"),("Prime numbers and divisibility",r"divisib|divides|prime|factors of")],
    "progressions":[("Geometric progressions",r"geometric progression|geometric series"),("Arithmetic progressions",r"arithmetic progression")],
    "means_logs":[("Logarithms",r"logarithm|\blog|natural log"),("Geometric and harmonic means",r"harmonic mean|geometric mean|arithmetic mean")],
    "polynomials":[("Factorization",r"factors?|factorization"),("Evaluation and roots",r"polynomial|roots")],
    "functions":[("Bijective functions and inverses",r"bijective|bijection|inverse function"),("Injective and surjective functions",r"one-to-one|onto|injective|surjective"),("Domain and range",r"domain|range of")],
    "matrices":[("Solving linear equations",r"solutions? (?:to|of)|linear equations|row operations|rank"),("Determinants and inverses",r"determinant|invertible matrix|inverse of|\bdet\("),("Matrix arithmetic and transpose",r"matri(?:x|ces)|transpose|diagonal|triangular")],
    "calculus":[("Maxima and minima",r"local max|local min|maximi|minimi|critical point"),("Integration and its applications",r"integral|integrate|antiderivative"),("Differentiation",r"derivative|rate of|differentiable|tangent|inflection")],
    "sets_relations":[("Equivalence relations",r"equivalence relation|transitive|antisymmetric|reflexive"),("Ordered pairs and relations",r"binary relation|relation [A-Z]"),("Set operations",r"venn diagram|subset|intersection of|union of")],
    "counting":[("Permutations",r"permut|arrangement|seated|seatings"),("Combinations",r"combination|choose a team|select a team"),("Elementary counting techniques",r"how many ways|number of ways")],
    "pigeonhole":[("Pigeonhole principle",r"pigeonhole|must exist|to be sure|to guarantee")],
    "binomial":[("Coefficient extraction",r"coefficient of"),("Expansion",r"expansion of"),("Binomial coefficients",r"binomial coefficient")],
    "induction":[("Inductive step",r"inducti")],
    "logic":[("Implication and equivalence",r"logically equivalent|logically from|implies"),("Truth tables",r"truth table|knight|knave|lying|liar|spoke the truth"),("Boolean connectives",r"boolean|proposition")],
    "probability":[("Independent events",r"independen"),("Complements and unions",r"event[s ]|at least one"),("Sample spaces and events",r"probability|at random|randomly")],
    "conditional":[("Bayes’ theorem",r"bayes|given that|given the"),("Conditional probability",r"conditioned|conditional probability")],
    "distributions":[("Standard distributions and Gaussian models",r"gaussian|normal distribution|binomial|exponential distribution"),("Mass and density functions",r"density|mass function"),("Cumulative distribution functions",r"distribution function"),("Random variables",r"random variable")],
    "moments":[("Variance and standard deviation",r"variance|standard deviation"),("Expected value",r"expected|expectation")],
    "data":[("Tables and graphs",r"chart|table|graph|figure|time zone|time table"),("Location and spread",r"median|variance|mean|average"),("Weighted aggregates",r"percentage|allocation|revenue|expenditure")],
    "pseudocode":[("Loops and outputs",r"\bfor .+ to |\bwhile\b|what does .+ return|pseudocode"),("Conditionals",r"\belse\b"),("Variables and expressions",r"program|code fragment|algorithm|array")],
}

def _infer(text,topic=None):
    matches=[]
    for t,patterns in RULES.items():
        if topic is not None and topic!=t: continue
        for subtopic,p in patterns:
            if re.search(p,text,re.I):
                matches.append((t,subtopic))
                break
    if len(matches)==1: return matches[0]
    return topic or "unclassified",None

WORKED = {
 (2025,"A",1):"Assign images successively. There are 4 choices, then 3, then 2, giving 24 injections. Three inputs cannot cover four outputs, so there are zero surjections. This proves c and d.",
 (2025,"A",3):"A real logarithm requires a positive argument. Factor the quadratic into (x−2)(x−3). Both factors have the same sign when x < 2 or x > 3. The endpoints give zero and must be excluded.",
 (2025,"A",10):"Give each child one bar. Distribute the five remaining identical bars among five distinct children. Four separators among nine positions encode all possibilities, giving 9 choose 4 = 126.",
 (2025,"A",11):"An implication fails precisely when its premise holds and its conclusion fails. Thus its negation is P AND (NOT Q), option d.",
 (2025,"B",7):"There are 999 positive integers below 1000. Among them 333 are multiples of 3 and 199 are multiples of 5. The 66 multiples of 15 occur in both counts. The complement has 999 − 333 − 199 + 66 = 533 elements.",
 (2025,"B",9):"Label the two apples in the all-apple bag separately. The three possible observed apples once conditioned on drawing an apple are equally likely. Two observations lead to the all-apple bag. The probability is 2/3.",
 (2023,"B",2):"Let p be the first player’s chance of winning. They win immediately with probability 1/2. After two tails the original state returns with probability 1/4. Thus p = 1/2 + p/4, giving p = 2/3.",
 (2023,"B",10):"The prime factors of 1000 are 2 and 5. An integer is coprime to 1000 precisely when neither divides it. Subtract the 500 even integers and 200 multiples of 5, then restore the 100 counted twice. This leaves 400.",
 (2023,"B",7):"A base-2 representation of 2 raised to 150 has a leading 1 and 150 zeroes, hence 151 bits. In base 10 its digit count is floor(150 log10(2)) + 1 = 46.",
 (2019,"A",1):"Each input independently chooses one of two outputs, giving 2 to the power n functions. For a surjection both outputs must occur. Remove the two constant functions. The count is 2 to the power n minus 2.",
 (2019,"A",2):"The two unions together cover the sample space. Their intersection is A because an outcome outside A cannot lie in both B and its complement. Inclusion–exclusion gives P(A) = 0.7 + 0.9 − 1 = 0.6.",
 (2019,"B",13):"Factor 2310 as 2×3×5×7×11. A divisor either includes or omits each of the five distinct primes, independently. There are 2⁵ = 32 positive divisors.",
}

# 1-based physical solution pages matched by question number and opening wording.
SOLUTION_PAGES = {"2018":{"A":[2,None,None,3,3,3,3,4,4,4,4,4,4,4,5,5,5,5,6,6],"B":[7,7,7,None,8,8,None,None,9,9,10,10,10,10,None,11,11,11,11,11]},"2019":{"A":[5,5,5,None,6,6,6,6,7,8,8,8,9,9,9,9,10,10],"B":[11,11,12,12,12,None,13,13,14,14,14,15,15,15,16,17,17,18]},"2020":{"A":[2,2,3,4,4,5,5,6,7,7,8,8,9,9,10,10,10,10,11,11],"B":[13,13,14,14,15,15,16,16,16,17,18,18,19,19,19,19,20,21,21,22]},"2021":{"A":[2,2,2,3,3,3,4,4,5,5,6,7,7,8,8,9,9,None,10,10],"B":[11,11,12,12,13,13,13,13,13,14,14,14,15,15,16,16,17,17,17,17]},"2022":{"A":[2,2,3,4,4,4,4,5,5,6,None,7,8,8,9,9,None,10,None,11],"B":[None,13,14,14,14,14,15,16,16,16,17,18,19,19,20,20,21,22,22,22]},"2023":{"A":[1,1,1,2,2,2,3,3,3,4,4,4,4,5,5,5,6,6,6,7],"B":[8,None,9,9,10,10,11,11,12,12,12,13,13,14,14,15,15,15,16,16]},"2024":{"A":[1,1,1,1,2,2,2,2,3,3,3,3,4,5,5,5,6,6,7,7],"B":[8,8,8,9,9,10,10,10,10,10,10,11,11,11,12,12,12,12,13,13]},"2025":{"A":[1,1,1,2,2,3,3,3,3,4,4,4,5,5,5,6,6,7,7,7],"B":[8,8,9,9,9,10,10,10,10,11,11,12,12,12,12,13,13,13,14,14]}}
