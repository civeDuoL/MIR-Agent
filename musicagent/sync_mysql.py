"""同步研究文献。保留旧记录，按指纹复用文档，附录只在本地目录展示。"""
from getpass import getpass
import hashlib
from pathlib import Path
import mysql.connector
from . import ROOT
from .organize import records


def sync(cur, items):
    counts = [0, 0, 0]
    for doc, group, target in items:
        key = doc["sha256"]
        cur.execute("SELECT id FROM documents WHERE content_sha256=%s FOR UPDATE", (key,))
        row = cur.fetchone()
        if row:
            did = row[0]
        else:
            cur.execute("INSERT INTO documents(display_name,content_sha256,pdf_metadata_title) "
                        "VALUES (%s,%s,%s)", (target.stem, key, doc["metadata_title"] or None))
            did = cur.lastrowid
        cur.execute("SELECT file_path FROM document_files WHERE document_id=%s", (did,))
        stored = {r[0] for r in cur.fetchall()}
        for path in doc["paths"]:
            if path not in stored:
                cur.execute("INSERT INTO document_files(document_id,file_path) VALUES (%s,%s)", (did,path))
        cur.execute("SELECT page_number,page_text,extraction_error FROM document_pages WHERE document_id=%s", (did,))
        old = {n:(t,e) for n,t,e in cur.fetchall()}
        expected = {p["page"]:(p["text"],p["error"]) for p in doc["pages"]}
        if any(expected.get(n)!=value for n,value in old.items()):
            raise ValueError(f"已有页面与导入数据不同，未覆盖 {target.name}")
        for n,(t,e) in expected.items():
            if n not in old:
                cur.execute("INSERT INTO document_pages(document_id,page_number,page_text,extraction_error) "
                            "VALUES (%s,%s,%s,%s)", (did,n,t,e))
        cur.execute("INSERT INTO library_catalog(document_id,category,local_pdf) VALUES (%s,%s,%s) "
                    "ON DUPLICATE KEY UPDATE category=%s,local_pdf=%s",
                    (did,group,str(target),group,str(target)))
        cur.execute("SELECT page_number,page_text,extraction_error FROM document_pages WHERE document_id=%s", (did,))
        if {n:(t,e) for n,t,e in cur.fetchall()} != expected:
            raise ValueError(f"页面校验失败 {target.name}")
        counts[0]+=1
        counts[1]+=len(doc["paths"])
        counts[2]+=len(expected)
    return counts


def prepare():
    items = [item for item in records() if not item[1].startswith("附录")]
    if not items:
        raise ValueError("没有文献")
    for doc,group,path in items:
        for file in [path, *map(Path,doc["paths"])]:
            if hashlib.sha256(file.read_bytes()).hexdigest()!=doc["sha256"]:
                raise ValueError(f"文件已变化 {file}")
    return items


def main():
    print("正在校验文献和地址…",flush=True)
    items = prepare()
    print(f"已校验 {len(items)} 份文献，即将同步到本机 music_agent。")
    user = input("MySQL 用户名（直接回车使用 root）").strip() or "root"
    with mysql.connector.connect(host="127.0.0.1",port=3306,user=user,
            password=getpass("本机 MySQL 密码（不回显）："),database="music_agent",
            charset="utf8mb4",autocommit=False,connection_timeout=8) as db:
        with db.cursor() as cur:
            # MySQL 建表会独立提交。后面的文献数据使用一个事务。
            cur.execute("CREATE TABLE IF NOT EXISTS library_catalog ("
                        "document_id INT UNSIGNED PRIMARY KEY, category VARCHAR(150) NOT NULL,"
                        "local_pdf TEXT NOT NULL, FOREIGN KEY(document_id) REFERENCES documents(id)"
                        ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4")
            try:
                counts = sync(cur,items)
                db.commit()
            except Exception:
                db.rollback()
                raise
    result = "已提交本批次：{} 份文献，{} 个来源地址，{} 页".format(*counts)
    print(result)
    (ROOT/"data/mysql-sync.txt").write_text(result,encoding="utf8")


if __name__=="__main__":
    main()
