import './Dashboard.css'
import UploadDataset from './UploadDataset'
import { useState, useEffect } from 'react'
import {
  Routes,
  Route,
  Navigate,
  Link,
  useNavigate,
  useLocation,
  useParams
} from 'react-router-dom'
import MyDatasets from './MyDatasets'
import DatasetDetail from './DatasetDetail'
import DuplicateDetection from './DuplicateDetection'
import MergeDiagnostics from './MergeDiagnostics'
import SafeDataMerge from './SafeDataMerge'
import MergeResults from './MergeResults'
import ProcessingHistory from './ProcessingHistory'
import DataQuality from './DataQuality'
import { apiClient } from './api/client'

function DatasetDetailRoute({ selectedDatasetId, onSelectDataset }) {
  const { datasetId: paramDatasetId } = useParams()
  const navigate = useNavigate()
  const location = useLocation()
  const resolvedDatasetId = paramDatasetId
    ? Number(paramDatasetId)
    : selectedDatasetId

  const fromUpload = location.state?.from === 'upload'

  return (
    <DatasetDetail
      datasetId={resolvedDatasetId}
      backLabel={fromUpload ? '← Upload Dataset' : '← My Datasets'}
      onBack={() => navigate(fromUpload ? '/upload' : '/datasets')}
      onDetect={(id) => {
        onSelectDataset(id)
        navigate(`/datasets/${id}/duplicates`, { state: { from: 'datasets' } })
      }}
      onQuality={(id) => {
        onSelectDataset(id)
        navigate(`/datasets/${id}/quality`)
      }}
      onHistory={(id) => {
        onSelectDataset(id)
        navigate(`/datasets/${id}/history`)
      }}
    />
  )
}

function DuplicateDetectionRoute({
  selectedDatasetId,
  onSelectDataset,
  onSelectGroup
}) {
  const { datasetId: paramDatasetId } = useParams()
  const navigate = useNavigate()
  const location = useLocation()
  const resolvedDatasetId = paramDatasetId
    ? Number(paramDatasetId)
    : selectedDatasetId

  return (
    <DuplicateDetection
      datasetId={resolvedDatasetId}
      onBack={() =>
        navigate(location.state?.from === 'datasets' ? '/datasets' : '/dashboard')
      }
      onReview={(group) => {
        console.log('Selected duplicate group:', group)
        onSelectDataset(resolvedDatasetId)
        onSelectGroup(group)
        navigate(
          `/datasets/${resolvedDatasetId}/groups/${group.duplicate_group_id}/diagnostics`
        )
      }}
    />
  )
}

function MergeDiagnosticsRoute({
  selectedDatasetId,
  selectedDuplicateGroup
}) {
  const { datasetId: paramDatasetId, groupId: paramGroupId } = useParams()
  const navigate = useNavigate()
  const resolvedDatasetId = paramDatasetId
    ? Number(paramDatasetId)
    : selectedDatasetId
  const parsedGroupId = paramGroupId ? Number(paramGroupId) : null
  const resolvedGroup =
    selectedDuplicateGroup &&
    (!parsedGroupId ||
      selectedDuplicateGroup.duplicate_group_id === parsedGroupId)
      ? selectedDuplicateGroup
      : parsedGroupId
        ? { duplicate_group_id: parsedGroupId, records: [] }
        : null

  return (
    <MergeDiagnostics
      datasetId={resolvedDatasetId}
      duplicateGroup={resolvedGroup}
      onBack={() =>
        navigate(
          resolvedDatasetId
            ? `/datasets/${resolvedDatasetId}/duplicates`
            : '/duplicates'
        )
      }
      onMerge={() =>
        navigate(
          resolvedDatasetId ? `/datasets/${resolvedDatasetId}/merge` : '/merge'
        )
      }
    />
  )
}

function SafeDataMergeRoute({ selectedDatasetId, selectedDuplicateGroup }) {
  const { datasetId: paramDatasetId } = useParams()
  const navigate = useNavigate()
  const resolvedDatasetId = paramDatasetId
    ? Number(paramDatasetId)
    : selectedDatasetId
  const groupId = selectedDuplicateGroup?.duplicate_group_id

  return (
    <SafeDataMerge
      datasetId={resolvedDatasetId}
      duplicateGroup={selectedDuplicateGroup}
      onBack={() =>
        navigate(
          resolvedDatasetId && groupId
            ? `/datasets/${resolvedDatasetId}/groups/${groupId}/diagnostics`
            : '/diagnostics'
        )
      }
      onResults={() =>
        navigate(
          resolvedDatasetId
            ? `/datasets/${resolvedDatasetId}/results`
            : '/results'
        )
      }
    />
  )
}

function MergeResultsRoute({ selectedDatasetId }) {
  const { datasetId: paramDatasetId } = useParams()
  const navigate = useNavigate()
  const resolvedDatasetId = paramDatasetId
    ? Number(paramDatasetId)
    : selectedDatasetId

  return (
    <MergeResults
      datasetId={resolvedDatasetId}
      onBack={() =>
        navigate(
          resolvedDatasetId ? `/datasets/${resolvedDatasetId}/merge` : '/merge'
        )
      }
    />
  )
}

function DataQualityRoute({ selectedDatasetId }) {
  const { datasetId: paramDatasetId } = useParams()
  const navigate = useNavigate()
  const resolvedDatasetId = paramDatasetId
    ? Number(paramDatasetId)
    : selectedDatasetId

  return (
    <DataQuality
      datasetId={resolvedDatasetId}
      onBack={() => navigate('/datasets')}
    />
  )
}

function ProcessingHistoryRoute({ selectedDatasetId }) {
  const { datasetId: paramDatasetId } = useParams()
  const navigate = useNavigate()
  const resolvedDatasetId = paramDatasetId
    ? Number(paramDatasetId)
    : selectedDatasetId

  return (
    <ProcessingHistory
      datasetId={resolvedDatasetId}
      onBack={() => navigate('/dashboard')}
    />
  )
}

function Dashboard({ user, onLogout }) {
  const [selectedDatasetId, setSelectedDatasetId] = useState(null)
  const [selectedDuplicateGroup, setSelectedDuplicateGroup] = useState(null)
  const [duplicateCounts, setDuplicateCounts] = useState({})
  const [stats, setStats] = useState({
    total_datasets: 0,
    duplicates_detected: 0,
    records_repaired: 0,
    safe_merges: 0
  })
  const [datasets, setDatasets] = useState([])

  const navigate = useNavigate()
  const location = useLocation()

  useEffect(() => {
    if (location.pathname !== '/dashboard') {
      return
    }

    let cancelled = false

    apiClient
      .getDatasetDuplicateCounts()
      .then((data) => {
        if (cancelled) return
        const counts = {}
        data.forEach((item) => {
          counts[item.dataset_id] = item.duplicate_count
        })
        setDuplicateCounts(counts)
      })
      .catch((error) => {
        console.error('Duplicate counts error:', error)
      })

    apiClient
      .getDatasets()
      .then((data) => {
        if (!cancelled) {
          setDatasets(data)
        }
      })
      .catch((error) => {
        console.error('Dashboard dataset error:', error)
      })

    apiClient
      .getDashboardStats()
      .then((data) => {
        if (!cancelled) {
          console.log('Dashboard statistics:', data)
          setStats(data)
        }
      })
      .catch((error) => {
        console.error('Dashboard statistics error:', error)
      })

    return () => {
      cancelled = true
    }
  }, [location.pathname])

  const duplicatesPath = selectedDatasetId
    ? `/datasets/${selectedDatasetId}/duplicates`
    : '/duplicates'
  const diagnosticsPath =
    selectedDatasetId && selectedDuplicateGroup?.duplicate_group_id
      ? `/datasets/${selectedDatasetId}/groups/${selectedDuplicateGroup.duplicate_group_id}/diagnostics`
      : '/diagnostics'
  const mergePath = selectedDatasetId
    ? `/datasets/${selectedDatasetId}/merge`
    : '/merge'
  const historyPath = selectedDatasetId
    ? `/datasets/${selectedDatasetId}/history`
    : '/history'

  const dashboardHome = (
    <div className="dashboard">
      {/* Sidebar */}
      <aside className="sidebar">
        <div className="dashboard-brand">
          <span className="brand-icon">▤</span>
          Duplicate<span>Safe</span>
        </div>

        <p className="nav-title">MAIN MENU</p>

        <nav className="sidebar-nav">
          <Link to="/dashboard" className="nav-link active">
            <span>▦</span> Dashboard
          </Link>

          <Link to="/datasets" className="nav-link">
            <span>▤</span> My Datasets
          </Link>

          <Link to={duplicatesPath} className="nav-link">
            <span>⌕</span> Duplicate Detection
          </Link>

          <Link to={diagnosticsPath} className="nav-link">
            <span>⚙</span> Merge Diagnostics
          </Link>

          <Link to={mergePath} className="nav-link">
            <span>⇄</span> Safe Data Merge
          </Link>

          <Link to={historyPath} className="nav-link">
            <span>◷</span> Processing History
          </Link>
        </nav>

        <div className="sidebar-bottom">
          <button className="nav-link logout-btn" onClick={onLogout}>
            <span>↪</span> Logout
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <main className="dashboard-main">
        <header className="dashboard-header">
          <div>
            <h1>Dashboard</h1>
            <p>Monitor and manage your data quality.</p>
          </div>

          <div className="profile">
            <div className="profile-avatar">
              {(user?.full_name?.[0] || 'U').toUpperCase()}
            </div>
            <div>
              <strong>{user?.full_name || 'User'}</strong>
              <p>{user?.role === 'admin' ? 'Administrator' : 'Data Manager'}</p>
            </div>
          </div>
        </header>

        {/* Statistics */}
        <section className="stats-grid">
          <div className="stat-card">
            <div className="stat-icon blue">▤</div>
            <p>Total Datasets</p>
            <h2>{stats.total_datasets}</h2>
            <span>Uploaded datasets</span>
          </div>

          <div className="stat-card">
            <div className="stat-icon orange">⌕</div>
            <p>Duplicates Detected</p>
            <h2>{stats.duplicates_detected}</h2>
            <span>Matching records found</span>
          </div>

          <div className="stat-card">
            <div className="stat-icon green">✓</div>
            <p>Records Repaired</p>
            <h2>{stats.records_repaired}</h2>
            <span>Duplicates resolved</span>
          </div>

          <div className="stat-card">
            <div className="stat-icon purple">⇄</div>
            <p>Safe Merges</p>
            <h2>{stats.safe_merges}</h2>
            <span>Validated merge operations</span>
          </div>
        </section>

        {/* Quick Actions */}
        <section className="dashboard-section">
          <h2>Quick Actions</h2>
          <p className="section-description">
            Start processing your datasets.
          </p>

          <div className="action-grid">
            <Link to="/upload" className="action-card">
              <span className="action-icon">＋</span>
              <div>
                <h3>Upload Dataset</h3>
                <p>Import a CSV file</p>
              </div>
              <span className="action-arrow">→</span>
            </Link>

            <Link to={duplicatesPath} className="action-card">
              <span className="action-icon">⌕</span>
              <div>
                <h3>Detect Duplicates</h3>
                <p>Find matching records</p>
              </div>
              <span className="action-arrow">→</span>
            </Link>

            <Link to={mergePath} className="action-card">
              <span className="action-icon">⇄</span>
              <div>
                <h3>Safe Data Merge</h3>
                <p>Merge and validate data</p>
              </div>
              <span className="action-arrow">→</span>
            </Link>
          </div>
        </section>

        {/* Recent Datasets */}
        <section className="dashboard-section recent-section">
          <div className="section-heading">
            <div>
              <h2>Recent Datasets</h2>
              <p className="section-description">
                Your recently uploaded files.
              </p>
            </div>

            <Link to="/datasets" className="view-all">
              View All →
            </Link>
          </div>

          <div className="table-wrapper">
            <table>
              <thead>
                <tr>
                  <th>Dataset Name</th>
                  <th>Records</th>
                  <th>Duplicates</th>
                  <th>Status</th>
                </tr>
              </thead>

              <tbody>
                {datasets.length > 0 ? (
                  [...datasets]
                    .sort(
                      (a, b) => new Date(b.created_at) - new Date(a.created_at)
                    )
                    .slice(0, 5)
                    .map((dataset) => (
                      <tr key={dataset.id}>
                        <td>{dataset.dataset_name}</td>
                        <td>{dataset.row_count}</td>
                        <td>{duplicateCounts[dataset.id] ?? 0}</td>
                        <td>{dataset.status}</td>
                      </tr>
                    ))
                ) : (
                  <tr>
                    <td colSpan="4" className="empty-state">
                      <div className="empty-icon">▤</div>
                      <strong>No datasets uploaded yet</strong>
                      <p>Upload a CSV file to get started.</p>
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      </main>
    </div>
  )

  return (
    <Routes>
      <Route path="/" element={<Navigate to="/dashboard" replace />} />
      <Route path="/dashboard" element={dashboardHome} />
      <Route
        path="/upload"
        element={
          <UploadDataset
            onBack={() => navigate('/dashboard')}
            onViewDataset={(datasetId) => {
              setSelectedDatasetId(datasetId)
              navigate(`/datasets/${datasetId}`, {
                state: { from: 'upload' }
              })
            }}
          />
        }
      />
      <Route
        path="/datasets"
        element={
          <MyDatasets
            onBack={() => navigate('/dashboard')}
            onPreview={(datasetId) => {
              setSelectedDatasetId(datasetId)
              navigate(`/datasets/${datasetId}`, {
                state: { from: 'datasets' }
              })
            }}
            onDetect={(datasetId) => {
              setSelectedDatasetId(datasetId)
              navigate(`/datasets/${datasetId}/duplicates`, {
                state: { from: 'datasets' }
              })
            }}
            onQuality={(datasetId) => {
              setSelectedDatasetId(datasetId)
              navigate(`/datasets/${datasetId}/quality`)
            }}
          />
        }
      />
      <Route
        path="/datasets/:datasetId"
        element={
          <DatasetDetailRoute
            selectedDatasetId={selectedDatasetId}
            onSelectDataset={setSelectedDatasetId}
          />
        }
      />
      <Route
        path="/duplicates"
        element={
          <DuplicateDetectionRoute
            selectedDatasetId={selectedDatasetId}
            onSelectDataset={setSelectedDatasetId}
            onSelectGroup={setSelectedDuplicateGroup}
          />
        }
      />
      <Route
        path="/datasets/:datasetId/duplicates"
        element={
          <DuplicateDetectionRoute
            selectedDatasetId={selectedDatasetId}
            onSelectDataset={setSelectedDatasetId}
            onSelectGroup={setSelectedDuplicateGroup}
          />
        }
      />
      <Route
        path="/diagnostics"
        element={
          <MergeDiagnosticsRoute
            selectedDatasetId={selectedDatasetId}
            selectedDuplicateGroup={selectedDuplicateGroup}
          />
        }
      />
      <Route
        path="/datasets/:datasetId/groups/:groupId/diagnostics"
        element={
          <MergeDiagnosticsRoute
            selectedDatasetId={selectedDatasetId}
            selectedDuplicateGroup={selectedDuplicateGroup}
          />
        }
      />
      <Route
        path="/merge"
        element={
          <SafeDataMergeRoute
            selectedDatasetId={selectedDatasetId}
            selectedDuplicateGroup={selectedDuplicateGroup}
          />
        }
      />
      <Route
        path="/datasets/:datasetId/merge"
        element={
          <SafeDataMergeRoute
            selectedDatasetId={selectedDatasetId}
            selectedDuplicateGroup={selectedDuplicateGroup}
          />
        }
      />
      <Route
        path="/results"
        element={<MergeResultsRoute selectedDatasetId={selectedDatasetId} />}
      />
      <Route
        path="/datasets/:datasetId/results"
        element={<MergeResultsRoute selectedDatasetId={selectedDatasetId} />}
      />
      <Route
        path="/quality"
        element={<DataQualityRoute selectedDatasetId={selectedDatasetId} />}
      />
      <Route
        path="/datasets/:datasetId/quality"
        element={<DataQualityRoute selectedDatasetId={selectedDatasetId} />}
      />
      <Route
        path="/history"
        element={
          <ProcessingHistoryRoute selectedDatasetId={selectedDatasetId} />
        }
      />
      <Route
        path="/datasets/:datasetId/history"
        element={
          <ProcessingHistoryRoute selectedDatasetId={selectedDatasetId} />
        }
      />
      <Route path="*" element={<Navigate to="/dashboard" replace />} />
    </Routes>
  )
}

export default Dashboard