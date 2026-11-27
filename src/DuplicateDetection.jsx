import { useState, useRef } from 'react'
function DuplicateDetection({ datasetId, onBack, onReview }) {
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const requestInProgress = useRef(false)
  async function detectDuplicates() {
    if (!datasetId || loading || requestInProgress.current) return

    requestInProgress.current = true
    setLoading(true)
    setError('')

    try {
      const response = await fetch(
        `http://127.0.0.1:8000/datasets/${datasetId}/detect-duplicates`,
        {
          method: 'POST'
        }
      )

      const data = await response.json()

      if (!response.ok) {
        throw new Error(data.detail || 'Duplicate detection failed.')
      }

      setResult(data)
    } catch (err) {
      setError(err.message)
    } finally {
      requestInProgress.current = false
      setLoading(false)
    }
  }

  // Confirmed duplicate groups
  const duplicateGroups = result?.groups || []

  // Possible duplicate groups
  const possibleGroups = result?.possible_groups || []

  // Flatten confirmed duplicate records
  const records = duplicateGroups.flatMap((group) =>
    group.records.map((record, index) => ({
      ...record,
      groupNumber: group.group_number,
      recordNumber: index + 1,
      similarity: group.similarity_score
    }))
  )

  return (
    <div className="module-page">
      <div className="module-header">
        <button className="back-button" onClick={onBack}>
          ← My Datasets
        </button>

        <div>
          <h1>Duplicate Detection</h1>
          <p>
            Identify exact and possible duplicate records in your dataset.
          </p>
        </div>
      </div>

      {datasetId && (
        <div className="dataset-card">
          <h2>Run Duplicate Detection</h2>

          <p className="table-subtitle">
            Analyze your dataset and identify duplicate records.
          </p>

          
  <button
    className="action-btn"
    disabled={loading}
    onClick={async () => {
      if (loading) return

      if (result) {
        const confirmed = window.confirm(
          'Are you sure you want to run duplicate detection again?'
        )

        if (!confirmed) return
      }

      await detectDuplicates()
    }}
  >
    {loading
      ? 'Detecting...'
      : result
        ? 'Run Detection Again'
        : 'Start Detection'}
  </button>

        </div>
      )}

      {!datasetId && (
        <div className="dataset-card">
          Please select a dataset from My Datasets first.
        </div>
      )}

      {loading && (
        <div className="dataset-card">
          Detecting duplicates... Please wait.
        </div>
      )}

      {error && (
        <div className="dataset-card">
          <p className="upload-error">{error}</p>
          <button
            className="action-btn"
            onClick={detectDuplicates}
          >
            Try Again
          </button>
        </div>
      )}

      {result && (
        <>
          {/* Detection Summary */}
          <div className="detection-summary">
            <div className="summary-card">
              <span>Dataset ID</span>
              <strong>{result.dataset_id}</strong>
            </div>

            <div className="summary-card">
              <span>Total Records</span>
              <strong>{result.total_records}</strong>
            </div>

            <div className="summary-card">
              <span>Exact Duplicate Records</span>
              <strong>{result.duplicate_records}</strong>
            </div>

            <div className="summary-card">
              <span>Exact Duplicate Groups</span>
              <strong>{result.duplicate_groups}</strong>
            </div>

            <div className="summary-card">
              <span>Possible Duplicate Groups</span>
              <strong>{result.possible_duplicate_groups || 0}</strong>
            </div>
          </div>

          {/* Detection Status */}
          <div className="detection-status">
            <div>
              <strong>Detection completed</strong>
              <p>
                Exact duplicates and possible matches have been identified.
              </p>
            </div>

            <span className="completed-badge">
              ✓ Completed
            </span>
          </div>

          {/* Exact Duplicate Groups */}
          <div className="dataset-card">
            <div className="dataset-title">
              <div>
                <h2>Confirmed Duplicate Groups</h2>
                <p className="table-subtitle">
                  Records identified as duplicates by the detection engine.
                </p>
              </div>
            </div>

            <div className="table-wrapper">
              <table className="dataset-table">
                <thead>
                  <tr>
                    <th>Group ID</th>
                    <th>Records</th>
                    <th>Similarity</th>
                    <th>Status</th>
                    <th>Action</th>
                  </tr>
                </thead>

                <tbody>
                  {duplicateGroups.length === 0 ? (
                    <tr>
                      <td colSpan="5">
                        No duplicate groups found.
                      </td>
                    </tr>
                  ) : (
                    duplicateGroups.map((group) => (
                      <tr key={group.group_number}>
                        <td>
                          <strong>
                            DG-{String(group.group_number).padStart(3, '0')}
                          </strong>
                        </td>

                        <td>{group.duplicate_count}</td>

                        <td>
                          <strong>{group.similarity_score}%</strong>
                        </td>

                        <td>
                          <span className="match-badge">
                            Review
                          </span>
                        </td>

                        <td>
                          <button
                            className="action-btn"
                            onClick={() =>
                              onReview({
                                ...group,
                                datasetId
                              })
                            }
                          >
                            Review
                          </button>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {/* Possible Duplicate Groups */}
          <div className="dataset-card">
            <div className="dataset-title">
              <div>
                <h2>Possible Duplicate Groups</h2>
                <p className="table-subtitle">
                  Similar records that require manual verification before
                  they can be considered for merging.
                </p>
              </div>
            </div>

            {possibleGroups.length === 0 ? (
              <p>No possible duplicate records found.</p>
            ) : (
              <div className="table-wrapper">
                <table className="dataset-table">
                  <thead>
                    <tr>
                      <th>Group ID</th>
                      <th>Customer IDs</th>
                      <th>Names</th>
                      <th>Similarity</th>
                      <th>Reason</th>
                      <th>Status</th>
                    </tr>
                  </thead>

                  <tbody>
                    {possibleGroups.map((group) => (
                      <tr key={group.group_number}>
                        <td>
                          <strong>
                            PG-{String(group.group_number).padStart(3, '0')}
                          </strong>
                        </td>

                        <td>
                          {group.records
                            .map((record) => record.customer_id ?? '-')
                            .join(' / ')}
                        </td>

                        <td>
                          {group.records
                            .map((record) => record.name ?? '-')
                            .join(' / ')}
                        </td>

                        <td>
                          <strong>{group.similarity_score}%</strong>
                        </td>

                        <td>{group.reason}</td>

                        <td>
                          <span className="match-badge">
                            Manual Review
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Possible Match Record Details */}
          {possibleGroups.length > 0 && (
            <div className="dataset-card">
              <div className="dataset-title">
                <div>
                  <h2>Possible Matching Record Details</h2>
                  <p className="table-subtitle">
                    Compare the individual records before confirming a match.
                  </p>
                </div>
              </div>

              {possibleGroups.map((group) => (
                <div
                  key={group.group_number}
                  className="possible-match-details"
                  style={{ marginBottom: '20px' }}
                >
                  <h3>
                    PG-{String(group.group_number).padStart(3, '0')}
                  </h3>

                  <p>
                    <strong>Reason:</strong> {group.reason}
                  </p>

                  <div className="table-wrapper">
                    <table className="dataset-table">
                      <thead>
                        <tr>
                          <th>Field</th>
                          {group.records.map((record, index) => (
                            <th key={index}>
                              Record {index + 1}
                            </th>
                          ))}
                        </tr>
                      </thead>

                      <tbody>
                        {Object.keys(group.records[0] || {}).map((key) => (
                          <tr key={key}>
                            <td>
                              <strong>{key}</strong>
                            </td>

                            {group.records.map((record, index) => (
                              <td key={index}>
                                {String(record[key] ?? '-')}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Confirmed Duplicate Records */}
          <div className="dataset-card detection-records">
            <div className="dataset-title">
              <div>
                <h2>Detected Matching Records</h2>
                <p className="table-subtitle">
                  Records belonging to confirmed duplicate groups.
                </p>
              </div>
            </div>

            {records.length === 0 ? (
              <p>No matching records available.</p>
            ) : (
              <div className="table-wrapper">
                <table className="dataset-table">
                  <thead>
                    <tr>
                      <th>Group</th>

                      {Object.keys(records[0])
                        .filter((key) =>
                          ![
                            'groupNumber',
                            'recordNumber',
                            'similarity'
                          ].includes(key)
                        )
                        .map((key) => (
                          <th key={key}>{key}</th>
                        ))}

                      <th>Similarity</th>
                    </tr>
                  </thead>

                  <tbody>
                    {records.map((record, index) => (
                      <tr key={`${record.groupNumber}-${index}`}>
                        <td>
                          DG-{String(record.groupNumber).padStart(3, '0')}
                        </td>

                        {Object.keys(records[0])
                          .filter((key) =>
                            ![
                              'groupNumber',
                              'recordNumber',
                              'similarity'
                            ].includes(key)
                          )
                          .map((key) => (
                            <td key={key}>
                              {String(record[key] ?? '')}
                            </td>
                          ))}

                        <td>
                          <span className="similarity-score">
                            {record.similarity}%
                          </span>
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

export default DuplicateDetection
