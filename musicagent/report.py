"""将问题、检索过程与原文写成可离线打开的 HTML。"""
from datetime import datetime
from html import escape
from . import DATA

OUTPUT = DATA / "检索报告"
STYLE = """
*{box-sizing:border-box}body{margin:auto;max-width:940px;padding:44px 5% 80px;
background:#f6f6f1;color:#183633;font:16px/1.75 system-ui,'Microsoft Yahei',sans-serif;overflow-wrap:anywhere}
header{border-top:4px solid #096354;padding-top:18px}small,summary{color:#4a665f}
summary{cursor:pointer}h1{font-size:clamp(24px,4vw,34px);line-height:1.4;margin:12px 0}
h2{font-size:20px;margin:32px 0 10px}h3{font-size:19px;line-height:1.45;margin:8px 0}
article{background:white;border:1px solid #d8e0dd;padding:22px 25px;border-radius:10px;margin-bottom:14px}
blockquote{border-left:3px solid #81b3a4;padding:4px 16px;margin:15px 0;color:#365550;font:17px/1.5 Georgia,serif}
a{color:#006752;font-weight:650;text-underline-offset:4px}span{display:inline-block;background:#e1ede7;
padding:1px 10px;margin:3px;font-size:14px;border-radius:4px}footer{margin-top:30px;color:#62736d}
aside{background:#f2f7f4;margin:18px 0 0;padding:14px 16px;border-radius:8px}
aside strong{color:#075c51}aside p{margin:5px 0}aside small{display:block}
@media print{article{break-inside:avoid}body{padding:0;background:white}}
"""


def page_link(pdf, page):
    if pdf.is_absolute() and pdf.suffix.lower()==".pdf" and pdf.is_file():
        return f'<a href="{escape(pdf.as_uri())}#page={page}" target="_blank" rel="noopener">打开 PDF 第 {page} 页 ↗</a>'
    return "本地 PDF 已移动，请更新资料库"


def save_report(question, source, intent, terms, notes, rows, model, findings=None, trace=None):
    OUTPUT.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    path = OUTPUT / (now.strftime("%Y%m%d-%H%M%S-%f") + ".html")
    mode = model if intent else "本地检索"
    blocks = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8">',
              '<meta name="viewport" content="width=device-width,initial-scale=1">',
              f'<title>文献检索 · {escape(question)}</title><style>{STYLE}</style><body>',
              f'<header><small>MUSIC AGENT　/　{escape(source)}　·　{mode}　·　{now:%Y-%m-%d %H:%M}</small>',
              f'<h1>{escape(question)}</h1></header>']
    if intent:
        blocks.append(f'<p>问题理解　{escape(intent)}</p>')
    blocks += [f'<p>{escape(n)}</p>' for n in notes]
    if rows and findings is not None:
        added = sum(bool(f.text) for f in findings.values())
        blocks.append(f'<aside><strong>证据核对</strong>　{len(rows)} 篇结果中，{len(findings)} 篇有核对目标，'
                      f'{added} 篇找到补充片段。<br><small>只在原论文内查找。关键词命中仅供定位，不能单独证明结论。</small></aside>')
    if trace:
        blocks.append('<p><small>排名按论文计算，显示模型筛选和分组之前的顺序。语义排名使用原问题，关键词排名使用下列词表。</small></p>')
    blocks.append('<details><summary>查看候选检索词（仅关键词通道使用）</summary>' +
                  ''.join(f'<span>{escape(t)}</span>' for t in terms) + '</details>')
    for group in ("直接相关", "辅助参考", "本地候选", "辅助候选"):
        group_rows = [row for row in rows if row[0] == group]
        if not group_rows:
            continue
        blocks.append(f'<h2>{group}　{len(group_rows)}</h2>')
        for _, paper, page, snippet, reason in group_rows:
            pdf = paper.path
            blocks.append(f'<article><small>{escape(paper.category)}　/　PDF 第 {page} 页</small>'
                          f'<h3>{escape(paper.title)}</h3><small>{escape((trace or {}).get(pdf, ""))}</small>'
                          f'<p>{escape(reason)}</p>'
                          f'<blockquote>{escape(snippet)}</blockquote>{page_link(pdf, page)}'
                          f'<details><summary>文件地址</summary>{escape(str(pdf))}</details>')
            if findings is not None:
                item = findings.get(pdf)
                if item:
                    blocks.append(f'<aside><strong>核对 · {escape(item.check.topic)}</strong>'
                                  f'<small>{escape(item.check.source)}　/　{escape(" · ".join(item.check.terms))}</small>'
                                  f'<p>{escape(item.status)}</p>')
                    if item.text:
                        blocks.append(f'<blockquote>{escape(item.text)}</blockquote>{page_link(pdf, item.page)}')
                    blocks.append('</aside>')
                else:
                    blocks.append('<p><small>未指定补查目标，保留首轮结果。</small></p>')
            blocks.append('</article>')
    blocks.append('<footer>名称取自整理版文件名。摘录已整理断行和字符，页码从 PDF 首页计。请对照原页核实研究结论。</footer></body></html>')
    path.write_text("\n".join(blocks), encoding="utf8")
    return path
