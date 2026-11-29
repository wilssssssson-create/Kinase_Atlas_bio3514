import { useEffect, useRef, useState } from 'react'

const origin = 'https://alphafold.ebi.ac.uk'
const colors = [
  ['90–100', '#2e71ff'], ['70–<90', '#58cefa'],
  ['50–<70', '#ffd86b'], ['<50', '#fb8c41'],
]

function colorForConfidence(confidence) {
  if (confidence >= 90) return colors[0][1]
  if (confidence >= 70) return colors[1][1]
  if (confidence >= 50) return colors[2][1]
  return colors[3][1]
}

async function asHex(sequence) {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(sequence))
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('')
}

async function readModel(accession, profile, packaged, signal) {
  let metadata = packaged
  let pdbUrl = '/api/v1/proteins/' + accession + '/structure'
  if (!packaged) {
    const response = await fetch(origin + '/api/prediction/' + accession, { signal })
    if (response.status === 404) throw new Error('AlphaFold DB 暂无此条目的全长预测模型。')
    if (!response.ok) throw new Error('AlphaFold DB 暂时无法访问。')
    const candidates = await response.json()
    const entry = candidates.find(row => row.entryId === `AF-${accession}-F1` &&
      row.uniprotAccession === accession && row.uniprotStart === 1 && row.uniprotEnd === profile.length_aa &&
      typeof row.sequence === 'string' && typeof row.pdbUrl === 'string' &&
      row.pdbUrl === `${origin}/files/${row.entryId}-model_v${row.latestVersion}.pdb`)
    if (!entry || await asHex(entry.sequence) !== profile.sequence_sha256) {
      throw new Error('没有与此快照残基编号完全匹配的 AlphaFold 全长模型。')
    }
    pdbUrl = entry.pdbUrl
    metadata = { model_id: entry.entryId, version: entry.latestVersion, mean_plddt: entry.globalMetricValue }
  }
  const response = await fetch(pdbUrl, { signal })
  if (!response.ok) throw new Error('无法读取结构坐标。')
  const pdb = await response.text()
  if (!/^ATOM  /m.test(pdb)) throw new Error('模型没有可显示的坐标。')
  return { pdb, metadata }
}

export default function StructureCanvas({ accession, profile, packaged, selected }) {
  const host = useRef(null)
  const scene = useRef(null)
  const [load, requestLoad] = useState(0)
  const [state, setState] = useState({ phase: 'idle' })
  const [spinning, setSpinning] = useState(false)
  const canLoad = profile && (packaged || load > 0)

  useEffect(() => {
    if (!canLoad) return
    const controller = new AbortController()
    const timeout = setTimeout(() => controller.abort(), 15000)
    let stopped = false
    let observer
    let viewer
    setState({ phase: 'working' })
    setSpinning(false)

    Promise.all([readModel(accession, profile, packaged, controller.signal), import('3dmol')])
      .then(([{ pdb, metadata }, module]) => {
        if (stopped) return
        const mol = module.default || module
        try {
          viewer = mol.createViewer(host.current, { backgroundColor: '#101b30', antialias: true })
        } catch {
          throw new Error('当前浏览器未启用 WebGL。下方残基轨道仍可使用。')
        }
        viewer.addModel(pdb, 'pdb')
        viewer.setStyle({}, { cartoon: { colorfunc: atom => colorForConfidence(atom.b) } })
        viewer.zoomTo()
        viewer.zoom(1.45)
        viewer.render()
        scene.current = { viewer, initial: viewer.getView() }
        observer = new ResizeObserver(() => { viewer.resize(); viewer.render() })
        observer.observe(host.current)
        setState({ phase: 'ready', metadata })
      })
      .catch(error => {
        if (!stopped) setState({ phase: 'error', message: error.name === 'AbortError' ? '加载模型超时，请重试。' : error.message })
      })
      .finally(() => clearTimeout(timeout))

    return () => {
      stopped = true
      clearTimeout(timeout)
      controller.abort()
      observer?.disconnect()
      if (viewer) {
        viewer.spin(false)
        if (viewer.destroy) viewer.destroy()
        else {
          viewer.clear()
          viewer.getCanvas()?.getContext('webgl2')?.getExtension('WEBGL_lose_context')?.loseContext()
        }
      }
      scene.current = null
    }
  }, [accession, profile, packaged, canLoad, load])

  useEffect(() => {
    const viewer = scene.current?.viewer
    if (!viewer || state.phase !== 'ready') return
    viewer.removeAllLabels()
    viewer.setStyle({}, { cartoon: { colorfunc: atom => colorForConfidence(atom.b) } })
    if (selected) {
      const short = selected.end_aa - selected.start_aa < 7
      const residues = { resi: `${selected.start_aa}-${selected.end_aa}`, chain: 'A' }
      viewer.setStyle(residues, {
        cartoon: { color: '#f2a6fb' },
        ...(short ? { stick: { color: '#f2a6fb', radius: 0.23 }, sphere: { color: '#f2a6fb', scale: 0.28 } } : {}),
      })
      if (short) {
        const label = selected.start_aa === selected.end_aa ? String(selected.start_aa) :
          `${selected.start_aa}–${selected.end_aa}`
        viewer.addLabel(label, { fontSize: 13, inFront: true, fontColor: 'white',
          backgroundColor: '#592b73', backgroundOpacity: 0.95, borderColor: '#f2a6fb',
          borderThickness: 1, screenOffset: { x: 18, y: -18 } }, { ...residues, atom: 'CA' }, true)
      }
    }
    viewer.render()
  }, [selected, state.phase])

  function spin() {
    const next = !spinning
    scene.current.viewer.spin(next ? 'y' : false, 0.45)
    setSpinning(next)
  }

  const ready = state.phase === 'ready'
  const metadata = state.metadata || packaged
  const modelLink = origin + '/entry/' + (metadata?.model_id || accession)
  return <div className="structure-window" id="atlas-model">
    <div className="structure-head">
      <div><strong>三维结构</strong><small>AlphaFold DB 预测模型{ready && ' · 拖动旋转'}</small></div>
      {metadata && <span className="structure-version">v{metadata.version}{metadata.mean_plddt == null ? '' : ` · 平均 pLDDT ${metadata.mean_plddt}`}</span>}
    </div>
    <div className="structure-stage" aria-busy={state.phase === 'working'}>
      <div className="molecular-canvas" ref={host} role="img" aria-label={ready ? `${accession} 的可旋转三维预测结构` : '三维结构显示区'} />
      {!ready && <div className="structure-message">
        {state.phase === 'working' ? <p role="status">正在加载三维结构…</p> :
          state.phase === 'error' ? <><p role="status">{state.message}</p><button className="viewer-control" onClick={() => requestLoad(load + 1)}>重试</button></> :
          profile ? <><p>{packaged ? '正在准备模型…' : '此条目可在线查询 AlphaFold DB。'}</p>
            {!packaged && <button className="viewer-control" onClick={() => requestLoad(load + 1)}>加载在线模型</button>}</> :
          <p>当前批次缺少用于核对残基编号的蛋白质档案。</p>}
      </div>}
      {ready && <div className="viewer-controls" aria-label="模型操作">
        <button title="持续旋转" aria-pressed={spinning} className="viewer-control" onClick={spin}>{spinning ? '暂停' : '旋转'}</button>
        <button className="viewer-control" onClick={() => scene.current.viewer.zoom(1.18, 120)}>放大</button>
        <button className="viewer-control" onClick={() => scene.current.viewer.zoom(0.85, 120)}>缩小</button>
        <button className="viewer-control" onClick={() => {
          scene.current.viewer.spin(false)
          scene.current.viewer.setView(scene.current.initial)
          setSpinning(false)
        }}>复位</button>
      </div>}
    </div>
    <div className="structure-footer">
      {ready && <div className="confidence-legend" aria-label="pLDDT 图例"><strong>pLDDT</strong>
        {colors.map(([label, color]) => <span key={label}><i style={{ background: color }} />{label}</span>)}
        {selected && <span><i style={{ background: '#f2a6fb' }} />选中</span>}
      </div>}
      <a href={modelLink} target="_blank" rel="noreferrer">AlphaFold DB 来源</a>
    </div>
  </div>
}
