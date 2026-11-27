import { useEffect, useState, useCallback } from 'react'
import { apiClient } from './api/client'

const SORT_OPTIONS = [
  { value: 'created_at:desc', label: 'Newest First' },
  { value: 'created_at:asc', label: 'Oldest First' },
  { value: 'dataset_name:asc', label: 'Name (A–Z)' },
  { value: 'dataset_name:desc', label: 'Name (Z–A)' },
  { value: 'row_count:desc', label: 'Most Records' },
  { value: 'row_count:asc', label: 'Fewest Records' }
]

function MyDatasets({ onBack, onPreview, onDetect, onQuality }) {
  const [datasets, setDatasets] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [searchInput, setSearchInput] = useState('')
  const [searchQuery, setSearchQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [sortOption, setSortOption] = useState('created_at:desc')
  const [page, setPage] = useState(1)
  const [total, setTotal] = useState(0)
  const [totalPages, setTotalPages] = useState(1)
  const [refreshKey, setRefreshKey] = useState(0)

  const pageSize = 10
  const [sortBy, sortDir] = sortOption.split(':')

  useEffect(() => {
    let cancelled = false

    apiClient
      .getDatasetsPaginated({
        page,
        pageSize,
        search: searchQuery,
        status: statusFilter,
        sortBy,
        sortDir
      })
      .then((data) => {
        if (cancelled) return
        setDatasets(data.items || [])
        setTotal(data.total ?? 0)
        setTotalPages(data.total_pages ?? 1)
        setError('')
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err.message)
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false)
        }
      })

    return () => {
      cancelled = true
    }
  }, [page, pageSize, searchQuery, statusFilter, sortBy, sortDir, refreshKey])

  const handleRefresh = useCallback(() => {
    setLoading(true)
    setError('')
    setRefreshKey((prev) => prev + 1)
  }, [])

  function handleSearchSubmit(e) {
    e.preventDefault()
    setLoading(true)
    setPage(1)
    setSearchQuery(searchInput.trim())
  }

  function handleClearSearch() {
    setSearchInput('')
    if (searchQuery) {
      setLoading(true)
      setPage(1)
      setSearchQuery('')
    }
  }

  return (
    <div className="module-page">
      <div className="module-header">
        <button className="back-button" onClick={onBack}>
          ← Dashboard
        </button>

        <div>
          <h1>My Datasets</h1>
          <p>Manage and review uploaded datasets.</p>
        </div>
      </div>

      <div className="dataset-card">
        <div className="dataset-title">
          <h2>Available Datasets</h2>

          <button
            className="action-btn"
            onClick={handleRefresh}
            disabled={loading}
          >
            {loading ? 'Refreshing...' : '↻ Refresh'}
          </button>
        </div>

        <form
          onSubmit={handleSearchSubmit}
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            gap: '10px',
            marginBottom: '18px',
            alignItems: 'center'
          }}
        >
          <input
            type="text"
            placeholder="Search by dataset or file name..."
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            aria-label="Search datasets"
            style={{
              flex: '1 1 220px',
              padding: '9px 12px',
              border: '1px solid #d6dfeb',
              borderRadius: '8px',
              fontSize: '14px'
            }}
          />

          <button type="submit" className="action-btn">
            Search
          </button>

          {searchQuery && (
            <button
              type="button"
              className="back-button"
              onClick={handleClearSearch}
            >
              Clear
            </button>
          )}

          <select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => {
              setLoading(true)
              setPage(1)
              setStatusFilter(e.target.value)
            }}
            style={{
              padding: '9px 12px',
              border: '1px solid #d6dfeb',
              borderRadius: '8px',
              background: '#ffffff',
              fontSize: '14px'
            }}
          >
            <option value="">All Statuses</option>
            <option value="uploaded">Uploaded</option>
            <option value="processed">Processed</option>
          </select>

          <select
            aria-label="Sort datasets"
            value={sortOption}
            onChange={(e) => {
              setLoading(true)
              setPage(1)
              setSortOption(e.target.value)
            }}
            style={{
              padding: '9px 12px',
              border: '1px solid #d6dfeb',
              borderRadius: '8px',
              background: '#ffffff',
              fontSize: '14px'
            }}
          >
            {SORT_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </form>

        {loading && <p>Loading datasets...</p>}

        {error && <p className="upload-error">{error}</p>}

        {!loading && !error && (
          <>
            <div className="table-wrapper">
              <table className="dataset-table">
                <thead>
                  <tr>
                    <th>Dataset</th>
                    <th>Records</th>
                    <th>Status</th>
                    <th>Uploaded</th>
                    <th>Action</th>
                  </tr>
                </thead>

                <tbody>
                  {datasets.length === 0 ? (
                    <tr>
                      <td colSpan="5">
                        {searchQuery || statusFilter
                          ? 'No datasets match your search or filter criteria.'
                          : 'No datasets uploaded yet.'}
                      </td>
                    </tr>
                  ) : (
                    datasets.map((data) => (
                      <tr key={data.id}>
                        <td>{data.file_name}</td>
                        <td>{data.row_count ?? 0}</td>
                        <td>
                          <span
                            className={`status ${(data.status || 'uploaded').toLowerCase()}`}
                          >
                            {data.status || 'Uploaded'}
                          </span>
                        </td>
                        <td>
                          {data.created_at
                            ? new Date(data.created_at).toLocaleDateString()
                            : '-'}
                        </td>
                        <td>
                          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                            {onPreview && (
                              <button
                                className="action-btn"
                                onClick={() => onPreview(data.id)}
                              >
                                Preview
                              </button>
                            )}

                            <button
                              className="action-btn"
                              onClick={() => onDetect(data.id)}
                            >
                              View / Detect
                            </button>

                            <button
                              className="action-btn"
                              onClick={() => onQuality(data.id)}
                            >
                              Quality Report
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>

            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                marginTop: '18px',
                flexWrap: 'wrap',
                gap: '12px'
              }}
            >
              <span className="table-subtitle" style={{ marginTop: 0 }}>
                Showing {datasets.length} of {total} dataset{total === 1 ? '' : 's'}
              </span>

              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <button
                  type="button"
                  className="back-button"
                  disabled={page <= 1}
                  onClick={() => {
                    setLoading(true)
                    setPage((p) => Math.max(1, p - 1))
                  }}
                >
                  ← Previous
                </button>

                <span style={{ fontSize: '14px', color: '#475569' }}>
                  Page {page} of {totalPages}
                </span>

                <button
                  type="button"
                  className="back-button"
                  disabled={page >= totalPages}
                  onClick={() => {
                    setLoading(true)
                    setPage((p) => Math.min(totalPages, p + 1))
                  }}
                >
                  Next →
                </button>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  )
}

export default MyDatasets
