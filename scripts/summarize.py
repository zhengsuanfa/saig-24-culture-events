"""Summarise test layers into evidence/test-summary.json (numbers only from real result files)."""
import json
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
E = ROOT / "evidence"
LAYER = {"test_unit": "单元", "test_integration": "真实数据库集成", "test_api": "API 契约", "test_blind": "独立未见样本（随机种子盲测）", "test_llm": "模型服务（本地假网关，不调付费接口）"}


def junit(path: Path, by_file: bool):
    out = defaultdict(lambda: {"total": 0, "passed": 0, "failed": 0, "skipped": 0})
    if not path.exists():
        return out
    for tc in ET.parse(path).getroot().iter("testcase"):
        key = tc.get("classname", "").split(".")[-1] if by_file else "e2e"
        if by_file:
            key = next((v for k, v in LAYER.items() if k in tc.get("classname", "")), key)
        else:
            key = "浏览器 E2E"
        r = out[key]
        r["total"] += 1
        if tc.find("failure") is not None or tc.find("error") is not None:
            r["failed"] += 1
        elif tc.find("skipped") is not None:
            r["skipped"] += 1
        else:
            r["passed"] += 1
    return out


def main():
    layers = {}
    st = E / "test-results" / "static.txt"
    if st.exists():
        ok = "pass" in st.read_text()
        layers["静态交接检查"] = {"total": 1, "passed": int(ok), "failed": int(not ok), "skipped": 0}
    layers.update(junit(E / "test-results" / "pytest.xml", True))
    layers.update(junit(E / "test-results" / "e2e.xml", False))
    jc = E / "test-results" / "judge-cases.txt"
    if jc.exists():
        m = re.search(r"JUDGE_CASES (\{.*\})", jc.read_text())
        if m:
            c = json.loads(m.group(1))
            layers["评委用例（HTTP 实跑）"] = {"total": sum(c.values()), "passed": c.get("pass", 0), "failed": c.get("fail", 0),
                                         "skipped": 0, "blocked": c.get("blocked", 0), "manual": c.get("manual", 0)}
    lc = E / "test-results" / "live-clock.txt"
    if lc.exists():
        m = re.search(r"LIVE_CLOCK (\{.*\})", lc.read_text())
        if m:
            c = json.loads(m.group(1))
            layers["实时栈时钟回归（真实 worker）"] = {"total": c["total"], "passed": c["passed"], "failed": c["total"] - c["passed"], "skipped": 0}
    (E / "test-summary.json").write_text(json.dumps(layers, ensure_ascii=False, indent=1))
    print(f"{'层':<24}{'总数':>6}{'通过':>6}{'失败':>6}{'跳过':>6}{'阻塞':>6}{'人工':>6}")
    for k, v in layers.items():
        print(f"{k:<24}{v['total']:>6}{v['passed']:>6}{v['failed']:>6}{v['skipped']:>6}{v.get('blocked', 0):>6}{v.get('manual', 0):>6}")


if __name__ == "__main__":
    main()
