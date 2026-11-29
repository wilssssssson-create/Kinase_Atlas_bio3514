import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { useRequest } from './api'
import { Search, Protein, Analysis } from './catalog'
import { Collections } from './collections'
import { Imports } from './imports'
import { Link, PageTitle, Router } from './ui'
import './style.css'

const nav = [
  ['/', '基因检索', '基因与蛋白质', '⌕'],
  ['/analysis', 'GO 分析', '查找与汇总证据', '◫'],
  ['/sets', '候选集合', '管理、比较与导出', '▤'],
  ['/imports', '导入溯源', '来源版本与拒绝记录', '◴'],
]

function App() {
  const [route, setRoute] = useState(location.pathname + location.search)
  const [sessionRevision, setSessionRevision] = useState(0)
  const details = new URL(route, location.origin)
  const path = details.pathname
  const params = details.searchParams
  const session = useRequest('/auth/session', sessionRevision)
  const refreshSession = () => setSessionRevision(value => value + 1)

  useEffect(() => {
    const back = () => setRoute(location.pathname + location.search)
    window.addEventListener('popstate', back)
    return () => window.removeEventListener('popstate', back)
  }, [])

  function navigate(to) {
    const next = new URL(to, location.origin)
    if (next.origin !== location.origin) return
    if (route !== next.pathname + next.search) history.pushState({}, '', next.pathname + next.search)
    if (next.pathname !== path) window.scrollTo({ top: 0 })
    setRoute(next.pathname + next.search)
  }

  const inCatalogue = path === '/' || path.startsWith('/protein/')
  const active = inCatalogue ? '/' : path
  const protein = path.match(/^\/protein\/([A-Za-z0-9]+)$/)
  let component
  if (path === '/') component = <Search key={route} params={params} />
  else if (protein) component = <Protein key={protein[1]} accession={protein[1].toUpperCase()} params={params} />
  else if (path === '/analysis') component = <Analysis key={route} params={params} />
  else if (path === '/sets') component = <Collections params={params} session={session} refreshSession={refreshSession} />
  else if (path === '/imports') component = <Imports params={params} />
  else component = <PageTitle section="数据库" title="页面未找到" action={<Link to="/" className="button secondary">返回基因检索</Link>} />

  return <Router.Provider value={navigate}>
    <a className="skip" href="#content">跳转到内容</a>
    <header className="top">
      <Link className="brand" to="/"><span className="brand-mark" aria-hidden="true">K</span><span>Kinase Atlas</span></Link>
      <p>BIO3514 · 数据库原理</p>
      <Link className="top-action" to="/sets">{session.value?.username || '维护者登录'}</Link>
    </header>
    <div className="layout">
      <aside className="sidebar">
        <p className="side-title">工作区</p>
        <nav aria-label="主要导航">{nav.map(([target, text, secondary, icon]) => <Link to={target} key={target}
          className={active === target ? 'nav-link current' : 'nav-link'} aria-current={active === target ? 'page' : undefined}>
          <span className="nav-icon" aria-hidden="true">{icon}</span><span>{text}<small>{secondary}</small></span>
        </Link>)}</nav>
        <div className="sidebar-meta"><span>数据范围</span><strong>Homo sapiens</strong><small>NCBI Taxonomy 9606</small></div>
      </aside>
      <main id="content">{component}
        <footer><span>Kinase Atlas</span><span>数据来源 UniProtKB · QuickGO · Gene Ontology</span></footer>
      </main>
    </div>
  </Router.Provider>
}

createRoot(document.getElementById('root')).render(<App />)
