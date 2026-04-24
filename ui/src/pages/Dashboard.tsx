import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Search, MapPin, Briefcase, Users, Zap, Bot, ChevronRight, RefreshCw } from 'lucide-react'
import { useFetch } from '../hooks/useApi'
import clsx from 'clsx'

interface Job {
  jd_id: string
  title: string
  department: string
  location: string
  category: string
  sourcing_status: string
  candidates_found: number
  skills_required: string[]
  employment_type: string
}

interface Stats {
  total_jobs: number
  jobs_sourced: number
  jobs_running: number
  total_candidates: number
  total_scored: number
}

const CATEGORY_LABELS: Record<string, string> = {
  engineering: 'Engineering',
  data_ai: 'Data & AI',
  product: 'Product',
  design: 'Design',
  other: 'Other',
}

const CATEGORY_COLORS: Record<string, string> = {
  engineering: 'bg-blue-50 text-blue-700 border-blue-200',
  data_ai: 'bg-purple-50 text-purple-700 border-purple-200',
  product: 'bg-green-50 text-green-700 border-green-200',
  design: 'bg-pink-50 text-pink-700 border-pink-200',
  other: 'bg-gray-50 text-gray-600 border-gray-200',
}

const STATUS_CONFIG: Record<string, { label: string; color: string; dot: string }> = {
  pending:  { label: 'Not Started', color: 'text-gray-500 bg-gray-50 border-gray-200', dot: 'bg-gray-400' },
  running:  { label: 'Sourcing...', color: 'text-amber-600 bg-amber-50 border-amber-200', dot: 'bg-amber-500 animate-pulse' },
  done:     { label: 'Ready',       color: 'text-green-700 bg-green-50 border-green-200', dot: 'bg-green-500' },
  error:    { label: 'Error',        color: 'text-red-600 bg-red-50 border-red-200', dot: 'bg-red-500' },
}

export default function Dashboard() {
  const navigate = useNavigate()
  const [search, setSearch] = useState('')
  const [category, setCategory] = useState('')

  const qs = new URLSearchParams()
  if (search) qs.set('search', search)
  if (category) qs.set('category', category)

  const { data, loading, error, refetch } = useFetch<{ total: number; jobs: Job[] }>(
    `/jobs${qs.toString() ? `?${qs}` : ''}`,
    [search, category]
  )
  const { data: stats } = useFetch<Stats>('/stats')

  const jobs = data?.jobs ?? []

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Open Roles at Lenskart</h1>
          <p className="mt-1 text-sm text-gray-500">
            Live from Recruitee · {data?.total ?? '—'} open positions
          </p>
        </div>
        <button
          onClick={refetch}
          className="flex items-center gap-2 px-4 py-2 text-sm font-medium text-gray-700 bg-white border border-gray-300 rounded-lg hover:bg-gray-50 transition-colors"
        >
          <RefreshCw className="w-4 h-4" />
          Refresh
        </button>
      </div>

      {/* Stats row */}
      {stats && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
          <StatCard label="Total Roles" value={stats.total_jobs} icon={<Briefcase className="w-5 h-5 text-orange-500" />} />
          <StatCard label="Sourced" value={stats.jobs_sourced} icon={<Bot className="w-5 h-5 text-green-500" />} />
          <StatCard label="Candidates Found" value={stats.total_candidates} icon={<Users className="w-5 h-5 text-blue-500" />} />
          <StatCard label="Scored" value={stats.total_scored} icon={<Zap className="w-5 h-5 text-purple-500" />} />
        </div>
      )}

      {/* Filters */}
      <div className="flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input
            type="text"
            placeholder="Search roles..."
            value={search}
            onChange={e => setSearch(e.target.value)}
            className="w-full pl-9 pr-4 py-2 text-sm border border-gray-300 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-orange-500 focus:border-transparent"
          />
        </div>
        <div className="flex gap-2 flex-wrap">
          {['', 'engineering', 'data_ai', 'product', 'design', 'other'].map(cat => (
            <button
              key={cat}
              onClick={() => setCategory(cat)}
              className={clsx(
                'px-3 py-2 text-sm font-medium rounded-lg border transition-colors',
                category === cat
                  ? 'bg-orange-500 text-white border-orange-500'
                  : 'bg-white text-gray-600 border-gray-300 hover:border-orange-300 hover:text-orange-600'
              )}
            >
              {cat ? CATEGORY_LABELS[cat] : 'All'}
            </button>
          ))}
        </div>
      </div>

      {/* Job grid */}
      {loading && (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {[...Array(9)].map((_, i) => (
            <div key={i} className="bg-white rounded-xl border border-gray-200 p-5 animate-pulse">
              <div className="h-4 bg-gray-200 rounded w-3/4 mb-3" />
              <div className="h-3 bg-gray-100 rounded w-1/2 mb-4" />
              <div className="h-3 bg-gray-100 rounded w-full" />
            </div>
          ))}
        </div>
      )}

      {error && (
        <div className="text-center py-16 text-red-500">
          <p className="font-medium">Failed to load jobs</p>
          <p className="text-sm mt-1">{error}</p>
          <p className="text-sm mt-2 text-gray-500">Make sure the API server is running: <code className="bg-gray-100 px-1.5 py-0.5 rounded">uvicorn api_server:app --reload</code></p>
        </div>
      )}

      {!loading && !error && jobs.length === 0 && (
        <div className="text-center py-16 text-gray-400">
          <Briefcase className="w-12 h-12 mx-auto mb-3 opacity-30" />
          <p className="font-medium">No jobs found</p>
        </div>
      )}

      {!loading && !error && jobs.length > 0 && (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {jobs.map(job => (
            <JobCard key={job.jd_id} job={job} onClick={() => navigate(`/jobs/${job.jd_id}`)} />
          ))}
        </div>
      )}
    </div>
  )
}

function JobCard({ job, onClick }: { job: Job; onClick: () => void }) {
  const status = STATUS_CONFIG[job.sourcing_status] ?? STATUS_CONFIG.pending
  const catColor = CATEGORY_COLORS[job.category] ?? CATEGORY_COLORS.other

  return (
    <button
      onClick={onClick}
      className="text-left bg-white rounded-xl border border-gray-200 p-5 hover:border-orange-300 hover:shadow-md transition-all group"
    >
      <div className="flex items-start justify-between mb-3">
        <span className={clsx('inline-flex items-center px-2 py-0.5 rounded-md text-xs font-medium border', catColor)}>
          {CATEGORY_LABELS[job.category] ?? 'General'}
        </span>
        <ChevronRight className="w-4 h-4 text-gray-300 group-hover:text-orange-400 transition-colors" />
      </div>

      <h3 className="font-semibold text-gray-900 text-sm leading-snug mb-1">{job.title}</h3>
      <div className="flex items-center gap-1 text-xs text-gray-500 mb-3">
        <MapPin className="w-3 h-3" />
        {job.location}
      </div>

      {job.skills_required?.length > 0 && (
        <div className="flex flex-wrap gap-1 mb-3">
          {job.skills_required.slice(0, 4).map(skill => (
            <span key={skill} className="px-1.5 py-0.5 bg-gray-100 text-gray-600 text-xs rounded">
              {skill}
            </span>
          ))}
          {job.skills_required.length > 4 && (
            <span className="px-1.5 py-0.5 bg-gray-100 text-gray-500 text-xs rounded">
              +{job.skills_required.length - 4}
            </span>
          )}
        </div>
      )}

      <div className="flex items-center justify-between pt-3 border-t border-gray-100">
        <span className={clsx('inline-flex items-center gap-1.5 text-xs font-medium px-2 py-0.5 rounded-full border', status.color)}>
          <span className={clsx('w-1.5 h-1.5 rounded-full', status.dot)} />
          {status.label}
        </span>
        {job.candidates_found > 0 && (
          <span className="text-xs text-gray-500 flex items-center gap-1">
            <Users className="w-3 h-3" />
            {job.candidates_found} found
          </span>
        )}
      </div>
    </button>
  )
}

function StatCard({ label, value, icon }: { label: string; value: number; icon: ReactNode }) {
  return (
    <div className="bg-white rounded-xl border border-gray-200 p-4 flex items-center gap-4">
      <div className="w-10 h-10 rounded-lg bg-gray-50 flex items-center justify-center flex-shrink-0">
        {icon}
      </div>
      <div>
        <p className="text-2xl font-bold text-gray-900">{value}</p>
        <p className="text-xs text-gray-500">{label}</p>
      </div>
    </div>
  )
}

import { ReactNode } from 'react'
