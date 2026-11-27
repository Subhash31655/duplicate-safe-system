
import { useEffect, useState, useCallback } from 'react'

function MyDatasets({ onBack, onDetect, onQuality }) {
  const [datasets, setDatasets] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const loadDatasets = useCallback(async () => {
    const response = await fetch(
      'http://127.0.0.1:8000/datasets'
    )

    if (!response.ok) {
      throw new Error('Failed to load datasets.')
    }

    const data = await response.json()

    return Array.isArray(data) ? data : data.datasets || []
  }, [])

  const fetchDatasets = useCallback(async () => {
    try {
      setLoading(true)
      setError('')
      const list = await loadDatasets()
      setDatasets(list)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [loadDatasets])

  useEffect(() => {
    let cancelled = false

    loadDatasets()
      .then((list) => {
        if (!cancelled) {
          setDatasets(list)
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
  }, [loadDatasets])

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
            onClick={fetchDatasets}
            disabled={loading}
          >
            {loading ? 'Refreshing...' : '↻ Refresh'}
          </button>
        </div>

        {loading && <p>Loading datasets...</p>}

        {error && <p className="upload-error">{error}</p>}

        {!loading && !error && (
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
                    No datasets uploaded yet.
                  </td>
                </tr>
              ) : (
                datasets.map((data) => (
                  <tr key={data.id}>
                    <td>{data.file_name}</td>
                    <td>{data.row_count}</td>
                    <td>
                      <span className={`status ${(data.status || 'uploaded').toLowerCase()}`}>
                        {data.status || 'Uploaded'}
                      </span>
                    </td>
                    <td>
                      {data.created_at
                        ? new Date(data.created_at).toLocaleDateString()
                        : '-'}
                    </td>
                    <td>
                      <div style={{ display: 'flex', gap: '8px' }}>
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
        )}
      </div>
    </div>
  )
}

export default MyDatasets
