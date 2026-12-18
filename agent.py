"""MusicAgent v0.4　问题拆解 → 本地混合检索 → 证据筛选 → 按需补查 → 本地报告。"""
import argparse
from getpass import getpass
import os
import re
import sys
import webbrowser

from musicagent.retrieval import category_match, local_terms, snapshot_papers, mysql_papers
from musicagent.hybrid import MODES, Retriever
from musicagent.siliconflow import APIError, MODEL, PLAN, REVIEW, chat, normalize_key, KeyErrorLocal
from musicagent.report import save_report
from musicagent.followup import investigate, model_check

EXAMPLE = "我想研究如何实现高质量的离线钢琴自动转录"


def input_key(window):
    if window:
        try:
            from tkinter import TclError, Tk, simpledialog
        except ImportError:
            return input_key(False)
        try:
            root = Tk()
            root.withdraw()
            try:
                root.attributes("-topmost", True)
                return simpledialog.askstring(
                    "MusicAgent · 硅基流动",
                    "请在这里粘贴完整的 API Key（Ctrl+V）。\n密钥仅本次使用。取消可跳过联网。",
                    parent=root, show="*")
            finally:
                root.destroy()
        except (TclError, RuntimeError):
            print("图形组件不可用，改用终端。")
    return getpass("硅基流动 API Key（右键粘贴，不回显，回车跳过） ")


def read_key(window):
    raw = os.getenv("SILICONFLOW_API_KEY")
    if raw:
        print("正在使用环境变量 SILICONFLOW_API_KEY。")
    else:
        raw = input_key(window)
    while raw:
        try:
            return normalize_key(raw)
        except KeyErrorLocal as err:
            print(f"本地格式检查未通过，{err}。未发送请求，请重新输入。", flush=True)
            raw = input_key(window)
    return None


def make_plan(question, key):
    plan = chat(key, PLAN, {"question": question}, 420)
    words, intent = plan.get("terms"), plan.get("intent")
    if not isinstance(words, list) or not isinstance(intent, str) or not intent.strip():
        raise APIError("没有得到有效的检索计划")
    terms = [w.strip().lower() for w in words if isinstance(w, str)
             and re.fullmatch(r"[\w +\-]{2,55}", w.strip())]
    if not terms:
        raise APIError("没有得到有效的检索词")
    return " ".join(intent.split())[:160], terms[:10]


def make_evidence(matches):
    records = {}
    for paper, passages in matches[:10]:
        for _, page, snippet, hits in passages[:2]:
            records[f"E{len(records)+1}"] = (paper, page, snippet[:450], hits)
    return records


def review(question, evidence, key, suggestions):
    # 模型只见到编号、资料名与短摘录。文献地址和页码留在本机。
    payload = [{"id": code, "title": paper.title, "text": snippet}
               for code, (paper, _, snippet, _) in evidence.items()]
    result = chat(key, REVIEW, {"question": question, "evidence": payload}, 1900)
    items = result.get("items")
    if not isinstance(items, list):
        raise APIError("未得到推荐列表")
    rows, seen = [], set()
    limits = {"直接相关": 4, "辅助参考": 2}
    for item in items:
        if not isinstance(item, dict):
            continue
        code, kind, reason = (item.get(k) for k in ("id", "kind", "reason"))
        if not all(isinstance(x, str) for x in (code, kind, reason)):
            continue
        if code not in evidence or not limits.get(kind) or not reason.strip():
            continue
        paper, page, snippet, _ = evidence[code]
        if paper.path in seen:
            continue
        seen.add(paper.path)
        limits[kind] -= 1
        check = model_check(item.get("check"))
        if check or ("check" in item and item["check"] is None):
            suggestions[paper.path] = check
        rows.append((kind, paper, page, snippet, reason.strip()[:240]))
    if items and not rows:
        raise APIError("推荐缺少可核对的证据编号")
    return rows


def run(question, papers, key, *, allow_review=False, findings=None, retriever=None, trace=None):
    suggestions = {}

    def finish(rows):
        if findings is not None:
            findings.clear()
            findings.update(investigate(question, rows, suggestions))
            print(f"补查结果　{sum(bool(f.text) for f in findings.values())} 篇新增原文线索")
        return intent, terms, notes, rows
    notes, intent, extra = [], "", []
    if key:
        print("1/3  调用硅基流动，拆解研究问题…", flush=True)
        try:
            intent, extra = make_plan(question, key)
        except APIError as err:
            notes.append(f"问题拆解失败，{err}。已改用本地关键词。")
            key = None
    terms = list(dict.fromkeys(extra + local_terms(question)))
    print("2/3  本地检索", " · ".join(terms), flush=True)
    retriever = retriever or Retriever(papers)
    matches = retriever.retrieve(question, terms, notes, trace if trace is not None else {})
    if not matches:
        notes.append("没有找到可引用的片段。可尝试英文任务名或放宽限定条件。")
        return finish([])
    if key and allow_review:
        print(f"3/3  请模型筛选 {len(matches)} 篇候选文献的片段…", flush=True)
        try:
            rows = review(question, make_evidence(matches), key, suggestions)
            if not rows:
                notes.append("模型没有选出足以推荐的证据。下面仅列本地匹配。")
            else:
                return finish(rows)
        except APIError as err:
            notes.append(f"证据筛选失败，{err}。")
    if key and not allow_review:
        notes.append("模型仅拆解问题，文献筛选由本机完成。")
    else:
        notes.append("以下为本地候选，未经对话模型评审。")
    rows = []
    for paper, passages in matches:
        _, n, snippet, hits = passages[0]
        reason = ("本页匹配 " + "、".join(hits) if hits else
                  "问题与论文标题和本页摘录的语义接近，请核对原文是否满足研究条件。")
        if "数据集" in paper.category:
            reason += "。可核查训练数据、标注和评测条件。"
        elif ("离线" in question or "offline" in question.lower()) and "实时与低延迟" in paper.category:
            reason += "。这篇侧重实时场景，可对照推理时的上下文限制。"
        elif "转录" in question:
            if "onset" in hits and "offset" in hits:
                reason += "。可用来考察音符起止时间的估计方法。"
            elif "pedal" in hits:
                reason += "。可进一步检查踏板处理对转录的影响。"
        auxiliary = category_match(question, paper) is False or (
            "数据集" in paper.category and "数据集" not in question and "dataset" not in question.lower()
        ) or ("实时与低延迟" in paper.category and "离线" in question)
        rows.append(("辅助候选" if auxiliary else "本地候选", paper, n, snippet, reason))
    return finish(rows)


def menu():
    print("\n1  文献检索（默认）\n2  本地离线检索\n3  打开分类目录\n"
          "4  重新扫描并整理 PDF\n5  同步到 MySQL\n6  测试硅基流动密钥\n"
          "7  从快照建立本地向量索引（首次下载约 135 MB 模型）\n0  退出")
    choices = {"": [], "1": [], "2": ["--offline", "--snapshot"], "3": ["--catalog"],
               "4": ["--build"], "5": ["--sync"], "6": ["--check-key"], "7": ["--prepare-index"]}
    while True:
        choice = input("请选择 ").strip()
        if choice == "0":
            return
        if choice in choices:
            return main(choices[choice] + ["--key-window"])
        print("请输入 0 到 7。")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--menu", action="store_true", help="显示启动菜单")
    actions.add_argument("--catalog", action="store_true", help="浏览本地分类目录")
    actions.add_argument("--build", action="store_true", help="重新扫描 PDF 并生成分类库")
    actions.add_argument("--sync", action="store_true", help="校验并同步文献到 MySQL")
    actions.add_argument("--prepare-index", action="store_true", help="准备 E5 模型和快照向量索引")
    parser.add_argument("--retrieval", choices=MODES, default="auto", help="默认优先混合检索")
    actions.add_argument("--page", nargs=2, type=int, metavar=("DOC", "PAGE"), help="按快照编号查看单页")
    parser.add_argument("--key-window", action="store_true", help="使用遮挡式密钥输入框")
    actions.add_argument("--check-key", action="store_true", help="只用固定短消息测试硅基流动，不读取论文")
    parser.add_argument("--snapshot", action="store_true", help="使用本地 JSON 快照")
    parser.add_argument("--offline", action="store_true", help="不请求外部服务")
    parser.add_argument("--question-only", action="store_true", help="只发送问题，不发送论文片段")
    parser.add_argument("--question", help="只运行这一个问题")
    parser.add_argument("--no-open", action="store_true", help="生成报告后不打开浏览器")
    parser.add_argument("--no-followup", action="store_true", help="跳过本地补查，保留首轮结果作对照")
    args = parser.parse_args(argv)
    if args.menu:
        return menu()
    if args.catalog:
        from musicagent.organize import OUT
        catalog = OUT / "打开文献库.html"
        if not catalog.is_file():
            parser.error("未找到分类目录，请先运行 --build")
        webbrowser.open(catalog.as_uri())
        return
    if args.build or args.page:
        from musicagent import library, organize
        if args.page:
            return library.show_page(*args.page)
        library.build_index()
        return organize.build()
    if args.sync:
        from musicagent import sync_mysql
        return sync_mysql.main()
    if args.prepare_index:
        try:
            from musicagent.embedding import build, prepare_model
            papers = snapshot_papers()
            if not papers:
                raise ValueError("请先运行 --build")
            if not args.offline:
                prepare_model()
            build(papers)
        except Exception as err:
            raise SystemExit(f"向量索引准备失败，{err}。仍可选择关键词检索。") from None
        return
    print(f"MusicAgent 0.4  /  {MODEL}")
    if args.check_key:
        if args.offline:
            parser.error("--offline 与 --check-key 不能同时使用")
        print("仅用固定测试消息调用模型一次，不读取数据库或论文。", flush=True)
        key = read_key(args.key_window)
        if not key:
            raise SystemExit("已取消，未发送请求。")
        try:
            chat(key, '仅返回一个 JSON 对象 {"ok":true}', {"message":"hello"}, 64)
        except APIError as err:
            raise SystemExit(f"测试未通过，{err}。") from None
        print("连接成功，硅基流动已接受密钥，Qwen 已返回 JSON。")
        return
    source = "JSON 快照"
    if args.snapshot:
        papers = snapshot_papers()
    else:
        import mysql.connector
        user = input("MySQL 用户名（回车用 root，输入 - 使用本地 JSON） ").strip() or "root"
        papers = []
        if user != "-":
            try:
                papers = mysql_papers(user, getpass("MySQL 密码（不显示） "))
            except mysql.connector.Error as e:
                print(f"MySQL 读取失败，错误码 {e.errno}，本次改读 JSON 快照。")
            if not papers:
                print("未读到 MySQL 文献，正在打开 JSON。")
        if papers:
            source = "MySQL"
        else:
            papers = snapshot_papers()
    print(source, len(papers), "份文献")
    if not papers:
        raise SystemExit("本地资料库为空，请先建立索引。")
    retriever = Retriever(papers, args.retrieval)
    key = None
    if not args.offline:
        print("只发送研究问题。" if args.question_only else
              "向硅基流动发送问题及最多 10 篇候选标题和摘录，每篇最多 2 段，每段最多 450 字符。")
        print("密钥仅本次使用，可跳过。", flush=True)
        key = read_key(args.key_window)
    while True:
        q = args.question if args.question is not None else input(f"研究问题（回车使用示例，q 退出）\n{EXAMPLE}\n> ")
        question = q.strip() or EXAMPLE
        if question.lower() == "q":
            break
        if len(question) > 600:
            raise SystemExit("请把课题缩短到 600 字以内。")
        findings = None if args.no_followup else {}
        trace = {}
        intent, terms, notes, rows = run(question, papers, key, allow_review=not args.question_only,
                                        findings=findings, retriever=retriever, trace=trace)
        for notice in notes:
            print(notice)
        for kind, paper, page, _, _ in rows:
            print(f"[{kind}] {paper.title} · 第 {page} 页")
        path = save_report(question, source, intent, terms, notes, rows, MODEL, findings, trace)
        print("报告已保存", path, flush=True)
        if not args.no_open:
            webbrowser.open(path.as_uri())
        if args.question is not None:
            break


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        sys.exit("已退出。")
    except (OSError, ValueError) as err:
        sys.exit(f"操作失败，{err}")
