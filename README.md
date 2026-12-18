# MIR-Agent

用中文提出音乐信息检索（MIR）课题，在自己的 PDF 文献库中找到相关论文、原文片段和页码。结果保存为本地 HTML，点击链接即可打开对应 PDF。

例如，研究音源分离时可追查 SDR 评测，研究实时跟谱时可核查延迟，研究音乐生成时可寻找听觉实验。每条结果都保留本地出处，方便核对推荐理由。

**v0.3 按需补查。** 第二次模型调用可为每篇推荐提出一个证据缺口，或明确停止。程序在本机回查对应文献，展示补查词、原文和 PDF 页码，无需额外上传。离线时可用内置规则。加 --no-followup 可对比只看首轮摘录的效果。

[教学与实操手册](教学/音乐文献库与Agent.md) · [数据库结构](sql/schema.sql) · [自动化测试](tests/test_agent.py)

## 快速开始

以下命令适用于 Windows PowerShell。项目使用 Python 3.10 开发。请先激活合适的 Python 环境，以下命令都使用该环境的 python。仓库不包含论文或预建索引，离线检索无需 MySQL 和 API Key。

### 1. 克隆项目并安装依赖

~~~powershell
git clone https://github.com/civeDuoL/MIR-Agent.git
cd MIR-Agent
python -m pip install -r requirements.txt
~~~

### 2. 准备自己的 PDF

仅在首次配置时复制模板。将至少一篇带文字层的论文放进 papers 文件夹，建议先用一篇与测试课题相关的英文论文。

~~~powershell
Copy-Item config/sources.example.json config/sources.json
Copy-Item config/categories.example.json config/categories.json
New-Item -ItemType Directory -Path papers
~~~

已有文献目录时，也可以直接修改 config/sources.json 中的 folders 数组，例如 ["D:/Research/Papers", "papers"]。相对路径以项目根目录为准。请将原始资料与生成的文献库分开存放。

### 3. 建立索引并试搜

~~~powershell
python -X utf8 agent.py --build
python -X utf8 agent.py --snapshot --offline --question "我想研究如何实现高质量的离线钢琴自动转录"
~~~

第一条命令递归扫描 PDF，按文件内容去重、提取每页文字并生成分类副本。第二条命令在本地快照中检索并打开报告。换用与你的文献相关的课题即可继续搜索。

| 本地生成的内容 | 位置 |
|---|---|
| 逐页文字、来源与解析记录 | data/library.json、data/catalog.md、data/extraction.log |
| 分类目录与可搜索的 HTML | 文献库/打开文献库.html |
| 文件指纹及原始路径 | 文献库/来源清单.md |
| 每次检索的独立报告 | data/检索报告/ |

新文件默认进入“待分类”。在 config/categories.json 中将来源清单里的 SHA-256 指纹映射到分类名称（如“自动转录/离线方法”），重新运行 --build。以“附录”开头的类别只在目录展示。修改分类或移动来源后不会自动删除旧副本和历史地址。

## 使用模型分析候选文献

从[硅基流动](https://cloud.siliconflow.cn/account/ak)创建密钥。使用弹窗输入，或由环境变量 SILICONFLOW_API_KEY 提供。请勿将密钥写入代码或提交到 Git。

~~~powershell
python -X utf8 agent.py --check-key --key-window
python -X utf8 agent.py --snapshot --key-window
~~~

第一条用固定短消息检查模型连接。第二条使用本地快照和 Qwen/Qwen2.5-7B-Instruct。进入交互模式后可连续提问，输入 q 退出。模型价格与限流以[平台目录](https://cloud.siliconflow.cn/open/models?types=chat)为准。

| 模式 | 发送到硅基流动的内容 | 返回结果 |
|---|---|---|
| --offline | 无 | 本地关键词候选 |
| --question-only | 研究问题 | 模型扩展检索词，本地筛选 |
| 默认联网，已输入密钥 | 问题、候选编号、资料名和短摘录 | 分组推荐与理由 |

每次最多两次模型调用，最多发送 10 份候选，每份最多 2 段，每段最多 450 个字符。程序从本机取回对应的页码和链接。接口失败时会在报告中注明并展示本地候选。

## 可选的 MySQL 工作流

1. 在本机 MySQL 8.4 的 Workbench 中执行 [schema.sql](sql/schema.sql)，初始化 music_agent 库和四张表。
2. 完成 --build 后运行下方同步命令，按提示在本机输入数据库账户和密码。用 [verify.sql](sql/verify.sql) 检查数量与文献首页。
3. 检索时省略 --snapshot，程序将从本机 127.0.0.1 的 3306 端口读取资料。若改读快照，终端会提示数据来源。

~~~powershell
python -X utf8 agent.py --sync
python -X utf8 agent.py --key-window
~~~

## 开发与验证

运行 python -X utf8 agent.py --menu 可打开统一菜单。Windows 用户也可以双击 [打开音乐文献助手.cmd](打开音乐文献助手.cmd)，启动器优先使用项目已有的 .venv，否则调用当前环境的 python。

~~~powershell
python -B -X utf8 -m unittest discover -v
~~~

测试使用模拟响应，不需要账户或外网。

| 模块 | 职责 |
|---|---|
| [agent.py](agent.py) | 命令入口、问题拆解与证据编号核对 |
| [library.py](musicagent/library.py) · [organize.py](musicagent/organize.py) | PDF 读取、去重、分类和目录生成 |
| [sync_mysql.py](musicagent/sync_mysql.py) | 批量同步、逐页回读校验和事务回滚 |
| [retrieval.py](musicagent/retrieval.py) | 双语词表、标题与段落规则排序 |
| [siliconflow.py](musicagent/siliconflow.py) · [report.py](musicagent/report.py) | 模型请求和本地报告 |

运行 python -m tests.evaluate_snapshot 可在已建立的快照上比较不同课题的检索结果，包含隐藏分类和文件名的对照组。开发语料的分类名仅作参考。

当前版本只允许在同篇论文内补查一次。检索依赖文字层与关键词，扫描页需要另行识别。报告标题来自文件名，模型理由需对照原页核实。不同版本的同一论文可能有不同指纹。
