import { useState } from 'react'
import { num, useRequest } from './api'
import { State } from './ui'
import StructureCanvas from './structure'
import './atlas.css'

const kinds = {
  domain: ['结构域', '#5278cf'], region: ['区段', '#358d83'], transmembrane: ['跨膜区', '#773fa5'],
  active: ['活性位点', '#a84767'], binding: ['结合位点', '#226c9a'],
  site: ['其他位点', '#55758c'], modified: ['修饰位点', '#98651d'],
}

function residues(item) {
  return item.start_aa === item.end_aa ? String(item.start_aa) : `${item.start_aa}–${item.end_aa}`
}

function featureName(item) {
  return [kinds[item.kind][0], residues(item), item.description || item.ligand].filter(Boolean).join(' · ')
}

function lanes(items) {
  const rows = []
  for (const item of items) {
    const open = rows.find(row => row.at(-1).end_aa < item.start_aa)
    if (open) open.push(item)
    else rows.push([item])
  }
  return rows
}

function FeatureMap({ features, length, active, onPick }) {
  if (!length || !features.length) return <p className="atlas-empty">当前快照没有可绘制的准确 UniProt 特征坐标。</p>
  const ticks = Array.from(new Set([1, ...[0.25, 0.5, 0.75].map(fraction => Math.max(1, Math.round(fraction * length))), length]))
  return <div className="residue-map">
    <div className="map-heading"><h3>残基轨道</h3><span>UniProt 标准条目 · {num(length)} aa</span></div>
    <p className="map-subtitle">点击轨道或列表选中位置。模型就绪后会同步高亮。</p>
    <div className="residue-axis"><span>位置 (aa)</span><div>{ticks.map(tick =>
      <span key={tick} style={{ left: `${100 * (tick - 1) / (length - 1 || 1)}%` }}>{num(tick)}</span>)}</div></div>
    {Object.entries(kinds).map(([kind, [label, color]]) => {
      const group = features.filter(row => row.kind === kind)
      if (!group.length) return null
      return <div className="residue-group" key={kind}>
        <div>{label} <small>{group.length}</small></div>
        <div>
          {lanes(group).map((row, index) => <div className="residue-lane" key={index}>
            {row.map(item => <button className="residue-mark" title={featureName(item)}
              aria-label={featureName(item)} aria-pressed={active?.ordinal === item.ordinal}
              style={{ left: `${100 * (item.start_aa - 1) / length}%`,
                width: `${100 * (item.end_aa - item.start_aa + 1) / length}%`, '--feature': color }}
              key={item.ordinal} onClick={() => onPick(item)} />)}
          </div>)}
        </div>
      </div>
    })}
  </div>
}

function evidenceLinks(evidences) {
  return evidences.slice(0, 8).map((entry, index) =>
    entry.source === 'PubMed' && /^\d+$/.test(entry.id) ?
      <a key={index} href={`https://pubmed.ncbi.nlm.nih.gov/${entry.id}/`} target="_blank" rel="noreferrer">PMID:{entry.id}</a> :
      <span key={index}>{[entry.evidenceCode, entry.id].filter(Boolean).join(' · ')}</span>)
}

function Structures({ data }) {
  const [selected, setSelected] = useState(null)
  const [kind, setKind] = useState('')
  const { accession, profile, model, features } = data
  const featured = features.filter(row => !kind || kind === row.kind)
  const pick = item => setSelected(current => current?.ordinal === item.ordinal ? null : item)

  return <div className="atlas-content">
    <div className="atlas-structure-grid">
      <StructureCanvas accession={accession} profile={profile} packaged={model} selected={selected} />
      <div className="atlas-feature-card">
        <div className="map-heading"><h3>蛋白质特征</h3><span>{num(features.length)} 项</span></div>
        <label className="atlas-filter">
          <span>特征类型</span>
          <select value={kind} onChange={event => setKind(event.target.value)}>
            <option value="">全部类型</option>
            {Object.entries(kinds).filter(([key]) => features.some(row => row.kind === key))
              .map(([key, [name]]) => <option key={key} value={key}>{name}</option>)}
          </select>
        </label>
        {selected && <div className="selected-feature" role="status">
          <div><strong>{kinds[selected.kind][0]} · {residues(selected)} aa</strong>
            <button className="text-button" onClick={() => setSelected(null)}>清除高亮</button></div>
          <p>{[selected.description, selected.ligand].filter(Boolean).join(' · ') || 'UniProt 残基特征'}</p>
          {selected.evidences.length > 0 && <div className="feature-citations">{evidenceLinks(selected.evidences)}</div>}
        </div>}
        <div className="feature-list" aria-label="残基特征列表">
          {featured.map(item => <button className="feature-item" key={item.ordinal} aria-pressed={selected?.ordinal === item.ordinal}
            onClick={() => pick(item)}>
            <i style={{ background: kinds[item.kind][1] }} aria-hidden="true" />
            <span><strong>{kinds[item.kind][0]}</strong><small>{item.description || item.ligand || 'UniProt 特征'}</small></span>
            <span className="code">{residues(item)}</span>
          </button>)}
          {!featured.length && <p className="atlas-empty">暂无对应特征。</p>}
        </div>
        <a className="feature-source" href={`https://www.uniprot.org/uniprotkb/${accession}/entry`} target="_blank" rel="noreferrer">UniProtKB {profile?.sources.uniprot.release || ''} 来源</a>
      </div>
    </div>
    <FeatureMap features={features} length={profile?.length_aa} active={selected} onPick={pick} />
  </div>
}

function TranscriptTrack({ locus }) {
  const [selected, choose] = useState(null)
  const length = locus.end_bp - locus.start_bp + 1
  const exonLabel = index => `第 ${locus.strand === 1 ? index + 1 : locus.exons.length - index} 个外显子`
  const exon = selected === null ? null : locus.exons[selected]
  return <div className="transcript-box">
    <div className="map-heading"><strong>转录本外显子</strong><span className="code">{locus.transcript || '—'}</span></div>
    {locus.exons.length ? <>
      <div className="transcript-track" role="group" aria-label={`Ensembl canonical transcript 的 ${locus.exons.length} 个外显子`}>
        {locus.exons.map(({ start_bp, end_bp }, index) => <button className="exon-mark"
          aria-pressed={selected === index} aria-label={exonLabel(index)}
          title={`${exonLabel(index)} · ${num(start_bp)}–${num(end_bp)} bp`} key={start_bp}
          onClick={() => choose(selected === index ? null : index)}
          style={{ left: `${100 * (start_bp - locus.start_bp) / length}%`,
            width: `${100 * (end_bp - start_bp + 1) / length}%` }} />)}
      </div>
      <p className="map-subtitle" role="status">{exon
        ? `${exonLabel(selected)} · ${num(exon.start_bp)}–${num(exon.end_bp)} bp（${num(exon.end_bp - exon.start_bp + 1)} bp）`
        : `Ensembl canonical transcript · ${locus.exons.length} 个外显子。横轴为基因组正向坐标。`}</p>
    </> : <p className="map-subtitle">当前快照没有可绘制的 canonical transcript 外显子。</p>}
    <div className="chromosome-axis"><span>{num(locus.start_bp)} bp</span><span>{num(locus.end_bp)} bp</span></div>
  </div>
}

function GeneMap({ loci, reference }) {
  if (!loci.length) return <p className="atlas-empty">当前快照没有此条目的可信基因组坐标。</p>
  return <div className="atlas-content locus-list">
    {loci.map(locus => {
      const length = locus.end_bp - locus.start_bp + 1
      const genome = `https://www.ensembl.org/Homo_sapiens/Gene/Summary?g=${locus.ensembl_id}`
      const midpoint = 100 * (locus.start_bp + locus.end_bp) / (2 * locus.chromosome_length)
      return <article className="locus-card" key={locus.gene_id}>
        <div className="map-heading"><div><h3>{locus.symbol} · Chr {locus.chromosome}</h3>
          <p>{locus.cytoband || reference.assembly} · {locus.strand === 1 ? '+ 正链' : '− 负链'}</p></div>
          <a href={genome} target="_blank" rel="noreferrer" className="chip code">{locus.ensembl_id}</a></div>
        <div className="locus-overview">
          <div role="img" className="chromosome-line" aria-label={`基因位于染色体 ${locus.chromosome} 的 ${midpoint.toFixed(1)}% 处`}>
            <span className="chromosome-pin" style={{ left: `${midpoint}%` }} />
          </div>
          <div className="chromosome-axis"><span>0 bp</span><span>{(locus.chromosome_length / 1e6).toFixed(1)} Mb</span></div>
        </div>
        <TranscriptTrack locus={locus} />
        <p className="locus-source">{reference.assembly} · Ensembl {reference.release} · {num(length)} bp · {locus.source_id}</p>
      </article>
    })}
  </div>
}

function LocationMap({ data, onEvidence }) {
  const [expanded, expand] = useState(false)
  if (!data.locations.length) return <p className="atlas-empty">当前快照没有直接正向的细胞组分注释。</p>
  return <div className="atlas-content">
    <div className="map-heading"><h3>GO 细胞组分</h3><span>{num(data.location_terms)} 个术语</span></div>
    <p className="map-subtitle">条形长度表示正向证据条数。点击术语可查看文献和证据。</p>
    <div className="location-list">
      {data.locations.slice(0, expanded ? 50 : 8).map(row => <button className="location-row" key={row.go_id}
        onClick={() => onEvidence(row.go_id)} aria-label={`查看 ${row.label} ${row.go_id} 的注释证据`}>
        <span><strong>{row.label}</strong><small className="code">{row.go_id}</small></span>
        <span className="location-bar" aria-hidden="true"><i style={{ width: `${row.evidence_count / data.locations[0].evidence_count * 100}%` }} /></span>
        <span className="location-count">{num(row.evidence_count)} 条</span>
      </button>)}
    </div>
    {data.locations.length > 8 && <button className="button secondary location-more" onClick={() => expand(!expanded)}>
      {expanded ? '收起术语' : `显示 ${Math.min(data.location_terms, 50)} 个术语`}
    </button>}
  </div>
}

export default function ProteinAtlas({ accession, onEvidence, initialTab }) {
  const [tab, setTab] = useState(initialTab || 'structure')
  const view = useRequest('/proteins/' + accession + '/visualization')
  const tabs = [['structure', '结构与位点'], ['genome', '基因组位置'], ['cell', '细胞定位']]
  return <section className="panel protein-atlas" id="protein-atlas">
    <div className="panel-heading"><div><h2>结构与注释图谱</h2>
      <p>按残基、染色体和细胞组分浏览 {accession}。</p></div></div>
    <div className="atlas-tabs" role="group" aria-label="图谱视图">
      {tabs.map(([key, label]) => <button aria-pressed={tab === key} key={key} onClick={() => setTab(key)}>{label}</button>)}
    </div>
    <State result={view}>{data => <>
      {tab === 'structure' && <Structures data={data} />}
      {tab === 'genome' && <GeneMap loci={data.loci} reference={data.profile?.sources.ensembl} />}
      {tab === 'cell' && <LocationMap data={data} onEvidence={onEvidence} />}
    </>}</State>
  </section>
}
