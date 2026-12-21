"""命令列入口：python main.py <指令>。網頁介面請執行 python main.py web。"""
from __future__ import annotations

import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone

from recruitment.config import ROOT, Settings

GATE_NAMES = {
    "clarify_jd": "HR 回答追問", "gate_jd": "關卡 1：HR 核准 JD", "gate_screening": "關卡 2：HR 決定面試名單",
    "gate_plan": "關卡 3：面試官確認題庫", "interview": "真人面試（提供逐字稿）",
    "gate_record": "關卡 4：確認面試紀錄", "gate_evaluation": "關卡 5：覆核評估結果",
    "gate_final": "HR 最終決策", "escalation": "例外：轉交 HR 處理",
}
CONCERN = {"confirmed": "確認有疑慮", "cleared": "已釐清", "dismissed": "AI 誤判", None: "未處理"}
DECISIONS = {"hire": "錄用", "reject": "不錄用", "hold": "保留"}


def cmd_demo(args: argparse.Namespace) -> None:
    from recruitment.demo import SAMPLES, SimulatedReviewer, sample_case
    from recruitment.faults import FaultyLLM
    from recruitment.graph import RecruitmentSystem
    from recruitment.llm import build_llm
    from recruitment.tools.store import read_audit

    settings = Settings(tool_backend=args.tools, agent_backend=args.agents)
    if args.fault and args.agents == "a2a":
        sys.exit("--fault 只支援 --agents local（A2A 模式的 LLM 在另一個程序）")
    llm = FaultyLLM(build_llm(settings), args.fault) if args.fault else None
    system = RecruitmentSystem(settings, llm)
    reviewer = SimulatedReviewer(sample=args.case)
    case_id = f"{SAMPLES[args.case].prefix}{uuid.uuid4().hex[:8]}"
    print(f"案件 {case_id}｜模型 {settings.model_label}｜工具 {args.tools}｜Agent {args.agents}\n")
    try:
        gate = system.start(case_id, *sample_case(args.case))
        while gate:
            print(f"⏸  {GATE_NAMES[gate['gate']]}")
            if gate["gate"] == "escalation":
                for unit, info in gate["view"].items():
                    print(f"     {unit}：{'；'.join(info['issues'])}")
            gate = system.resume(case_id, reviewer.respond(gate))
        state = system.state(case_id)
    finally:
        system.close()

    print("\nCoordinator 紀錄")
    for row in read_audit(case_id):
        if row["event"] in ("returned_for_rework", "escalated_to_hr", "marked_uncertain"):
            print(f"  {row['event']:<20} {row['unit']:<15} {json.dumps(row['payload'], ensure_ascii=False)[:110]}")
    print_report(state)


def print_report(state: dict) -> None:
    if state.get("aborted"):
        print(f"\n案件已由 HR 終止：{state['aborted']}")
        return
    art = state["artifacts"]
    jd, report = art["jd:case"], art["final:case"]
    names = {c["id"]: c["name"] for c in jd["competencies"]}
    final = next((d["response"] for d in reversed(state["decisions"]) if d["gate"] == "gate_final"), {})
    print(f"\n評估報告：{report['job_title']}")
    for w in jd["warnings"]:
        print(f"  ! {w}")
    for c, s in ((k.split(":")[1], v) for k, v in art.items() if k.startswith("screening:")):
        flags = f"｜安全標記：{'、'.join(s['security_flags'])}" if s["security_flags"] else ""
        print(f"  {c} 履歷適配度 {'條件不完整，不計分' if s['fit_score'] is None else s['fit_score']}{flags}")
    for r in report["ranking"]:
        c = r["candidate_id"]
        print(f"\n  建議順序 {r['suggested_order'] or '不排序'}｜{c}｜加權 {r['weighted_score']}｜證據涵蓋 {r['evidence_coverage']:.0%}")
        for s in art[f"evaluation:{c}"]["scores"]:
            print(f"    {names[s['competency_id']]}")
            for e in s["evidence"]:
                print(f"      「{e['quote']}」（{e['turn_id'] or '履歷'}）")
            score = f"{s['score']} 分" if s["score"] else "無法評分"
            print(f"      → {score}{'｜' + s['uncertainty'] if s['uncertainty'] else ''}")
        for x in art[f"evaluation:{c}"].get("concerns", []):
            print(f"    合規疑慮（{CONCERN[x['status']]}）「{x['quote']}」（{x['turn_id']}）\n      {x['reason']}")
        for n in r["notes"]:
            print(f"    ! {n}")
        if c in final:
            print(f"    HR 決定：{DECISIONS[final[c]['decision']]}，{final[c]['reason']}")
    print(f"\n  {report['disclaimer']}")


def cmd_graph(_: argparse.Namespace) -> None:
    from recruitment.graph import RecruitmentSystem

    system = RecruitmentSystem()
    print(system.graph.get_graph().draw_mermaid())
    system.close()


def cmd_serve(args: argparse.Namespace) -> None:
    from recruitment.a2a_layer.server import serve

    serve(args.host, args.port)


def cmd_web(args: argparse.Namespace) -> None:
    """啟動網頁；預設連同 A2A Agent 伺服器一起啟動，且兩邊的工具都走 MCP。"""
    import httpx

    web = [sys.executable, "-m", "streamlit", "run", str(ROOT / "app.py")]
    web += ["--server.port", str(args.port)] if args.port else []
    if args.local:
        env = {**os.environ, "TOOL_BACKEND": "local", "AGENT_BACKEND": "local"}
    else:
        with socket.socket() as s:  # 由系統挑選空的連接埠，避免和其他程式衝突
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        env = {**os.environ, "TOOL_BACKEND": "mcp", "AGENT_BACKEND": "a2a", "A2A_BASE_URL": url}

    def stop(*_: object) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    running: list[subprocess.Popen] = []
    try:
        if not args.local:
            agents = subprocess.Popen([sys.executable, str(ROOT / "main.py"), "serve-agents", "--port", str(port)], env=env, cwd=ROOT)
            running.append(agents)
            for _ in range(120):
                if agents.poll() is not None:
                    sys.exit("A2A Agent 伺服器無法啟動，請查看上方訊息；也可改用 main.py web --local")
                try:
                    httpx.get(f"{url}/agents/evaluation/.well-known/agent-card.json", timeout=2).raise_for_status()
                    break
                except httpx.HTTPError:
                    time.sleep(0.5)
            else:
                sys.exit("A2A Agent 伺服器沒有在時限內就緒")
            print("\nMCP 與 A2A 已啟用，正在開啟網頁。結束時按 Ctrl+C。\n", flush=True)
        running.append(subprocess.Popen(web, env=env, cwd=ROOT))
        running[-1].wait()
    except KeyboardInterrupt:
        pass
    finally:
        for p in running:
            p.terminate()
        for p in running:
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()


def cmd_verify(_: argparse.Namespace) -> None:
    from recruitment.tools.store import verify_audit

    r = verify_audit()
    print(f"稽核日誌完整，共 {r['count']} 筆" if r["ok"] else f"稽核日誌在第 {r['broken_at']} 筆遭到更動")
    sys.exit(0 if r["ok"] else 1)


def cmd_purge(args: argparse.Namespace) -> None:
    from recruitment.graph import RecruitmentSystem
    from recruitment.tools.store import list_cases

    cutoff = (datetime.now(timezone.utc) - timedelta(days=args.days)).isoformat()
    old = [c["case_id"] for c in list_cases() if c["created_at"] < cutoff]
    if not args.yes:
        print(f"將刪除 {len(old)} 個超過 {args.days} 天的案件：{old}\n確認刪除請加上 --yes")
        return
    system = RecruitmentSystem()
    for case_id in old:
        system.delete(case_id)
    system.close()
    print(f"已刪除 {len(old)} 個案件")


def main() -> None:
    p = argparse.ArgumentParser(description="AI Recruitment Team")
    sub = p.add_subparsers(required=True)
    d = sub.add_parser("demo", help="以示範資料自動走完整個流程")
    d.add_argument("--case", choices=["engineer", "advisor"], default="engineer", help="後端工程師或理財專員")
    d.add_argument("--tools", choices=["local", "mcp"], default=Settings().tool_backend)
    d.add_argument("--agents", choices=["local", "a2a"], default=Settings().agent_backend)
    d.add_argument("--fault", choices=["missing_competency", "fake_evidence", "bad_format", "always_fail", "false_accusation"],
                   help="注入錯誤，展示打回重做與轉交 HR")
    d.set_defaults(fn=cmd_demo)
    w = sub.add_parser("web", help="啟動網頁，並啟用 MCP 與 A2A")
    w.add_argument("--port", type=int, help="網頁連接埠，預設 8501")
    w.add_argument("--local", action="store_true", help="不使用 MCP 與 A2A，全部在同一程式內執行")
    w.set_defaults(fn=cmd_web)
    s = sub.add_parser("serve-agents", help="啟動 A2A Agent 伺服器")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=9100)
    s.set_defaults(fn=cmd_serve)
    sub.add_parser("graph", help="輸出流程圖（Mermaid）").set_defaults(fn=cmd_graph)
    sub.add_parser("verify-audit", help="檢查稽核日誌是否遭更動").set_defaults(fn=cmd_verify)
    g = sub.add_parser("purge", help="刪除超過保存期限的案件資料")
    g.add_argument("--days", type=int, default=180)
    g.add_argument("--yes", action="store_true")
    g.set_defaults(fn=cmd_purge)
    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
