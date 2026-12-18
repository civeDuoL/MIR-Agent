# 音乐文献库与 Agent · 从研究问题到可核查的证据

[安装和首次运行](../README.md) · [同步程序](../musicagent/sync_mysql.py)

首次使用请先按 README 建库。本文中的 74 份文献是开发时的本机实验记录。生成后，可在文献库目录打开“打开文献库.html”和“来源清单.md”。示例中的 .venv 是开发机已有的环境，使用其他环境时将解释器路径换成 python。

## v0.2　第一次用 API 研究一个课题

你已经用 Python 向 MySQL 发过查询。调用模型的共同点是程序发出请求、服务返回结果。一个关键区别是 SQL 查到的页码可以直接核对，模型写出的推荐理由可能有误。我们把两者放在同一张结果卡上，便于检查。

### 第一次运行

1. 登录[硅基流动](https://cloud.siliconflow.cn/)，在 [API 密钥页](https://cloud.siliconflow.cn/account/ak) 创建密钥，名称可以取 MusicAgent。复制密钥，保存在个人密码管理器里。API Key 是平台识别调用账户的凭据，和 MySQL 密码各自独立。
2. 双击项目里的 [打开音乐文献助手.cmd](../打开音乐文献助手.cmd)，回车选择文献检索。输入 MySQL 用户名，回车默认用现有 root 账户。输入本机数据库密码。若只想试用快照，用户名处输入减号。看到 MySQL 74 份文献说明已从数据库读取。看到 JSON 快照说明这次读取本地文件。
3. 在弹出的 API Key 输入框中用 Ctrl+V 粘贴完整密钥，看到星号后按回车。程序不将输入的密钥写入文件。已有 SILICONFLOW_API_KEY 环境变量时优先读取。取消输入可跳过联网。
4. 课题处直接回车试用“我想研究如何实现高质量的离线钢琴自动转录”。等浏览器打开结果，展开检索词，点击一篇文献的页码，对照摘要。若阅读器不支持自动跳页，手动输入显示的 PDF 页码。
5. 回到同一窗口即可继续问，输入 q 退出。每次提问独立，报告在 data/检索报告 中，含本地路径、问题和摘录。

### 密钥排错实验

打开启动菜单，选择 6（测试硅基流动密钥），只请求一次固定的 hello 消息并要求模型返回 JSON，不读取数据库或论文。测试结束后，正式启动助手仍需重新输入密钥。直接运行 agent.py 时加 --key-window 也可以打开输入框。

| 看到的现象 | 到了哪一步 | 如何处理 |
|---|---|---|
| 本地格式检查未通过 | 请求还没发出 | 重新复制完整密钥，避免使用列表中的打码值。终端收到 Ctrl+V 控制符时改用弹窗 |
| HTTP 401 | 平台已收到请求，认证未通过 | 检查是否用错、已撤销或过期。若显示正在使用环境变量，先核对该变量 |
| HTTP 429 | 服务限流 | 稍后再试 |
| 返回格式异常 | 请求有响应，但应用无法解析内容 | 记录提示，单独检查模型输出格式 |

旧版把空格、非 ASCII 字符和不可见控制符都报成空格。因此旧提示不能证明密钥无效。新版只清理边界空白、常见不可见边界字符、成对引号和 Bearer 前缀，遇到内部空白会重新询问。

### 一次提问如何变成两次 API 调用

**第一次调用用来理解需求。** [agent.py](../agent.py) 的 make_plan 把研究问题交给 [siliconflow.py](../musicagent/siliconflow.py) 的 chat。程序通过 HTTPS 向硅基流动的 /v1/chat/completions 地址提交 POST 请求。Authorization 请求头中的 Bearer 后接密钥，密钥不放进模型消息。下面是简化的请求体，便于观察结构。

~~~json
{
  "model": "Qwen/Qwen2.5-7B-Instruct",
  "messages": [
    {"role": "system", "content": "把课题拆成中英文检索词，按指定 JSON 格式返回。"},
    {"role": "user", "content": "我想研究如何实现高质量的离线钢琴自动转录"}
  ],
  "temperature": 0.1,
  "max_tokens": 420,
  "stream": false
}
~~~

system 描述任务和输出格式，user 放本次问题。低 temperature 减少随机性，不能保证正确。token 是模型切分文本的单位，max_tokens 限制生成长度。stream 为 false 时，程序等整条回复到齐再处理。

平台返回的外层 JSON 含有 choices 列表。Python 取出 result["choices"][0]["message"]["content"]，得到模型生成的一段字符串。下面是示意内容。

~~~json
{"intent":"允许使用未来帧，关注音符边界精度","terms":["piano transcription","onset","offset","bidirectional","钢琴转录"]}
~~~

再用 json.loads 把字符串解析成 Python 字典，才能取出词表。HTTP 200 表示请求成功，回复仍可能格式错误，因此程序还会检查字段。代码固定使用[官方目录](https://cloud.siliconflow.cn/open/models?types=chat)当前标为 Free 的模型，不自动切换到 Pro 或其他模型。价格和可用性以平台当时显示为准。参见[快速入门](https://docs.siliconflow.cn/docs/userguide/quickstart)与[对话接口参数](https://docs.siliconflow.cn/docs/api/chat-completions-post)。

**两次调用之间由本机检索。** [retrieval.py](../musicagent/retrieval.py) 以只读事务读取文献和页面，在 Python 中把模型词与小型双语词表合并。当前 721 页可以一次读入内存。按标题匹配、片段命中、摘要位置和任务条件排序，每篇最多取两个不同页的片段。保留少量数据集候选，降低离线问题中实时论文的优先级。这个分数是规则分，不能解释为相关概率。

**第二次调用用来选择证据。** 本机给候选片段编号 E1、E2 等，发送研究问题、编号、资料名和摘录。最多 10 篇，每篇最多 2 段，每段最多 450 个字符。模型只返回编号、相关类型和中文理由。举例来说，若 E1 来自某篇文章的第 3 页，模型返回 E1，程序从本地取回第 3 页的文字和链接。模型自填的页码不会被采用，未知编号被丢弃，同一文档只展示一次。

**阅读输出。** “直接相关”和“辅助参考”表示模型已给出筛选结果。“本地候选”和“辅助候选”来自本地规则，可能是跳过调用、收到空列表或遇到接口错误。问题理解出现只说明第一步成功，第二步状态请看报告提示。联网成功最多给出 4 篇直接相关、2 篇辅助参考。标题使用整理版文件名，摘录对断行、空格和字符做过整理。程序能检查出处，不能保证理由符合上下文。

### 如何验证模型是否有帮助

在项目目录的 PowerShell 用相同的问题分别跑下面三组命令。前两组可作为对照实验，正常使用直接双击启动器即可。

~~~powershell
.\.venv\Scripts\python.exe -X utf8 agent.py --offline
.\.venv\Scripts\python.exe -X utf8 agent.py --question-only
.\.venv\Scripts\python.exe -X utf8 agent.py
~~~

| 模式 | 发给硅基流动的内容 | 要观察的差异 |
|---|---|---|
| --offline | 无 | 双语词表能否找到已知论文 |
| --question-only | 问题 | 新词找回了什么，也带来哪些误匹配 |
| 默认 | 问题、候选编号、资料名与片段 | 推荐理由能否由引文支持 |

三种模式都可加 --snapshot 读取 JSON。程序不会上传 PDF 文件、数据库密码或文件路径字段。问题与摘录本身会原样作为文本发送，请选择适合资料的模式。每次最多调用两次，不自动重试。401 检查密钥，403 检查权限，429 等待限流解除。若看到格式异常，先用离线模式核对库和原页。排查时只需提供错误码和提示，勿粘贴密钥。

## 先做一个能看出差异的实验

要研究高质量离线钢琴自动转录，先在文献库中搜 piano onset，打开第一条看起来相关的 PDF。再搜 piano onset offline。第二次多加了一个条件，如果结果变少，能否说消失的论文不适合离线处理？

不能。目录用同页关键词匹配，论文可能用 bidirectional 描述利用未来帧，也可能在另一页说明推理条件。先找候选，再看原文。首个匹配页只提供线索。页面中给出的摘录也可能只覆盖部分关键词。

## 一份资料如何进入系统

两处原始 PDF → 逐页文字快照 → 分类副本和来源清单 → MySQL → 检索工具 → 带出处的回答。

| 对象 | 一行对应什么 | 为什么单独保存 |
|---|---|---|
| documents | 一份不同字节内容的文件 | SHA-256 唯一，多个副本共享编号 |
| document_files | 一个原始地址 | 搬动或复制 PDF 不需要重复保存正文 |
| document_pages | 一份文档的一页 | 文档编号与页码组合唯一，引用可以定位 |
| library_catalog | 一份文档的分类和整理版地址 | 给检索结果一个优先打开的位置，保留所有来源供核对 |

**文档身份和论文身份有区别。** 文件指纹相同可以合并副本。PianoVAM 的两份 PDF 标题相同，提取文字有差异，先保留两份。以后评估推荐时要按论文归组，避免一个研究占两个名额。建议进一步对照 DOI、作者与版本，保留各版页码。

**第一次导入的陷阱。** Onsets and Frames 有 8 页、2 个来源。直接把页面和来源按文档编号连接，得到 16 行。若按命中行数排序，有副本的论文会获得不应有的优势。先按文档聚合匹配页，再关联唯一的整理位置，可以消除这种偏差。

## 用一个查询理解检索

在 Workbench 中运行。先猜每条结果代表一页还是一篇，再看查询中的 GROUP BY。

~~~sql
USE music_agent;
SELECT d.id, d.display_name, c.category, c.local_pdf,
       MIN(p.page_number) AS first_page, COUNT(*) AS matching_pages
FROM documents d
JOIN library_catalog c ON c.document_id = d.id
JOIN document_pages p ON p.document_id = d.id
WHERE p.page_text LIKE '%piano%' AND p.page_text LIKE '%onset%'
GROUP BY d.id, d.display_name, c.category, c.local_pdf
ORDER BY matching_pages DESC, d.id
LIMIT 10;
~~~

每行对应一个文档版本。取第一篇的编号和页码，替换下面两个数字，逐页核验。这里的第 1 页指阅读器页码。

~~~sql
SELECT page_text, extraction_error FROM music_agent.document_pages
WHERE document_id = 1 AND page_number = 1;
~~~

命中页数倾向于长文档。若长篇综述排第一，尝试把摘要中的直接匹配、方法段描述与仅在参考文献出现的匹配分开评分。模型评分前也要检查正文是否可读。MAPS 的 12 页目前无可用文字，仍可按标题查找并打开原件。

## 如何判断同步可靠

[导入脚本](../musicagent/sync_mysql.py) 复用文件指纹，新增文档时读回真实编号，使用参数绑定写入路径和原文。提交前核对每页。任一文档页面冲突或发生写入错误就回滚本批数据。分类表的建表操作独立提交。已有文档和历史地址不会自动删除，来源变化后以分类库中的整理版为优先入口。

~~~sql
USE music_agent;
SELECT COUNT(*) AS docs,
       SUM((SELECT COUNT(*) FROM document_files f WHERE f.document_id=c.document_id)) AS paths,
       SUM((SELECT COUNT(*) FROM document_pages p WHERE p.document_id=c.document_id)) AS pages
FROM library_catalog c;
~~~

当前快照预期 74、78、721。第二次同步同一快照不应增加计数。数字正确仍需抽查标题、地址和原文。重新连接后执行 USE 选择数据库。连接会话的默认库可能变化，已提交记录会保留。

## 从检索工具到 Agent

v0.2 使用固定的检索增强生成流程，Python 决定步骤顺序。后续要验证的是模型能否根据已有证据发现缺口并有效补查。

**问题拆解。** 暂将离线理解为能读取整段录音。若研究目标是断网运行，则要检查本地权重和外部依赖。高质量也要区分音符、起止时间、力度、踏板及不同录音环境的表现。

| 观察到的证据 | 下一步动作 | 可支持的结论 |
|---|---|---|
| 摘要提到 onset 与 frame 联合预测 | 读方法段，确认推理使用哪些帧 | 说明起音建模的方法 |
| 结果只提实时延迟 | 补查 bidirectional、context 和推理设置 | 确认在线限制，判断方法能否借鉴 |
| 只找到数据集介绍 | 标为辅助资料，另查相同测试集的模型论文 | 解释训练或评测价值 |
| 两篇都报告 F1 | 对比数据划分、起止容差、是否含力度 | 评测口径一致才比较数字 |

**工具**接收明确参数并返回可验证数据。例如检索返回候选片段和页码，页面查看工具返回单页原文和地址。当前读取使用只读事务，仍可使用已有账户，后续可另配只读账户。写入由单独的同步程序完成。

**RAG** 先检索，再用证据生成回答。**Agent** 还要根据上一次结果决定下一次行动。可以让它最多补查两轮，若没有新证据就停止，标记未核实的条件。固定流程也能完成明确的查询，引入决策的价值要用实验验证。

**验收练习。** 用同一个课题，人工标记前五条的直接相关、辅助相关和无关。记录直接相关篇数、同一论文重复数、能在指定 PDF 页找到引文的条数。只调整一个因素，例如扩展同义词，再比较。若前五条全部来自同一种方法，还应检查是否漏掉关键路线。

一条合格的推荐应包含正式标题、与课题的具体关系、短引文、PDF 页码、可打开的地址，以及证据无法说明的部分。以 Onsets and Frames 为例，摘要支持说明起音预测如何影响逐帧预测。仅凭这段不能断言它在各类离线条件下表现最好。

## 运行与复盘

项目 PowerShell 中按需运行。仅新增或移动来源时才需要重扫。新文件在 config/categories.json 中没有指纹映射时先放入待分类，检查后再同步。旧的输出副本不会自动删除。

~~~powershell
.\.venv\Scripts\python.exe -X utf8 agent.py --build
.\.venv\Scripts\python.exe -X utf8 agent.py --sync
~~~

- VS Code 提示找不到 mysql 时，检查 Python: Select Interpreter 是否选择项目 .venv。Workbench 与 Python 各自建立连接。
- 登录失败先查账户与本机服务 MySQL84。1046 检查默认库，1146 检查表名，1050 提示已有表时用 SHOW CREATE TABLE 核实结构。
- 新环境在 Workbench 中运行 [schema.sql](../sql/schema.sql) 创建四张表。启动菜单 4 负责扫描和整理，5 负责同步，最后运行 [verify.sql](../sql/verify.sql) 核对数量和首页。已有库无需重复初始化。

## 实操记录

2026-12-18 已完成密钥测试操作。项目统一由 agent.py 调度。可在 [源码目录](../musicagent) 对照检索流程，使用 [回归测试](../tests/test_agent.py) 复现接口异常。

v0.2 已使用本地快照实测示例课题，检索 74 份文献并生成 10 条候选。[自动检查](../tests/test_agent.py) 使用模拟 HTTP 响应验证了编号检查、去重、调用范围、限流回退和报告转义。真实 API 调用以本机报告中的模式和结果为准。

2026-12-15 至 17：从 98 个 PDF 读取 94 份不同内容的文档，共 959 页。完成 MySQL 安装、三表建模与 Python 连接。第一次导入文档 1，提交 1 个有效地址和 8 页，Workbench 查到 8 页。随后定位 D 盘根目录更名，修复配置并逐个核对 98 个地址与指纹。主库包含 74 份研究文献，附录包含 12 份周报、7 份课程资料和 1 本电子书。批量同步已提交 74 份文献、78 个来源地址、721 页。94 个整理版链接均已核对，主库中有 44 份文献在同一页出现 piano 和 onset。该数字只表示关键词命中。
