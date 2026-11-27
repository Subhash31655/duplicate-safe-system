import { useEffect, useState } from 'react'
import { apiClient } from './api/client'

function formatFileSize(bytes) {
  if (bytes === null || bytes === undefined) return '-'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function DatasetDetail({
  datasetId,
  backLabel = '← My Datasets',
  onBack,
  onDetect,
  onQuality,
  onHistory
}) {
  const [detail, setDetail] = useState(null)
  const [preview, setPreview] = useState(null)
  const [loading, setLoading] = useState(Boolean(datasetId))
  const [previewLoading, setPreviewLoading] = useState(false)
  const [error, setError] = useState('')
  const [page, setPage] = useState(1)
  const [searchInput, setSearchInput] = useState('')
  const [searchQuery, setSearchQuery] = useState('')

  const pageSize = 25

  useEffect(() => {
    if (!datasetId) {
      return
    }

    let cancelled = false

    apiClient
      .getDatasetDetail(datasetId)
      .then((data) => {
        if (!cancelled) {
          setDetail(data)
          setError('')
        }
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
  }, [datasetId])

  useEffect(() => {
    if (!datasetId) {
      return
    }

    let cancelled = false

    apiClient
      .getDatasetPreview(datasetId, {
        page,
        pageSize,
        search: searchQuery
      })
      .then((data) => {
        if (!cancelled) {
          setPreview(data)
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err.message)
        }
      })
      .finally(() => {
        if (!cancelled) {
          setPreviewLoading(false)
        }
      })

    return () => {
      cancelled = true
    }
  }, [datasetId, page, pageSize, searchQuery])

  const effectiveError = !datasetId
    ? 'Please select a dataset from My Datasets first.'
    : error
  const effectiveLoading = Boolean(datasetId) && loading

  function handleSearchSubmit(e) {
    e.preventDefault()
    setPreviewLoading(true)
    setPage(1)
    setSearchQuery(searchInput.trim())
  }

  function handleClearSearch() {
    setSearchInput('')
    if (searchQuery) {
      setPreviewLoading(true)
      setPage(1)
      setSearchQuery('')
    }
  }

  const columns = preview?.columns?.length
    ? preview.columns
    : detail?.columns || []

  return (
    <div className="module-page">
      <div className="module-header">
        <button className="back-button" onClick={onBack}>
          {backLabel}
        </button>

        <div>
          <h1>{detail?.dataset_name || 'Dataset Details'}</h1>
          <p>{detail?.file_name || 'Inspect dataset metadata and raw records.'}</p>
        </div>
      </div>

      {effectiveLoading && (
        <div className="dataset-card">
          <p>Loading dataset details...</p>
        </div>
      )}

      {effectiveError && (
        <div className="dataset-card">
          <p className="upload-error">{effectiveError}</p>
        </div>
      )}

      {!effectiveLoading && !effectiveError && detail && (
        <>
          <div className="detection-summary">
            <div className="summary-card">
              <span>Records</span>
              <strong>{detail.row_count ?? 0}</strong>
            </div>

            <div className="summary-card">
              <span>Columns</span>
              <strong>{detail.column_count ?? columns.length}</strong>
            </div>

            <div className="summary-card">
              <span>File Size</span>
              <strong>{formatFileSize(detail.file_size)}</strong>
            </div>

            <div className="summary-card">
              <span>Status</span>
              <strong style={{ textTransform: 'capitalize' }}>
                {detail.status || 'uploaded'}
              </strong>
            </div>
          </div>

          <div className="dataset-card" style={{ marginBottom: '24px' }}>
            <div className="dataset-title">
              <div>
                <h2>Dataset Metadata & Actions</h2>
                <p className="table-subtitle">
                  Original CSV integrity and quick processing actions.
                </p>
              </div>

              <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                <button
                  className="action-btn"
                  onClick={() => onDetect(detail.id)}
                >
                  Detect Duplicates
                </button>
                <button
                  className="action-btn"
                  onClick={() => onQuality(detail.id)}
                >
                  Quality Report
                </button>
                <button
                  className="action-btn"
                  onClick={() => onHistory(detail.id)}
                >
                  Processing History
                </button>
              </div>
            </div>

            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
                gap: '12px',
                fontSize: '14px',
                color: '#475569'
              }}
            >
              <div>
                <strong>Dataset ID:</strong> {detail.id}
              </div>
              <div>
                <strong>Uploaded:</strong>{' '}
                {detail.created_at
                  ? new Date(detail.created_at).toLocaleString()
                  : '-'}
              </div>
              <div>
                <strong>Detected Duplicates:</strong> {detail.duplicate_count ?? 0}
              </div>
              <div>
                <strong>Encoding / Delimiter:</strong>{' '}
                {detail.encoding || 'utf-8'} /{' '}
                {detail.delimiter === '\t' ? 'TAB' : detail.delimiter || ','}
              </div>
              <div style={{ gridColumn: '1 / -1', overflowWrap: 'anywhere' }}>
                <strong>SHA-256:</strong>{' '}
                <code>{detail.sha256_hash || 'Not computed'}</code>
              </div>
            </div>

            {columns.length > 0 && (
              <div style={{ marginTop: '16px' }}>
                <strong style={{ fontSize: '14px', color: '#475569' }}>
                  Columns ({columns.length}):
                </strong>
                <div
                  style={{
                    display: 'flex',
                    flexWrap: 'wrap',
                    gap: '8px',
                    marginTop: '8px'
                  }}
                >
                  {columns.map((col) => (
                    <span
                      key={col}
                      style={{
                        padding: '4px 10px',
                        borderRadius: '16px',
                        background: '#eaf2ff',
                        color: '#1677ed',
                        fontSize: '13px',
                        fontWeight: 600
                      }}
                    >
                      {col}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </div>

          <div className="dataset-card">
            <div className="dataset-title">
              <div>
                <h2>Record Preview</h2>
                <p className="table-subtitle">
                  Raw dataset values preserved verbatim
                  {preview?.source === 'database'
                    ? ' (PostgreSQL dataset_records).'
                    : preview?.source === 'csv_fallback'
                      ? ' (read-only CSV fallback).'
                      : '.'}
                </p>
              </div>
            </div>

            {preview && !preview.preview_available ? (
              <p className="table-subtitle">
                {preview.message || 'Preview is not available for this dataset.'}
              </p>
            ) : (
              <>
                <form
                  onSubmit={handleSearchSubmit}
                  style={{
                    display: 'flex',
                    gap: '10px',
                    marginBottom: '16px',
                    flexWrap: 'wrap'
                  }}
                >
                  <input
                    type="text"
                    placeholder="Search record values..."
                    value={searchInput}
                    onChange={(e) => setSearchInput(e.target.value)}
                    aria-label="Search record values"
                    style={{
                      flex: '1 1 220px',
                      padding: '9px 12px',
                      border: '1px solid #d6dfeb',
                      borderRadius: '8px',
                      fontSize: '14px'
                    }}
                  />
                  <button type="submit" className="action-btn">
                    Filter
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
                </form>

                {previewLoading ? (
                  <p>Loading records...</p>
                ) : (
                  <>
                    <div className="table-wrapper">
                      <table className="dataset-table">
                        <thead>
                          <tr>
                            <th>Row</th>
                            {columns.map((col) => (
                              <th key={col}>{col}</th>
                            ))}
                          </tr>
                        </thead>

                        <tbody>
                          {!preview || preview.records.length === 0 ? (
                            <tr>
                              <td colSpan={columns.length + 1}>
                                No matching records found.
                              </td>
                            </tr>
                          ) : (
                            preview.records.map((rec) => (
                              <tr key={rec.source_row_id}>
                                <td>{rec.source_row_id + 1}</td>
                                {columns.map((col) => {
                                  const rawVal = rec.values?.[col]
                                  return (
                                    <td key={col}>
                                      {rawVal === '' || rawVal === undefined || rawVal === null ? (
                                        <span style={{ color: '#94a3b8' }}>—</span>
                                      ) : (
                                        String(rawVal)
                                      )}
                                    </td>
                                  )
                                })}
                              </tr>
                            ))
                          )}
                        </tbody>
                      </table>
                    </div>

                    {preview && (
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
                          Showing {preview.records.length} of {preview.total} record
                          {preview.total === 1 ? '' : 's'}
                        </span>

                        <div
                          style={{
                            display: 'flex',
                            alignItems: 'center',
                            gap: '10px'
                          }}
                        >
                          <button
                            type="button"
                            className="back-button"
                            disabled={page <= 1}
                            onClick={() => {
                              setPreviewLoading(true)
                              setPage((p) => Math.max(1, p - 1))
                            }}
                          >
                            ← Previous
                          </button>

                          <span style={{ fontSize: '14px', color: '#475569' }}>
                            Page {page} of {preview.total_pages || 1}
                          </span>

                          <button
                            type="button"
                            className="back-button"
                            disabled={page >= (preview.total_pages || 1)}
                            onClick={() => {
                              setPreviewLoading(true)
                              setPage((p) =>
                                Math.min(preview.total_pages || 1, p + 1)
                              )
                            }}
                          >
                            Next →
                          </button>
                        </div>
                      </div>
                    )}
                  </>
                )}
              </>
            )}
          </div>
        </>
      )}
    </div>
  )
}

export default DatasetDetail
