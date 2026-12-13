"""Optional live stdio probes. No patient input or persisted messages. Requires the MCP Python SDK."""

import argparse
import asyncio
import json
import os
import tempfile
from pathlib import Path

PMID = "31445743"
TERM = "acetaminophen"
SOURCES = ("rxnorm", "dailymed")
REQUESTS = {
    "bio": [
        ("search", dict(entity="article", keyword="allergic rhinitis antihistamine", limit=2, json=True)),
        ("get", dict(entity="article", id=PMID, json=True)),
    ],
    "pharmacy": [
        ("query_pharmacy", dict(query=TERM, sources=list(SOURCES), capabilities=["identity", "label"], limit=2))
    ],
}


def check_payload(tool, value):
    """Only validate response shape and provenance. Never produce medical recommendations."""
    if not isinstance(value, dict):
        raise ValueError("缺结构化结果")
    if tool == "search":
        hits = value.get("results")
        if not isinstance(hits, list) or not hits or not all(
            isinstance(h, dict) and h.get("title") for h in hits
        ):
            raise ValueError("没有可查题录")
        return dict(records=len(hits), complete=value.get("complete") is True,
                    warnings=bool(value.get("_meta", {}).get("warnings")))
    if tool == "get":
        if str(value.get("pmid")) != PMID or not value.get("title"):
            raise ValueError("题录或 PMID 不匹配")
        return dict(pmid=PMID, full_text_verified=False)
    if tool != "query_pharmacy":
        raise ValueError("未知工具")
    fields = {"schema_version", "status", "data", "warnings", "errors", "sources", "meta"}
    if (value.keys() != fields or value["schema_version"] != "1.0"
            or value["status"] not in ("ok", "partial")
            or not all(isinstance(value[k], list) for k in ("sources", "warnings", "errors"))):
        raise ValueError("药学查询失败或格式变化")
    data = value["data"]
    if not isinstance(data, dict) or data.get("query") != TERM:
        raise ValueError("成分检索词不一致")
    providers = {s["provider"] for s in value["sources"]}
    if not providers.issubset(SOURCES):
        raise ValueError("意外的来源")
    results = data["provider_results"]
    attempted = data.get("providers_queried", [])
    if (not isinstance(results, dict) or not results.keys() <= set(SOURCES)
            or not isinstance(attempted, list) or not set(attempted) <= set(SOURCES)):
        raise ValueError("意外的药学结果来源")
    identities = results.get("rxnorm") or []
    labels = (results.get("dailymed") or {}).get("results", [])
    identity = "rxnorm" in providers and any(r.get("rxcui") and r.get("name") for r in identities)
    label = "dailymed" in providers and any(r.get("setid") and r.get("title") for r in labels)
    if not identity and not label:
        raise ValueError("没有带来源的候选记录")
    return dict(status=value["status"], identity=identity, label_index=label,
                warnings=len(value["warnings"]), errors=len(value["errors"]),
                partial=not (identity and label and value["status"] == "ok" and not value["errors"]),
                product_verified=False)


async def probe(name, executable, directory):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    env = {k: v for k, v in os.environ.items() if k.upper() in (
        "SYSTEMROOT", "WINDIR", "COMSPEC", "PATH", "TMP", "TEMP", "LANG"
    )}
    for field in ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "XDG_CACHE_HOME", "XDG_CONFIG_HOME"):
        env[field] = directory
    params = StdioServerParameters(command=str(executable), args=["serve"] if name == "bio" else [],
                                   cwd=directory, env=env)
    report = {}
    async with stdio_client(params) as streams:
        async with ClientSession(*streams) as client:
            await client.initialize()
            tools = {t.name for t in (await client.list_tools()).tools}
            for tool, args in REQUESTS[name]:
                if tool not in tools:
                    raise ValueError(f"未注册 {tool}")
                reply = await client.call_tool(tool, args)
                if reply.isError:
                    raise ValueError(f"{tool} 返回错误")
                result = reply.structuredContent
                if result is None and name == "bio":
                    result = json.loads(reply.content[0].text)
                report[tool] = check_payload(tool, result)
    return report


def main():
    parser = argparse.ArgumentParser(description="只测指定的本地 MCP 可执行文件，仅用内置公开查询")
    parser.add_argument("--bio", type=Path)
    parser.add_argument("--pharmacy", type=Path)
    args = parser.parse_args()
    selected = {k: v for k, v in vars(args).items() if v is not None}
    if not selected:
        parser.error("请指定已核实的 --bio 或 --pharmacy 可执行文件")
    failed = False
    for name, path in selected.items():
        try:
            exe = path.expanduser().resolve(strict=True)
            if not exe.is_file() or exe.suffix.lower() in (".cmd", ".bat"):
                raise ValueError("仅支持直接运行的程序")
            with tempfile.TemporaryDirectory() as folder:
                result = asyncio.run(asyncio.wait_for(probe(name, exe, folder), timeout=120))
            print(json.dumps({name: result}, ensure_ascii=False))
            if result.get("query_pharmacy", {}).get("partial"):
                failed = True
        except Exception as exc:
            print(json.dumps({name: "未完成", "error": type(exc).__name__}, ensure_ascii=False))
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
