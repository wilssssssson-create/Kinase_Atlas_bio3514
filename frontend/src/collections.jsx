import { useContext, useState } from 'react'
import { api, day, num, url, useRequest } from './api'
import { GeneRows, Link, PageTitle, Pager, Router, State, Table } from './ui'

const operations = [
  ['intersection', '交集 A ∩ B'], ['union', '并集 A ∪ B'],
  ['a_minus_b', '差集 A − B'], ['b_minus_a', '差集 B − A'],
]

export function Collections({ params, session, refreshSession }) {
  const navigate = useContext(Router)
  const [logoutError, setLogoutError] = useState(null)
  return <>
    <PageTitle section="工作区 / 候选集合" title="候选基因集合" action={session.value?.username &&
      <button className="button secondary" onClick={async () => {
        try { await api('/auth/session', { method: 'DELETE' }); setLogoutError(null); refreshSession() }
        catch (error) { setLogoutError(error.message) }
      }}>退出登录</button>}>
      按基因编号维护集合，在 PostgreSQL 中比较集合并导出结果。
    </PageTitle>
    {logoutError && <p className="alert" role="alert">{logoutError}</p>}
    <State result={session}>{data => data.username
      ? <Workspace params={params} user={data.username} navigate={navigate} />
      : <Login onLogin={refreshSession} />}</State>
  </>
}

function Login({ onLogin }) {
  const [status, setStatus] = useState({})
  return <section className="panel auth-panel">
    <div className="panel-heading"><div><h2>维护者登录</h2><p>登录后可管理账号下的集合。</p></div></div>
    <form className="stack-form" onSubmit={async event => {
      event.preventDefault()
      const data = new FormData(event.currentTarget)
      setStatus({ busy: true })
      try {
        await api('/auth/session', { method: 'POST', body: Object.fromEntries(data) })
        onLogin()
      } catch (error) { setStatus({ error: error.message }) }
    }}>
      <div className="field"><label htmlFor="username">用户名</label><input id="username" name="username" autoComplete="username" required maxLength={40} /></div>
      <div className="field"><label htmlFor="password">密码</label><input id="password" name="password" type="password" autoComplete="current-password" maxLength={200} required /></div>
      <button className="button primary" disabled={status.busy}>登录</button>
      {status.error && <p className="alert" role="alert">{status.error}</p>}
    </form>
  </section>
}

function Workspace({ params, user, navigate }) {
  const [revision, setRevision] = useState(0)
  const [status, setStatus] = useState({})
  const active = params.get('set')
  const names = useRequest(url('/gene-sets', { page: params.get('sets_page') }), revision)
  const members = useRequest(active ? url(`/gene-sets/${active}/members`, { page: params.get('members_page') }) : null, revision)
  const selection = useRequest(active ? '/gene-sets/' + active : null, revision)
  const selected = selection.value
  const a = params.get('a'), b = params.get('b'), op = params.get('op') || 'intersection'
  const allParams = Object.fromEntries(params)
  const go = updates => navigate(url('/sets', { ...allParams, ...updates }))
  const comparisonPath = a && b ? `/gene-sets/${a}/comparison` : null
  const comparison = useRequest(comparisonPath ? url(comparisonPath, { other: b, op, page: params.get('compare_page') }) : null, revision)

  async function change(path, method, body, message, then) {
    setStatus({ busy: true })
    try {
      const result = await api(path, { method, body })
      setStatus({ message: typeof message === 'function' ? message(result) : message })
      setRevision(value => value + 1)
      then?.(result)
    } catch (error) { setStatus({ error: error.message }) }
  }

  return <>
    <p className="workspace-user">当前维护者 <strong>{user}</strong></p>
    {status.message && <p className="notice" role="status">{status.message}</p>}
    {status.error && <p className="alert" role="alert">{status.error}</p>}
    <section className="panel">
      <div className="panel-heading"><div><h2>我的集合</h2><p>选择集合进行重命名或维护成员。</p></div></div>
      <form className="filter-form panel-form" onSubmit={event => {
        event.preventDefault()
        const form = event.currentTarget
        change('/gene-sets', 'POST', Object.fromEntries(new FormData(form)), '集合已创建。', result => {
          form.reset()
          go({ set: result.id, members_page: undefined, sets_page: undefined })
        })
      }}>
        <div className="field"><label htmlFor="new-set">新集合名称</label><input id="new-set" name="name" required maxLength={80} /></div>
        <div className="field grow"><label htmlFor="new-description">说明</label><input id="new-description" name="description" maxLength={500} placeholder="可选" /></div>
        <button className="button primary" disabled={status.busy}>创建集合</button>
      </form>
      <State result={names} empty="还没有候选集合。">{data => <>
        <Table heads={['集合名称', '集合编号', '成员数', '说明', '创建日期']}>{data.items.map(row => <tr key={row.id} className={String(row.id) === active ? 'selected' : undefined}>
          <td><Link to={url('/sets', { ...allParams, set: row.id, members_page: undefined })}>{row.name}</Link></td>
          <td className="code">{row.id}</td><td>{num(row.member_count)}</td><td>{row.description || '—'}</td><td>{day(row.created_at)}</td></tr>)}</Table>
        <Pager data={data} onPage={page => go({ sets_page: page })} />
      </>}</State>
    </section>
    {active && <section className="panel">
      <div className="panel-heading"><div><h2>集合成员 · {selected?.name || '#' + active}</h2><p>从<Link to="/">基因检索</Link>复制基因编号，使用逗号或空格批量输入。</p></div></div>
      {selected && <form key={selected.id + ':' + selected.name + ':' + selected.description} className="filter-form panel-form" onSubmit={event => {
        event.preventDefault()
        change(`/gene-sets/${active}`, 'PATCH', Object.fromEntries(new FormData(event.currentTarget)), '集合已更新。')
      }}>
        <div className="field"><label htmlFor="rename-set">集合名称</label><input id="rename-set" name="name" defaultValue={selected.name} required maxLength={80} /></div>
        <div className="field grow"><label htmlFor="edit-description">集合说明</label><input id="edit-description" name="description" defaultValue={selected.description || ''} maxLength={500} /></div>
        <button className="button secondary" disabled={status.busy}>保存修改</button>
        <button className="button danger" type="button" disabled={status.busy} onClick={() => {
          if (window.confirm(`删除「${selected.name}」及其全部成员关系？`)) change(`/gene-sets/${active}`, 'DELETE', undefined,
            '集合已删除。', () => go({ set: undefined, a: a === active ? undefined : a, b: b === active ? undefined : b }))
        }}>删除集合</button>
      </form>}
      <form className="filter-form panel-form" onSubmit={event => {
        event.preventDefault()
        const form = event.currentTarget
        const raw = new FormData(form).get('gene_ids').trim()
        change(`/gene-sets/${active}/members`, 'POST', { gene_ids: raw ? raw.split(/[\s,，]+/) : [] },
          result => `加入 ${result.added} 个成员，${result.already_present} 个已在集合内。`, () => form.reset())
      }}>
        <div className="field grow"><label htmlFor="members">基因编号</label><input id="members" name="gene_ids" required maxLength={2000} /></div>
        <button className="button primary" disabled={status.busy}>加入成员</button>
      </form>
      <State result={members} empty="集合当前为空。">{data => <>
        <GeneRows rows={data.items} from={'/sets' + location.search} remove={(gene, symbol) => {
          if (!status.busy && window.confirm(`从集合移除 ${symbol}？`)) {
            change(`/gene-sets/${active}/members/${gene}`, 'DELETE', undefined, '成员已移除。', () => {
              if (data.items.length === 1 && data.page > 1) go({ members_page: data.page - 1 })
            })
          }
        }} /><Pager data={data} onPage={page => go({ members_page: page })} />
      </>}</State>
    </section>}
    <section className="panel">
      <div className="panel-heading"><div><h2>比较与导出</h2><p>输入两个集合编号。CSV 含完整筛选结果及来源 ID。</p></div>
        {comparison.value && <a className="button secondary" href={url('/api/v1' + comparisonPath, { other: b, op, format: 'csv' })}>下载 CSV</a>}
      </div>
      <form key={`${a}:${b}:${op}:${active}`} className="filter-form panel-form" onSubmit={event => {
        event.preventDefault()
        go({ ...Object.fromEntries(new FormData(event.currentTarget)), compare_page: undefined })
      }}>
        <div className="field"><label htmlFor="set-a">集合 A 编号</label><input id="set-a" name="a" defaultValue={a || active || ''} inputMode="numeric" pattern="[0-9]+" required /></div>
        <div className="field"><label htmlFor="set-b">集合 B 编号</label><input id="set-b" name="b" defaultValue={b || ''} inputMode="numeric" pattern="[0-9]+" required /></div>
        <div className="field"><label htmlFor="operation">集合运算</label><select id="operation" name="op" defaultValue={op}>
          {operations.map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></div>
        <button className="button primary">比较集合</button>
      </form>
      <State result={comparison} empty="该运算的结果为空集合。">{data => <>
        <GeneRows rows={data.items} from={'/sets' + location.search} /><Pager data={data} onPage={page => go({ compare_page: page })} />
      </>}</State>
    </section>
  </>
}
