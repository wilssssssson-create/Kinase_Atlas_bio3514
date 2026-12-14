#set page(width: 320mm, height: 180mm, margin: (x: 16mm, top: 12mm, bottom: 11mm), fill: rgb("#f5f8ff"))
#set text(font: ("Noto Sans CJK SC", "DejaVu Sans"), lang: "zh", size: 17pt, fill: rgb("#182848"))
#set par(leading: 0.78em, spacing: 0.9em)

#let ink = rgb("#182848")
#let blue = rgb("#224ba8")
#let dim = rgb("#4d6081")
#let rule-color = rgb("#d6e0f3")

#let card(title, body) = block(
  width: 100%, radius: 10pt, stroke: rule-color, fill: white, inset: 12pt,
  [#text(weight: "bold", fill: blue, size: 18pt)[#title] #v(5pt) #body],
)
#let card-row(..cards) = grid(columns: cards.pos().map(_ => 1fr), gutter: 12pt, ..cards.pos())
#let take-away(body) = block(
  width: 100%, radius: 8pt, fill: rgb("#e7efff"), inset: (x: 12pt, y: 8pt),
  text(fill: blue, weight: "medium", size: 16pt)[#body],
)
#let eyebrow(content) = text(fill: blue, weight: "bold", size: 12pt)[#content]
#let heading(title, section) = [
  #eyebrow(section)
  #v(5pt)
  #text(weight: "bold", size: 32pt)[#title]
  #v(8pt)
  #line(length: 100%, stroke: rgb("#9db5eb"))
  #v(10pt)
]
#let slide(title, section, body) = [
  #heading(title, section)
  #body
  #v(1fr)
  #text(fill: dim, size: 10pt)[KINASE ATLAS ・ BIO3514 P01]
  #pagebreak(weak: true)
]
#let table-style(..items) = table(
  columns: (1fr, 1fr, 1.25fr), inset: (x: 10pt, y: 7pt), stroke: rule-color,
  fill: (x, y) => if y == 0 { rgb("#e7efff") } else if calc.rem(y, 2) == 1 { white },
  align: (left, left, left), ..items.pos(),
)

#v(15mm)
#eyebrow[BIO3514 数据库原理 · P01 结项答辩]
#v(11mm)
#text(size: 45pt, weight: "bold", fill: ink)[人类蛋白质激酶的]
#linebreak()
#text(size: 45pt, weight: "bold", fill: ink)[基因—功能注释与候选集合数据库]
#v(7mm)
#text(size: 22pt, weight: "medium", fill: blue)[Kinase Atlas]
#v(8mm)
#text(size: 18pt, fill: dim)[从歧义标识符查阅 GO 证据，维护可追溯的候选基因集合]
#v(1fr)
#text(size: 15pt)[孙一鸣 · 个人项目 · 2026 年 11 月]
#pagebreak()

#slide([一个名称可能对应两个基因], [需求与业务问题], [
  在激酶文献或数据库中遇到 *PDK1* 时，先确认指代的基因，再查看对应证据。
  #v(10pt)
  #card-row(
    card([PDK1 是基因主符号], [
      PDK1 · HGNC:8809       UniProt accession：Q15118
    ]),
    card([PDK1 也是另一个基因的别名], [
      PDPK1 · HGNC:8816       UniProt accession：O15530
    ]),
  )
  #v(9pt)
  读者检索基因、查看证据、查询双 GO 和批次。维护者登录后创建、比较并导出本人候选集合。
  #v(8pt)
  #take-away[基因身份用稳定来源键。名称和别名允许重名。]
])

#slide([冻结数据与导入边界], [数据来源], [
  #card-row(
    card([625 条蛋白质], [UniProtKB Swiss-Prot 2026_04       人类 Taxon 9606 · KW-0418]),
    card([49,625 条证据], [QuickGO 原始 49,670 条       当前证据包含 50 条 NOT]),
    card([3,960 个关联术语], [GO-plus 2026-11-21       另有 1 个已导入术语未关联证据]),
  )
  #v(10pt)
  - 624 个基因以 HGNC 标识，P12532 有两个可能的基因交叉引用，保留蛋白质并登记映射拒绝。
  - 45 条带额外产物标识的注释保留为拒绝原行。
  - 批次记录抓取时间、来源版本和各文件 SHA-256。
  #take-away[开题记录为 UniProt 2026_03。结项以实际下载的 2026_04 为准。]
])

#slide([实体、证据与集合的关系], [概念设计], [
  #align(center, image("../design/er.svg", height: 98mm))
])

#slide([关键关系符合第三范式], [逻辑设计], [
  #table-style(
    [*关系*], [*决定项*], [*依赖与约束*],
    [gene], [id 或 (namespace, source_id)], [决定符号和物种。符号用于检索。],
    [annotation], [id 或 source_key], [决定证据字段。GO 名称通过 GO ID 关联。],
    [gene_set_member], [(set_id, gene_id)], [添加时间依赖完整组合键。],
  )
  #v(9pt)
  上述决定项都是候选键。成员键与证据来源键分别由 PostgreSQL 唯一约束保证。
  #v(7pt)
  #take-away[独立存放 GO 术语、基因别名和证据。更正名称时只需维护该实体。]
])

#slide([前后端解耦，API 同源部署], [系统架构], [
  #align(center, image("../design/architecture.svg", width: 83%))
  #v(8pt)
  - React 和 Vite 独立构建，URL 保存筛选与分页。
  - Flask-RESTful 提供 25 个方法—路径组合。psycopg 绑定参数。
  - 网页数据库角色仅对候选集合和成员表有写权限。导入命令单独使用管理角色。
])

#slide([每条证据都可追溯], [证据身份与导入], [
  #card-row(
    card([身份], [QuickGO 注释 ID 优先。      来源 ID 缺失时按证据内容计算 SHA-256。]),
    card([入库], [核对清单后用事务导入。      相同快照指纹直接复用已存在批次。]),
    card([版本], [证据更新或撤回前保存旧内容。      冲突的来源行使整次事务回滚。]),
  )
  #v(10pt)
  本案例中，P28482 和 GO:0004674 对应 *8 条*直接正向证据。每条记录保留关联的提供者、参考来源和版本。
  #v(7pt)
  #take-away[注释缺失表达当前证据空白。NOT 是显式的来源断言。]
])

#slide([两个 GO 条件命中 344 个蛋白质], [查询与索引], [
  #grid(columns: (1.2fr, 1fr), gutter: 14pt, [
    #block(width: 100%, fill: rgb("#162a4b"), radius: 9pt, inset: 11pt,
      text(size: 14pt, fill: white)[
        ```sql
        SELECT accession FROM current_annotation
        WHERE go_id = 'GO:0004674' AND NOT is_negative
        INTERSECT
        SELECT accession FROM current_annotation
        WHERE go_id = 'GO:0005524' AND NOT is_negative;
        ```
      ])
  ], [
    #card([一次暖缓存 EXPLAIN 实测], [
      部分 B-tree 可用       *16* 个缓冲页命中 · *0.615 ms*       #v(2pt)
      单列 GO 索引可用       *930* 个缓冲页命中 · *3.017 ms*
    ])
  ])
  #v(10pt)
  两次均产出 344 个不同 accession。覆盖查询字段的部分索引减少了访问堆页的次数。
  #v(8pt)
  #take-away[Q4 按行计证据，用 COUNT(DISTINCT accession) 统计蛋白质数。]
])

#slide([从检索结果进入证据详情], [业务演示], [
  #grid(columns: (1fr, 1fr), gutter: 10pt,
    [#image("../media/search.png", width: 84%) #v(3pt) #text(size: 13pt)[PDK1 检索得到 Q15118 与 O15530。]],
    [#image("../media/evidence.png", width: 84%) #v(3pt) #text(size: 13pt)[P28482 的 GO 证据显示术语、关系、机构和批次。]]
  )
  #v(10pt)
  #take-away[同一筛选条件可保存在 URL，详情跳转后可回到原列表。]
])

#slide([从残基到染色体的蛋白质图谱], [图谱联动], [
  #grid(columns: (1.1fr, 1fr), gutter: 10pt,
    [#image("../media/structure.png", width: 90%) #v(2pt) #text(size: 13pt)[P28482：第 149 位活性位点在模型中高亮。]],
    [#image("../media/genome.png", width: 90%) #v(2pt) #text(size: 13pt)[MAPK1：Chr 22 负链与 9 段 canonical transcript 外显子。]]
  )
  #v(6pt)
  18 个 AlphaFold 预测模型可离线使用。624 个基因具有定位数据。点击细胞组分可查阅对应的原始 GO 证据。
])

#slide([候选集合写入、去重与导出], [事务与集合运算], [
  #card-row(
    card([集合 A], [MAPK1、PDK1]),
    card([集合 B], [PDK1、PDPK1]),
    card([重复加入 PDK1], [已存在成员数加一，成员总数保持。]),
  )
  #v(8pt)
  #table-style([*交集 A ∩ B*], [*并集 A ∪ B*], [*差集 A − B*],
    [PDK1], [MAPK1、PDK1、PDPK1], [MAPK1])
  #v(8pt)
  校验归属和全部基因编号后写入。唯一键控制并发重复，名称冲突返回 409。
  #v(7pt)
  #take-away[导出针对同一运算的完整 CSV，保留 HGNC ID 和 accession。]
])

#slide([已验证的部署和恢复], [验收结果], [
  #card-row(
    card([27 项集成测试], [包括歧义别名、NOT、越权、并发重复、导入冲突回滚、修订。]),
    card([浏览器联调], [检索、刷新子路由、证据筛选、登录写入、CSV 下载、批次追溯。]),
    card([独立库恢复], [用 PostgreSQL custom dump 恢复，Q1–Q6 的原生 SQL 输出一致。]),
  )
  #v(11pt)
  本机关联运行 Nginx、Gunicorn 与 PostgreSQL。Compose 文件通过配置校验。镜像源连接失败后用同一前端构建与代理规则完成本机验证。
  #v(7pt)
  #take-away[演示以冻结快照提供数据，运行时无需访问 UniProt 或 QuickGO。]
])

#slide([现场演示与答辩], [交付与分工], [
  #grid(columns: (1.1fr, 1fr), gutter: 13pt,
    card([现场操作], [
      1. 搜索 PDK1 并进入详情。
      2. 在 MAPK1 图谱高亮位点并核对 GO。
      3. 登录创建两个集合并导出交集。
      4. 追查 P12532 的映射拒绝。
    ]),
    card([提交与贡献], [
      孙一鸣负责选题、开题、验收与答辩。结项实现使用 Codex 辅助，依据可执行测试和记录复验。
      #v(4pt)
      源码、冻结数据、OpenAPI、报告、演示录像和版本 v1.1.0 随本地提交。
    ]),
  )
  #v(9pt)
  数据范围为人类主 accession 的直接 GO 注释。缺失记录仍受原始数据库覆盖与当前导入边界影响。
  #v(7pt)
  #text(size: 13pt, fill: dim)[数据源 UniProtKB · QuickGO · Gene Ontology]
])
