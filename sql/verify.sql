USE music_agent;

SELECT DATABASE() AS current_database,
       (SELECT COUNT(*) FROM documents) AS documents,
       (SELECT COUNT(*) FROM document_files) AS sources,
       (SELECT COUNT(*) FROM document_pages) AS pages,
       (SELECT COUNT(*) FROM library_catalog) AS catalog_entries;

-- 查看第一份已归类文档的首页。每篇只使用一个整理版路径。
SELECT d.display_name, c.category, c.local_pdf, p.page_number,
       LEFT(p.page_text, 300) AS preview
FROM documents d
JOIN library_catalog c ON c.document_id = d.id
JOIN document_pages p ON p.document_id = d.id
WHERE p.page_number = 1
ORDER BY d.id LIMIT 1;
