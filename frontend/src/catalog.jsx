import { useContext, useEffect, useMemo, useState } from 'react'
import { aspects, day, num, url, useRequest } from './api'
import { Boxes, Dna, BookOpenCheck, Network, Search as SearchIcon } from 'lucide-react'
import ProteinAtlas from './protein-atlas'
import { AspectSelect, GeneRows, Link, PageTitle, Pager, Router, State, Table } from './ui'

export function Search({ params }) {
  const navigate = useContext(Router)
  const [q, setQ] = useState(params.get('q') || '')
  const [go, setGo] = useState(params.get('go') || '')
  const [species, setSpecies] = useState(params.get('species') || '9606')
  const filters = { q: params.get('q'), go: params.get('go'), species: params.get('species') || '9606' }
  const genes = useRequest(url('/genes', { ...filters, page: params.get('page') }))
  const summary = useRequest('/summary')
  const probe = filters.q?.toUpperCase()
  const unmapped = useRequest(genes.value?.total === 0 && !filters.go && filters.species === '9606' &&
    /^[A-Z0-9]{6}([A-Z0-9]{4})?$/.test(probe || '') ? '/proteins/' + probe : null)

  return <>
    <section className="catalog-banner">
      <div><p className="organism">Homo sapiens · Taxon 9606</p>
        <h1>人类激酶注释数据库</h1>
        <p>从基因名称追溯蛋白质结构、功能注释与文献证据。</p>
      </div>
      <Link className="model-link" to="/protein/P28482">
        <img src="/mapk1.png" alt="" />
        <span>探索 MAPK1 三维结构</span>
      </Link>
    </section>
    <div className="metrics">
      {[
        ['审阅蛋白质', 'proteins', Boxes],
        ['已映射基因', 'genes', Dna],
        ['GO 注释证据', 'annotations', BookOpenCheck],
        ['已关联 GO 术语', 'terms', Network],
      ].map(([label, field, Icon]) => <div className="metric" key={field}>
        <Icon size={24} aria-hidden="true" />
        <span>{label}</span><strong>{num(summary.value?.[field])}</strong>
      </div>)}
    </div>
    {summary.error && <p className="alert" role="alert">{summary.error.message}</p>}
    <section className="panel search-panel">
      <div className="panel-heading"><div><h2>检索基因与蛋白质</h2><p>名称和标识符支持忽略大小写的精确匹配。</p></div>
        {summary.value?.uniprot_version && <Link className="badge" to="/imports">UniProt {summary.value.uniprot_version}</Link>}</div>
      <form className="filter-form" onSubmit={event => {
        event.preventDefault()
        navigate(url('/', { q: q.trim(), go: go.trim(), species }))
      }}>
        <div className="field grow"><label htmlFor="search">基因名、别名、HGNC 或 UniProt ID</label>
          <input id="search" value={q} onChange={event => setQ(event.target.value)} placeholder="例如 PDK1 或 P28482" maxLength={80} /></div>
        <div className="field"><label htmlFor="species">物种</label><select id="species" value={species} onChange={event => setSpecies(event.target.value)}>
          {species !== '9606' && <option value={species}>Taxon {species}</option>}
          <option value="9606">人类 · 9606</option>
        </select></div>
        <div className="field"><label htmlFor="go">正向 GO 注释</label>
          <input id="go" value={go} onChange={event => setGo(event.target.value)} placeholder="GO:0004674" maxLength={10} /></div>
        <button className="button primary" type="submit"><SearchIcon size={17} aria-hidden="true" />搜索</button>
      </form>
      <div className="sample-links"><span>试试</span>{['PDK1', 'MAPK1', 'P28482'].map(item => <Link className="chip code" key={item} to={url('/', { q: item, species })}>{item}</Link>)}
        <Link className="chip code" to={url('/', { go: 'GO:0004674', species })}>GO:0004674</Link>
        {(filters.q || filters.go) && <Link to="/" className="text-button">清空筛选</Link>}
      </div>
    </section>
    <section className="panel">
      <div className="panel-heading"><div><h2>基因结果</h2><p>点击 UniProt 编号查看结构、基因位置与 GO 证据。</p></div>
        {genes.value && <span className="badge">{num(genes.value.total)} 个基因</span>}</div>
      {unmapped.value && <p className="state">该蛋白质可直接查阅，当前快照缺少可用基因映射。{' '}
        <Link className="chip code" to={url('/protein/' + probe, { from: '/' + location.search })}>{probe}</Link></p>}
      <State result={genes}>{data => <><GeneRows rows={data.items} from={'/' + location.search} />
        <Pager data={data} onPage={page => navigate(url('/', { ...filters, page }))} /></>}</State>
    </section>
  </>
}

function referenceLink(ref) {
  if (!ref) return null
  if (/^PMID:\d+$/.test(ref)) return `https://pubmed.ncbi.nlm.nih.gov/${ref.slice(5)}/`
  if (/^GO_REF:\d+$/.test(ref)) return `https://geneontology.org/GO_REF/${ref.slice(7)}.html`
  return null
}

export function Protein({ accession, params }) {
  const navigate = useContext(Router)
  const details = useRequest('/proteins/' + accession)
  const filters = useMemo(() => Object.fromEntries(['aspect', 'evidence', 'go', 'reference', 'polarity', 'page']
    .map(key => [key, params.get(key) || ''])), [params])
  const [draft, setDraft] = useState(filters)
  const annotations = useRequest(url('/proteins/' + accession + '/annotations', filters))
  const from = params.get('from')
  const back = from?.startsWith('/') && !from.startsWith('//') && !from.includes('\\') ? from : '/'
  const path = '/protein/' + accession
  const evidenceView = params.get('view') === 'evidence'
  useEffect(() => { setDraft(filters) }, [filters])
  useEffect(() => {
    if (evidenceView && details.value) document.getElementById('go-evidence')?.scrollIntoView()
  }, [details.value, evidenceView, filters.go])
  const field = key => ({ value: draft[key], onChange: event => setDraft({ ...draft, [key]: event.target.value }) })

  return <>
    <PageTitle section="数据库 / 蛋白质详情" title={accession} action={<Link className="button secondary" to={back}>返回列表</Link>}>
      {details.value?.protein_name || 'UniProtKB 蛋白质记录'}
    </PageTitle>
    <State result={details}>{protein => <section className="panel">
      <div className="panel-heading"><div><h2>标识符与基因映射</h2><p>{protein.entry_name} · {protein.scientific_name} ({protein.taxon_id})</p></div>
        <Link className="badge" to={url('/imports', { batch: protein.batch_id })}>批次 {protein.batch_id} · UniProt {protein.uniprot_version}</Link></div>
      {protein.genes.length ? <Table heads={['基因符号', '稳定 ID', '别名', '映射规则', '基因编号']}>
        {protein.genes.map(gene => <tr key={gene.id}><td><Link to={url('/', { q: gene.source_id })}>{gene.symbol}</Link></td>
          <td className="code">{gene.source_id}</td><td>{gene.aliases.join(' · ') || '—'}</td>
          <td>{gene.mapping_rule}</td><td className="code">{gene.id}</td></tr>)}</Table>
        : <p className="state">当前批次未能建立可信的基因映射。</p>}
    </section>}</State>
    {details.value && <ProteinAtlas accession={accession} initialTab={evidenceView ? 'cell' : 'structure'}
      onEvidence={go => navigate(url(path, { from, go, aspect: 'CC', polarity: 'positive', view: 'evidence' }))} />}
    <section className="panel" id="go-evidence">
      <div className="panel-heading"><div><h2>GO 注释证据</h2><p>表格逐条展示证据，同一术语可以出现多次。</p></div>
        {annotations.value && <span className="badge">{num(annotations.value.total)} 条证据</span>}</div>
      <form className="filter-form panel-form" onSubmit={event => {
        event.preventDefault()
        navigate(url(path, { ...draft, from, page: undefined }))
      }}>
        <div className="field"><label htmlFor="aspect">GO 类别</label><AspectSelect id="aspect" {...field('aspect')} /></div>
        <div className="field"><label htmlFor="evidence">证据代码</label><input id="evidence" placeholder="如 IDA" maxLength={4} {...field('evidence')} /></div>
        <div className="field"><label htmlFor="term">GO ID</label><input id="term" placeholder="GO:0004674" maxLength={10} {...field('go')} /></div>
        <div className="field"><label htmlFor="reference">参考来源</label><input id="reference" placeholder="PMID:26754294" maxLength={100} {...field('reference')} /></div>
        <div className="field"><label htmlFor="polarity">注释方向</label><select id="polarity" {...field('polarity')}>
          <option value="">全部注释</option><option value="positive">仅正向</option><option value="negative">仅 NOT</option>
        </select></div>
        <button className="button primary" type="submit">应用筛选</button>
      </form>
      <State result={annotations} empty="当前快照没有符合筛选的证据。缺失注释无法判定生物功能。">{data => <>
        <Table heads={['GO 术语', '类别', '关系 / 方向', '证据', '参考来源', '注释机构 / 日期', '批次']}>
          {data.items.map(row => <tr key={row.id}>
            <td><a href={`https://www.ebi.ac.uk/QuickGO/term/${row.go_id}`} target="_blank" rel="noreferrer" className="code">{row.go_id}</a><small className="block muted">{row.label}</small></td>
            <td><span className="badge">{row.aspect}</span></td>
            <td>{row.is_negative && <span className="badge negative">NOT</span>}<small className="block">{row.relation || '—'}</small></td>
            <td className="code" title={row.eco_id || undefined}>{row.evidence_code || '—'}</td>
            <td className="code">{referenceLink(row.reference_id)
              ? <a href={referenceLink(row.reference_id)} target="_blank" rel="noreferrer">{row.reference_id}</a>
              : row.reference_id || '—'}</td>
            <td>{row.assigned_by || '—'}<small className="block muted">{day(row.evidence_date)}</small></td>
            <td><Link className="chip code" title={row.source_key} to={url('/imports', { batch: row.batch_id })}>#{row.batch_id}</Link></td>
          </tr>)}
        </Table><Pager data={data} onPage={page => navigate(url(path, { ...filters, from, page }))} />
      </>}</State>
    </section>
  </>
}

export function Analysis({ params }) {
  const navigate = useContext(Router)
  const filters = Object.fromEntries(['a', 'b', 'group', 'aspect', 'include_negative', 'accession', 'page', 'term_q'].map(key => [key, params.get(key) || '']))
  const [draft, setDraft] = useState(filters)
  const [termInput, setTermInput] = useState(filters.term_q)
  const terms = useRequest(filters.term_q ? url('/go-terms', { q: filters.term_q, page_size: 8 }) : null)
  const proteins = useRequest(filters.a && filters.b ? url('/proteins', { go_all: filters.a + ',' + filters.b, page: filters.page }) : null)
  const stats = useRequest(url('/statistics', { group: filters.group, aspect: filters.aspect,
    include_negative: filters.include_negative, accession: filters.accession }))
  const field = key => ({ value: draft[key], onChange: event => setDraft({ ...draft, [key]: event.target.value }) })

  return <>
    <PageTitle section="数据库 / GO 分析" title="功能证据分析">组合 GO 条件查找蛋白质，按类别或证据代码汇总记录。</PageTitle>
    <section className="panel">
      <div className="panel-heading"><div><h2>双 GO 术语交集</h2><p>按 accession 返回同时匹配两个直接正向注释的蛋白质。</p></div></div>
      <form className="filter-form panel-form" onSubmit={event => { event.preventDefault(); navigate(url('/analysis', {
        ...filters, a: draft.a, b: draft.b, page: undefined })) }}>
        <div className="field"><label htmlFor="go-a">GO 术语 A</label><input id="go-a" placeholder="GO:0004674" maxLength={10} required {...field('a')} /></div>
        <div className="field"><label htmlFor="go-b">GO 术语 B</label><input id="go-b" placeholder="GO:0005524" maxLength={10} required {...field('b')} /></div>
        <button className="button primary" type="submit">求交集</button>
        <Link className="button secondary" to={url('/analysis', { ...filters, a: 'GO:0004674', b: 'GO:0005524', page: undefined })}>载入示例</Link>
      </form>
      <details className="term-helper" open={filters.term_q ? true : undefined}><summary>按名称查找 GO ID</summary>
        <form className="filter-form" onSubmit={event => { event.preventDefault(); navigate(url('/analysis', { ...filters, term_q: termInput })) }}>
          <div className="field grow"><label htmlFor="term-q">术语名称或 GO ID</label>
            <input id="term-q" value={termInput} onChange={event => setTermInput(event.target.value)} placeholder="protein kinase" maxLength={80} required /></div>
          <button type="submit" className="button secondary">查找术语</button>
        </form>
        <State result={terms}>{data => <><p className="muted">显示 {data.items.length} / {data.total} 项</p>
          <Table heads={['GO ID', '类别', '术语', '用于查询']}>{data.items.map(term => <tr key={term.go_id}>
            <td className="code">{term.go_id}</td><td>{term.aspect}</td><td>{term.label}{term.is_obsolete ? '（已废弃）' : ''}</td>
            <td><button className="text-button" onClick={() => setDraft({ ...draft, a: term.go_id })}>填入 A</button>
            <button className="text-button" onClick={() => setDraft({ ...draft, b: term.go_id })}>填入 B</button></td>
          </tr>)}</Table></>}</State>
      </details>
      <State result={proteins}>{data => <><Table heads={['UniProt accession', '记录名', '蛋白质名称']}>
        {data.items.map(row => <tr key={row.accession}><td><Link className="chip code"
          to={url('/protein/' + row.accession, { from: '/analysis' + location.search })}>{row.accession}</Link></td>
          <td className="code">{row.entry_name}</td><td>{row.protein_name}</td></tr>)}</Table>
        <Pager data={data} onPage={page => navigate(url('/analysis', { ...filters, page }))} /></>}</State>
    </section>
    <section className="panel">
      <div className="panel-heading"><div><h2>证据汇总</h2><p>每组蛋白质按 accession 去重。证据条数按记录计数。</p></div></div>
      <form className="filter-form panel-form" onSubmit={event => { event.preventDefault(); navigate(url('/analysis', {
        ...filters, group: draft.group, accession: draft.accession, aspect: draft.aspect, include_negative: draft.include_negative })) }}>
        <div className="field"><label htmlFor="group">分组</label><select id="group" {...field('group')}><option value="">按 GO 类别</option><option value="evidence">按证据代码</option></select></div>
        <div className="field"><label htmlFor="stat-aspect">GO 类别</label><AspectSelect id="stat-aspect" {...field('aspect')} /></div>
        <div className="field"><label htmlFor="stat-accession">蛋白质 accession</label><input id="stat-accession" placeholder="全部蛋白质" maxLength={10} {...field('accession')} /></div>
        <div className="field"><label htmlFor="include-not">注释方向</label><select id="include-not" {...field('include_negative')}>
          <option value="">仅正向</option><option value="true">包含 NOT</option></select></div>
        <button className="button primary" type="submit">更新汇总</button>
      </form>
      <State result={stats}>{data => {
        const max = Math.max(...data.items.map(item => item.annotation_count), 1)
        return <Table heads={['分组', '不同蛋白质（个）', '证据数量（条）']}>{data.items.map(row => <tr key={row.category || 'null'}>
          <td><strong>{row.category || '缺失代码'}</strong>{aspects[row.category] && <small className="block muted">{aspects[row.category]}</small>}</td>
          <td>{num(row.protein_count)}</td><td><div className="bar-value"><div className="bar-track" aria-hidden="true"><span style={{ width: `${row.annotation_count / max * 100}%` }} /></div>{num(row.annotation_count)}</div></td>
        </tr>)}</Table>
      }}</State>
    </section>
  </>
}
