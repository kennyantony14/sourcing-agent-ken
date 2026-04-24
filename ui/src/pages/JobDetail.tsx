import { useState, useEffect } from 'react'
import { useParams, Link } from 'react-router-dom'
import {
  ArrowLeft, MapPin, Zap, Users, Play, RefreshCw,
  Star, Building2, GraduationCap, Github, Linkedin,
  TrendingUp, Brain, Filter
} from 'lucide-react'
import { useFetch, triggerSourcing, fetchBatches } from '../hooks/useApi'
import clsx from 'clsx'

interface Job {
  jd_id: string; title: string; department: string; location: string;
  description_raw: string; skills_required: string[]; sourcing_status: string;
  candidates_found: number; category: string;
}

interface Candidate {
  candidate_id: string; full_name: string; current_title: string;
  current_company: string; location: string; years_experience: number;
  skills: string[]; total_score: number; skill_score: number;
  education_score: number; company_score: number; scale_score: number;
  ai_boost_points: number; ai_tag: string; company_category: string;
  location_tag: string; education_tier: number; company_tier: number;
  ai_summary: string; linkedin_url: string; github_url: string; source: string;
}

const AI_TAG_CONFIG: Record<string, { label: string; color: string; icon: string }> = {
  ai_boost:    { label: 'AI Boost',    color: 'bg-purple-100 text-purple-700 border-purple-200', icon: '⚡' },
  ai_relevant: { label: 'AI Relevant', color: 'bg-blue-50 text-blue-700 border-blue-200',       icon: '🤖' },
  none:        { label: 'No AI',       color: 'bg-gray-50 text-gray-500 border-gray-200',        icon: '—' },
}

const LOC_TAG: Record<string, { label: string; color: string }> = {
  primary:               { label: 'BLR / GGN', color: 'bg-green-50 text-green-700 border-green-200' },
  metro_open_to_relocate:{ label: 'Metro → Relocate', color: 'bg-amber-50 text-amber-700 border-amber-200' },
  other:                 { label: 'Other', color: 'bg-gray-50 text-gray-500 border-gray-200' },
}

const CO_CAT: Record<string, { label: string; color: string }> = {
  enterprise: { label: 'Enterprise', color: 'text-indigo-700 bg-indigo-50' },
  mid:        { label: 'Mid-size',   color: 'text-teal-700 bg-teal-50' },
  small:      { label: 'Startup',    color: 'text-orange-700 bg-orange-50' },
}

export default function JobDetail() {
  const { jdId } = useParams<{ jdId: string }>()
  const { data: job, loading: jobLoading } = useFetch<Job>(`/jobs/${jdId}`)

  const [candidates, setCandidates] = useState<Candidate[]>([])
  const [loadingCandidates, setLoadingCandidates] = useState(false)
  const [sourcingStatus, setSourcingStatus] = useState<string>('pending')
  const [dimension, setDimension] = useState('total')
  const [aiFilter, setAiFilter] = useState('')
  const [locFilter, setLocFilter] = useState('')
  const [coFilter, setCoFilter] = useState('')
  const [pollInterval, setPollInterval] = useState<ReturnType<typeof setInterval> | null>(null)

  useEffect(() => {
    if (job) setSourcingStatus(job.sourcing_status)
  }, [job])

  async function loadBatches() {
    if (!jdId) return
    setLoadingCandidates(true)
    try {
      const params: Record<string, string | number> = { dimension }
      if (aiFilter) params.ai_tag = aiFilter
      if (locFilter) params.location_tag = locFilter
      if (coFilter) params.company_cat = coFilter
      const data = await fetchBatches(jdId, params)
      setCandidates(data.candidates ?? [])
    } finally {
      setLoadingCandidates(false)
    }
  }

  useEffect(() => { if (sourcingStatus === 'done') loadBatches() }, [sourcingStatus, dimension, aiFilter, locFilter, coFilter])

  async function handleSource() {
    if (!jdId) return
    setSourcingStatus('running')
    await triggerSourcing(jdId)

    const interval = setInterval(async () => {
      const res = await fetch(`/api/jobs/${jdId}/status`)
      const data = await res.json()
      setSourcingStatus(data.status)
      if (data.status === 'done' || data.status === 'error') {
        clearInterval(interval)
        setPollInterval(null)
        if (data.status === 'done') loadBatches()
      }
    }, 3000)
    setPollInterval(interval)
  }

  if (jobLoading) return (
    <div className="animate-pulse space-y-4">
      <div className="h-6 bg-gray-200 rounded w-1/3" />
      <div className="h-4 bg-gray-100 rounded w-1/2" />
    </div>
  )

  if (!job) return <div className="text-red-500">Job not found</div>

  return (
    <div className="space-y-6">
      {/* Back + header */}
      <div>
        <Link to="/" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-gray-700 mb-4">
          <ArrowLeft className="w-4 h-4" /> All Roles
        </Link>
        <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold text-gray-900">{job.title}</h1>
            <div className="flex items-center gap-3 mt-1 text-sm text-gray-500">
              <span className="flex items-center gap-1"><MapPin className="w-3.5 h-3.5" />{job.location}</span>
              <span className="text-gray-300">·</span>
              <span>{job.department}</span>
            </div>
          </div>

          <button
            onClick={handleSource}
            disabled={sourcingStatus === 'running'}
            className={clsx(
              'flex items-center gap-2 px-5 py-2.5 rounded-lg text-sm font-medium transition-all flex-shrink-0',
              sourcingStatus === 'running'
                ? 'bg-amber-50 text-amber-700 border border-amber-200 cursor-not-allowed'
                : 'bg-orange-500 text-white hover:bg-orange-600 shadow-sm'
            )}
          >
            {sourcingStatus === 'running'
              ? <><RefreshCw className="w-4 h-4 animate-spin" /> Sourcing…</>
              : <><Play className="w-4 h-4" /> Source Candidates</>
            }
          </button>
        </div>
      </div>

      {/* Skills */}
      {job.skills_required?.length > 0 && (
        <div className="bg-white rounded-xl border border-gray-200 p-4">
          <p className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-3">Required Skills</p>
          <div className="flex flex-wrap gap-2">
            {job.skills_required.map(s => (
              <span key={s} className="px-2.5 py-1 bg-gray-100 text-gray-700 text-xs rounded-md font-medium">{s}</span>
            ))}
          </div>
        </div>
      )}

      {/* Candidates section */}
      <div>
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-lg font-semibold text-gray-900 flex items-center gap-2">
            <Users className="w-5 h-5 text-orange-500" />
            Candidate Batches
            {candidates.length > 0 && (
              <span className="ml-1 text-sm font-normal text-gray-500">({candidates.length} shown)</span>
            )}
          </h2>
        </div>

        {/* Filters */}
        <div className="bg-white rounded-xl border border-gray-200 p-4 mb-4">
          <div className="flex items-center gap-2 mb-3">
            <Filter className="w-4 h-4 text-gray-400" />
            <span className="text-xs font-semibold text-gray-500 uppercase tracking-wide">Filters & Sort</span>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <FilterSelect
              label="Sort by"
              value={dimension}
              onChange={setDimension}
              options={[
                { value: 'total', label: 'Total Score' },
                { value: 'skill', label: 'Skills' },
                { value: 'education', label: 'Education' },
                { value: 'company', label: 'Company' },
                { value: 'scale', label: 'Scale' },
              ]}
            />
            <FilterSelect
              label="AI Tag"
              value={aiFilter}
              onChange={setAiFilter}
              options={[
                { value: '', label: 'All' },
                { value: 'ai_boost', label: 'AI Boost' },
                { value: 'ai_relevant', label: 'AI Relevant' },
                { value: 'none', label: 'No AI' },
              ]}
            />
            <FilterSelect
              label="Location"
              value={locFilter}
              onChange={setLocFilter}
              options={[
                { value: '', label: 'All' },
                { value: 'primary', label: 'BLR / GGN' },
                { value: 'metro_open_to_relocate', label: 'Metro → Relocate' },
              ]}
            />
            <FilterSelect
              label="Company Size"
              value={coFilter}
              onChange={setCoFilter}
              options={[
                { value: '', label: 'All' },
                { value: 'enterprise', label: 'Enterprise' },
                { value: 'mid', label: 'Mid-size' },
                { value: 'small', label: 'Startup' },
              ]}
            />
          </div>
        </div>

        {/* Status / loading */}
        {sourcingStatus === 'pending' && (
          <div className="text-center py-16 bg-white rounded-xl border border-dashed border-gray-300">
            <Zap className="w-10 h-10 mx-auto text-gray-300 mb-3" />
            <p className="font-medium text-gray-500">No candidates sourced yet</p>
            <p className="text-sm text-gray-400 mt-1">Click "Source Candidates" to start</p>
          </div>
        )}

        {sourcingStatus === 'running' && (
          <div className="text-center py-16 bg-amber-50 rounded-xl border border-amber-200">
            <RefreshCw className="w-10 h-10 mx-auto text-amber-500 mb-3 animate-spin" />
            <p className="font-medium text-amber-700">Sourcing in progress…</p>
            <p className="text-sm text-amber-600 mt-1">Searching GitHub + LinkedIn. This takes ~30–60 seconds.</p>
          </div>
        )}

        {loadingCandidates && sourcingStatus === 'done' && (
          <div className="grid gap-4">
            {[...Array(4)].map((_, i) => (
              <div key={i} className="bg-white rounded-xl border border-gray-200 p-5 animate-pulse">
                <div className="h-4 bg-gray-200 rounded w-1/3 mb-2" />
                <div className="h-3 bg-gray-100 rounded w-1/2" />
              </div>
            ))}
          </div>
        )}

        {sourcingStatus === 'done' && !loadingCandidates && candidates.length === 0 && (
          <div className="text-center py-12 bg-white rounded-xl border border-gray-200 text-gray-400">
            <Users className="w-8 h-8 mx-auto mb-2 opacity-30" />
            <p>No candidates match the current filters</p>
          </div>
        )}

        {sourcingStatus === 'done' && !loadingCandidates && candidates.length > 0 && (
          <div className="space-y-3">
            {candidates.map((c, idx) => (
              <CandidateCard key={c.candidate_id} candidate={c} rank={idx + 1} />
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

function CandidateCard({ candidate: c, rank }: { candidate: Candidate; rank: number }) {
  const ai = AI_TAG_CONFIG[c.ai_tag] ?? AI_TAG_CONFIG.none
  const loc = LOC_TAG[c.location_tag] ?? LOC_TAG.other
  const co = CO_CAT[c.company_category] ?? CO_CAT.small

  return (
    <div className="bg-white rounded-xl border border-gray-200 p-5 hover:border-orange-200 hover:shadow-sm transition-all">
      <div className="flex flex-col sm:flex-row sm:items-start gap-4">
        {/* Rank + score */}
        <div className="flex-shrink-0 flex flex-col items-center w-16">
          <div className={clsx(
            'w-10 h-10 rounded-full flex items-center justify-center text-sm font-bold',
            rank === 1 ? 'bg-yellow-100 text-yellow-700' :
            rank === 2 ? 'bg-gray-100 text-gray-600' :
            rank === 3 ? 'bg-orange-100 text-orange-700' :
            'bg-gray-50 text-gray-500'
          )}>
            #{rank}
          </div>
          <div className="mt-1 text-center">
            <span className="text-lg font-bold text-gray-900">{c.total_score.toFixed(0)}</span>
            <span className="text-xs text-gray-400">/100</span>
          </div>
        </div>

        {/* Main info */}
        <div className="flex-1 min-w-0">
          <div className="flex flex-wrap items-center gap-2 mb-1">
            <h3 className="font-semibold text-gray-900">{c.full_name || 'Unknown'}</h3>
            <span className={clsx('inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium border', ai.color)}>
              {ai.icon} {ai.label}
            </span>
            {c.ai_boost_points > 0 && (
              <span className="text-xs text-purple-600 font-medium">+{c.ai_boost_points}pts</span>
            )}
          </div>

          <p className="text-sm text-gray-600 mb-2">
            {c.current_title || 'Engineer'} at{' '}
            <span className="font-medium">{c.current_company || 'Unknown'}</span>
            {c.years_experience > 0 && <span className="text-gray-400"> · {c.years_experience}y exp</span>}
          </p>

          {/* Tags */}
          <div className="flex flex-wrap gap-2 mb-3">
            <span className={clsx('px-2 py-0.5 rounded text-xs font-medium border', loc.color)}>{loc.label}</span>
            <span className={clsx('px-2 py-0.5 rounded text-xs font-medium', co.color)}>{co.label}</span>
            {c.source === 'github' && (
              <span className="px-2 py-0.5 rounded text-xs font-medium bg-gray-900 text-white">GitHub</span>
            )}
          </div>

          {/* Score bars */}
          <div className="grid grid-cols-4 gap-2 mb-3">
            <ScoreBar label="Skills" value={c.skill_score} color="bg-blue-400" />
            <ScoreBar label="Education" value={c.education_score} color="bg-green-400" />
            <ScoreBar label="Company" value={c.company_score} color="bg-purple-400" />
            <ScoreBar label="Scale" value={c.scale_score} color="bg-orange-400" />
          </div>

          {/* AI Summary */}
          {c.ai_summary && (
            <p className="text-xs text-gray-500 italic line-clamp-2 mb-2">{c.ai_summary}</p>
          )}

          {/* Skills */}
          {c.skills?.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {c.skills.slice(0, 6).map((s: string) => (
                <span key={s} className="px-1.5 py-0.5 bg-gray-100 text-gray-600 text-xs rounded">{s}</span>
              ))}
            </div>
          )}
        </div>

        {/* Links */}
        <div className="flex gap-2 flex-shrink-0">
          {c.linkedin_url && (
            <a href={c.linkedin_url} target="_blank" rel="noopener noreferrer"
               className="p-2 rounded-lg bg-blue-50 text-blue-600 hover:bg-blue-100 transition-colors" title="LinkedIn">
              <Linkedin className="w-4 h-4" />
            </a>
          )}
          {c.github_url && (
            <a href={c.github_url} target="_blank" rel="noopener noreferrer"
               className="p-2 rounded-lg bg-gray-100 text-gray-700 hover:bg-gray-200 transition-colors" title="GitHub">
              <Github className="w-4 h-4" />
            </a>
          )}
        </div>
      </div>
    </div>
  )
}

function ScoreBar({ label, value, color }: { label: string; value: number; color: string }) {
  return (
    <div>
      <div className="flex justify-between text-xs text-gray-500 mb-1">
        <span>{label}</span>
        <span>{value.toFixed(0)}</span>
      </div>
      <div className="h-1.5 bg-gray-100 rounded-full overflow-hidden">
        <div className={clsx('h-full rounded-full', color)} style={{ width: `${Math.min(value, 100)}%` }} />
      </div>
    </div>
  )
}

function FilterSelect({ label, value, onChange, options }: {
  label: string; value: string;
  onChange: (v: string) => void;
  options: { value: string; label: string }[]
}) {
  return (
    <div>
      <label className="block text-xs text-gray-500 mb-1">{label}</label>
      <select
        value={value}
        onChange={e => onChange(e.target.value)}
        className="w-full text-sm border border-gray-300 rounded-lg px-2.5 py-1.5 bg-white focus:outline-none focus:ring-2 focus:ring-orange-500"
      >
        {options.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
    </div>
  )
}
