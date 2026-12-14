import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { useRequest } from './api'
import { Search, Protein, Analysis } from './catalog'
import { Collections } from './collections'
import { Imports } from './imports'
import { Link, PageTitle, Router } from './ui'
import { Dna, Search as SearchIcon, ChartColumn, Folders, Database, UserRound } from 'lucide-react'
import './style.css'

const nav = [
  ['/', '基因检索', SearchIcon],
  ['/analysis', 'GO 分析', ChartColumn],
  ['/sets', '候选集合', Folders],
  ['/imports', '导入溯源', Database],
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
      <Link className="brand" to="/"><Dna aria-hidden="true" size={32} />Kinase Atlas</Link>
      <nav aria-label="主要导航">{nav.map(([target, label, Icon]) =>
        <Link to={target} key={target} aria-current={active === target ? 'page' : undefined}>
          <Icon size={18} aria-hidden="true" />{label}
        </Link>)}</nav>
      <Link className="top-action" to="/sets"><UserRound size={17} aria-hidden="true" />{session.value?.username || '维护者登录'}</Link>
    </header>
    <div className="layout">
      <main id="content">{component}
        <footer><span>Kinase Atlas</span><span>数据来源 UniProtKB · QuickGO · Gene Ontology</span></footer>
      </main>
    </div>
  </Router.Provider>
}

createRoot(document.getElementById('root')).render(<App />)
