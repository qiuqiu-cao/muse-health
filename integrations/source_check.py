"""Resolve one public identifier to citation or US label metadata. No patient input."""
import argparse
import hashlib
import json
import re
import urllib.request
from datetime import datetime, timezone
from xml.etree import ElementTree as ET

MAX = 4_000_000
GUID = r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}"
NS = "{urn:hl7-org:v3}"
ID = {"pmid": r"[1-9][0-9]{0,8}", "spl": GUID}


def endpoint(kind, number):
    if kind not in ID or not re.fullmatch(ID[kind], number):
        raise ValueError("只接受单个公开 PMID 或小写美国标签 Set ID")
    if kind == "pmid":
        return ("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?"
                f"db=pubmed&id={number}&retmode=xml")
    return f"https://dailymed.nlm.nih.gov/dailymed/services/v2/spls/{number}.xml"


def clean(node):
    return "" if node is None else " ".join("".join(node.itertext()).split())


def article(root, number):
    records = root.findall("PubmedArticle")
    if root.tag != "PubmedArticleSet" or len(records) != 1 or len(root) != 1:
        raise ValueError("需要一条明确的 PubMed 期刊论文记录")
    record = records[0]
    citations = record.findall("MedlineCitation")
    if len(citations) != 1:
        raise ValueError("题录不唯一")
    cite = citations[0]
    primary = cite.findall("PMID")
    listed = [n for n in record.findall("PubmedData/ArticleIdList/ArticleId")
              if n.get("IdType", "").strip().casefold() == "pubmed"]
    if (len(primary) != 1 or primary[0].text != number or len(listed) > 1
            or (listed and listed[0].text != number)):
        raise ValueError("论文主编号缺失、重复或不一致")
    title = clean(cite.find("Article/ArticleTitle"))
    if not title:
        raise ValueError("论文无标题")
    kinds = [clean(n) for n in cite.findall("Article/PublicationTypeList/PublicationType")]
    links = [{"type": n.get("RefType"), "pmid": n.findtext("PMID")}
             for n in cite.findall("CommentsCorrectionsList/CommentsCorrections")]
    dois = {clean(n) for n in record.findall("PubmedData/ArticleIdList/ArticleId[@IdType='doi']")}
    dois.update(clean(n) for n in cite.findall("Article/ELocationID[@EIdType='doi']")
                if n.get("ValidYN", "Y") != "N")
    if "Retracted Publication" in kinds or any(n["type"] == "RetractionIn" for n in links):
        status = "检测到撤稿标记，不用于支持建议"
    elif links or len(dois) > 1 or set(kinds) & {
        "Retraction of Publication", "Published Erratum", "Expression of Concern"}:
        status = "有关联记录、公告或标识差异，请逐项打开核对"
    else:
        status = "本条未检测到相关标记，不能据此确认出版状态"
    return dict(pmid=number, title=title, journal=clean(cite.find("Article/Journal/Title")),
                doi=sorted(dois), publication_types=kinds, linked_records=links, status=status,
                page=f"https://pubmed.ncbi.nlm.nih.gov/{number}/",
                scope="仅题录。未核论文全文、结论适用性和独立撤稿数据库。")


def label(root, number):
    def attr(name, key):
        nodes = root.findall(NS + name)
        if len(nodes) != 1 or not nodes[0].get(key):
            raise ValueError("美国标签标识或版本缺失")
        return nodes[0].get(key)

    if root.tag != NS + "document" or attr("setId", "root").lower() != number:
        raise ValueError("标签编号不符")
    version, day = attr("versionNumber", "value"), attr("effectiveTime", "value")
    if not re.fullmatch("[0-9]+", version) or not re.fullmatch("[0-9]{8}", day):
        raise ValueError("无法辨认标签版本或日期")
    datetime.strptime(day, "%Y%m%d")
    title = clean(root.find(NS + "title"))
    if not title:
        raise ValueError("标签标题不明")
    active = set()
    for item in root.iter(NS + "ingredient"):
        if item.get("classCode", "").startswith("ACTI"):
            name = clean(item.find(f"{NS}ingredientSubstance/{NS}name"))
            if not name:
                raise ValueError("标签活性成分名称缺失")
            active.add(name)
    if not active:
        raise ValueError("未识别结构化活性成分，请核对原文")
    sections = sorted({v.get("displayName") for v in root.findall(f".//{NS}section/{NS}code")
                       if v.get("displayName")})
    return dict(setid=number, title=title, version=version, effective=day,
                observed_active_names=sorted(active), section_names=sections,
                page=f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={number}",
                scope="仅美国标签索引。成分按整份文件汇集，可能跨规格或套装且有遗漏。"
                      "未核用户实物、在售状态、具体警示、剂量、合用或工作安全。")


def parse(kind, number, data):
    url = endpoint(kind, number)
    if len(data) > MAX:
        raise ValueError("来源响应过大")
    text = data.decode("utf-8-sig")
    if "<!ENTITY" in text.upper() or "\x00" in text or re.search(r"<!DOCTYPE[^>]*\[", text, re.I):
        raise ValueError("不接受 XML 实体或内部声明")
    # ElementTree does not load external DTDs or apply XSL stylesheets.
    root = ET.fromstring(text)
    result = (article if kind == "pmid" else label)(root, number)
    return dict(source=url, sha256=hashlib.sha256(data).hexdigest(), size=len(data), record=result)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("来源重定向，请人工核实")


def retrieve(kind, number):
    url = endpoint(kind, number)
    with urllib.request.build_opener(NoRedirect).open(url, timeout=20) as response:
        if response.geturl() != url or response.status != 200:
            raise ValueError("未收到原始数据")
        data = response.read(MAX + 1)
    return dict(**parse(kind, number, data), retrieved=datetime.now(timezone.utc).isoformat())


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("source", choices=ID)
    cli.add_argument("identifier")
    args = cli.parse_args()
    try:
        result = retrieve(args.source, args.identifier)
    except (OSError, ValueError, ET.ParseError) as exc:
        cli.exit(1, f"未核实，不能据此决策。请直接核对官方原文。{type(exc).__name__}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
