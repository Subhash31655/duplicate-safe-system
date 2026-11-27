
import { useEffect, useState } from 'react'

function ProcessingHistory({ datasetId, onBack }) {
  const [history, setHistory] = useState([])
  const [totalJobs, setTotalJobs] = useState(0)
  const [mergeResults, setMergeResults] = useState([])
  const [loading, setLoading] = useState(Boolean(datasetId))
  const [error, setError] = useState('')

  useEffect(() => {
    if (!datasetId) {
      return
    }

    let cancelled = false

    const fetchHistory = async () => {
      try {
        const [historyResponse, mergeResponse] = await Promise.all([
          fetch(`http://127.0.0.1:8000/datasets/${datasetId}/processing-history`),
          fetch(`http://127.0.0.1:8000/datasets/${datasetId}/merge-results`)
        ])

        if (!historyResponse.ok || !mergeResponse.ok) {
          throw new Error('Failed to fetch processing history.')
        }

        const historyData = await historyResponse.json()
        const mergeData = await mergeResponse.json()

        if (cancelled) return

        setHistory(historyData.history || [])
        setTotalJobs(historyData.total_jobs || 0)
        setMergeResults(mergeData.results || [])
        setError('')
      } catch (err) {
        if (!cancelled) {
          setError(err.message || 'Something went wrong.')
        }
      } finally {
        if (!cancelled) {
          setLoading(false)
        }
      }
    }

    fetchHistory()

    return () => {
      cancelled = true
    }
  }, [datasetId])

  const effectiveError = !datasetId ? 'Please select a dataset first.' : error
  const effectiveLoading = Boolean(datasetId) && loading

  const completedJobs = history.filter(
    job => job.status?.toLowerCase() === 'completed'
  ).length

  const recordsProcessed = history.reduce(
    (total, job) => total + (job.processed_records || 0),
    0
  )

  const duplicatesResolved = mergeResults.reduce(
    (total, result) => total + (result.duplicates_removed || 0),
    0
  )

  const formatDate = (dateString) => {
    if (!dateString) return { date: '-', time: '-' }

    const date = new Date(dateString)

    return {
      date: date.toLocaleDateString('en-IN', {
        day: '2-digit',
        month: 'short',
        year: 'numeric'
      }),
      time: date.toLocaleTimeString('en-IN', {
        hour: '2-digit',
        minute: '2-digit'
      })
    }
  }

  return (
    <div className="module-page">

      <div className="module-header">
        <button className="back-button" onClick={onBack}>
          ← Dashboard
        </button>

        <div>
          <h1>Processing History</h1>
          <p>
            View previous duplicate detection and data merge operations.
          </p>
        </div>
      </div>

      {effectiveLoading ? (
        <div className="dataset-card">
          <p>Loading processing history...</p>
        </div>
      ) : effectiveError ? (
        <div className="dataset-card">
          <p>{effectiveError}</p>
          <button onClick={() => window.location.reload()}>
            Retry
          </button>
        </div>
      ) : (
        <>
          <div className="detection-summary">

            <div className="summary-card">
              <span>Total Jobs</span>
              <strong>{totalJobs}</strong>
            </div>

            <div className="summary-card">
              <span>Completed</span>
              <strong>{completedJobs}</strong>
            </div>

            <div className="summary-card">
              <span>Records Processed</span>
              <strong>{recordsProcessed.toLocaleString('en-IN')}</strong>
            </div>

            <div className="summary-card">
              <span>Duplicates Resolved</span>
              <strong>{duplicatesResolved}</strong>
            </div>

          </div>

          <div className="dataset-card">

            <div className="dataset-title">
              <div>
                <h2>Processing Jobs</h2>
                <p className="table-subtitle">
                  History of dataset processing and safe merge operations.
                </p>
              </div>
            </div>

            <div className="history-table-wrapper">

              <table className="dataset-table">

                <thead>
                  <tr>
                    <th>Job ID</th>
                    <th>Operation</th>
                    <th>Total Records</th>
                    <th>Processed Records</th>
                    <th>Status</th>
                    <th>Date</th>
                  </tr>
                </thead>

                <tbody>

                  {history.length === 0 ? (
                    <tr>
                      <td colSpan="6">No processing history available.</td>
                    </tr>
                  ) : (
                    history.map((job) => {
                      const formatted = formatDate(job.created_at)

                      return (
                        <tr key={job.job_id}>
                          <td>
                            <strong>JOB-{job.job_id}</strong>
                          </td>

                          <td>
                            {job.job_type === 'safe_merge'
                              ? 'Safe Merge'
                              : job.job_type === 'duplicate_detection'
                                ? 'Duplicate Detection'
                                : job.job_type}
                          </td>

                          <td>{job.total_records ?? 0}</td>

                          <td>{job.processed_records ?? 0}</td>

                          <td>
                            <span
                              className={`status ${job.status?.toLowerCase()}`}
                            >
                              {job.status}
                            </span>
                          </td>

                          <td>
                            <div className="history-date">
                              <strong>{formatted.date}</strong>
                              <span>{formatted.time}</span>
                            </div>
                          </td>
                        </tr>
                      )
                    })
                  )}

                </tbody>

              </table>

            </div>
          </div>

          <div className="dataset-card">

            <h2>Processing Workflow</h2>

            <p className="table-subtitle">
              Each processing job follows the same data quality workflow.
            </p>

            <div className="history-flow">

              <div className="history-step">
                <div className="history-step-number">1</div>
                <strong>Upload</strong>
                <span>Dataset received</span>
              </div>

              <div className="history-arrow">→</div>

              <div className="history-step">
                <div className="history-step-number">2</div>
                <strong>Detection</strong>
                <span>Find duplicates</span>
              </div>

              <div className="history-arrow">→</div>

              <div className="history-step">
                <div className="history-step-number">3</div>
                <strong>Diagnostics</strong>
                <span>Analyze conflicts</span>
              </div>

              <div className="history-arrow">→</div>

              <div className="history-step">
                <div className="history-step-number">4</div>
                <strong>Repair</strong>
                <span>Resolve conflicts</span>
              </div>

              <div className="history-arrow">→</div>

              <div className="history-step">
                <div className="history-step-number">5</div>
                <strong>Merge</strong>
                <span>Validate & merge</span>
              </div>

            </div>

          </div>

          <div className="detection-footer">
            Showing {history.length} processing jobs for Dataset ID {datasetId}.
          </div>
        </>
      )}

    </div>
  )
}
export default ProcessingHistory
