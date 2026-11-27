
import { useEffect, useState, useCallback } from 'react'

function DataQuality({ datasetId, onBack }) {
  const [report, setReport] = useState(null)
  const [records, setRecords] = useState([])
  const [columns, setColumns] = useState([])
  const [loading, setLoading] = useState(true)
  const [recordsLoading, setRecordsLoading] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [editingRow, setEditingRow] = useState(null)
  const [draft, setDraft] = useState({})
  const [saving, setSaving] = useState(false)

  const qualityScore = report?.quality_score ?? 0

  const scoreColor =
    qualityScore >= 80
      ? '#16a34a'
      : qualityScore >= 50
        ? '#f59e0b'
        : '#dc2626'

  const loadReport = useCallback(async () => {
    const response = await fetch(
      `http://127.0.0.1:8000/datasets/${datasetId}/quality-report`
    )

    if (!response.ok) {
      throw new Error('Failed to generate quality report.')
    }

    const data = await response.json()
    setReport(data)
  }, [datasetId])

  const loadRecords = useCallback(async () => {
    setRecordsLoading(true)

    try {
      const response = await fetch(
        `http://127.0.0.1:8000/datasets/${datasetId}/quality-records`
      )

      if (!response.ok) {
        throw new Error('Failed to retrieve dataset records.')
      }

      const data = await response.json()

      setRecords(data.records)
      setColumns(data.columns)
    } finally {
      setRecordsLoading(false)
    }
  }, [datasetId])

  useEffect(() => {
    async function initialize() {
      try {
        setLoading(true)
        setError('')

        await Promise.all([loadReport(), loadRecords()])
      } catch (err) {
        setError(err.message)
      } finally {
        setLoading(false)
      }
    }

    initialize()
  }, [loadReport, loadRecords])

  function startEditing(record) {
    setEditingRow(record.row_index)
    setDraft({ ...record.values })
    setError('')
    setSuccess('')
  }

  function cancelEditing() {
    setEditingRow(null)
    setDraft({})
  }

  function handleChange(column, value) {
    setDraft(previous => ({
      ...previous,
      [column]: value
    }))
  }

  async function saveRecord(rowIndex) {
    try {
      setSaving(true)
      setError('')
      setSuccess('')

      const response = await fetch(
        `http://127.0.0.1:8000/datasets/${datasetId}/quality-records/${rowIndex}`,
        {
          method: 'PUT',
          headers: {
            'Content-Type': 'application/json'
          },
          body: JSON.stringify({
            values: draft
          })
        }
      )

      const data = await response.json()

      if (!response.ok) {
        throw new Error(data.detail || 'Failed to save corrections.')
      }

      setSuccess('Record updated successfully!')

      setEditingRow(null)
      setDraft({})

      await Promise.all([loadRecords(), loadReport()])
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="module-page">
      <div className="module-header">
        <button className="back-button" onClick={onBack}>
          ← My Datasets
        </button>

        <div>
          <h1>Data Quality Report</h1>
          <p>Analyze missing values and data type inconsistencies.</p>
        </div>
      </div>

      {loading && <p>Generating quality report...</p>}

      {error && <p className="upload-error">{error}</p>}

      {success && (
        <p style={{ color: '#16a34a', fontWeight: '600' }}>
          {success}
        </p>
      )}

      {report && (
        <>
          <div className="dataset-card">
            <h2>{report.dataset_name}</h2>

            <a
              href={`http://127.0.0.1:8000/datasets/${datasetId}/quality-report/pdf`}
              className="download-pdf-button"
              download
            >
              ↓ Download PDF Report
            </a>
            <a
              href={`http://127.0.0.1:8000/datasets/${datasetId}/download-quality-csv`}
              className="download-pdf-button"
              download
            >
              ↓ Download Corrected CSV
            </a>
            <div className="quality-score-section">
              <div
                className="quality-score-circle"
                style={{
                  background: `conic-gradient(${scoreColor} ${qualityScore}%, #e5e7eb ${qualityScore}% 100%)`
                }}
              >
                <div className="quality-score-inner">
                  <strong>{qualityScore}</strong>
                  <span>/ 100</span>
                </div>
              </div>

              <div>
                <h3>Data Quality Score</h3>
                <p style={{ color: scoreColor }}>
                  {qualityScore >= 80
                    ? 'Good Quality'
                    : qualityScore >= 50
                      ? 'Moderate Quality'
                      : 'Poor Quality'}
                </p>
              </div>
            </div>

            <div className="quality-metrics-grid">
              {[
                ['Total Records', report.total_records],
                ['Total Columns', report.total_columns],
                ['Missing Values', report.total_missing_values],
                ['Duplicate Records', report.duplicate_records],
                ['Invalid Emails', report.total_invalid_emails],
                ['Invalid Phone Numbers', report.total_invalid_phone_numbers],
                ['Inconsistent Values', report.total_inconsistent_values],
                ['Total Quality Issues', report.total_quality_issues],
                ['Quality Status', report.quality_status.toUpperCase()]
              ].map(([label, value]) => (
                <div className="quality-metric-card" key={label}>
                  <span>{label}</span>
                  <h3>{value}</h3>
                </div>
              ))}
            </div>
          </div>

          <div className="dataset-card">
            <h2>Column-wise Analysis</h2>

            <div style={{ overflowX: 'auto' }}>
              <table className="dataset-table">
                <thead>
                  <tr>
                    <th>Invalid Emails</th>
                    <th>Invalid Phone Numbers</th>
                    <th>Column</th>
                    <th>Data Type</th>
                    <th>Missing Values</th>
                    <th>Unique Values</th>
                    <th>Data Type Status</th>
                    <th>Inconsistent Values</th>
                  </tr>
                </thead>

                <tbody>
                  {report.columns.map((column, index) => (
                    <tr key={index}>
                      <td>
                        {column.invalid_emails?.length
                          ? column.invalid_emails.join(', ')
                          : '-'}
                      </td>
                      <td>
                        {column.invalid_phone_numbers?.length
                          ? column.invalid_phone_numbers.join(', ')
                          : '-'}
                      </td>
                      <td>{column.column_name}</td>
                      <td>{column.data_type}</td>
                      <td>
                        {column.missing_values} ({column.missing_percentage}%)
                      </td>
                      <td>{column.unique_values}</td>
                      <td>{column.data_type_status}</td>
                      <td>
                        {column.inconsistent_values?.length
                          ? column.inconsistent_values.join(', ')
                          : '-'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Data Cleaning and Repair */}
          <div className="dataset-card">
            <h2>Data Cleaning & Repair</h2>

            <p>
              Edit missing or invalid values and save the corrected records.
            </p>

            {recordsLoading ? (
              <p>Loading dataset records...</p>
            ) : (
              <div style={{ overflowX: 'auto' }}>
                <table className="dataset-table">
                  <thead>
                    <tr>
                      <th>Row</th>

                      {columns.map(column => (
                        <th key={column}>{column}</th>
                      ))}

                      <th>Action</th>
                    </tr>
                  </thead>

                  <tbody>
                    {records.map(record => (
                      <tr key={record.row_index}>
                        <td>{record.row_index + 1}</td>

                        {columns.map(column => (
                          <td key={column}>
                            {editingRow === record.row_index ? (
                              <input
                                type="text"
                                value={draft[column] ?? ''}
                                onChange={e =>
                                  handleChange(column, e.target.value)
                                }
                                style={{
                                  width: '130px',
                                  padding: '6px'
                                }}
                              />
                            ) : (
                              record.values[column] || (
                                <span style={{ color: '#dc2626' }}>
                                  Missing
                                </span>
                              )
                            )}
                          </td>
                        ))}

                        <td>
                          {editingRow === record.row_index ? (
                            <div style={{
                              display: 'flex',
                              gap: '6px'
                            }}>
                              <button
                                onClick={() => saveRecord(record.row_index)}
                                disabled={saving}
                              >
                                {saving ? 'Saving...' : 'Save'}
                              </button>

                              <button
                                onClick={cancelEditing}
                                disabled={saving}
                              >
                                Cancel
                              </button>
                            </div>
                          ) : (
                            <button
                              onClick={() => startEditing(record)}
                              disabled={editingRow !== null}
                            >
                              Edit
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  )
}

export default DataQuality
