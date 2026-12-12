"""Extract a reviewable syllabus draft in a bounded helper process."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import resource
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

MAX_INPUT = 20 * 1024**2
MAX_EXPANDED = 100 * 1024**2
MAX_TEXT = 1024**2
MAX_ROWS = 10_000
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
UNIT = re.compile(r"^(?:unit|module|chapter)\s+(?:\d+|[ivxlcdm]+)\b", re.I)
NUMBERED = re.compile(r"^(\d+(?:\.\d+)+|\d+(?=[.)]))[.)]?\s+")
BULLET = re.compile(r"^(\s*)[-*•▪‣]\s+")


@dataclass(frozen=True)
class SourceLine:
    label: str
    text: str
    style: str = ""


def _read_xml(archive, name, limit=8 * 1024**2):
    if archive.getinfo(name).file_size > limit:
        raise ValueError("The DOCX XML exceeds the file limit.")
    with archive.open(name) as item:
        data = item.read(limit + 1)
    if len(data) > limit or b"\0" in data or re.search(br"<!\s*(?:doctype|entity)", data, re.I):
        raise ValueError("The DOCX contains unsupported XML declarations.")
    return ET.fromstring(data)


def _docx(path):
    with ZipFile(path) as archive:
        members = archive.infolist()
        names = {entry.filename for entry in members}
        if (len(members) > 4096 or len(names) != len(members)
                or sum(entry.file_size for entry in members) > MAX_EXPANDED
                or any(entry.flag_bits & 1 or ".." in entry.filename.split("/")
                       or entry.filename.startswith("/") or "\\" in entry.filename
                       or stat.S_IFMT(entry.external_attr >> 16) == stat.S_IFLNK
                       for entry in members)
                or any("vbaproject" in name.lower() or name.lower().startswith("word/embeddings/")
                       for name in names)):
            raise ValueError("The DOCX archive has unsupported or oversized contents.")
        types = _read_xml(archive,"[Content_Types].xml")
        main = next((node.get("ContentType","") for node in types
                     if node.get("PartName") == "/word/document.xml"),"")
        if main != "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml":
            raise ValueError("Choose a standard DOCX without macros or embedded objects.")
        root = _read_xml(archive,"word/document.xml")
        body = root.find(W+"body")
        if body is None:
            raise ValueError("The DOCX has no readable document body.")
        rows = []
        for index, paragraph in enumerate(body.iter(W+"p"),1):
            text = "".join(node.text or "" for node in paragraph.iter(W+"t")).strip()
            if not text:
                continue
            properties = paragraph.find(W+"pPr")
            style = ""
            if properties is not None:
                heading = properties.find(W+"pStyle")
                if heading is not None:
                    style = heading.get(W+"val","")
                if properties.find(W+"numPr") is not None:
                    style = style or "ListParagraph"
            rows.append(SourceLine(f"Paragraph {index}",text,style))
        return rows


def _tool(name):
    system = Path("/usr/bin") / name
    executable = str(system) if system.is_file() else shutil.which(name)
    if not executable:
        raise ValueError("PDF import needs Poppler tools (pdfinfo and pdftotext).")
    return executable


def _pdf(path):
    with path.open("rb") as source:
        if not source.read(8).startswith(b"%PDF-"):
            raise ValueError("The file does not have a PDF header.")
    env = dict(os.environ, LC_ALL="C")
    info = subprocess.run([_tool("pdfinfo"),str(path)],env=env,stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL,timeout=10,check=False)
    if info.returncode or not re.search(br"^Encrypted:\s+no\b",info.stdout,re.M):
        raise ValueError("The PDF is encrypted or unreadable.")
    pages = re.search(br"^Pages:\s+(\d+)",info.stdout,re.M)
    if not pages or not 1 <= int(pages[1]) <= 500:
        raise ValueError("Choose a PDF of up to 500 pages.")
    with TemporaryDirectory(prefix="academicos-extract-") as directory:
        output=Path(directory)/"pages.txt"
        result=subprocess.run([_tool("pdftotext"),"-enc","UTF-8",str(path),str(output)],
                              env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                              timeout=15,check=False)
        if result.returncode:
            raise ValueError("The PDF text layer could not be read.")
        with output.open("rb") as text:
            data=text.read(MAX_TEXT+1)
        if len(data)>MAX_TEXT:
            raise ValueError("The extracted PDF text exceeds 1 MiB.")
    return [SourceLine(f"Page {number}, line {line}",text)
            for number,page in enumerate(data.decode("utf-8").split("\f"),1)
            for line,text in enumerate(page.splitlines(),1) if text.strip()]


def _suggest(lines, title):
    draft, spans, source = [], [], []
    have_topic=False
    unassigned=0
    for row in lines:
        plain=row.text.strip()
        style=row.style.casefold().replace(" ","")
        source.append(f"{row.label}  {plain}")
        number=NUMBERED.match(plain)
        bullet=BULLET.match(row.text)
        if style=="heading1" or UNIT.match(plain):
            depth=0
        elif style=="heading2":
            depth=1
        elif style=="heading3":
            depth=2 if have_topic else 1
        elif style=="listparagraph" or bullet or number:
            depth=2 if have_topic and ((number and number[1].count(".") >= 2)
                                       or (bullet and len(bullet[1])>=2)) else 1
        else:
            unassigned+=1
            continue
        if len(plain)>500:
            unassigned+=1
            continue
        if depth and not draft:
            draft.append(title[:500] or "Imported syllabus")
            spans.append("Document title")
        draft.append("  "*depth+plain)
        spans.append(row.label)
        have_topic=depth!=0
    return {"draft":"\n".join(draft),"spans":spans,"source":"\n".join(source),
            "unassigned":unassigned}


def extract(path):
    path=Path(path).resolve(strict=True)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as source:
        metadata=os.fstat(source.fileno())
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_size>MAX_INPUT:
            raise ValueError("Choose a regular syllabus file up to 20 MiB.")
    suffix=path.suffix.lower()
    if suffix==".pdf":
        lines=_pdf(path)
    elif suffix==".docx":
        lines=_docx(path)
    else:
        raise ValueError("Choose a PDF or DOCX syllabus.")
    if not lines:
        raise ValueError("No text was found. For a scanned PDF, paste OCR text or enter the outline manually.")
    if len(lines)>MAX_ROWS or sum(len(row.text.encode("utf-8")) for row in lines)>MAX_TEXT:
        raise ValueError("The document exceeds the text or line limit.")
    return _suggest(lines,path.stem)


def main():
    resource.setrlimit(resource.RLIMIT_AS,(512*1024**2,512*1024**2))
    resource.setrlimit(resource.RLIMIT_CPU,(25,25))
    resource.setrlimit(resource.RLIMIT_FSIZE,(2*1024**2,2*1024**2))
    try:
        result=extract(sys.argv[1])
    except (ValueError,OSError,KeyError,MemoryError,BadZipFile,ET.ParseError,
            subprocess.TimeoutExpired) as error:
        result={"error":str(error) if type(error) is ValueError else
                "The document could not be read within the import limits."}
    print(json.dumps(result,ensure_ascii=False))


if __name__=="__main__":
    main()
