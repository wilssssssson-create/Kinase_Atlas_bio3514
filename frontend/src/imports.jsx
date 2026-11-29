import { useContext } from 'react'
import { day, num, url, useRequest } from './api'
import { Link, PageTitle, Pager, Router, State, Table } from './ui'

const labels = {
  input_annotations: '输入证据', inserted_annotations: '新增', updated_annotations: '更新 / 恢复',
  unchanged_annotations: '保持原样', duplicate_annotations: '文件内重复', rejected_annotations: '拒绝证据', withdrawn_annotations: '撤回',
}
const reasons = { unmapped_protein: '来源 ID 超出主 accession 范围', unmapped_go_term: '未找到 GO 术语',
  missing_or_ambiguous_gene_mapping: '缺失或有歧义的基因映射', out_of_scope_taxon: '物种超出范围' }

export function Imports({ params }) {
  const navigate = useContext(Router)
  const filters = Object.fromEntries(params)
  const batches = useRequest(url('/import-batches', { page: filters.page }))
  const batch = filters.batch || batches.value?.items[0]?.id
  const detail = useRequest(batch ? '/import-batches/' + batch : null)
  const rejections = useRequest(batch ? url('/import-batches/' + batch + '/rejections', {
    page: filters.reject_page, entity_type: filters.entity_type,
  }) : null)
  return <>
    <PageTitle section="数据库 / 导入溯源" title="导入批次与来源">核对来源版本、文件校验和及未能映射的记录。</PageTitle>
    <section className="panel">
      <div className="panel-heading"><div><h2>导入批次</h2><p>选择批次查看证据处理结果和原始来源。</p></div></div>
      <State result={batches}>{data => <>
        <Table heads={['批次', 'UniProt 版本', '采集完成', '入库日期', '输入证据', '拒绝记录']}>
          {data.items.map(row => <tr key={row.id} className={String(row.id) === String(batch) ? 'selected' : undefined}>
            <td><Link className="chip code" to={url('/imports', { page: filters.page, batch: row.id })}>#{row.id}</Link></td>
            <td className="code">{row.uniprot_version}</td><td>{day(row.acquired_at)}</td><td>{day(row.imported_at)}</td>
            <td>{num(row.input_annotations)}</td><td>{num(row.rejected_annotations + row.rejected_mappings)}</td>
          </tr>)}
        </Table><Pager data={data} onPage={page => navigate(url('/imports', { page }))} />
      </>}</State>
    </section>
    <State result={detail}>{data => <section className="panel">
      <div className="panel-heading"><div><h2>批次 #{data.id} · 数据来源</h2><p>快照指纹</p><span className="code hash muted">{data.fingerprint}</span></div></div>
      <div className="batch-counts">{Object.entries(labels).map(([field, label]) => <div key={field}><span>{label}</span><strong>{num(data[field])}</strong></div>)}</div>
      <Table heads={['文件', '版本 / 来源接口', 'SHA-256']}>{data.sources.map(source => <tr key={source.name}>
        <td className="code">{source.file_name}</td><td><span className="block version">{source.version}</span>
          <small><a href={source.name === 'ontology' ? source.version : source.url} target="_blank" rel="noreferrer">{source.name}</a></small></td>
        <td className="code hash">{source.sha256}</td></tr>)}</Table>
    </section>}</State>
    {batch && <section className="panel">
      <div className="panel-heading"><div><h2>拒绝与未映射记录</h2><p>记录因来源 ID 或映射规则被拒绝。生物功能需结合有效证据判断。</p></div>
        <div className="field"><label htmlFor="entity-type">记录类型</label><select id="entity-type" value={filters.entity_type || ''} onChange={event =>
          navigate(url('/imports', { ...filters, batch, entity_type: event.target.value, reject_page: undefined }))}>
          <option value="">全部类型</option><option value="mapping">基因映射</option><option value="annotation">GO 注释</option>
        </select></div></div>
      <State result={rejections} empty="该批次没有符合筛选的拒绝记录。">{data => <>
        <Table heads={['类别', '来源 ID', '原因']}>{data.items.map(row => <tr key={row.id}>
          <td>{row.entity_type === 'mapping' ? '基因映射' : 'GO 注释'}</td><td className="code">{row.entity_type === 'mapping' && row.source_id
            ? <Link to={url('/protein/' + row.source_id, { from: '/imports' + location.search })}>{row.source_id}</Link>
            : row.source_id || '—'}</td>
          <td>{reasons[row.reason] || row.reason}</td></tr>)}</Table>
        <Pager data={data} onPage={reject_page => navigate(url('/imports', { ...filters, batch, reject_page }))} />
      </>}</State>
    </section>}
  </>
}
