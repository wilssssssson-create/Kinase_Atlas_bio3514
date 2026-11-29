import { createContext, useContext } from 'react'
import { aspects, num } from './api'

export const Router = createContext(null)

export function Link({ to, children, ...props }) {
  const navigate = useContext(Router)
  return <a href={to} {...props} onClick={event => {
    if (event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
      event.preventDefault()
      navigate(to)
    }
  }}>{children}</a>
}

export function PageTitle({ section, title, children, action }) {
  return <header className="page-title">
    <div><p className="eyebrow">{section}</p><h1>{title}</h1>{children && <p>{children}</p>}</div>
    {action}
  </header>
}

export function State({ result, children, empty = '没有符合筛选条件的记录。' }) {
  if (result.loading) return <p className="state" role="status">正在读取数据库…</p>
  if (result.error) return <p className="alert" role="alert">{result.error.message}</p>
  if (!result.value) return null
  if (result.value.items?.length === 0) return <p className="state" role="status">{empty}</p>
  return children(result.value)
}

export function Pager({ data, onPage }) {
  const pages = Math.max(1, Math.ceil(data.total / data.page_size))
  return <div className="pagination">
    <span>共 {num(data.total)} 条 · 第 {num(data.page)} / {num(pages)} 页</span>
    <div><button className="button secondary" disabled={data.page <= 1} onClick={() => onPage(data.page - 1)}>上一页</button>
    <button className="button secondary" disabled={data.page >= pages} onClick={() => onPage(data.page + 1)}>下一页</button></div>
  </div>
}

export function Table({ heads, children }) {
  return <div className="table-scroll"><table><thead><tr>{heads.map(label => <th scope="col" key={label}>{label}</th>)}</tr></thead>
    <tbody>{children}</tbody></table></div>
}

export function AccessionLinks({ values, from = '/' }) {
  return values.length ? <div className="chips">{values.map(value => <Link className="chip code" key={value}
    to={'/protein/' + value + '?from=' + encodeURIComponent(from)}>{value}</Link>)}</div> : '—'
}

export function AspectSelect({ id, value, onChange }) {
  return <select id={id} value={value} onChange={onChange}><option value="">全部类别</option>
    {Object.entries(aspects).map(([key, label]) => <option value={key} key={key}>{key} · {label}</option>)}</select>
}

export function GeneRows({ rows, from, remove }) {
  return <Table heads={['基因符号', '别名', '来源 ID', 'UniProt accession', '基因编号', ...(remove ? ['操作'] : [])]}>
    {rows.map(gene => <tr key={gene.id}><td><strong>{gene.symbol}</strong></td>
      <td>{gene.aliases.join(' · ') || '—'}</td><td className="code">{gene.source_id}</td>
      <td><AccessionLinks values={gene.accessions} from={from} /></td><td className="code muted">{gene.id}</td>
      {remove && <td><button className="text-button danger" onClick={() => remove(gene.id, gene.symbol)}>移除</button></td>}
    </tr>)}</Table>
}
